"""End-to-end tests on bundled real NOAA GHCN-Daily stations and HTTP server."""

from __future__ import annotations

import json
import threading
import urllib.request
from pathlib import Path

import numpy as np

from climate_workbench.indices import (
    compute_drought_events,
    compute_heatwaves_tx90p,
    compute_pet_thornthwaite,
    compute_spei_batch,
    compute_spi_batch,
    compute_temperature_anomalies,
)
from climate_workbench.ingest import aggregate_daily_to_monthly, load_station_network, qa_qc_daily
from climate_workbench.server import create_server


def test_real_noaa_stations_pipeline() -> None:
    data_dir = Path(__file__).resolve().parent.parent / "data"
    net = load_station_network(data_dir)
    assert len(net.station_ids) >= 20

    tx, tn, pr, qa = qa_qc_daily(net.dates, net.tmax, net.tmin, net.prcp)
    assert qa["n_stations"] == len(net.station_ids)

    mon = aggregate_daily_to_monthly(net.dates, tx, tn, pr)
    _, _, ann_anom = compute_temperature_anomalies(mon.tmean, mon.years, mon.months)
    assert ann_anom.shape[0] == len(net.station_ids)

    spi3 = compute_spi_batch(mon.prcp, scale=3)
    lats = np.array([m["lat"] for m in net.metadata], dtype=np.float64)
    pet = compute_pet_thornthwaite(mon.tmean, mon.years, mon.months, lats)
    spei3 = compute_spei_batch(mon.prcp - pet, scale=3)
    assert spi3.shape == mon.prcp.shape
    assert spei3.shape == mon.prcp.shape

    droughts = compute_drought_events(spi3[0], mon.years, mon.months)
    assert len(droughts) > 0

    hws = compute_heatwaves_tx90p(net.dates, tx[:2])
    assert len(hws) == 2


def test_http_server_endpoints() -> None:
    data_dir = Path(__file__).resolve().parent.parent / "data"
    server = create_server(host="127.0.0.1", port=0, data_dir=data_dir)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{port}"
        with urllib.request.urlopen(f"{base}/") as r:
            assert r.status == 200
            assert b"Climate Anomaly" in r.read()

        with urllib.request.urlopen(f"{base}/api/stations") as r:
            data = json.loads(r.read().decode("utf-8"))
            assert len(data["stations"]) >= 20
            sid = data["stations"][0]["id"]
            sid2 = data["stations"][1]["id"]

        with urllib.request.urlopen(f"{base}/api/coastlines") as r:
            coast = json.loads(r.read().decode("utf-8"))
            assert coast.get("type") == "FeatureCollection"
            assert len(coast.get("features", [])) > 10

        with urllib.request.urlopen(
            f"{base}/api/station/{sid}?scale=3&pet=hargreaves&baseline=1991-2020"
        ) as r:
            detail = json.loads(r.read().decode("utf-8"))
            assert detail["metadata"]["id"] == sid
            assert detail["pet"] == "hargreaves"
            assert detail["baseline"] == "1991-2020"
            assert len(detail["spi"]) > 100
            assert "annual_rolling_5y" in detail
            assert "trend_line" in detail
            assert "monthly_anom_matrix" in detail
            assert "monthly_completeness_matrix" in detail
            assert "annual_heatwave_days" in detail

        with urllib.request.urlopen(
            f"{base}/api/compare?a={sid}&b={sid2}&scale=3&pet=hargreaves"
        ) as r:
            comp = json.loads(r.read().decode("utf-8"))
            assert comp["station_a"]["id"] == sid
            assert comp["station_b"]["id"] == sid2
            assert "pearson_r" in comp
            assert "diff_warming_slope" in comp
            assert "drought_overlap_pct" in comp

        with urllib.request.urlopen(f"{base}/api/export/{sid}.csv") as r:
            csv_body = r.read().decode("utf-8")
            assert csv_body.startswith("year_month,tmax_c,tmin_c,prcp_mm")
            assert len(csv_body.splitlines()) > 100

        with urllib.request.urlopen(f"{base}/api/benchmark") as r:
            bench = json.loads(r.read().decode("utf-8"))
            assert bench["daily_rows"] > 1_000_000
    finally:
        server.shutdown()
        server.server_close()
