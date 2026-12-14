"""Deterministic vectorized synthetic station network generator."""

from __future__ import annotations

import numpy as np

from .ingest import StationNetwork


def generate_synthetic_network(
    n_stations: int = 500,
    n_years: int = 50,
    start_year: int = 1975,
    seed: int = 42,
) -> StationNetwork:
    """Generate a deterministic synthetic daily station network for benchmarks."""
    rng = np.random.default_rng(seed)
    start_date = np.datetime64(f"{start_year:04d}-01-01", "D")
    end_date = np.datetime64(f"{start_year + n_years:04d}-01-01", "D")
    dates = np.arange(start_date, end_date, dtype="datetime64[D]")
    n_days = dates.size

    doy = ((dates - dates.astype("datetime64[Y]").astype("datetime64[D]")).astype(np.float64) + 1.0)
    season = np.sin(2.0 * np.pi * (doy - 105.0) / 365.25)[None, :]  # (1, n_days)
    trend = np.linspace(0.0, 1.2, n_days, dtype=np.float64)[None, :]

    lats = rng.uniform(-50.0, 60.0, size=n_stations)
    lons = rng.uniform(-170.0, 170.0, size=n_stations)
    base_t = 22.0 - 0.35 * np.abs(lats)[:, None]

    tmean = base_t + 10.0 * season + trend + rng.normal(0.0, 2.5, size=(n_stations, n_days))
    diurnal = rng.uniform(6.0, 12.0, size=(n_stations, 1))
    tmax = tmean + 0.5 * diurnal + rng.normal(0.0, 0.8, size=(n_stations, n_days))
    tmin = tmean - 0.5 * diurnal + rng.normal(0.0, 0.8, size=(n_stations, n_days))
    tmin = np.minimum(tmin, tmax - 0.5)

    # Zero-inflated Gamma-like daily precipitation
    wet_prob = 0.32
    is_wet = rng.random(size=(n_stations, n_days)) < wet_prob
    prcp = np.where(is_wet, rng.gamma(shape=1.4, scale=6.5, size=(n_stations, n_days)), 0.0)

    station_ids = [f"SYN{i:05d}" for i in range(n_stations)]
    metadata = [
        {
            "id": sid,
            "name": f"Synthetic Station {i}",
            "region": "Synthetic",
            "lat": float(lats[i]),
            "lon": float(lons[i]),
            "elev_m": 100.0,
        }
        for i, sid in enumerate(station_ids)
    ]

    return StationNetwork(
        station_ids=station_ids,
        dates=dates,
        tmax=tmax,
        tmin=tmin,
        prcp=prcp,
        metadata=metadata,
    )
