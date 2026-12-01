"""End-to-end, clearly synthetic ML demo for the seeded Liveslide map."""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

import numpy as np
import pandas as pd


def _rolling_sum(values: np.ndarray, width: int) -> np.ndarray:
    cumulative = np.cumsum(values, axis=1)
    result = cumulative.copy()
    if width < values.shape[1]:
        result[:, width:] = cumulative[:, width:] - cumulative[:, :-width]
    return result


def generate_inputs(config: dict, input_root: Path, *, days: int = 365) -> dict:
    """Write synthetic drivers/events matching the statewide Assam demo grid."""
    expected_bbox = [89.6, 24.0, 96.0, 28.3]
    if config.get("state_code") != "AS" or not np.allclose(config.get("bbox", []), expected_bbox):
        raise ValueError("The synthetic demo generator expects the Assam-wide 30x30 demo map")
    if days < 120:
        raise ValueError("Use at least 120 days so the synthetic demo has multiple wet/dry periods")

    seed = int(config["random_seed"])
    rng = np.random.default_rng(seed)
    rows, cols = np.indices((30, 30))
    row_idx, col_idx = rows.ravel(), cols.ravel()
    n_cells = 900
    today = datetime.now(timezone.utc).date()
    first_day = today - timedelta(days=days + 2)
    label_window = int(config["label_window_days"])
    n_weather_days = days + label_window
    dates = pd.date_range(first_day, periods=days, freq="D", tz="UTC")
    weather_dates = pd.date_range(first_day, periods=n_weather_days, freq="D", tz="UTC")

    hill = np.clip((row_idx + col_idx) / 58 + rng.normal(0, 0.12, n_cells), 0, 1)
    elevation = 90 + hill * 1500 + rng.uniform(0, 90, n_cells)
    slope = np.clip(3 + hill * 37 + rng.normal(0, 4, n_cells), 1, 48)
    curvature = rng.normal(0, 0.45, n_cells)
    twi = np.clip(2 + (1 - hill) * 6 + rng.normal(0, 1, n_cells), 0, 14)
    lithology = np.where(hill > 0.66, "weak_sedimentary",
                         np.where(hill > 0.32, "mixed", "competent_rock"))
    tectonic = np.where(row_idx > 19, "collisional_margin", "intraplate_context")
    distance_fault = np.clip(2 + np.abs((col_idx % 9) - 4) * 3 + rng.uniform(0, 4, n_cells), 0, 35)
    distance_plate = np.clip(35 + row_idx * 1.5 + rng.normal(0, 8, n_cells), 15, 90)
    plate_velocity = np.where(tectonic == "collisional_margin", 28.0, 12.0)
    loss_1y = np.clip(rng.gamma(1.3, 0.65, n_cells) + hill * 0.8, 0, 7)
    loss_5y = np.clip(loss_1y + rng.gamma(1.6, 1.5, n_cells), 0, 18)
    vegetation = np.clip(0.92 - loss_5y * 0.018 + rng.normal(0, 0.035, n_cells), 0.25, 1)

    # Approximate district centers weighted by ASDMA-reported landslide deaths
    # (2014–2022). This is a casualty-impact proxy, not an event inventory.
    historical_impact = np.zeros(n_cells, dtype=np.float64)
    district_impacts = [
        ("Cachar", 14, 92.83, 24.83), ("Goalpara", 7, 90.62, 26.17),
        ("Golaghat", 2, 93.97, 26.52), ("Hojai", 15, 92.85, 26.00),
        ("Kamrup Metro", 23, 91.75, 26.18), ("Karbi Anglong", 2, 93.50, 26.00),
        ("Karimganj", 17, 92.35, 24.87),
    ]
    min_lon, min_lat, max_lon, max_lat = expected_bbox
    grid_width, grid_height = (max_lon - min_lon) / 30, (max_lat - min_lat) / 30
    cell_lon = min_lon + (col_idx + 0.5) * grid_width
    cell_lat = min_lat + (row_idx + 0.5) * grid_height
    for _district, deaths, lon, lat in district_impacts:
        # Approximate 30 km influence radius, with longitude adjusted for latitude.
        dx = (cell_lon - lon) * 111.32 * np.cos(np.radians(lat))
        dy = (cell_lat - lat) * 111.32
        historical_impact += deaths * np.exp(-0.5 * (dx**2 + dy**2) / (30.0**2))
    historical_impact /= max(float(historical_impact.max()), 1.0)

    day_of_year = weather_dates.dayofyear.to_numpy()
    monsoon = np.exp(-0.5 * ((day_of_year - 190) / 45) ** 2)
    scale = 3.0 + 18.0 * monsoon
    cell_rain_factor = rng.uniform(0.72, 1.28, n_cells)
    rain = rng.gamma(1.7, scale[None, :], size=(n_cells, n_weather_days))
    rain *= cell_rain_factor[:, None]
    rain_7d = _rolling_sum(rain, 7)
    soil = np.clip(0.10 + 0.66 * (rain_7d / (rain_7d + 90))
                   + rng.normal(0, 0.045, (n_cells, n_weather_days)), 0.03, 0.98)
    vegetation_daily = np.clip(vegetation[:, None] + rng.normal(0, 0.025, (n_cells, n_weather_days)), 0, 1)
    erosion = np.clip((rain_7d / 100) * (slope[:, None] / 45)
                      * (1 - vegetation_daily) * 10, 0, 15)

    # Sparse, seeded synthetic earthquake catalog and per-cell distance impacts.
    quake_count = max(12, days // 22)
    quake_events = []
    quake_features_count = np.zeros((n_cells, n_weather_days), dtype=np.float32)
    quake_features_mag = np.full((n_cells, n_weather_days), np.nan, dtype=np.float32)
    quake_features_dist = np.full((n_cells, n_weather_days), np.nan, dtype=np.float32)
    for quake_ix in range(quake_count):
        event_day = int(rng.integers(0, n_weather_days))
        epicentre = int(rng.integers(0, n_cells))
        magnitude = float(np.clip(rng.normal(4.1, 0.55), 3.0, 5.8))
        drow = row_idx - row_idx[epicentre]
        dcol = col_idx - col_idx[epicentre]
        distance = np.sqrt(drow ** 2 + dcol ** 2)
        impacted = np.flatnonzero(distance <= 7.0)
        event_ts = weather_dates[event_day]
        for cell in impacted:
            distance_km = float(distance[cell])
            quake_events.append({
                "cell_id": f"AS-{row_idx[cell]:04d}-{col_idx[cell]:04d}",
                "event_id": f"SYNTH-Q-{quake_ix:04d}", "event_ts": event_ts,
                "magnitude": magnitude, "depth_km": float(rng.uniform(4, 35)),
                "distance_km": distance_km, "catalog": "SYNTHETIC-demo",
                "catalog_url": None, "query_min_magnitude": 0.0,
                "impact_radius_km": 7.0,
            })
            end = min(n_weather_days, event_day + 31)
            quake_features_count[cell, event_day:end] += 1
            current_mag = quake_features_mag[cell, event_day:end]
            quake_features_mag[cell, event_day:end] = np.where(
                np.isnan(current_mag), magnitude, np.maximum(current_mag, magnitude))
            current_dist = quake_features_dist[cell, event_day:end]
            quake_features_dist[cell, event_day:end] = np.where(
                np.isnan(current_dist), distance_km, np.minimum(current_dist, distance_km))

    # This is a fabricated but learnable event mechanism for software demonstration only.
    weak = (lithology == "weak_sedimentary").astype(float)
    logit = (-8.7 + 0.045 * slope[:, None] + 0.010 * rain_7d
             + 0.95 * soil + 0.075 * loss_5y[:, None]
             + 0.45 * weak[:, None] + 0.17 * quake_features_count
             + 0.40 * (slope[:, None] / 45) * (rain_7d / 100)
             + 0.025 * erosion + 0.65 * historical_impact[:, None])
    event_probability = 1 / (1 + np.exp(-np.clip(logit, -20, 8)))
    events = []
    for event_day in range(1, n_weather_days):
        triggered = rng.random(n_cells) < event_probability[:, event_day - 1]
        for cell in np.flatnonzero(triggered):
            events.append({
                "cell_id": f"AS-{row_idx[cell]:04d}-{col_idx[cell]:04d}",
                "event_date": weather_dates[event_day], "source": "SYNTHETIC-demo",
                "event_id": f"SYNTH-LS-{event_day:04d}-{cell:04d}",
                "location_accuracy_m": 250.0,
            })

    width, height = grid_width, grid_height
    static = pd.DataFrame({
        "cell_id": [f"AS-{r:04d}-{c:04d}" for r, c in zip(row_idx, col_idx)],
        "state": "AS", "row": row_idx, "col": col_idx,
        "min_lon": min_lon + col_idx * width, "min_lat": min_lat + row_idx * height,
        "max_lon": min_lon + (col_idx + 1) * width, "max_lat": min_lat + (row_idx + 1) * height,
        "longitude": min_lon + (col_idx + 0.5) * width,
        "latitude": min_lat + (row_idx + 0.5) * height,
        "elevation_m": elevation, "slope_deg": slope, "curvature": curvature, "twi": twi,
        "lithology_class": lithology, "distance_to_fault_km": distance_fault,
        "tectonic_setting": tectonic, "distance_to_plate_boundary_km": distance_plate,
        "relative_plate_velocity_mm_yr": plate_velocity, "synthetic": True,
        "historical_impact_proxy_2014_2022": historical_impact,
    })
    cell_ids = static["cell_id"].to_numpy()
    days_frame = pd.DataFrame({
        "cell_id": np.repeat(cell_ids, days),
        "ts": np.tile(dates, n_cells),
        "rain_mm": rain[:, :days].reshape(-1),
        "soil_moisture": soil[:, :days].reshape(-1),
        "forest_loss_pct_1y": np.repeat(loss_1y, days),
        "forest_loss_pct_5y": np.repeat(loss_5y, days),
        "vegetation_index": vegetation_daily[:, :days].reshape(-1),
        "vegetation_change_1y": np.repeat(-loss_1y, days),
        "erosion_index": erosion[:, :days].reshape(-1),
        "inventory_observed": True,
    })

    input_root.mkdir(parents=True, exist_ok=True)
    # Spark 3.5 cannot read Parquet's nanosecond timestamp logical type.
    parquet_options = {"coerce_timestamps": "us", "allow_truncated_timestamps": True}
    days_frame.to_parquet(input_root / "daily_drivers.parquet", index=False, **parquet_options)
    static.to_parquet(input_root / "static_cells.parquet", index=False, **parquet_options)
    pd.DataFrame(quake_events, columns=[
        "cell_id", "event_id", "event_ts", "magnitude", "depth_km", "distance_km",
        "catalog", "catalog_url", "query_min_magnitude", "impact_radius_km",
    ]).to_parquet(input_root / "earthquake_impacts.parquet", index=False, **parquet_options)
    pd.DataFrame(events, columns=[
        "cell_id", "event_date", "source", "event_id", "location_accuracy_m",
    ]).to_parquet(input_root / "landslide_events.parquet", index=False, **parquet_options)
    metadata = {
        "synthetic": True, "seed": seed, "cells": n_cells, "days": days,
        "feature_start": dates.min().isoformat(), "feature_end": dates.max().isoformat(),
        "landslide_events": len(events), "earthquake_impacts": len(quake_events),
        "historical_impact_proxy": {
            "method": "Gaussian-smoothed district fatality totals around approximate district centers; normalized 0–1",
            "period": "2014-2022", "source": "ASDMA landslide report, reproduced in NRSC DRM Meet 2023 presentation",
            "district_deaths": {name: count for name, count, _lon, _lat in district_impacts},
            "limitation": "Fatality counts are not landslide counts or susceptibility labels; district centers are approximate.",
        },
        "warning": "Generated scenario data for software demonstration; not observations or a forecast. Historical values are district fatality totals used only as a synthetic spatial proxy.",
    }
    (input_root / "synthetic_metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    return metadata


def run_demo(config: dict, repo_root: str | Path, *, days: int = 365,
             publish_to_local_api: bool = False) -> dict:
    """Generate, Spark-assemble, train, evaluate, and optionally publish synthetic scores."""
    if not config.get("synthetic", False):
        raise ValueError("demo-synthetic requires the explicitly synthetic region config")
    try:
        from pyspark.sql import SparkSession
        import joblib
        from dotenv import load_dotenv
    except ImportError as exc:
        raise RuntimeError("Install the model extras with pip install -e '.[spark]'") from exc

    root = Path(repo_root)
    processed = root / "data/processed"
    input_root = processed / "spark_inputs_synthetic"
    output_path = processed / "features_synthetic.parquet"
    metadata = generate_inputs(config, input_root, days=days)
    from .features.spark_pipeline import build_spark_features
    spark = SparkSession.builder.appName("liveslide-synthetic-ml-demo").master("local[*]").getOrCreate()
    try:
        spark_report = build_spark_features(
            spark, input_root, output_path,
            label_window_days=int(config["label_window_days"]),
            negative_ratio=int(config["negative_sampling_ratio"]),
            seed=int(config["random_seed"]), spatial_block_km=5.0,
        )
    finally:
        spark.stop()

    frame = pd.read_parquet(output_path)
    frame["ts"] = pd.to_datetime(frame["ts"].astype(str), utc=True)
    from .eval.metrics import binary_metrics
    from .eval.report import DYNAMIC_FEATURES, STATIC_FEATURES
    from .models.gbm import apply_categories, build_model, prepare_categorical_pair, tune_model

    available = [name for name in DYNAMIC_FEATURES + STATIC_FEATURES
                 if name in frame and frame[name].notna().any()]
    if not available:
        raise RuntimeError("Synthetic Spark output contained no available model features")
    test_days = max(30, min(60, days // 4))
    cutoff = frame["ts"].max() - pd.Timedelta(days=test_days)
    train = frame[frame["ts"] < cutoff].copy()
    test = frame[frame["ts"] >= cutoff].copy()
    if train["label"].nunique() != 2 or test["label"].nunique() != 2:
        raise RuntimeError("Synthetic train/holdout split needs positive and negative labels")
    x_train, x_test, categories = prepare_categorical_pair(train[available], test[available])
    model = build_model("v1", int(config["random_seed"]),
                        int(train["label"].sum()), int((train["label"] == 0).sum()))
    model, tuning = tune_model(model, x_train, train["label"].astype(int), train["block_id"])
    probabilities = model.predict_proba(x_test)[:, 1]
    metrics = binary_metrics(test["label"].astype(int), probabilities)

    # Score one recent row per seeded app cell. The API row is stamped now so it appears
    # at the top of the demo dashboard; both bundle and API rows remain synthetic=true.
    latest = (frame.sort_values("ts").groupby("cell_id", as_index=False, sort=False).tail(1)
              .sort_values("cell_id"))
    latest_features = apply_categories(latest[available], categories)
    latest_probabilities = model.predict_proba(latest_features)[:, 1]
    now = datetime.now(timezone.utc).isoformat()
    scores = []
    for cell_id, probability in zip(latest["cell_id"], latest_probabilities):
        action = ("IGNORE" if probability < .30 else "WATCH" if probability < .60
                  else "VERIFY" if probability < .80 else "WARN")
        scores.append({"cell_id": str(cell_id), "ts": now, "risk_p": float(probability),
                       "action": action, "model_version": "SYNTHETIC-LGBM-v1",
                       "synthetic": True})

    run_dir = root / "services/model/results/SYNTHETIC-demo"
    run_dir.mkdir(parents=True, exist_ok=True)
    bundle = {"model": model, "version": "SYNTHETIC-LGBM-v1", "features": available,
              "categories": categories, "seed": int(config["random_seed"]),
              "synthetic": True, "warning": metadata["warning"], "tuning": tuning}
    joblib.dump(bundle, run_dir / "model.joblib")
    report = {
        "synthetic": True, "warning": metadata["warning"], "source_metadata": metadata,
        "spark": spark_report, "train_rows": len(train), "holdout_rows": len(test),
        "holdout_start": cutoff.isoformat(), "features": available,
        "tuning": tuning, "metrics": metrics, "scored_cells": len(scores),
        "published_to_local_api": False,
    }
    (run_dir / "metrics.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    (run_dir / "scores.json").write_text(json.dumps(scores, indent=2), encoding="utf-8")

    if publish_to_local_api:
        load_dotenv(root / ".env", override=False)
        from .publish.api_client import publish_batches
        api_url = os.getenv("API_URL", "http://localhost:8000/api/v1")
        parsed = urlparse(api_url)
        if parsed.hostname not in {"localhost", "127.0.0.1", "api"}:
            raise RuntimeError("Synthetic demo scores may only be sent to a local API host")
        if os.getenv("DISPATCH_MODE", "mock").lower() != "mock":
            raise RuntimeError("Synthetic demo publishing requires DISPATCH_MODE=mock")
        key = os.getenv("API_SERVICE_KEY", "")
        if not key:
            raise RuntimeError("Set the local API_SERVICE_KEY in .env before synthetic score publishing")
        publish_batches("scores", scores, dry_run=False, output_dir=run_dir / "publish",
                        base_url=api_url, service_key=key)
        report["published_to_local_api"] = True
        (run_dir / "metrics.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report
