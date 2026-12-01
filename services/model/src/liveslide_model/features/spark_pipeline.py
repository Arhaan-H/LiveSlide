"""Assemble source-harmonized cell/day predictors and event labels with PySpark.

Inputs are source-normalized Parquet tables. Spatial raster sampling and event-to-cell
matching happen in source adapters before this job; this module does temporal aggregation,
joins, label construction, leakage guards, and reproducible Parquet output at scale.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


DAILY_REQUIRED = {"cell_id", "ts", "rain_mm", "inventory_observed"}
STATIC_REQUIRED = {"cell_id", "latitude", "longitude"}
EVENT_REQUIRED = {"cell_id", "event_date", "source"}
QUAKE_REQUIRED = {"cell_id", "event_ts", "magnitude", "distance_km"}


def _require_columns(frame, required: set[str], name: str) -> None:
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f"{name} is missing required columns: {', '.join(sorted(missing))}")


def build_spark_features(spark, input_root: str | Path, output_path: str | Path,
                         *, label_window_days: int = 3, negative_ratio: int = 10,
                         seed: int = 26001, spatial_block_km: float = 20.0) -> dict:
    """Read canonical cell tables, assemble predictors/labels, and write partitioned Parquet.

    Required inputs under ``input_root``:
      * ``daily_drivers.parquet``: cell_id, ts, rain_mm, inventory_observed; optional soil_moisture,
        vegetation_index, forest_loss_pct_1y, forest_loss_pct_5y, erosion_index.
      * ``static_cells.parquet``: cell_id, latitude, longitude; optional elevation_m,
        slope_deg, curvature, twi, lithology_class, distance_to_fault_km,
        tectonic_setting, distance_to_plate_boundary_km, relative_plate_velocity_mm_yr,
        susceptibility_prior (kept as a separate prior, never used as the label).
      * ``earthquake_impacts.parquet``: cell_id, event_ts, magnitude, distance_km.
        One row per cell/event inside the configured impact radius.
      * ``landslide_events.parquet``: cell_id, event_date, source, optional event_id.

    All timestamps are UTC. Event-to-cell assignment must preserve source accuracy and
    provenance; absence of event data is an error rather than a fabricated negative set.
    """
    try:
        from pyspark.sql import Window, functions as F
    except ImportError as exc:
        raise RuntimeError("Install the optional Spark dependencies: pip install -e '.[spark]'") from exc
    if spatial_block_km <= 0:
        raise ValueError("spatial_block_km must be positive")

    root = Path(input_root)
    daily = spark.read.parquet(str(root / "daily_drivers.parquet"))
    static = spark.read.parquet(str(root / "static_cells.parquet"))
    quakes = spark.read.parquet(str(root / "earthquake_impacts.parquet"))
    events = spark.read.parquet(str(root / "landslide_events.parquet"))
    _require_columns(daily, DAILY_REQUIRED, "daily_drivers")
    _require_columns(static, STATIC_REQUIRED, "static_cells")
    _require_columns(quakes, QUAKE_REQUIRED, "earthquake_impacts")
    _require_columns(events, EVENT_REQUIRED, "landslide_events")

    daily = daily.withColumn("ts", F.to_date("ts"))
    if daily.groupBy("cell_id", "ts").count().filter(F.col("count") > 1).limit(1).count():
        raise ValueError("daily_drivers must have one row per cell and date")
    continuity = Window.partitionBy("cell_id").orderBy("ts")
    gaps = (daily.withColumn("prior_ts", F.lag("ts").over(continuity))
            .filter(F.col("prior_ts").isNotNull()
                    & (F.datediff("ts", "prior_ts") != 1)).limit(1).count())
    if gaps:
        raise ValueError("daily_drivers must have consecutive daily rows per cell; fill or scope gaps explicitly")
    if static.groupBy("cell_id").count().filter(F.col("count") > 1).limit(1).count():
        raise ValueError("static_cells must have exactly one row per cell")
    events = (events.withColumn("event_date", F.to_date("event_date"))
              .filter(F.col("event_date").isNotNull()).dropDuplicates(["cell_id", "event_date", "source"]))
    if events.limit(1).count() == 0:
        raise ValueError("No dated landslide events are available; refusing to create pseudo-labels")

    # Rainfall accumulations and wetness use only observations available on/before date T.
    by_cell_day = Window.partitionBy("cell_id").orderBy(F.col("ts").cast("timestamp").cast("long"))
    for days in (1, 3, 7, 20):
        rows = by_cell_day.rowsBetween(-(days - 1), 0)
        count_name = f"_rain_valid_{days}d"
        daily = daily.withColumn(
            count_name, F.count("rain_mm").over(rows),
        ).withColumn(
            f"rain_{days}d",
            F.when(F.col(count_name) == days, F.sum("rain_mm").over(rows)),
        ).drop(count_name)
    for days in (3, 7, 30):
        if "soil_moisture" in daily.columns:
            rows = by_cell_day.rowsBetween(-(days - 1), 0)
            count_name = f"_soil_valid_{days}d"
            daily = daily.withColumn(count_name, F.count("soil_moisture").over(rows)) \
                .withColumn(f"soil_moisture_mean_{days}d",
                            F.when(F.col(count_name) == days, F.avg("soil_moisture").over(rows))) \
                .drop(count_name)

    # Spread each event's influence into a bounded 30-day period. Distance-weighting
    # preserves proximity and magnitude rather than treating every quake as equivalent.
    quake_rows = (quakes.withColumn("event_day", F.to_date("event_ts"))
                  .withColumn("lag_day", F.explode(F.sequence(F.lit(0), F.lit(30))))
                  .withColumn("ts", F.date_add("event_day", F.col("lag_day"))))
    quake_daily = (quake_rows.groupBy("cell_id", "ts")
                   .agg(F.count(F.lit(1)).alias("earthquake_count_30d"),
                        F.max("magnitude").alias("earthquake_max_magnitude_30d"),
                        F.min("distance_km").alias("nearest_earthquake_km_30d")))

    frame = (daily.join(static, "cell_id", "inner")
             .join(quake_daily, ["cell_id", "ts"], "left"))
    frame = frame.fillna({"earthquake_count_30d": 0})

    # Label an event only when it occurs after the predictor day and within the forecast
    # horizon. Event time/date and source are deliberately excluded from model predictors.
    horizon_events = (events.select("cell_id", F.col("event_date").alias("label_date"))
                      .dropDuplicates(["cell_id", "label_date"]))
    labels = (frame.select("cell_id", "ts").alias("p")
              .join(horizon_events.alias("e"),
                    (F.col("p.cell_id") == F.col("e.cell_id"))
                    & (F.col("e.label_date") > F.col("p.ts"))
                    & (F.col("e.label_date") <= F.date_add(F.col("p.ts"), label_window_days)),
                    "left")
              .groupBy(F.col("p.cell_id").alias("cell_id"), F.col("p.ts").alias("ts"))
              .agg(F.max(F.when(F.col("e.label_date").isNotNull(), 1).otherwise(0)).alias("label")))
    frame = frame.join(labels, ["cell_id", "ts"], "inner")

    # Exclude an event-uncertainty buffer around positives from the negative class.
    uncertain_events = horizon_events.withColumn("uncertain_start", F.date_sub("label_date", 3))
    uncertain = (frame.select("cell_id", "ts").alias("p")
                 .join(uncertain_events.alias("e"),
                       (F.col("p.cell_id") == F.col("e.cell_id"))
                       & (F.col("p.ts") >= F.col("e.uncertain_start"))
                       & (F.col("p.ts") <= F.col("e.label_date")), "inner")
                 .select(F.col("p.cell_id").alias("cell_id"), F.col("p.ts").alias("ts"))
                 .distinct().withColumn("uncertain", F.lit(1)))
    frame = frame.join(uncertain, ["cell_id", "ts"], "left")
    frame = frame.filter(
        (F.col("label") == 1)
        | ((F.col("inventory_observed") == F.lit(True)) & F.col("uncertain").isNull())
    ).drop("uncertain", "inventory_observed")

    # Reproducible negative sampling, stratified by calendar month, keeps class balance
    # manageable without synthesizing landslide examples.
    month_window = Window.partitionBy(F.month("ts")).orderBy(F.rand(seed))
    positive_count = frame.filter(F.col("label") == 1).groupBy(F.month("ts").alias("month")) \
        .count().withColumnRenamed("count", "positive_count")
    negative_ranked = (frame.filter(F.col("label") == 0)
                       .withColumn("month", F.month("ts"))
                       .withColumn("negative_rank", F.row_number().over(month_window))
                       .join(positive_count, "month", "inner")
                       .filter(F.col("negative_rank") <= F.col("positive_count") * negative_ratio)
                       .drop("month", "negative_rank", "positive_count"))
    frame = frame.filter(F.col("label") == 1).unionByName(negative_ranked)
    label_counts = {int(row["label"]): int(row["count"])
                    for row in frame.groupBy("label").count().collect()}
    if label_counts.get(1, 0) == 0 or label_counts.get(0, 0) == 0:
        raise ValueError("Need both observed positive landslides and verified negative coverage to train")

    # Stable spatial block key is used by grouped validation. The CRS/coordinate scale
    # is explicit; this approximation should be replaced by projected-grid IDs for a
    # production study region spanning a wide latitude range.
    frame = (frame.withColumn("block_x", F.floor(F.col("longitude") * F.lit(111.32)
                                                     * F.cos(F.radians("latitude")) / F.lit(spatial_block_km)))
             .withColumn("block_y", F.floor(F.col("latitude") * F.lit(111.32) / F.lit(spatial_block_km)))
             .withColumn("block_id", F.concat_ws(":", "block_x", "block_y"))
             .drop("block_x", "block_y"))

    # Null future windows are valid warm-up rows; retain them for model-side native
    # missing-value handling. Remove fields that encode the target or data provenance.
    excluded = {"label_date", "event_date", "event_ts", "event_id", "source", "lag_day"}
    output_cols = [c for c in frame.columns if c not in excluded]
    result = frame.select(*output_cols).orderBy("cell_id", "ts")
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    result.write.mode("overwrite").partitionBy("ts").parquet(str(output))
    report = {"rows": sum(label_counts.values()), "output": str(output), "feature_columns": [
        c for c in result.columns if c not in {"cell_id", "ts", "label", "block_id"}
    ], "label_counts": {str(label): count for label, count in label_counts.items()}}
    source_hashes = {}
    for table in ("daily_drivers.parquet", "static_cells.parquet",
                  "earthquake_impacts.parquet", "landslide_events.parquet"):
        digest = hashlib.sha256()
        source_path = root / table
        paths = [source_path] if source_path.is_file() else sorted(source_path.rglob("*"))
        for path in paths:
            if path.is_file():
                digest.update(path.relative_to(root).as_posix().encode())
                with path.open("rb") as stream:
                    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                        digest.update(chunk)
        source_hashes[table] = digest.hexdigest()
    report["source_sha256"] = source_hashes
    (output.parent / "features.manifest.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Build Liveslide's cell/day ML table with Spark")
    parser.add_argument("--input", default="data/processed/spark_inputs")
    parser.add_argument("--output", default="data/processed/features.parquet")
    parser.add_argument("--label-window-days", type=int, default=3)
    parser.add_argument("--negative-ratio", type=int, default=10)
    parser.add_argument("--seed", type=int, default=26001)
    parser.add_argument("--master", default="local[*]")
    args = parser.parse_args()
    try:
        from pyspark.sql import SparkSession
    except ImportError as exc:
        raise SystemExit("Install Spark support with: pip install -e '.[spark]'") from exc
    spark = SparkSession.builder.appName("liveslide-feature-pipeline").master(args.master).getOrCreate()
    try:
        report = build_spark_features(spark, args.input, args.output,
                                      label_window_days=args.label_window_days,
                                      negative_ratio=args.negative_ratio, seed=args.seed)
        print(json.dumps(report, indent=2))
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
