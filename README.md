# Historical Climate Anomaly & Drought-Index Workbench

A vectorized Python + NumPy + SciPy engine and interactive web dashboard for analyzing multi-decade daily meteorological station records, temperature anomalies, heatwaves, and standardized drought indices (SPI & SPEI).

## Implemented

- **Vectorized Ingestion & QA/QC (`src/climate_workbench/ingest.py`)**:
  - Aligns multi-station daily CSVs onto a 2D `(n_stations, n_days)` NumPy grid.
  - Flags impossible values (`TMIN > TMAX`, `PRCP < 0`), counts missing days and longest gaps, and aggregates daily records to monthly means/totals with WMO completeness masking.
- **Climate & Drought Indices (`src/climate_workbench/indices.py`)**:
  - Monthly and annual temperature anomalies relative to a 1961–1990 baseline.
  - ETCCDI `TX90p` heatwave event detector.
  - Vectorized calendar-month stratified Gamma MLE **SPI** (`compute_spi`, `compute_spi_batch`).
  - Thornthwaite & Hargreaves **PET** and calendar-month stratified 3-parameter Log-Logistic **SPEI** via Unbiased PWMs (`compute_spei`, `compute_spei_batch`).
  - Run-theory drought event extractor (`compute_drought_events`).
- **Trend Analysis (`src/climate_workbench/trends.py`)**:
  - Exact Mann-Kendall trend test with tie-corrected variance (`mann_kendall`, `mann_kendall_batch`).
  - Theil-Sen median slope & intercept estimator (`theil_sen`, `theil_sen_batch`).
- **Interactive Dashboard & HTTP Server (`src/climate_workbench/server.py`, `src/climate_workbench/web/`)**:
  - Built-in `ThreadingHTTPServer` on port `8060` with:
    - **Geographic World Map**: Natural Earth 110m coastlines (`/api/coastlines`), choropleth layer switcher (Warming Trend, Latest SPI, Latest SPEI, Record Length), pulsing active marker, and hover tooltips.
    - **Zoomable Climate & Drought Charts**: 5-year rolling mean, Theil-Sen trend line, WMO drought severity bands (`-1.0`, `-1.5`, `-2.0`), year-range zoom slider, and live PET (`thornthwaite` / `hargreaves`) & baseline (`1961-1990` / `1991-2020`) selectors.
    - **Multi-Station Comparison (`/api/compare`)**: Dual-station overlay with Pearson correlation `r`, differential warming slope, and synchronized drought-month overlap %.
    - **Year × Month Matrix Heatmap**: Interactive monthly anomaly, SPI, SPEI, and QA/QC completeness (%) matrix with cell hover inspection.
    - **Heatwave Escalation Timeline, Sortable Leaderboard & CSV Export (`/api/export/<id>.csv`)**.
- **Verification (`tests/`)**:
  - Accuracy tests against SciPy reference implementations across 500 synthetic 50-year stations.
  - 10M-row end-to-end performance benchmark (< 10.0s).
  - Real NOAA station pipeline and HTTP server endpoint tests.

## Data Sources

- **20 real multi-decade NOAA GHCN-Daily stations** spanning North America, Europe, Asia, and Oceania (68–163 years per station), downloaded via `scripts/fetch_ghcn_stations.py` from:
  `https://www.ncei.noaa.gov/data/global-historical-climatology-network-daily/access/<STATION_ID>.csv`
- See `data/DATA_SOURCES.md` and `data/stations_metadata.json` for full station inventory.

## Quickstart

```bash
# Run the verification suite
PYTHONPATH=src pytest -v

# Start the interactive Climate & Drought Workbench server
PYTHONPATH=src python3 -m climate_workbench.server --port 8060
```

Then open `http://127.0.0.1:8060` in your browser.
