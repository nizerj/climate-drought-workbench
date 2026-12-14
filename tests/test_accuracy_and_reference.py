"""Accuracy tests against SciPy reference implementations across 500 synthetic 50-year stations."""

from __future__ import annotations

import numpy as np
from scipy.special import gamma as gamma_fn, ndtri
from scipy.stats import gamma as scipy_gamma, kendalltau, theilslopes

from climate_workbench.indices import compute_spei_batch, compute_spi_batch
from climate_workbench.ingest import aggregate_daily_to_monthly
from climate_workbench.synthetic import generate_synthetic_network
from climate_workbench.trends import mann_kendall, theil_sen


def _scalar_spi_scipy(prcp_1d: np.ndarray, scale: int = 3) -> np.ndarray:
    n = prcp_1d.size
    acc = np.full(n, np.nan, dtype=np.float64)
    for i in range(scale - 1, n):
        acc[i] = np.sum(prcp_1d[i - scale + 1 : i + 1])
    out = np.full(n, np.nan, dtype=np.float64)
    for m_off in range(12):
        cols = np.arange(m_off, n, 12)
        sub = acc[cols]
        fin = np.isfinite(sub)
        pos = fin & (sub > 0.0)
        vals = sub[pos]
        shape, _, scale_p = scipy_gamma.fit(vals, floc=0.0)
        q = (np.sum(fin) - np.sum(pos)) / np.sum(fin)
        cdf = q + (1.0 - q) * scipy_gamma.cdf(sub[fin], a=shape, loc=0.0, scale=scale_p)
        cdf = np.clip(cdf, 1e-9, 1.0 - 1e-9)
        z = np.full(sub.shape, np.nan, dtype=np.float64)
        z[fin] = ndtri(cdf)
        out[cols] = z
    return out


def _scalar_spei_pwm(wb_1d: np.ndarray, scale: int = 3) -> np.ndarray:
    n = wb_1d.size
    acc = np.full(n, np.nan, dtype=np.float64)
    for i in range(scale - 1, n):
        acc[i] = np.sum(wb_1d[i - scale + 1 : i + 1])
    out = np.full(n, np.nan, dtype=np.float64)
    for m_off in range(12):
        cols = np.arange(m_off, n, 12)
        sub = acc[cols]
        fin = np.isfinite(sub)
        x = np.sort(sub[fin])
        m = x.size
        idx = np.arange(m, dtype=np.float64)
        w0 = np.mean(x)
        w1 = np.sum(((m - 1.0 - idx) / (m - 1.0)) * x) / m
        w2 = np.sum(((m - 1.0 - idx) * (m - 2.0 - idx) / ((m - 1.0) * (m - 2.0))) * x) / m
        beta = np.clip((2.0 * w1 - w0) / (6.0 * w1 - w0 - 6.0 * w2), 1.05, 50.0)
        g_prod = gamma_fn(1.0 + 1.0 / beta) * gamma_fn(1.0 - 1.0 / beta)
        alpha = (w0 - 2.0 * w1) * beta / g_prod
        gamma_loc = w0 - alpha * g_prod
        diff = sub[fin] - gamma_loc
        cdf = np.where(diff > 0.0, 1.0 / (1.0 + (alpha / np.maximum(diff, 1e-12)) ** beta), 1e-9)
        cdf = np.clip(cdf, 1e-9, 1.0 - 1e-9)
        z = np.full(sub.shape, np.nan, dtype=np.float64)
        z[fin] = ndtri(cdf)
        out[cols] = z
    return out


def test_500_station_accuracy_against_scipy() -> None:
    net = generate_synthetic_network(n_stations=500, n_years=50, seed=123)
    mon = aggregate_daily_to_monthly(net.dates, net.tmax, net.tmin, net.prcp)

    spi_batch = compute_spi_batch(mon.prcp, scale=3)
    wb = mon.prcp - 60.0
    spei_batch = compute_spei_batch(wb, scale=3)

    # Check 25 stratified stations across the 500-station network against SciPy reference
    for s in range(0, 500, 20):
        ref_spi = _scalar_spi_scipy(mon.prcp[s], scale=3)
        mask = np.isfinite(ref_spi) & np.isfinite(spi_batch[s])
        assert np.max(np.abs(spi_batch[s, mask] - ref_spi[mask])) < 1e-4

        ref_spei = _scalar_spei_pwm(wb[s], scale=3)
        mask_e = np.isfinite(ref_spei) & np.isfinite(spei_batch[s])
        assert np.max(np.abs(spei_batch[s, mask_e] - ref_spei[mask_e])) < 1e-4

        # Mann-Kendall vs scipy.stats.kendalltau
        series = mon.tmean[s, :60]
        mk = mann_kendall(series)
        tau, p_ref = kendalltau(np.arange(series.size), series)
        n_mk = series.size
        assert abs(mk["S"] / (n_mk * (n_mk - 1) / 2) - tau) < 1e-4
        assert abs(mk["p_value"] - p_ref) < 1e-2

        # Theil-Sen vs scipy.stats.theilslopes
        ts = theil_sen(series)
        slope_ref, intercept_ref, _, _ = theilslopes(series, np.arange(series.size))
        assert abs(ts["slope"] - slope_ref) < 1e-4
        assert abs(ts["intercept"] - intercept_ref) < 1e-4
