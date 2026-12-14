"""Vectorized station data ingestion, QA/QC, and daily-to-monthly aggregation."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np


@dataclass
class StationNetwork:
    """Aligned 2D daily station network."""

    station_ids: list[str]
    dates: np.ndarray  # shape (n_days,), datetime64[D]
    tmax: np.ndarray  # shape (n_stations, n_days), float64
    tmin: np.ndarray  # shape (n_stations, n_days), float64
    prcp: np.ndarray  # shape (n_stations, n_days), float64
    metadata: list[dict]


@dataclass
class MonthlyDataset:
    """Aligned 2D monthly station dataset."""

    years: np.ndarray  # shape (n_months,), int32
    months: np.ndarray  # shape (n_months,), int32 (1..12)
    tmax: np.ndarray  # shape (n_stations, n_months), float64
    tmin: np.ndarray  # shape (n_stations, n_months), float64
    tmean: np.ndarray  # shape (n_stations, n_months), float64
    prcp: np.ndarray  # shape (n_stations, n_months), float64


def load_station_csv(path: str | Path) -> dict[str, np.ndarray]:
    """Load a trimmed station CSV (DATE,TMAX_C,TMIN_C,PRCP_MM)."""
    p = Path(path)
    raw = np.genfromtxt(
        p,
        delimiter=",",
        names=True,
        dtype=None,
        encoding="utf-8",
        missing_values="",
        filling_values=np.nan,
    )
    if raw.ndim == 0:
        raw = np.array([raw])
    dates = raw["DATE"].astype("datetime64[D]")
    tmax = raw["TMAX_C"].astype(np.float64)
    tmin = raw["TMIN_C"].astype(np.float64)
    prcp = raw["PRCP_MM"].astype(np.float64)
    return {"dates": dates, "tmax": tmax, "tmin": tmin, "prcp": prcp}


def load_station_network(data_dir: str | Path) -> StationNetwork:
    """Load all stations from data_dir/stations_metadata.json onto a common daily grid."""
    d = Path(data_dir)
    meta_file = d / "stations_metadata.json"
    meta_json = json.loads(meta_file.read_text(encoding="utf-8"))
    stations_meta = meta_json["stations"]

    loaded = []
    min_d = None
    max_d = None
    for m in stations_meta:
        rec = load_station_csv(d / m["file"])
        loaded.append((m, rec))
        d0, d1 = rec["dates"].min(), rec["dates"].max()
        min_d = d0 if min_d is None or d0 < min_d else min_d
        max_d = d1 if max_d is None or d1 > max_d else max_d

    dates = np.arange(min_d, max_d + np.timedelta64(1, "D"), dtype="datetime64[D]")
    n_s = len(loaded)
    n_d = len(dates)
    tmax = np.full((n_s, n_d), np.nan, dtype=np.float64)
    tmin = np.full((n_s, n_d), np.nan, dtype=np.float64)
    prcp = np.full((n_s, n_d), np.nan, dtype=np.float64)

    for i, (_, rec) in enumerate(loaded):
        idx = (rec["dates"] - min_d).astype(np.int64)
        tmax[i, idx] = rec["tmax"]
        tmin[i, idx] = rec["tmin"]
        prcp[i, idx] = rec["prcp"]

    return StationNetwork(
        station_ids=[m["id"] for m, _ in loaded],
        dates=dates,
        tmax=tmax,
        tmin=tmin,
        prcp=prcp,
        metadata=[m for m, _ in loaded],
    )


def _longest_true_run_2d(mask: np.ndarray) -> np.ndarray:
    """Compute longest consecutive True run along axis=1 for a 2D boolean array."""
    n_s, n_d = mask.shape
    out = np.zeros(n_s, dtype=np.int64)
    if n_d == 0:
        return out
    padded = np.pad(mask.astype(np.int8), ((0, 0), (1, 1)), constant_values=0)
    diffs = np.diff(padded, axis=1)
    for i in range(n_s):
        starts = np.flatnonzero(diffs[i] == 1)
        ends = np.flatnonzero(diffs[i] == -1)
        if starts.size > 0:
            out[i] = int(np.max(ends - starts))
    return out


def qa_qc_daily(
    dates: np.ndarray,
    tmax: np.ndarray,
    tmin: np.ndarray,
    prcp: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, dict]:
    """Run vectorized QA/QC checks on 2D (n_stations, n_days) arrays."""
    tmax_c = tmax.copy()
    tmin_c = tmin.copy()
    prcp_c = prcp.copy()

    inv_temp = (~np.isnan(tmax_c)) & (~np.isnan(tmin_c)) & (tmin_c > tmax_c)
    inv_prcp = (~np.isnan(prcp_c)) & (prcp_c < 0.0)

    tmax_c[inv_temp] = np.nan
    tmin_c[inv_temp] = np.nan
    prcp_c[inv_prcp] = np.nan

    miss_tmax = np.isnan(tmax_c)
    miss_tmin = np.isnan(tmin_c)
    miss_prcp = np.isnan(prcp_c)

    report = {
        "n_stations": int(tmax.shape[0]),
        "n_days": int(tmax.shape[1]),
        "impossible_tmin_gt_tmax": inv_temp.sum(axis=1).tolist(),
        "impossible_prcp_lt_0": inv_prcp.sum(axis=1).tolist(),
        "missing_tmax_days": miss_tmax.sum(axis=1).tolist(),
        "missing_tmin_days": miss_tmin.sum(axis=1).tolist(),
        "missing_prcp_days": miss_prcp.sum(axis=1).tolist(),
        "longest_gap_tmax": _longest_true_run_2d(miss_tmax).tolist(),
        "longest_gap_tmin": _longest_true_run_2d(miss_tmin).tolist(),
        "longest_gap_prcp": _longest_true_run_2d(miss_prcp).tolist(),
    }
    return tmax_c, tmin_c, prcp_c, report


def aggregate_daily_to_monthly(
    dates: np.ndarray,
    tmax: np.ndarray,
    tmin: np.ndarray,
    prcp: np.ndarray,
    min_completeness: float = 0.8,
) -> MonthlyDataset:
    """Vectorized daily-to-monthly aggregation with WMO completeness masking."""
    months_dt = dates.astype("datetime64[M]")
    uniq_m, inv = np.unique(months_dt, return_inverse=True)
    n_s = tmax.shape[0]
    n_m = len(uniq_m)

    years = uniq_m.astype("datetime64[Y]").astype(np.int32) + 1970
    months = (uniq_m.astype(np.int64) % 12 + 1).astype(np.int32)

    days_in_month = np.bincount(inv, minlength=n_m).astype(np.float64)

    def _agg_mean(arr: np.ndarray) -> np.ndarray:
        valid = ~np.isnan(arr)
        vals = np.where(valid, arr, 0.0)
        sums = np.zeros((n_s, n_m), dtype=np.float64)
        cnts = np.zeros((n_s, n_m), dtype=np.float64)
        for s in range(n_s):
            sums[s] = np.bincount(inv, weights=vals[s], minlength=n_m)
            cnts[s] = np.bincount(inv, weights=valid[s].astype(np.float64), minlength=n_m)
        ok = (cnts / days_in_month[None, :]) >= min_completeness
        out = np.full((n_s, n_m), np.nan, dtype=np.float64)
        out[ok] = sums[ok] / cnts[ok]
        return out

    def _agg_sum(arr: np.ndarray) -> np.ndarray:
        valid = ~np.isnan(arr)
        vals = np.where(valid, arr, 0.0)
        sums = np.zeros((n_s, n_m), dtype=np.float64)
        cnts = np.zeros((n_s, n_m), dtype=np.float64)
        for s in range(n_s):
            sums[s] = np.bincount(inv, weights=vals[s], minlength=n_m)
            cnts[s] = np.bincount(inv, weights=valid[s].astype(np.float64), minlength=n_m)
        ok = (cnts / days_in_month[None, :]) >= min_completeness
        out = np.full((n_s, n_m), np.nan, dtype=np.float64)
        out[ok] = sums[ok]
        return out

    tmax_m = _agg_mean(tmax)
    tmin_m = _agg_mean(tmin)
    tmean_m = 0.5 * (tmax_m + tmin_m)
    prcp_m = _agg_sum(prcp)

    return MonthlyDataset(
        years=years,
        months=months,
        tmax=tmax_m,
        tmin=tmin_m,
        tmean=tmean_m,
        prcp=prcp_m,
    )
