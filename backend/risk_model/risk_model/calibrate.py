"""Isotonic calibration + calibration diagnostics.

The reliability diagram is the headline submission artifact (design.md §11): it
shows that a predicted P(default) of X% actually defaults ~X% of the time.
"""
from __future__ import annotations

import matplotlib

matplotlib.use("Agg")  # headless: write PNGs without a display
import matplotlib.pyplot as plt
import numpy as np
from sklearn.isotonic import IsotonicRegression
from sklearn.metrics import brier_score_loss, log_loss, roc_auc_score

SEED = 42


def fit_isotonic(raw_p: np.ndarray, y: np.ndarray) -> IsotonicRegression:
    """Fit isotonic regression mapping raw model scores -> calibrated probabilities."""
    iso = IsotonicRegression(out_of_bounds="clip", y_min=0.0, y_max=1.0)
    iso.fit(raw_p, y)
    return iso


def metrics(p: np.ndarray, y: np.ndarray) -> dict[str, float]:
    return {
        "brier": float(brier_score_loss(y, p)),
        "log_loss": float(log_loss(y, np.clip(p, 1e-7, 1 - 1e-7))),
        "auc": float(roc_auc_score(y, p)),
    }


def reliability_curve(p: np.ndarray, y: np.ndarray, n_bins: int = 10):
    """Equal-width bins; return (bin_centers, observed_rate, mean_pred, counts)."""
    edges = np.linspace(0.0, 1.0, n_bins + 1)
    idx = np.clip(np.digitize(p, edges[1:-1]), 0, n_bins - 1)
    centers, observed, mean_pred, counts = [], [], [], []
    for b in range(n_bins):
        m = idx == b
        centers.append((edges[b] + edges[b + 1]) / 2)
        counts.append(int(m.sum()))
        if m.any():
            observed.append(float(y[m].mean()))
            mean_pred.append(float(p[m].mean()))
        else:
            observed.append(np.nan)
            mean_pred.append(np.nan)
    return (
        np.array(centers),
        np.array(observed),
        np.array(mean_pred),
        np.array(counts),
    )


def plot_reliability(
    p_uncal: np.ndarray,
    p_cal: np.ndarray,
    y: np.ndarray,
    out_path: str,
    n_bins: int = 10,
):
    """Reliability diagram: uncalibrated vs calibrated, with a histogram of scores."""
    _, obs_u, mp_u, _ = reliability_curve(p_uncal, y, n_bins)
    _, obs_c, mp_c, _ = reliability_curve(p_cal, y, n_bins)

    fig, (ax, axh) = plt.subplots(
        2, 1, figsize=(6, 7), height_ratios=[3, 1], constrained_layout=True
    )
    ax.plot([0, 1], [0, 1], "--", color="gray", label="perfect")
    ax.plot(mp_u, obs_u, "o-", color="tab:red", alpha=0.7, label="uncalibrated")
    ax.plot(mp_c, obs_c, "s-", color="tab:blue", label="isotonic-calibrated")
    ax.set_xlabel("mean predicted P(default)")
    ax.set_ylabel("observed default rate")
    ax.set_title("Reliability diagram (test set)")
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.legend(loc="upper left")

    axh.hist(p_cal, bins=n_bins, range=(0, 1), color="tab:blue", alpha=0.6)
    axh.set_xlabel("predicted P(default)")
    axh.set_ylabel("count")
    axh.set_xlim(0, 1)

    fig.savefig(out_path, dpi=130)
    plt.close(fig)
