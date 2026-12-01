"""Download and summarize UMD Hansen Global Forest Change 2024 tiles."""
from __future__ import annotations

import math
from pathlib import Path

import pandas as pd


GFC_BASE = "https://storage.googleapis.com/earthenginepartners-hansen/GFC-2024-v1.12"
GFC_VERSION = "GFC-2024-v1.12"
LAYERS = ("treecover2000", "lossyear", "datamask")


def _tile_name(lat_top: int, lon_left: int) -> str:
    lat = f"{abs(lat_top):02d}{'N' if lat_top >= 0 else 'S'}"
    lon = f"{abs(lon_left):03d}{'E' if lon_left >= 0 else 'W'}"
    return f"{lat}_{lon}"


def tile_names(bbox: tuple[float, float, float, float]) -> list[str]:
    min_lon, min_lat, max_lon, max_lat = bbox
    west_start = math.floor(min_lon / 10) * 10
    west_end = math.floor((max_lon - 1e-10) / 10) * 10
    north_start = math.ceil((max_lat - 1e-10) / 10) * 10
    north_end = math.floor(min_lat / 10) * 10
    return [_tile_name(north, west)
            for north in range(north_start, north_end, -10)
            for west in range(west_start, west_end + 1, 10)]


def download_tiles(bbox: tuple[float, float, float, float], raw_dir: str | Path) -> list[Path]:
    """Fetch only the three small layers needed for loss features in intersecting tiles."""
    import httpx

    target = Path(raw_dir) / GFC_VERSION
    target.mkdir(parents=True, exist_ok=True)
    paths = []
    with httpx.Client(timeout=300, follow_redirects=True,
                      headers={"User-Agent": "Liveslide research pipeline/0.1"}) as client:
        for tile in tile_names(bbox):
            for layer in LAYERS:
                name = f"Hansen_{GFC_VERSION}_{layer}_{tile}.tif"
                path = target / name
                if not path.is_file():
                    response = client.get(f"{GFC_BASE}/{name}")
                    response.raise_for_status()
                    path.write_bytes(response.content)
                paths.append(path)
    return paths


def summarize_cells(cells: pd.DataFrame, dates, raw_dir: str | Path, *,
                    bbox: tuple[float, float, float, float], treecover_threshold: int = 30) -> pd.DataFrame:
    """Build daily antecedent forest-loss fractions using only prior complete years.

    Forest loss is a land-disturbance proxy. This does not identify whether loss was
    caused by clearing, fire, harvest, or other disturbance and is not an erosion label.
    """
    try:
        import rasterio
        from rasterio.merge import merge
        from rasterio.features import geometry_mask
        from rasterio.windows import from_bounds
        from shapely.geometry import box, mapping
    except ImportError as exc:
        raise RuntimeError("Install the optional geo dependencies to process GFC rasters") from exc

    needed = {"cell_id", "min_lon", "min_lat", "max_lon", "max_lat", "latitude", "longitude"}
    if needed - set(cells):
        raise ValueError(f"cells lack columns: {', '.join(sorted(needed - set(cells)))}")
    dates = pd.DatetimeIndex(pd.to_datetime(dates, utc=True)).floor("D").unique().sort_values()
    if dates.empty:
        raise ValueError("At least one feature date is required")
    target = Path(raw_dir) / GFC_VERSION
    per_cell_year: dict[str, dict[int, float | None]] = {}
    raster_cache = {}
    try:
        for cell in cells.itertuples(index=False):
            bounds = (float(cell.min_lon), float(cell.min_lat), float(cell.max_lon), float(cell.max_lat))
            tiles = tile_names(bounds)
            datasets = {layer: [] for layer in LAYERS}
            for tile in tiles:
                for layer in LAYERS:
                    path = target / f"Hansen_{GFC_VERSION}_{layer}_{tile}.tif"
                    if not path.is_file():
                        raise FileNotFoundError(f"Missing GFC tile: {path}; download tiles for bbox {bbox}")
                    if path not in raster_cache:
                        raster_cache[path] = rasterio.open(path)
                    datasets[layer].append(raster_cache[path])
            loss_ds = datasets["lossyear"][0]
            if len(tiles) == 1:
                window = from_bounds(*bounds, transform=loss_ds.transform).round_offsets().round_lengths()
                if window.width <= 0 or window.height <= 0:
                    per_cell_year[str(cell.cell_id)] = {}
                    continue
                loss = datasets["lossyear"][0].read(1, window=window)
                cover = datasets["treecover2000"][0].read(1, window=window)
                mask = datasets["datamask"][0].read(1, window=window)
                out_transform = loss_ds.window_transform(window)
            else:
                mosaics = []
                out_transform = None
                for layer in LAYERS:
                    mosaic, transform = merge(
                        datasets[layer], bounds=bounds,
                        res=(abs(loss_ds.transform.a), abs(loss_ds.transform.e)),
                        indexes=1,
                    )
                    mosaics.append(mosaic[0] if mosaic.ndim == 3 else mosaic)
                    out_transform = transform
                cover, loss, mask = mosaics
            inside = geometry_mask([mapping(box(*bounds))], out_shape=loss.shape,
                                   transform=out_transform, invert=True)
            valid = inside & (mask == 1)
            baseline = valid & (cover >= treecover_threshold)
            denominator = int(baseline.sum())
            has_valid_pixels = bool(valid.any())
            by_year = {}
            for year in range(2001, 2025):
                code = year - 2000
                numerator = int((baseline & (loss == code)).sum())
                by_year[year] = (None if not has_valid_pixels else
                                 100.0 * numerator / denominator if denominator else 0.0)
            per_cell_year[str(cell.cell_id)] = by_year
    finally:
        for dataset in raster_cache.values():
            dataset.close()

    rows = []
    for cell_id, annual in per_cell_year.items():
        for timestamp in dates:
            year = int(timestamp.year)
            one_year = annual.get(year - 1)
            prior_five = [annual.get(item) for item in range(year - 5, year)]
            five_year = (sum(value for value in prior_five if value is not None)
                         if any(value is not None for value in prior_five) else None)
            rows.append({"cell_id": cell_id, "ts": timestamp,
                         "forest_loss_pct_1y": one_year,
                         "forest_loss_pct_5y": five_year})
    return pd.DataFrame(rows)


def ingest(config: dict, cells: pd.DataFrame, dates, raw_dir: str | Path,
           *, treecover_threshold: int = 30) -> pd.DataFrame:
    download_tiles(tuple(config["bbox"]), raw_dir)
    return summarize_cells(cells, dates, raw_dir, bbox=tuple(config["bbox"]),
                           treecover_threshold=treecover_threshold)
