"""Prepare canonical Spark tables from the existing source ingestion outputs."""
from __future__ import annotations

import argparse
import json
from datetime import timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from ..ingest.usgs_quakes import fetch_and_map


def _map_events(events: pd.DataFrame, cells: pd.DataFrame, buffer_m: float,
                cell_km: float) -> pd.DataFrame:
    from sklearn.neighbors import BallTree

    required = {"event_date", "latitude", "longitude", "source"}
    missing = required - set(events)
    if missing:
        raise ValueError(f"Landslide inventory lacks columns: {', '.join(sorted(missing))}")
    if events.empty:
        raise ValueError("The scoped landslide inventory is empty; no supervised labels can be built")
    centres = cells.reset_index(drop=True)
    tree = BallTree(np.radians(centres[["latitude", "longitude"]].to_numpy()), metric="haversine")
    points = np.radians(events[["latitude", "longitude"]].to_numpy())
    angular, indices = tree.query(points, k=1)
    max_distance_km = (buffer_m / 1000) + float(np.sqrt(2) * cell_km / 2)
    keep = angular[:, 0] * 6371.0088 <= max_distance_km
    mapped = events.loc[keep].copy()
    mapped["cell_id"] = centres.iloc[indices[keep, 0]]["cell_id"].to_numpy()
    mapped["event_date"] = pd.to_datetime(mapped["event_date"], utc=True).dt.floor("D")
    return mapped


def prepare_tables(repo_root: str | Path, *, min_magnitude: float, quake_radius_km: float,
                   label_buffer_m: float = 1000, cell_km: float = 1.0,
                   label_window_days: int = 3) -> dict:
    """Create four Spark input tables without inventing inventory-coverage negatives.

    `data/raw/inventory_coverage.parquet` must explicitly define covered cell/date
    intervals. Forest and geologic supplements are optional input files until their
    chosen regional source products have been reviewed and harmonized.
    """
    root = Path(repo_root)
    processed = root / "data/processed"
    raw = root / "data/raw"
    required_paths = [processed / "cells.parquet", processed / "daily_rain.parquet",
                      processed / "events.parquet", raw / "inventory_coverage.parquet"]
    missing = [str(path) for path in required_paths if not path.exists()]
    if missing:
        raise FileNotFoundError("Run source ingestion and create verified coverage first: "
                                + ", ".join(missing))

    cells = pd.read_parquet(processed / "cells.parquet")
    daily = pd.read_parquet(processed / "daily_rain.parquet")
    events = pd.read_parquet(processed / "events.parquet")
    coverage = pd.read_parquet(raw / "inventory_coverage.parquet")
    if "synthetic" in cells and cells["synthetic"].fillna(False).any():
        raise ValueError("Synthetic cells cannot enter the real Spark modeling pipeline")
    if "synthetic" in events and events["synthetic"].fillna(False).any():
        raise ValueError("Synthetic landslide events cannot create real labels")

    coverage_required = {"cell_id", "coverage_start", "coverage_end", "inventory_observed"}
    if coverage_required - set(coverage):
        raise ValueError("inventory_coverage.parquet needs cell_id, coverage_start, coverage_end, inventory_observed")
    coverage = coverage.copy()
    coverage["coverage_start"] = pd.to_datetime(coverage["coverage_start"], utc=True).dt.floor("D")
    coverage["coverage_end"] = pd.to_datetime(coverage["coverage_end"], utc=True).dt.floor("D")
    def parse_coverage(value):
        if pd.isna(value):
            return None
        if isinstance(value, (bool, np.bool_)):
            return bool(value)
        if value in (1, 1.0, "1", "true", "True", "TRUE"):
            return True
        if value in (0, 0.0, "0", "false", "False", "FALSE"):
            return False
        return None

    coverage_values = coverage["inventory_observed"].map(parse_coverage)
    if coverage_values.isna().any():
        raise ValueError("inventory_observed must contain only boolean values")
    coverage["inventory_observed"] = coverage_values.astype(bool)
    if not coverage["inventory_observed"].any():
        raise ValueError("No cell/date interval is marked as inventory_observed")

    daily["ts"] = pd.to_datetime(daily["ts"], utc=True).dt.floor("D")
    if "soil_moisture" not in daily:
        daily["soil_moisture"] = np.nan
    # Each cell interval is explicitly supplied by the data steward, so a report-free
    # day only becomes a negative within that verified observation window.
    daily["inventory_observed"] = False
    by_cell = {key: group for key, group in coverage.groupby("cell_id")}
    for cell_id, indices in daily.groupby("cell_id").groups.items():
        for row in by_cell.get(cell_id, pd.DataFrame()).itertuples(index=False):
            timestamps = daily.loc[indices, "ts"]
            mask = ((timestamps >= row.coverage_start)
                    & (timestamps + pd.Timedelta(days=label_window_days) <= row.coverage_end))
            if bool(row.inventory_observed):
                daily.loc[np.asarray(indices)[mask.to_numpy()], "inventory_observed"] = True

    forest_path = raw / "forest_daily.parquet"
    if forest_path.exists():
        forest = pd.read_parquet(forest_path)
        if not {"cell_id", "ts"} <= set(forest):
            raise ValueError("forest_daily.parquet needs cell_id and ts")
        forest["ts"] = pd.to_datetime(forest["ts"], utc=True).dt.floor("D")
        daily = daily.merge(forest, on=["cell_id", "ts"], how="left", validate="one_to_one")

    geology_path = raw / "geology_static.parquet"
    if geology_path.exists():
        geology = pd.read_parquet(geology_path)
        if "cell_id" not in geology or geology["cell_id"].duplicated().any():
            raise ValueError("geology_static.parquet needs one row per cell")
        cells = cells.merge(geology, on="cell_id", how="left", validate="one_to_one")

    mapped_events = _map_events(events, cells, buffer_m=label_buffer_m, cell_km=cell_km)
    impact = fetch_and_map({"bbox": [cells.min_lon.min(), cells.min_lat.min(),
                                     cells.max_lon.max(), cells.max_lat.max()],
                            "start_date": (daily.ts.min().date() - timedelta(days=30)).isoformat(),
                            "end_date": daily.ts.max().date().isoformat()},
                           cells, min_magnitude=min_magnitude,
                           radius_km=quake_radius_km)
    target = processed / "spark_inputs"
    target.mkdir(parents=True, exist_ok=True)
    daily.to_parquet(target / "daily_drivers.parquet", index=False)
    cells.to_parquet(target / "static_cells.parquet", index=False)
    impact.to_parquet(target / "earthquake_impacts.parquet", index=False)
    mapped_events.to_parquet(target / "landslide_events.parquet", index=False)
    return {"daily_rows": len(daily), "cells": len(cells), "earthquake_cell_events": len(impact),
            "landslide_events": len(mapped_events), "inventory_observed_rows": int(daily.inventory_observed.sum()),
            "forest_data": forest_path.exists(), "geology_data": geology_path.exists(),
            "output": str(target)}


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepare standard input Parquet tables for the Spark ETL")
    parser.add_argument("--repo-root", default=".")
    parser.add_argument("--min-magnitude", type=float, required=True)
    parser.add_argument("--quake-radius-km", type=float, required=True)
    parser.add_argument("--label-window-days", type=int, default=3)
    args = parser.parse_args()
    print(json.dumps(prepare_tables(args.repo_root, min_magnitude=args.min_magnitude,
                                    quake_radius_km=args.quake_radius_km,
                                    label_window_days=args.label_window_days), indent=2))


if __name__ == "__main__":
    main()
