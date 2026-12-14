"""10-million-row end-to-end performance benchmark (< 10.0 seconds)."""

from __future__ import annotations

import time

import numpy as np

from climate_workbench.indices import (
    compute_pet_thornthwaite,
    compute_spei_batch,
    compute_spi_batch,
)
from climate_workbench.ingest import aggregate_daily_to_monthly, qa_qc_daily
from climate_workbench.synthetic import generate_synthetic_network
from climate_workbench.trends import mann_kendall_batch


def test_10m_rows_under_10_seconds() -> None:
    # 548 stations x 50 years = ~10,007,576 daily rows
    net = generate_synthetic_network(n_stations=548, n_years=50, seed=99)
    assert net.tmax.size >= 10_000_000

    lats = np.array([m["lat"] for m in net.metadata], dtype=np.float64)

    t0 = time.perf_counter()
    tx, tn, pr, _ = qa_qc_daily(net.dates, net.tmax, net.tmin, net.prcp)
    mon = aggregate_daily_to_monthly(net.dates, tx, tn, pr)
    _ = compute_spi_batch(mon.prcp, scale=3)
    _ = compute_spi_batch(mon.prcp, scale=12)
    pet = compute_pet_thornthwaite(mon.tmean, mon.years, mon.months, lats)
    wb = mon.prcp - pet
    _ = compute_spei_batch(wb, scale=3)
    _ = compute_spei_batch(wb, scale=12)
    _ = mann_kendall_batch(mon.tmean[:, ::12])
    elapsed = time.perf_counter() - t0

    assert elapsed < 10.0, f"10M-row pipeline took {elapsed:.2f}s (limit: 10.0s)"
