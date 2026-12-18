"""Data drift (PSI, KS) and performance drift monitoring."""

from __future__ import annotations

from typing import Any

import numpy as np
from scipy.stats import ks_2samp


def compute_psi(reference: np.ndarray, current: np.ndarray, bins: int = 10) -> float:
    """Compute Population Stability Index (PSI) between reference and current arrays."""
    ref = np.asarray(reference, dtype=np.float64)
    cur = np.asarray(current, dtype=np.float64)
    ref = ref[np.isfinite(ref)]
    cur = cur[np.isfinite(cur)]
    if len(ref) < 5 or len(cur) < 5:
        return 0.0

    quantiles = np.linspace(0.0, 1.0, bins + 1)
    edges = np.unique(np.quantile(ref, quantiles))
    if len(edges) < 3:
        return 0.0
    edges[0] = -np.inf
    edges[-1] = np.inf

    ref_counts, _ = np.histogram(ref, bins=edges)
    cur_counts, _ = np.histogram(cur, bins=edges)
    ref_pct = np.clip(ref_counts / max(len(ref), 1), 1e-4, 1.0)
    cur_pct = np.clip(cur_counts / max(len(cur), 1), 1e-4, 1.0)
    psi = float(np.sum((cur_pct - ref_pct) * np.log(cur_pct / ref_pct)))
    return round(psi, 4)


def detect_drift(
    reference: np.ndarray,
    current: np.ndarray,
    *,
    rolling_mae: float | None = None,
    baseline_mae: float | None = None,
    psi_threshold: float = 0.25,
    ks_alpha: float = 0.01,
) -> dict[str, Any]:
    """Detect data drift (PSI/KS) and performance drift (rolling MAE vs baseline)."""
    psi = compute_psi(reference, current)
    ref = np.asarray(reference, dtype=np.float64)
    cur = np.asarray(current, dtype=np.float64)
    ref, cur = ref[np.isfinite(ref)], cur[np.isfinite(cur)]

    ks_stat = 0.0
    ks_p = 1.0
    if len(ref) >= 5 and len(cur) >= 5:
        res = ks_2samp(ref, cur)
        ks_stat = round(float(res.statistic), 4)
        ks_p = round(float(res.pvalue), 6)

    perf_drift = False
    if rolling_mae is not None and baseline_mae is not None and baseline_mae > 0:
        perf_drift = rolling_mae > 1.15 * baseline_mae

    data_drift = psi >= psi_threshold or ks_p < ks_alpha
    alert = data_drift or perf_drift
    reasons: list[str] = []
    if psi >= psi_threshold:
        reasons.append(f"PSI={psi} >= {psi_threshold}")
    if ks_p < ks_alpha:
        reasons.append(f"KS p={ks_p} < {ks_alpha}")
    if perf_drift:
        reasons.append(f"rolling_mae={rolling_mae} > 1.15*baseline({baseline_mae})")

    return {
        "drift_detected": alert,
        "data_drift": data_drift,
        "performance_drift": perf_drift,
        "psi": psi,
        "ks_stat": ks_stat,
        "ks_pvalue": ks_p,
        "reason": "; ".join(reasons) if reasons else "No significant drift detected.",
    }
