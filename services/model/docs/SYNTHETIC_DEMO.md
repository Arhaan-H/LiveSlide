# Run the synthetic ML demo end to end

From the repository root, run:

```bash
make ml-demo
```

This starts the local Docker app, seeds the demo users and 900 cells across an Assam-wide
bounding region (89.6–96.0°E, 24.0–28.3°N), then
builds the one-shot Spark/LightGBM runner. It generates deterministic synthetic rainfall,
soil moisture, forest-loss, earthquake, terrain, geology and landslide-event inputs,
assembles cell/day features with Spark, trains LightGBM, scores the seeded cells, and
posts those scores to the local API with `synthetic=true`. The model container is an
ephemeral batch job; it exits after publishing. The web and API containers keep running.

Open <http://localhost:3000/login>. Demo accounts are documented in the root README.
The officer and admin dashboards display a synthetic-ML banner, a geographic risk map,
and a model-run panel with train/holdout row counts and evaluation metrics. The panel's
authenticated downloads provide the `metrics.json`, `scores.json`, and `model.joblib`
artifacts.

Generated artifacts are ignored by Git:

- `services/model/results/synthetic_data/processed/spark_inputs_synthetic/` — generated driver and event tables.
- `services/model/results/synthetic_data/processed/features_synthetic.parquet/` — Spark cell/day feature dataset.
- `services/model/results/SYNTHETIC-demo/metrics.json` — synthetic holdout metrics.
- `services/model/results/SYNTHETIC-demo/model.joblib` — synthetic model bundle.
- `services/model/results/SYNTHETIC-demo/scores.json` — per-cell demo predictions.

Every value in this demo is generated for software validation. The model's probabilities,
metrics, forest-loss signals, earthquake exposures and landslide events are not measured
observations and must not be used as warnings or research findings. `make ml-demo` always
uses the synthetic config and the local API host; its scores carry `synthetic=true` in
the database and the UI labels them as a demo.

The synthetic event generator includes a normalized spatial prior based on ASDMA-reported
district landslide fatalities for 2014–2022. It uses approximate district centers and
Gaussian smoothing solely to demonstrate how historical context could enter a model.
Fatalities are not landslide counts, and this proxy is not an event inventory, susceptibility
map, or operational forecast. The statewide grid uses a rectangular bounding region rather
than an official state-border mask, so its outer edge includes some neighboring areas.

Historical context source: [NRSC DRM Meet 2023 presentation, “Map Showing Landslide Deaths
in Assam (2014–2022), source: ASDMA”](https://www.nrsc.gov.in/nrscnew/assets/pdf/announcements/DRM_Meet_2023/S-VI_ClimateChange.pdf).
The [ISRO Landslide Atlas](https://www.isro.gov.in/Landslide_Atlas_India.html) describes a
national inventory of mapped landslides for 1998–2022, but its public summary does not provide
a complete year-by-year Assam event table; use the source inventory itself for real labels.
