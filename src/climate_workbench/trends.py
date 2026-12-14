"""Vectorized Mann-Kendall trend test and Theil-Sen slope estimator."""

from __future__ import annotations

import numpy as np
from scipy.stats import norm


def mann_kendall(x: np.ndarray) -> dict[str, float | int]:
    """Exact Mann-Kendall trend test with tie-corrected variance."""
    arr = np.asarray(x, dtype=np.float64)
    arr = arr[np.isfinite(arr)]
    n = arr.size
    if n < 3:
        return {"S": 0, "var_s": 0.0, "Z": 0.0, "p_value": 1.0, "n": int(n)}

    s_val = 0
    for i in range(n - 1):
        s_val += int(np.sum(np.sign(arr[i + 1 :] - arr[i])))

    _, counts = np.unique(arr, return_counts=True)
    ties = counts[counts > 1]
    tie_term = float(np.sum(ties * (ties - 1) * (2 * ties + 5))) if ties.size > 0 else 0.0
    var_s = (n * (n - 1) * (2 * n + 5) - tie_term) / 18.0

    if var_s <= 0.0:
        z = 0.0
        p = 1.0
    else:
        if s_val > 0:
            z = (s_val - 1.0) / np.sqrt(var_s)
        elif s_val < 0:
            z = (s_val + 1.0) / np.sqrt(var_s)
        else:
            z = 0.0
        p = float(2.0 * norm.sf(abs(z)))

    return {"S": int(s_val), "var_s": float(var_s), "Z": float(z), "p_value": p, "n": int(n)}


def mann_kendall_batch(x_2d: np.ndarray) -> dict[str, np.ndarray]:
    """Vectorized Mann-Kendall trend test for 2D (n_stations, n_steps)."""
    arr = np.asarray(x_2d, dtype=np.float64)
    n_s, n_t = arr.shape
    s_out = np.zeros(n_s, dtype=np.float64)
    z_out = np.zeros(n_s, dtype=np.float64)
    p_out = np.ones(n_s, dtype=np.float64)

    # Fast path when no NaNs
    if not np.any(np.isnan(arr)):
        if n_t < 3:
            return {"S": s_out, "Z": z_out, "p_value": p_out}
        for i in range(n_t - 1):
            s_out += np.sum(np.sign(arr[:, i + 1 :] - arr[:, i : i + 1]), axis=1)
        var_s = (n_t * (n_t - 1) * (2 * n_t + 5)) / 18.0
        pos = s_out > 0
        neg = s_out < 0
        sq = np.sqrt(var_s)
        z_out[pos] = (s_out[pos] - 1.0) / sq
        z_out[neg] = (s_out[neg] + 1.0) / sq
        p_out = 2.0 * norm.sf(np.abs(z_out))
        return {"S": s_out, "Z": z_out, "p_value": p_out}

    for s in range(n_s):
        res = mann_kendall(arr[s])
        s_out[s] = res["S"]
        z_out[s] = res["Z"]
        p_out[s] = res["p_value"]
    return {"S": s_out, "Z": z_out, "p_value": p_out}


def theil_sen(x: np.ndarray, t: np.ndarray | None = None) -> dict[str, float]:
    """Exact Theil-Sen median slope and intercept estimator."""
    y = np.asarray(x, dtype=np.float64)
    if t is None:
        t_arr = np.arange(y.size, dtype=np.float64)
    else:
        t_arr = np.asarray(t, dtype=np.float64)

    fin = np.isfinite(y) & np.isfinite(t_arr)
    y = y[fin]
    t_arr = t_arr[fin]
    n = y.size
    if n < 2:
        return {"slope": 0.0, "intercept": float(y[0]) if n == 1 else 0.0}

    i_idx, j_idx = np.triu_indices(n, k=1)
    dt = t_arr[j_idx] - t_arr[i_idx]
    valid = dt != 0.0
    slopes = (y[j_idx[valid]] - y[i_idx[valid]]) / dt[valid]
    slope = float(np.median(slopes))
    intercept = float(np.median(y) - slope * np.median(t_arr))
    return {"slope": slope, "intercept": intercept}


def theil_sen_batch(x_2d: np.ndarray, t: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray]:
    """Batch Theil-Sen estimator for 2D (n_stations, n_steps)."""
    n_s = x_2d.shape[0]
    slopes = np.zeros(n_s, dtype=np.float64)
    intercepts = np.zeros(n_s, dtype=np.float64)
    for s in range(n_s):
        res = theil_sen(x_2d[s], t=t)
        slopes[s] = res["slope"]
        intercepts[s] = res["intercept"]
    return slopes, intercepts
