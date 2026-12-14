# Data Sources

All bundled meteorological station records are sourced from the public-domain **NOAA National Centers for Environmental Information (NCEI) Global Historical Climatology Network - Daily (GHCN-Daily)** archive:

- Base URL: `https://www.ncei.noaa.gov/data/global-historical-climatology-network-daily/access/<STATION_ID>.csv`
- Units converted from GHCN-Daily tenths (`0.1 °C`, `0.1 mm`) to `TMAX_C` (°C), `TMIN_C` (°C), and `PRCP_MM` (mm).
- Total bundled stations: **20**

| Station ID | Name | Region | Lat | Lon | Start | End | Rows |
| :--- | :--- | :--- | ---: | ---: | :--- | :--- | ---: |
| `CHM00054511` | Beijing, China | Asia | 39.93 | 116.28 | 1951-01-01 | 2025-08-24 | 26,157 |
| `IN022021900` | New Delhi/Safdarjung, India | Asia | 28.58 | 77.20 | 1901-01-01 | 2025-08-24 | 44,405 |
| `JA000047412` | Sapporo, Japan | Asia | 43.06 | 141.33 | 1951-01-01 | 2026-12-07 | 27,281 |
| `JA000047662` | Tokyo, Japan | Asia | 35.69 | 139.75 | 1951-01-01 | 2025-08-24 | 26,814 |
| `GME00111445` | Berlin-Tempelhof, Germany | Europe | 52.47 | 13.40 | 1931-01-01 | 2026-10-31 | 32,674 |
| `GME00127786` | Frankfurt/Main, Germany | Europe | 50.05 | 8.60 | 1953-09-01 | 2026-10-31 | 26,177 |
| `SPE00120287` | Madrid-Retiro, Spain | Europe | 40.41 | -3.68 | 1945-05-01 | 2026-10-31 | 29,769 |
| `SZ000003700` | Zurich/Fluntern, Switzerland | Europe | 47.38 | 8.57 | 1901-01-01 | 2026-12-07 | 45,985 |
| `UKE00105888` | Armagh, United Kingdom | Europe | 54.35 | -6.65 | 1959-12-31 | 2026-10-31 | 24,412 |
| `USW00012839` | Miami Intl AP, FL | North America | 25.79 | -80.32 | 1948-01-01 | 2026-12-06 | 28,830 |
| `USW00023062` | Denver Stapleton, CO | North America | 39.76 | -104.87 | 1948-01-01 | 2026-11-30 | 28,767 |
| `USW00023174` | Los Angeles Intl AP, CA | North America | 33.94 | -118.39 | 1944-08-01 | 2026-12-06 | 30,078 |
| `USW00023183` | Phoenix Sky Harbor Intl AP, AZ | North America | 33.43 | -112.00 | 1933-06-01 | 2026-12-06 | 32,265 |
| `USW00024233` | Seattle Tacoma Intl AP, WA | North America | 47.44 | -122.31 | 1948-01-01 | 2026-12-06 | 28,830 |
| `USW00094728` | New York Central Park, NY | North America | 40.78 | -73.97 | 1869-01-01 | 2026-12-06 | 57,683 |
| `USW00094846` | Chicago O'Hare Intl AP, IL | North America | 41.99 | -87.93 | 1958-11-01 | 2026-12-06 | 24,873 |
| `ASN00009021` | Perth Airport, Australia | Oceania | -31.93 | 115.98 | 1944-05-01 | 2026-12-03 | 30,167 |
| `ASN00040214` | Brisbane Regional Office, Australia | Oceania | -27.48 | 153.03 | 1841-07-01 | 1994-06-30 | 47,966 |
| `ASN00066062` | Sydney Observatory Hill, Australia | Oceania | -33.86 | 151.21 | 1858-07-01 | 2020-08-31 | 59,232 |
| `ASN00086071` | Melbourne Regional Office, Australia | Oceania | -37.81 | 144.97 | 1855-04-01 | 2015-01-06 | 58,355 |

## Geographic Map Data

- `world_countries.geojson`: Public-domain **Natural Earth 110m** country polygons (`ne_110m_admin_0_countries.geojson`, stripped to `NAME`, `CONTINENT`, `ISO_A3`, and `Polygon` / `MultiPolygon` geometry) used for offline world map rendering and land-clipped spatial heatmaps.
- `world_coastlines.json`: Public-domain **Natural Earth 110m** coastline linework (`LineString` GeoJSON features).

