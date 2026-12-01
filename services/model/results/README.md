# Model results and generated demo data

Generated datasets and model artifacts live here locally. They are ignored by Git because
the Spark feature dataset contains thousands of Parquet part files and should be
regenerated with `make ml-demo` rather than committed.

For the synthetic demo:

- `synthetic_data/processed/spark_inputs_synthetic/` contains generated daily drivers,
  terrain/static cell data, earthquake impacts, and landslide labels.
- `synthetic_data/processed/features_synthetic.parquet/` is the Spark output, partitioned
  into `ts=YYYY-MM-DD/part-*.parquet` files.
- `synthetic_data/processed/features.manifest.json` records feature columns, label counts,
  and input hashes.
- `SYNTHETIC-demo/` contains `model.joblib`, holdout `metrics.json`, and per-cell
  `scores.json`.

The code that creates these files is in `src/liveslide_model/synthetic_demo.py` and
`src/liveslide_model/features/spark_pipeline.py`. See
[`docs/SYNTHETIC_DEMO.md`](../docs/SYNTHETIC_DEMO.md) for the run command and details.
All demo outputs are synthetic and are not observations or operational forecasts.
