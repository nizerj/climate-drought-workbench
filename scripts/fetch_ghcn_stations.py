#!/usr/bin/env python3
"""Download and trim real public-domain NOAA GHCN-Daily station records.

Fetches CSVs from:
https://www.ncei.noaa.gov/data/global-historical-climatology-network-daily/access/<STATION_ID>.csv
Converts tenths of °C / tenths of mm to °C and mm, and saves compact UTF-8 CSVs:
DATE,TMAX_C,TMIN_C,PRCP_MM
"""

from __future__ import annotations

import csv
import io
import json
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

BASE_URL = "https://www.ncei.noaa.gov/data/global-historical-climatology-network-daily/access/{station_id}.csv"

STATIONS = [
    # North America
    {"id": "USW00094728", "name": "New York Central Park, NY", "region": "North America", "lat": 40.7789, "lon": -73.9692, "elev_m": 39.6},
    {"id": "USW00094846", "name": "Chicago O'Hare Intl AP, IL", "region": "North America", "lat": 41.9950, "lon": -87.9336, "elev_m": 201.8},
    {"id": "USW00023174", "name": "Los Angeles Intl AP, CA", "region": "North America", "lat": 33.9381, "lon": -118.3889, "elev_m": 29.6},
    {"id": "USW00024233", "name": "Seattle Tacoma Intl AP, WA", "region": "North America", "lat": 47.4447, "lon": -122.3144, "elev_m": 112.8},
    {"id": "USW00012839", "name": "Miami Intl AP, FL", "region": "North America", "lat": 25.7906, "lon": -80.3164, "elev_m": 8.8},
    {"id": "USW00023062", "name": "Denver Stapleton, CO", "region": "North America", "lat": 39.7633, "lon": -104.8694, "elev_m": 1611.2},
    {"id": "USW00023183", "name": "Phoenix Sky Harbor Intl AP, AZ", "region": "North America", "lat": 33.4278, "lon": -112.0039, "elev_m": 337.4},
    {"id": "CA006158350", "name": "Toronto Pearson Intl AP, ON", "region": "North America", "lat": 43.6772, "lon": -79.6306, "elev_m": 173.4},
    {"id": "CA001108447", "name": "Vancouver Intl AP, BC", "region": "North America", "lat": 49.1950, "lon": -123.1819, "elev_m": 4.3},
    # Europe
    {"id": "GME00111445", "name": "Berlin-Tempelhof, Germany", "region": "Europe", "lat": 52.4675, "lon": 13.4022, "elev_m": 48.0},
    {"id": "GME00127786", "name": "Frankfurt/Main, Germany", "region": "Europe", "lat": 50.0456, "lon": 8.5983, "elev_m": 112.0},
    {"id": "UKE00105888", "name": "Armagh, United Kingdom", "region": "Europe", "lat": 54.3500, "lon": -6.6500, "elev_m": 62.0},
    {"id": "FRE00104899", "name": "Paris-Montsouris, France", "region": "Europe", "lat": 48.8217, "lon": 2.3378, "elev_m": 75.0},
    {"id": "SZ000003700", "name": "Zurich/Fluntern, Switzerland", "region": "Europe", "lat": 47.3833, "lon": 8.5667, "elev_m": 556.0},
    {"id": "SWE00139042", "name": "Stockholm-Bromma, Sweden", "region": "Europe", "lat": 59.3500, "lon": 17.9500, "elev_m": 14.0},
    {"id": "SPE00120287", "name": "Madrid-Retiro, Spain", "region": "Europe", "lat": 40.4119, "lon": -3.6781, "elev_m": 667.0},
    # Asia
    {"id": "JA000047662", "name": "Tokyo, Japan", "region": "Asia", "lat": 35.6917, "lon": 139.7500, "elev_m": 36.0},
    {"id": "JA000047772", "name": "Osaka, Japan", "region": "Asia", "lat": 34.6833, "lon": 135.5167, "elev_m": 83.0},
    {"id": "JA000047412", "name": "Sapporo, Japan", "region": "Asia", "lat": 43.0600, "lon": 141.3283, "elev_m": 26.0},
    {"id": "CHM00054511", "name": "Beijing, China", "region": "Asia", "lat": 39.9333, "lon": 116.2833, "elev_m": 55.0},
    {"id": "CHM00058362", "name": "Shanghai, China", "region": "Asia", "lat": 31.4000, "lon": 121.4833, "elev_m": 4.0},
    {"id": "IN022021900", "name": "New Delhi/Safdarjung, India", "region": "Asia", "lat": 28.5833, "lon": 77.2000, "elev_m": 216.0},
    # Oceania
    {"id": "ASN00066062", "name": "Sydney Observatory Hill, Australia", "region": "Oceania", "lat": -33.8607, "lon": 151.2050, "elev_m": 39.0},
    {"id": "ASN00086071", "name": "Melbourne Regional Office, Australia", "region": "Oceania", "lat": -37.8075, "lon": 144.9700, "elev_m": 31.2},
    {"id": "ASN00009021", "name": "Perth Airport, Australia", "region": "Oceania", "lat": -31.9275, "lon": 115.9764, "elev_m": 15.4},
    {"id": "ASN00040214", "name": "Brisbane Regional Office, Australia", "region": "Oceania", "lat": -27.4778, "lon": 153.0306, "elev_m": 38.0},
]


def _parse_tenth(val: str | None) -> str:
    if val is None:
        return ""
    s = val.strip()
    if not s or s in {"-9999", "9999"}:
        return ""
    try:
        return f"{int(s) / 10.0:.1f}"
    except ValueError:
        return ""


def fetch_station(meta: dict, out_dir: Path) -> dict | None:
    sid = meta["id"]
    url = BASE_URL.format(station_id=sid)
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "climate-drought-workbench/1.0"})
        with urllib.request.urlopen(req, timeout=45) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except Exception as exc:
        print(f"[WARN] Failed {sid}: {exc}")
        return None

    reader = csv.DictReader(io.StringIO(raw))
    rows_out: list[tuple[str, str, str, str]] = []
    valid_tmax = valid_tmin = valid_prcp = 0
    min_date = max_date = ""

    for row in reader:
        date = (row.get("DATE") or "").strip()
        if not date:
            continue
        tmax = _parse_tenth(row.get("TMAX"))
        tmin = _parse_tenth(row.get("TMIN"))
        prcp = _parse_tenth(row.get("PRCP"))
        if not (tmax or tmin or prcp):
            continue
        if tmax:
            valid_tmax += 1
        if tmin:
            valid_tmin += 1
        if prcp:
            valid_prcp += 1
        if not min_date or date < min_date:
            min_date = date
        if not max_date or date > max_date:
            max_date = date
        rows_out.append((date, tmax, tmin, prcp))

    if len(rows_out) < 45 * 365:
        print(f"[WARN] Skipping {sid}: only {len(rows_out)} rows (<45 yrs)")
        return None

    out_path = out_dir / f"{sid}.csv"
    with out_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["DATE", "TMAX_C", "TMIN_C", "PRCP_MM"])
        writer.writerows(rows_out)

    years_span = int(max_date[:4]) - int(min_date[:4]) + 1
    print(f"[OK] {sid} ({meta['name']}): {len(rows_out)} rows ({min_date}..{max_date}, {years_span} yrs)")
    return {
        **meta,
        "file": f"stations/{sid}.csv",
        "start_date": min_date,
        "end_date": max_date,
        "years_span": years_span,
        "row_count": len(rows_out),
        "valid_tmax": valid_tmax,
        "valid_tmin": valid_tmin,
        "valid_prcp": valid_prcp,
    }


def main() -> None:
    repo_root = Path(__file__).resolve().parent.parent
    data_dir = repo_root / "data"
    stations_dir = data_dir / "stations"
    stations_dir.mkdir(parents=True, exist_ok=True)

    results: list[dict] = []
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = {pool.submit(fetch_station, m, stations_dir): m["id"] for m in STATIONS}
        for fut in as_completed(futures):
            res = fut.result()
            if res is not None:
                results.append(res)

    results.sort(key=lambda r: (r["region"], r["id"]))
    meta_path = data_dir / "stations_metadata.json"
    meta_path.write_text(json.dumps({"source": "NOAA NCEI GHCN-Daily", "stations": results}, indent=2), encoding="utf-8")

    lines = [
        "# Data Sources",
        "",
        "All bundled meteorological station records are sourced from the public-domain **NOAA National Centers for Environmental Information (NCEI) Global Historical Climatology Network - Daily (GHCN-Daily)** archive:",
        "",
        "- Base URL: `https://www.ncei.noaa.gov/data/global-historical-climatology-network-daily/access/<STATION_ID>.csv`",
        "- Units converted from GHCN-Daily tenths (`0.1 °C`, `0.1 mm`) to `TMAX_C` (°C), `TMIN_C` (°C), and `PRCP_MM` (mm).",
        f"- Total bundled stations: **{len(results)}**",
        "",
        "| Station ID | Name | Region | Lat | Lon | Start | End | Rows |",
        "| :--- | :--- | :--- | ---: | ---: | :--- | :--- | ---: |",
    ]
    for s in results:
        lines.append(
            f"| `{s['id']}` | {s['name']} | {s['region']} | {s['lat']:.2f} | {s['lon']:.2f} | {s['start_date']} | {s['end_date']} | {s['row_count']:,} |"
        )
    (data_dir / "DATA_SOURCES.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Saved {len(results)} stations to {stations_dir}")


if __name__ == "__main__":
    main()
