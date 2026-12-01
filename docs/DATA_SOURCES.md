# Data source register

Status: inventory of candidate sources as checked on 2026-11-25. The study region and date range are not confirmed, so no real-data result can be produced yet. Recheck collection version, dates, license and regional coverage immediately before ingestion. Raw files stay under `data/raw/` and must not be committed.

| Source | Candidate product / version | Resolution and coverage | Access and license | Current decision / known gap |
|---|---|---|---|---|
| Rainfall | GPM IMERG Final daily, `GPM_3IMERGDF_07`, V07 | 0.1° daily; global | NASA GES DISC / Earthdata; NASA government data terms. Cite product metadata and access date in each run. | Candidate. Current reader samples the nearest source pixel at each 1 km cell centroid. This repeats coarse rainfall values across cells; do not imply 1 km rainfall detail. |
| Soil moisture | SMAP L4 Geophysical Data, `SPL4SMGP`, Version 8 | 3-hourly, 9 km EASE-Grid 2.0; global | NSIDC DAAC; Earthdata account required. Cite DOI `10.5067/T5RUATAQREF8`. | Candidate. Current reader uses the nearest 9 km pixel and averages available 3-hourly values by UTC day. Check missingness and latency. |
| Terrain | NASA SRTM Global 1 arc-second, `SRTMGL1`, Version 003 | 1 arc-second; global | USGS LP DAAC / Earthdata; check current product terms and attribution before redistribution. | Candidate. Derive elevation, slope, curvature and TWI after reprojection. Record algorithms, neighborhood and output CRS. |
| Event inventory | Geological Survey of India (GSI) Bhukosh / National Geoscience Data Repository; ISRO/NRSC Landslide Atlas; NASA COOLR as complementary international reports | Event-dependent spatial accuracy and date range | GSI portal provides inventory and susceptibility downloads; ISRO reports a national remote-sensing inventory; COOLR event layers include source-specific citations. Review each layer's terms and validation. | Preferred labels are dated, mapped GSI/ISRO events for the confirmed region, with source, location accuracy and mapping date preserved. COOLR can supplement, not silently replace, local validated inventories. |
| Roads and settlements | OpenStreetMap data | Region- and extract-date-dependent | ODbL. Attribute © OpenStreetMap contributors and link to the copyright/license page. | Candidate. Record extract timestamp/provider; preserve attribution. Confirm compatibility before distributing derived database exports. |
| LHASA baseline | `Global_Landslide_Nowcast`, Version 1.1 (collection `Global_Landslide_Nowcast_1.1`) | Daily, 1 km; archive 2000-06-14 through 2020-12-31, latitude 60°S–60°N | NASA GES DISC / Earthdata; DOI `10.5067/0D23ALHMHHT5`; public NASA data. | Prompt candidate verified. Its archive ends in 2020, so it cannot benchmark later dates. Check the newer Version 2 collection before locking a study period; if no temporal overlap exists, report LHASA unavailable. |
| Earthquakes | USGS FDSN Event Web Service GeoJSON; compare with the relevant national/regional catalog (India: National Center for Seismology / ISC where access and license permit) | Event-based; catalog completeness and magnitude thresholds vary by region/time | Public query API; retain catalog event IDs, magnitude, depth, origin time, query and access date. | Dynamic count, magnitude and nearest distance over a 30-day window. An earthquake is not assumed to trigger a landslide; use geologic and timing context. Do not interpret no catalog event as no shaking without completeness review. |
| Forest change | UMD Global Forest Change 2000–2024, v1.12 (tree-cover extent/loss); consider local forest agency or Sentinel-2 change products for recent monitoring | 30 m Landsat-derived annual tree-cover-loss layers; not a direct measurement of erosion or cause | UMD download, CC BY 4.0 attribution, versioned release. | Pipeline summarizes prior completed-year loss as percent of baseline tree-cover pixels. UMD cautions on year-to-year product consistency and against area estimates based on raw pixel counts; treat as a disturbance proxy, not proof of deforestation or erosion. |
| Geology / tectonics | GSI geology/fault data for local geology; PB2002 plate-boundary model as regional tectonic context | Geology/fault detail depends on published local map scale; PB2002 is a global plate model | Use GSI Bhukosh/NGDR terms and cite map sheets; PB2002 source is Bird (2003), DOI `10.1029/2001GC000252`. | Prefer distance to mapped active faults and lithology class over a broad plate-boundary indicator for local variation. Plate-boundary proximity alone is not a landslide trigger. |
| Susceptibility baseline | NASA/GSFC global landslide susceptibility map, as catalogued by World Bank | Static regional susceptibility product | World Bank Data Catalog identifies CC BY 4.0 access; retain version and attribution. | Use as an external map/baseline for comparison, not as the supervised target or an unexamined predictor. The product incorporates factors such as roads, tree loss, faults, bedrock and slope, overlapping model features. |

## Access and reproducibility

Earthdata credentials belong only in the developer's ignored local `.env`; never print or commit them. The pipeline will record collection short name, version, access date, date range, license/attribution, processing method, file hash and code commit in each output manifest. Region selection must be justified from available event counts, location accuracy, source coverage and the project scope before any source data are downloaded.

## References checked

- [IMERG Final daily V07 product page](https://disc.gsfc.nasa.gov/datasets/GPM_3IMERGDF_07/summary)
- [NSIDC SMAP L4 SPL4SMGP Version 8](https://nsidc.org/data/spl4smgp/versions/8)
- [USGS LP DAAC SRTM Collection User Guide](https://lpdaac.usgs.gov/documents/179/SRTM_User_Guide_V3.pdf)
- [NASA COOLR events service and per-event citation guidance](https://gis.earthdata.nasa.gov/portal/rest/services/Landslides/COOLR_Events_Polygons/MapServer)
- [OpenStreetMap attribution and ODbL guidance](https://www.openstreetmap.org/copyright)
- [NASA LHASA Version 1.1 catalog metadata](https://access.earthdata.nasa.gov/collections/C2036912694-GES_DISC)
- [USGS FDSN earthquake catalog API](https://earthquake.usgs.gov/fdsnws/event/1/)
- [UMD Global Forest Change 2000–2024 v1.12 download](https://storage.googleapis.com/earthenginepartners-hansen/GFC-2024-v1.12/download.html)
- [Geological Survey of India landslide hazard and Bhukosh information](https://gsi.gov.in/landslide-hazard/)
- [ISRO Landslide Atlas of India](https://www.isro.gov.in/Landslide_Atlas_India.html)
- [NRSC DRM Meet 2023 presentation with ASDMA Assam district fatality totals, 2014–2022](https://www.nrsc.gov.in/nrscnew/assets/pdf/announcements/DRM_Meet_2023/S-VI_ClimateChange.pdf)
- [Survey of India state maps, including Assam](https://surveyofindia.gov.in/pages/state-maps)
- [NASA COOLR overview](https://gpm.nasa.gov/applications/landslides/coolr)
- [NASA/GSFC susceptibility product metadata](https://datacatalog.worldbank.org/search/dataset/0067119/landslide-susceptibility)
