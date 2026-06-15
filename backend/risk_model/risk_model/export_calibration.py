"""Export the v1 model's holdout reliability curve to JSON for the LP dashboard.

This does NOT retrain or touch the model artifact / hash. It loads the already
serialized `model_v1.joblib`, reproduces the exact seed-42 60/20/20 split (same
code path as train.py), recomputes raw + calibrated test predictions, and dumps
the reliability bins + headline metrics + per-grade default rates as JSON.

The output is the real, honest source for the dashboard's calibration chart —
predicted vs. observed default frequency on a held-out test set the model never
saw during training or calibration.

Run:  uv run python -m risk_model.export_calibration
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np

from . import calibrate
from .data_loader import LABEL, load_dataset
from .train import ARTIFACT_PATH, META_PATH, OUTPUTS, _split

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
log = logging.getLogger("risk_model.export_calibration")

OUT_PATH = OUTPUTS / "calibration.json"

# Production grade cutoffs (mirror backend/risk_service/predict.py::_grade).
GRADE_EDGES = [("A", 0.0, 0.05), ("B", 0.05, 0.10), ("C", 0.10, 0.20), ("D", 0.20, 1.01)]


def _bins_payload(p: np.ndarray, y: np.ndarray, n_bins: int = 10) -> list[dict]:
    centers, observed, mean_pred, counts = calibrate.reliability_curve(p, y, n_bins)
    out = []
    for c, o, mp, n in zip(centers, observed, mean_pred, counts):
        out.append(
            {
                "bin_center": round(float(c), 4),
                "mean_pred": None if np.isnan(mp) else round(float(mp), 4),
                "observed": None if np.isnan(o) else round(float(o), 4),
                "count": int(n),
            }
        )
    return out


def _per_grade(p: np.ndarray, y: np.ndarray) -> list[dict]:
    """Predicted vs. observed default rate, bucketed by production risk grade."""
    rows = []
    for grade, lo, hi in GRADE_EDGES:
        m = (p >= lo) & (p < hi)
        n = int(m.sum())
        rows.append(
            {
                "grade": grade,
                "count": n,
                "mean_pred": round(float(p[m].mean()), 4) if n else None,
                "observed": round(float(y[m].mean()), 4) if n else None,
            }
        )
    return rows


def main() -> None:
    artifact = joblib.load(ARTIFACT_PATH)
    model = artifact["model"]
    iso = artifact["calibrator"]
    fp = artifact["feature_pipeline"]

    df = load_dataset()
    _, _, test_df = _split(df)
    X_test = fp.transform(test_df)
    y_test = test_df[LABEL].to_numpy()

    test_raw = model.predict_proba(X_test)[:, 1]
    test_cal = iso.predict(test_raw)

    meta = json.loads(META_PATH.read_text())

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "model_hash": meta["sha256"],
        "n_test": int(len(y_test)),
        "base_rate": round(float(y_test.mean()), 4),
        "metrics_calibrated": {k: round(v, 4) for k, v in artifact["test_metrics_calibrated"].items()},
        "metrics_uncalibrated": {k: round(v, 4) for k, v in artifact["test_metrics_uncalibrated"].items()},
        "reliability_calibrated": _bins_payload(test_cal, y_test),
        "reliability_uncalibrated": _bins_payload(test_raw, y_test),
        "by_grade": _per_grade(test_cal, y_test),
        "label_definition": meta["label_definition"],
    }

    OUT_PATH.write_text(json.dumps(payload, indent=2))
    log.info("wrote %s (n_test=%d, base_rate=%.3f)", OUT_PATH, payload["n_test"], payload["base_rate"])
    print(json.dumps({"by_grade": payload["by_grade"], "metrics": payload["metrics_calibrated"]}, indent=2))


if __name__ == "__main__":
    main()
