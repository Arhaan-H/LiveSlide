"""Download USGS FDSN earthquake events and assign cell impacts."""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import numpy as np


USGS_EVENT_API = "https://earthquake.usgs.gov/fdsnws/event/1/query"


def fetch_and_map(config: dict, cells: pd.DataFrame, *, min_magnitude: float = 2.5,
                  radius_km: float = 100, output_path: str | Path | None = None) -> pd.DataFrame:
    """Query USGS by month and map event points to cells within ``radius_km``.

    The returned table is an observed USGS catalog, not a complete regional seismicity
    inventory. Set and document magnitude threshold/radius for a specific study first.
    For local India work, compare with NCS/ISC catalog coverage and completeness.
    """
    try:
        import httpx
        from sklearn.neighbors import BallTree
    except ImportError as exc:
        raise RuntimeError("Install the model package dependencies before querying USGS") from exc

    required = {"cell_id", "latitude", "longitude"}
    if required - set(cells):
        raise ValueError(f"cells must include {', '.join(sorted(required))}")
    min_lon, min_lat, max_lon, max_lat = map(float, config["bbox"])
    pad_lat = radius_km / 110.574
    pad_lon = radius_km / (111.320 * max(0.05, np.cos(np.radians((min_lat + max_lat) / 2))))
    start = date.fromisoformat(str(config["start_date"]))
    end = date.fromisoformat(str(config["end_date"]))
    cells = cells.reset_index(drop=True)
    tree = BallTree(np.radians(cells[["latitude", "longitude"]].to_numpy()), metric="haversine")
    rows: list[dict] = []
    cursor = start
    with httpx.Client(timeout=90, headers={"User-Agent": "Liveslide research pipeline/0.1"}) as client:
        while cursor <= end:
            month_end = min(date(cursor.year + (cursor.month == 12),
                                 1 if cursor.month == 12 else cursor.month + 1, 1)
                            - timedelta(days=1), end)
            response = client.get(USGS_EVENT_API, params={
                "format": "geojson", "starttime": cursor.isoformat(),
                "endtime": f"{month_end.isoformat()}T23:59:59", "minlatitude": min_lat - pad_lat,
                "maxlatitude": max_lat + pad_lat, "minlongitude": min_lon - pad_lon,
                "maxlongitude": max_lon + pad_lon, "minmagnitude": min_magnitude,
                "orderby": "time-asc", "limit": 20000,
            })
            response.raise_for_status()
            payload = response.json()
            if int((payload.get("metadata") or {}).get("count", 0)) >= 20000:
                raise RuntimeError("USGS query reached its 20,000-event limit; query a shorter date interval")
            for feature in payload.get("features", []):
                props = feature.get("properties") or {}
                coords = (feature.get("geometry") or {}).get("coordinates") or []
                if len(coords) < 3 or props.get("time") is None or props.get("mag") is None:
                    continue
                lon, lat, depth_km = map(float, coords[:3])
                # Haversine distance on a spherical Earth; include only cells in the
                # explicit influence radius. The estimate is for feature engineering,
                # not a ground-motion model.
                nearby, angular_distances = tree.query_radius(
                    np.radians([[lat, lon]]), r=radius_km / 6371.0088,
                    return_distance=True,
                )
                for index, angular in zip(nearby[0], angular_distances[0]):
                    cell = cells.iloc[int(index)]
                    rows.append({
                        "cell_id": str(cell.cell_id),
                        "event_id": str(feature.get("id", "")),
                        "event_ts": pd.to_datetime(props["time"], unit="ms", utc=True),
                        "magnitude": float(props["mag"]),
                        "depth_km": depth_km,
                        "distance_km": float(angular * 6371.0088),
                        "catalog": "USGS FDSN Event Web Service",
                        "catalog_url": props.get("url"),
                        "query_min_magnitude": float(min_magnitude),
                        "impact_radius_km": float(radius_km),
                    })
            cursor = month_end + timedelta(days=1)
    frame = pd.DataFrame(rows, columns=[
        "cell_id", "event_id", "event_ts", "magnitude", "depth_km", "distance_km",
        "catalog", "catalog_url", "query_min_magnitude", "impact_radius_km",
    ])
    if output_path is not None:
        target = Path(output_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        frame.to_parquet(target, index=False)
    return frame
