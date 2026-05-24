"""Train the baseline LightGBM default-risk model and prove it calibrates.

Pipeline (dataset-agnostic — all dataset specifics live in data_loader/features):
  1. Load + label (data_loader).
  2. 60/20/20 stratified split, seed 42.
  3. LightGBM binary classifier, monotonic constraints, early stopping on val log-loss.
  4. Isotonic calibration fit on val (test stays fully held out).
  5. Test-set metrics (Brier, log-loss, AUC) + reliability diagram + SHAP summary.
  6. Serialize {model, calibrator, feature pipeline, metadata} to one joblib artifact.
  7. sha256 the artifact -> ModelRegistry hash; write meta JSON.

Run:  uv run train
"""
from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime, timezone
from pathlib import Path

import joblib
import lightgbm as lgb
import numpy as np
from sklearn.model_selection import train_test_split

from . import calibrate
from .data_loader import LABEL, load_dataset
from .features import FeaturePipeline

SEED = 42
ROOT = Path(__file__).resolve().parents[1]
OUTPUTS = ROOT / "outputs"
ARTIFACTS = ROOT / "artifacts"
ARTIFACT_PATH = ARTIFACTS / "model_v1.joblib"
META_PATH = ARTIFACTS / "model_v1_meta.json"
CALIBRATION_PNG = OUTPUTS / "calibration.png"
SHAP_PNG = OUTPUTS / "shap.png"

LGB_PARAMS = dict(
    objective="binary",
    n_estimators=600,
    learning_rate=0.03,
    num_leaves=31,
    min_child_samples=50,
    subsample=0.8,
    subsample_freq=1,
    colsample_bytree=0.8,
    reg_lambda=1.0,
    random_state=SEED,
    n_jobs=-1,
    verbose=-1,
)

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
log = logging.getLogger("risk_model.train")


def _split(df):
    """60/20/20 stratified on the label, seed 42."""
    y = df[LABEL].to_numpy()
    train_df, hold_df = train_test_split(
        df, test_size=0.40, stratify=y, random_state=SEED
    )
    val_df, test_df = train_test_split(
        hold_df, test_size=0.50, stratify=hold_df[LABEL].to_numpy(), random_state=SEED
    )
    return train_df, val_df, test_df


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _shap_summary(model, X_test, out_path: Path):
    import shap  # local import: heavy, only needed at train time

    explainer = shap.TreeExplainer(model)
    sv = explainer.shap_values(X_test)
    # LightGBM binary can return a list [class0, class1]; take positive class.
    if isinstance(sv, list):
        sv = sv[1]
    import matplotlib.pyplot as plt

    plt.figure()
    shap.summary_plot(sv, X_test, show=False, max_display=15)
    plt.tight_layout()
    plt.savefig(out_path, dpi=130, bbox_inches="tight")
    plt.close()


def main() -> None:
    OUTPUTS.mkdir(exist_ok=True)
    ARTIFACTS.mkdir(exist_ok=True)

    df = load_dataset()
    train_df, val_df, test_df = _split(df)
    log.info("split sizes — train:%d val:%d test:%d", len(train_df), len(val_df), len(test_df))

    # Fit feature pipeline on TRAIN only (vocabularies), apply to all splits.
    fp = FeaturePipeline().fit(train_df)
    X_train, X_val, X_test = (fp.transform(d) for d in (train_df, val_df, test_df))
    y_train = train_df[LABEL].to_numpy()
    y_val = val_df[LABEL].to_numpy()
    y_test = test_df[LABEL].to_numpy()

    monotone = fp.monotone_constraints()
    log.info("features (%d): %s", len(fp.feature_names), fp.feature_names)
    log.info(
        "monotone constraints: %s",
        {n: c for n, c in zip(fp.feature_names, monotone) if c},
    )

    model = lgb.LGBMClassifier(monotone_constraints=monotone, **LGB_PARAMS)
    model.fit(
        X_train,
        y_train,
        eval_set=[(X_val, y_val)],
        eval_metric="binary_logloss",
        callbacks=[lgb.early_stopping(50), lgb.log_evaluation(0)],
    )
    log.info("best_iteration: %s", model.best_iteration_)

    # Calibrate on val raw scores; evaluate everything on the held-out test set.
    val_raw = model.predict_proba(X_val)[:, 1]
    iso = calibrate.fit_isotonic(val_raw, y_val)

    test_raw = model.predict_proba(X_test)[:, 1]
    test_cal = iso.predict(test_raw)

    m_raw = calibrate.metrics(test_raw, y_test)
    m_cal = calibrate.metrics(test_cal, y_test)
    print("\n=== TEST METRICS ===")
    print(f"{'':14}{'uncalibrated':>14}{'calibrated':>14}")
    for k in ("brier", "log_loss", "auc"):
        print(f"{k:14}{m_raw[k]:>14.4f}{m_cal[k]:>14.4f}")

    calibrate.plot_reliability(test_raw, test_cal, y_test, str(CALIBRATION_PNG))
    log.info("wrote %s", CALIBRATION_PNG)
    _shap_summary(model, X_test, SHAP_PNG)
    log.info("wrote %s", SHAP_PNG)

    # One self-contained artifact for risk_service.
    artifact = {
        "model": model,
        "calibrator": iso,
        "feature_pipeline": fp,
        "feature_names": fp.feature_names,
        "monotone_constraints": monotone,
        "seed": SEED,
        "label": LABEL,
        "label_definition": "defaulted = clear_date > due_in_date (paid after due date)",
        "test_metrics_calibrated": m_cal,
        "test_metrics_uncalibrated": m_raw,
        "trained_at": datetime.now(timezone.utc).isoformat(),
    }
    joblib.dump(artifact, ARTIFACT_PATH)
    digest = _sha256(ARTIFACT_PATH)

    meta = {
        "artifact": ARTIFACT_PATH.name,
        "sha256": digest,
        "seed": SEED,
        "feature_names": fp.feature_names,
        "label_definition": artifact["label_definition"],
        "test_metrics_calibrated": m_cal,
        "test_metrics_uncalibrated": m_raw,
        "n_train": len(train_df),
        "n_val": len(val_df),
        "n_test": len(test_df),
        "trained_at": artifact["trained_at"],
    }
    META_PATH.write_text(json.dumps(meta, indent=2))

    print("\n=== ARTIFACT ===")
    print(f"path:   {ARTIFACT_PATH}")
    print(f"sha256: {digest}")
    print("        ^ register this hash in ModelRegistry.sol")


if __name__ == "__main__":
    main()
