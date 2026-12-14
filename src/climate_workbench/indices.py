"""Climate indices: temperature anomalies, TX90p heatwaves, Gamma-MLE SPI, PET, PWM Log-Logistic SPEI, and drought run-theory."""

from __future__ import annotations

import numpy as np
from scipy.special import digamma, gamma as gamma_fn, gammainc, ndtri, polygamma


def _rolling_sum_2d(arr: np.ndarray, scale: int) -> np.ndarray:
    """Compute trailing `scale`-month sum along axis=1, propagating NaNs."""
    if scale <= 1:
        return arr.copy()
    n_s, n_m = arr.shape
    out = np.full((n_s, n_m), np.nan, dtype=np.float64)
    if n_m < scale:
        return out
    cs = np.cumsum(np.where(np.isnan(arr), 0.0, arr), axis=1)
    nan_cs = np.cumsum(np.isnan(arr).astype(np.int32), axis=1)
    cs_pad = np.pad(cs, ((0, 0), (1, 0)), constant_values=0.0)
    nan_pad = np.pad(nan_cs, ((0, 0), (1, 0)), constant_values=0)
    win_sum = cs_pad[:, scale:] - cs_pad[:, :-scale]
    win_nan = nan_pad[:, scale:] - nan_pad[:, :-scale]
    valid = win_nan == 0
    out[:, scale - 1 :][valid] = win_sum[valid]
    return out


def compute_temperature_anomalies(
    tmean_monthly: np.ndarray,
    years: np.ndarray,
    months: np.ndarray,
    baseline: tuple[int, int] = (1961, 1990),
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Compute monthly temperature anomalies and annual mean anomalies.

    Returns:
        monthly_anom: shape (n_stations, n_months)
        annual_years: shape (n_years,)
        annual_anom: shape (n_stations, n_years)
    """
    n_s, n_m = tmean_monthly.shape
    base_mask = (years >= baseline[0]) & (years <= baseline[1])
    clim = np.full((n_s, 12), np.nan, dtype=np.float64)
    for m_idx in range(12):
        m_mask = (months == (m_idx + 1)) & base_mask
        if np.any(m_mask):
            clim[:, m_idx] = np.nanmean(tmean_monthly[:, m_mask], axis=1)
        fallback = np.isnan(clim[:, m_idx])
        if np.any(fallback):
            all_m = months == (m_idx + 1)
            if np.any(all_m):
                clim[fallback, m_idx] = np.nanmean(tmean_monthly[fallback][:, all_m], axis=1)

    monthly_anom = tmean_monthly - clim[:, months - 1]

    uniq_years = np.unique(years)
    annual_anom = np.full((n_s, len(uniq_years)), np.nan, dtype=np.float64)
    for yi, y in enumerate(uniq_years):
        ymask = years == y
        sub = monthly_anom[:, ymask]
        cnt = np.sum(~np.isnan(sub), axis=1)
        ok = cnt >= 9
        if np.any(ok):
            annual_anom[ok, yi] = np.nanmean(sub[ok], axis=1)
    return monthly_anom, uniq_years, annual_anom


def compute_heatwaves_tx90p(
    dates: np.ndarray,
    tmax: np.ndarray,
    baseline: tuple[int, int] = (1961, 1990),
    min_duration: int = 3,
) -> list[list[dict]]:
    """Detect ETCCDI TX90p heatwave events per station.

    Returns a list (length n_stations) of event dicts:
    {start_date, end_date, duration_days, peak_tmax_c, mean_exceedance_c}.
    """
    n_s, n_d = tmax.shape
    years = dates.astype("datetime64[Y]").astype(np.int32) + 1970
    year_starts = dates.astype("datetime64[Y]").astype("datetime64[D]")
    doy = (dates - year_starts).astype(np.int32) + 1  # 1..366
    base_mask = (years >= baseline[0]) & (years <= baseline[1])
    if not np.any(base_mask):
        base_mask = np.ones(n_d, dtype=bool)

    thresh = np.full((n_s, 366), np.nan, dtype=np.float64)
    for d in range(1, 367):
        win = np.abs(doy - d) <= 2
        m = base_mask & win
        if np.any(m):
            thresh[:, d - 1] = np.nanpercentile(tmax[:, m], 90.0, axis=1)

    daily_thresh = thresh[:, doy - 1]
    hot = (~np.isnan(tmax)) & (~np.isnan(daily_thresh)) & (tmax > daily_thresh)

    events_all: list[list[dict]] = []
    for s in range(n_s):
        row = hot[s].astype(np.int8)
        padded = np.pad(row, (1, 1), constant_values=0)
        diffs = np.diff(padded)
        starts = np.flatnonzero(diffs == 1)
        ends = np.flatnonzero(diffs == -1)
        st_events: list[dict] = []
        for st, en in zip(starts, ends):
            dur = int(en - st)
            if dur >= min_duration:
                seg_t = tmax[s, st:en]
                seg_th = daily_thresh[s, st:en]
                st_events.append(
                    {
                        "start_date": str(dates[st]),
                        "end_date": str(dates[en - 1]),
                        "duration_days": dur,
                        "peak_tmax_c": float(np.max(seg_t)),
                        "mean_exceedance_c": float(np.mean(seg_t - seg_th)),
                    }
                )
        events_all.append(st_events)
    return events_all


def _gamma_mle_vec(s_stat: np.ndarray, mean_x: np.ndarray, n_iter: int = 8) -> tuple[np.ndarray, np.ndarray]:
    """Vectorized Gamma MLE for shape alpha and scale beta (floc=0).

    s_stat = ln(mean(x)) - mean(ln(x)) > 0.
    Uses Thom's approximation followed by Newton-Raphson on:
    f(a) = ln(a) - digamma(a) - s_stat = 0.
    """
    s_safe = np.maximum(s_stat, 1e-12)
    alpha = (1.0 + np.sqrt(1.0 + 4.0 * s_safe / 3.0)) / (4.0 * s_safe)
    for _ in range(n_iter):
        f = np.log(alpha) - digamma(alpha) - s_safe
        fp = (1.0 / alpha) - polygamma(1, alpha)
        alpha = np.maximum(alpha - f / fp, 1e-6)
    beta = mean_x / alpha
    return alpha, beta


def compute_spi_batch(prcp_monthly: np.ndarray, scale: int = 3) -> np.ndarray:
    """Vectorized calendar-month stratified Gamma-MLE SPI for 2D (n_stations, n_months)."""
    acc = _rolling_sum_2d(prcp_monthly, scale)
    n_s, n_m = acc.shape
    spi = np.full((n_s, n_m), np.nan, dtype=np.float64)

    for m_off in range(12):
        cols = np.arange(m_off, n_m, 12)
        if cols.size == 0:
            continue
        sub = acc[:, cols]  # (n_s, n_y)
        finite = np.isfinite(sub)
        pos = finite & (sub > 0.0)
        n_tot = np.sum(finite, axis=1)
        n_pos = np.sum(pos, axis=1)
        ok = n_pos >= 5

        if not np.any(ok):
            continue

        sub_ok = sub[ok]
        pos_ok = pos[ok]
        n_pos_ok = n_pos[ok].astype(np.float64)
        n_tot_ok = n_tot[ok].astype(np.float64)

        vals_pos = np.where(pos_ok, sub_ok, 0.0)
        mean_x = np.sum(vals_pos, axis=1) / n_pos_ok
        log_x = np.where(pos_ok, np.log(np.maximum(sub_ok, 1e-300)), 0.0)
        mean_log_x = np.sum(log_x, axis=1) / n_pos_ok
        s_stat = np.log(np.maximum(mean_x, 1e-300)) - mean_log_x

        alpha, beta = _gamma_mle_vec(s_stat, mean_x)
        q = (n_tot_ok - n_pos_ok) / n_tot_ok

        cdf = q[:, None] + (1.0 - q[:, None]) * gammainc(
            alpha[:, None], np.maximum(sub_ok, 0.0) / beta[:, None]
        )
        cdf = np.clip(cdf, 1e-9, 1.0 - 1e-9)
        z = ndtri(cdf)
        z[~finite[ok]] = np.nan
        spi[np.ix_(ok, cols)] = z

    return spi


def compute_spi(prcp_monthly_1d: np.ndarray, scale: int = 3) -> np.ndarray:
    """1D wrapper for compute_spi_batch."""
    return compute_spi_batch(prcp_monthly_1d[None, :], scale=scale)[0]


def _daylight_factor_thornthwaite(months: np.ndarray, lat_deg: np.ndarray) -> np.ndarray:
    """Approximate monthly daylight/days factor for Thornthwaite PET. Returns (n_s, n_m)."""
    mid_doy = np.array([15, 46, 74, 105, 135, 166, 196, 227, 258, 288, 319, 349], dtype=np.float64)
    days_in_m = np.array([31, 28.25, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31], dtype=np.float64)
    decl = 0.409 * np.sin(2.0 * np.pi * mid_doy / 365.0 - 1.39)  # (12,)
    lat_rad = np.deg2rad(np.clip(lat_deg, -65.0, 65.0))[:, None]  # (n_s, 1)
    ws = np.arccos(np.clip(-np.tan(lat_rad) * np.tan(decl[None, :]), -1.0, 1.0))  # (n_s, 12)
    dl_hours = 24.0 / np.pi * ws
    factor_12 = (dl_hours / 12.0) * (days_in_m[None, :] / 30.0)
    return factor_12[:, months - 1]


def compute_pet_thornthwaite(
    tmean_monthly: np.ndarray,
    years: np.ndarray,
    months: np.ndarray,
    lat_deg: np.ndarray,
) -> np.ndarray:
    """Vectorized Thornthwaite PET (mm/month) for (n_stations, n_months)."""
    t_pos = np.maximum(tmean_monthly, 0.0)
    i_monthly = (t_pos / 5.0) ** 1.514
    # Annual heat index I per station-year
    n_s, n_m = tmean_monthly.shape
    pet = np.full((n_s, n_m), np.nan, dtype=np.float64)
    uniq_y = np.unique(years)
    heat_idx = np.zeros((n_s, n_m), dtype=np.float64)
    for y in uniq_y:
        ym = years == y
        iy = np.nanmean(i_monthly[:, ym], axis=1) * 12.0
        heat_idx[:, ym] = np.maximum(iy[:, None], 1e-6)

    a = (
        6.75e-7 * (heat_idx**3)
        - 7.71e-5 * (heat_idx**2)
        + 1.792e-2 * heat_idx
        + 0.49239
    )
    k = _daylight_factor_thornthwaite(months, lat_deg)
    valid = np.isfinite(tmean_monthly)
    raw_pet = np.where(t_pos > 0.0, 16.0 * k * ((10.0 * t_pos / heat_idx) ** a), 0.0)
    pet[valid] = raw_pet[valid]
    return pet


def compute_pet_hargreaves(
    tmax_monthly: np.ndarray,
    tmin_monthly: np.ndarray,
    years: np.ndarray,
    months: np.ndarray,
    lat_deg: np.ndarray,
) -> np.ndarray:
    """Vectorized Hargreaves-Samani PET (mm/month) for (n_stations, n_months)."""
    mid_doy = np.array([15, 46, 74, 105, 135, 166, 196, 227, 258, 288, 319, 349], dtype=np.float64)
    days_in_m = np.array([31, 28.25, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31], dtype=np.float64)
    dr = 1.0 + 0.033 * np.cos(2.0 * np.pi * mid_doy / 365.0)
    decl = 0.409 * np.sin(2.0 * np.pi * mid_doy / 365.0 - 1.39)
    lat_rad = np.deg2rad(np.clip(lat_deg, -65.0, 65.0))[:, None]
    ws = np.arccos(np.clip(-np.tan(lat_rad) * np.tan(decl[None, :]), -1.0, 1.0))
    ra = (
        (24.0 * 60.0 / np.pi)
        * 0.0820
        * dr[None, :]
        * (ws * np.sin(lat_rad) * np.sin(decl[None, :]) + np.cos(lat_rad) * np.cos(decl[None, :]) * np.sin(ws))
    )
    # Convert MJ m-2 day-1 to mm/day (divide by 2.45) * days_in_m
    ra_mm = (ra / 2.45) * days_in_m[None, :]
    ra_full = ra_mm[:, months - 1]
    tmean = 0.5 * (tmax_monthly + tmin_monthly)
    td = np.maximum(tmax_monthly - tmin_monthly, 0.0)
    return 0.0023 * ra_full * (tmean + 17.8) * np.sqrt(td)


def compute_spei_batch(water_balance_monthly: np.ndarray, scale: int = 3) -> np.ndarray:
    """Vectorized calendar-month stratified 3-param Log-Logistic SPEI via Unbiased PWMs."""
    acc = _rolling_sum_2d(water_balance_monthly, scale)
    n_s, n_m = acc.shape
    spei = np.full((n_s, n_m), np.nan, dtype=np.float64)

    for m_off in range(12):
        cols = np.arange(m_off, n_m, 12)
        if cols.size < 5:
            continue
        sub = acc[:, cols]  # (n_s, n_y)
        for s in range(n_s):
            row = sub[s]
            fin = np.isfinite(row)
            n = int(np.sum(fin))
            if n < 5:
                continue
            x = np.sort(row[fin])
            idx = np.arange(n, dtype=np.float64)
            w0 = np.mean(x)
            w1 = np.sum(((n - 1.0 - idx) / (n - 1.0)) * x) / n
            w2 = np.sum(((n - 1.0 - idx) * (n - 2.0 - idx) / ((n - 1.0) * (n - 2.0))) * x) / n

            denom = 6.0 * w1 - w0 - 6.0 * w2
            if abs(denom) < 1e-12:
                continue
            beta = (2.0 * w1 - w0) / denom
            if beta <= 1.05 or beta > 50.0:
                beta = np.clip(beta, 1.05, 50.0)
            g_prod = gamma_fn(1.0 + 1.0 / beta) * gamma_fn(1.0 - 1.0 / beta)
            alpha = (w0 - 2.0 * w1) * beta / g_prod
            if alpha <= 1e-9:
                continue
            gamma_loc = w0 - alpha * g_prod

            diff = row[fin] - gamma_loc
            cdf = np.where(diff > 0.0, 1.0 / (1.0 + (alpha / np.maximum(diff, 1e-12)) ** beta), 1e-9)
            cdf = np.clip(cdf, 1e-9, 1.0 - 1e-9)
            z = np.full(row.shape, np.nan, dtype=np.float64)
            z[fin] = ndtri(cdf)
            spei[s, cols] = z

    return spei


def compute_spei(water_balance_1d: np.ndarray, scale: int = 3) -> np.ndarray:
    """1D wrapper for compute_spei_batch."""
    return compute_spei_batch(water_balance_1d[None, :], scale=scale)[0]


def compute_drought_events(
    index_1d: np.ndarray,
    years: np.ndarray,
    months: np.ndarray,
    threshold: float = -1.0,
) -> list[dict]:
    """Extract drought events using Run Theory (contiguous runs <= threshold)."""
    below = np.isfinite(index_1d) & (index_1d <= threshold)
    padded = np.pad(below.astype(np.int8), (1, 1), constant_values=0)
    diffs = np.diff(padded)
    starts = np.flatnonzero(diffs == 1)
    ends = np.flatnonzero(diffs == -1)

    events: list[dict] = []
    for st, en in zip(starts, ends):
        seg = index_1d[st:en]
        events.append(
            {
                "start": f"{int(years[st]):04d}-{int(months[st]):02d}",
                "end": f"{int(years[en - 1]):04d}-{int(months[en - 1]):02d}",
                "duration_months": int(en - st),
                "severity": float(np.sum(np.abs(seg))),
                "peak_intensity": float(np.min(seg)),
            }
        )
    return events
