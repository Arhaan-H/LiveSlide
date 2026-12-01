# Spark data contract and run guide

The model inputs were missing from this checkout. This adds the Spark ETL and a strict
input contract; it does not create or label real landslides from invented examples.
Get the source files, record their access dates/licenses, and prepare four source-normalized
Parquet tables under `data/processed/spark_inputs/` (data files are ignored by Git).

## Tables

| File | Required columns | Optional predictors / notes |
|---|---|---|
| `daily_drivers.parquet` | `cell_id`, UTC day `ts`, `rain_mm`, `inventory_observed` | `soil_moisture`, `vegetation_index`, `vegetation_change_1y`, `forest_loss_pct_1y`, `forest_loss_pct_5y`, `erosion_index` |
| `static_cells.parquet` | `cell_id`, `latitude`, `longitude` | `elevation_m`, `slope_deg`, `curvature`, `twi`, `lithology_class`, `distance_to_fault_km`, `tectonic_setting`, `distance_to_plate_boundary_km`, `relative_plate_velocity_mm_yr`, `susceptibility_prior` |
| `earthquake_impacts.parquet` | `cell_id`, UTC `event_ts`, `magnitude`, `distance_km` | One record per cell affected within the chosen radius; retain event id, catalog and provenance in your source staging table. |
| `landslide_events.parquet` | `cell_id`, `event_date`, `source` | `event_id`, `location_accuracy_m`, `inventory_version`, `citation`; preserve event source/provenance outside model predictors. |

`inventory_observed` is true only where the landslide inventory is known to be observed
with adequate coverage. A missing report in an incomplete inventory is **not** a negative
example. The pipeline labels observed events in the configured forecast horizon, removes
an uncertainty buffer around event dates, and samples negatives only where this coverage
flag is true for the entire forecast horizon after the feature date. If no dated events
exist, it stops instead of manufacturing labels.

All point/raster sampling must already have been aligned to the same cell grid and dates.
Keep measurement uncertainty and native resolution in source metadata: e.g. 0.1-degree
rainfall and 9-km soil-moisture observations do not become 1-km measurements when copied
onto 1-km cells. Tectonic setting is mostly static context; use dated earthquake events
and a sourced fault-distance measure for local triggers. Tree-cover loss is a proxy for
land-cover disturbance, not proof of deforestation or erosion at a specific landslide.

## Run

1. Confirm study area, dates, grid/CRS, event horizon, and inventory coverage policy.
2. Install the Spark extras: `python -m pip install -e 'services/model[spark,geo,nasa]'`.
3. Provide a cleaned, licensed landslide CSV at the configured `inventory_file`, and
   NASA Earthdata credentials through the developer's local environment. After review,
   set `synthetic: false` and `real_data_enabled: true`, then run the existing `ingest`
   command to build rainfall, soil-moisture, terrain and event tables. Run `ingest-forest`
   to fetch intersecting GFC 2024 tiles and derive antecedent tree-cover-loss features.
4. Supply `data/raw/inventory_coverage.parquet` with verified observation intervals;
   each interval must extend through the end of the label horizon so later events are
   observable for every candidate negative.
   Add reviewed GSI geology/fault/tectonic data as `data/raw/geology_static.parquet`.
   The process will not assume missing reports are non-events without coverage metadata.
5. With a non-synthetic config and real source files present, prepare the normalized
   tables and assemble the model matrix from the repository root. The USGS threshold
   and radius are required arguments because they must be chosen for the study region
   and catalog completeness, not guessed by the software:

   ```bash
   PYTHONPATH=services/model/src python -m liveslide_model ingest \
     --config services/model/configs/region.yaml
   PYTHONPATH=services/model/src python -m liveslide_model ingest-forest \
     --config services/model/configs/region.yaml
   PYTHONPATH=services/model/src python -m liveslide_model prepare-spark-inputs \
     --config services/model/configs/region.yaml \
     --quake-min-magnitude <reviewed-threshold> \
     --quake-radius-km <reviewed-radius>
   PYTHONPATH=services/model/src python -m liveslide_model spark-features \
     --config services/model/configs/region.yaml
   ```

The result is a Spark Parquet dataset at `data/processed/features.parquet/`, with a
`features.manifest.json` beside it containing row counts and hashes of all four input
tables. The model's `train`, `evaluate`, and guarded `publish --live` commands consume
that output. Evaluation still requires a committed evaluation protocol, spatial groups,
and adequate positive events across validation blocks/seasons. Publish only after review.
The code enforces the protocol-first rule: training/evaluation will stop until the
protocol is reviewed and committed before a later model-code commit, and the relevant
files have no uncommitted changes. Once this gate is satisfied, run `train` and
`evaluate` with the same real config; `publish --live` is the explicit step that writes
score inputs to the API for display in the app.

`prepare-spark-inputs` expects `data/processed/cells.parquet`, `daily_rain.parquet`, and
`events.parquet` from the existing NASA/DEM/local-inventory ingestion path, plus a
steward-reviewed `data/raw/inventory_coverage.parquet` with one or more rows per cell:
`cell_id`, `coverage_start`, `coverage_end`, `inventory_observed`. Add validated,
per-cell/day `data/raw/forest_daily.parquet` and per-cell `data/raw/geology_static.parquet`
to bring those source families into the integrated matrix. The process fetches and maps
USGS events for the configured extent and dates; preserve the API catalog and query
parameters with the generated files. Data from incomplete inventories are not negative
examples.

## Feature treatment

LightGBM receives separate predictors for antecedent rainfall, soil-moisture windows,
earthquake frequency/magnitude/distance, forest-cover loss/vegetation change, erosion
proxy, terrain, lithology and distance to faults. It can learn nonlinearities and
interactions when event data support them; no fixed hand-written causal weights are
presented as scientific findings. `susceptibility_prior` is retained in the assembled
table for mapping and comparison, but excluded from model predictors because an
independent susceptibility product may already encode several of these same drivers.
The binary outcome is future event occurrence in a configured time window, not a causal
attribution of which trigger caused it.
