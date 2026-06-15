"""Inference wrapper around the trained risk-model artifact.

Loads the self-contained joblib produced by `risk_model.train` (model + isotonic
calibrator + FeaturePipeline + metadata), reconstructs the exact feature transform,
and turns one invoice into a calibrated, priced underwriting decision.

The artifact pickles `risk_model.features.FeaturePipeline`, so `risk_model` must be
importable here — it is wired as a path dependency in pyproject.toml.
"""
from __future__ import annotations

import hashlib
import logging
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd

from .schema import FeatureVector, RiskScore

log = logging.getLogger("risk_service.predict")

# Default artifact location: backend/risk_model/artifacts/model_v1.joblib, resolved
# relative to this file so the service works regardless of CWD. Override with env.
_DEFAULT_ARTIFACT = (
    Path(__file__).resolve().parents[2] / "risk_model" / "artifacts" / "model_v1.joblib"
)

# Pricing knobs (design.md §8.4). Tunable via env; pool governance owns these in prod.
TARGET_IRR = float(os.getenv("TARGET_IRR", "0.15"))
RECOVERY_RATE = float(os.getenv("RECOVERY_RATE", "0.30"))

# Reserve (issuer first-loss collateral) as a fraction of face, by grade.
RESERVE_RATE = {"A": 0.05, "B": 0.10, "C": 0.15, "D": 0.20}

# Grade cutoffs on calibrated P(default) (risk_service spec).
def _grade(p: float) -> str:
    if p < 0.05:
        return "A"
    if p < 0.10:
        return "B"
    if p < 0.20:
        return "C"
    return "D"


@dataclass
class LoadedModel:
    model: Any
    calibrator: Any
    feature_pipeline: Any
    feature_names: list[str]
    model_hash: str
    explainer: Any  # shap.TreeExplainer, lazily built


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_model(path: str | Path | None = None) -> LoadedModel:
    """Load the artifact and build the SHAP explainer once, at startup."""
    artifact_path = Path(path or os.getenv("RISK_MODEL_PATH") or _DEFAULT_ARTIFACT)
    if not artifact_path.exists():
        raise FileNotFoundError(
            f"model artifact not found at {artifact_path}; set RISK_MODEL_PATH or run `uv run train`"
        )
    bundle = joblib.load(artifact_path)
    digest = _sha256(artifact_path)

    import shap  # heavy import; only at load time

    model = bundle["model"]
    explainer = shap.TreeExplainer(model)
    log.info("loaded model artifact %s (sha256=%s)", artifact_path.name, digest)
    return LoadedModel(
        model=model,
        calibrator=bundle["calibrator"],
        feature_pipeline=bundle["feature_pipeline"],
        feature_names=bundle["feature_names"],
        model_hash=digest,
        explainer=explainer,
    )


def _to_frame(fv: FeatureVector) -> pd.DataFrame:
    """Reconstruct the columns FeaturePipeline._build reads from one invoice.

    The pipeline expects the data_loader's derived columns (`_amount`, `_due_dt`,
    `_baseline_dt`, `_posting_dt`) plus the raw category columns.
    """
    return pd.DataFrame(
        {
            "_amount": [float(fv.invoice_amount)],
            "_due_dt": [pd.Timestamp(fv.due_date)],
            "_baseline_dt": [pd.Timestamp(fv.baseline_create_date)],
            "_posting_dt": [pd.Timestamp(fv.posting_date)],
            "invoice_currency": [fv.invoice_currency],
            "business_code": [fv.business_code],
            "cust_payment_terms": [fv.cust_payment_terms],
        }
    )


def _price(p: float, face: float, days: int, grade: str) -> tuple[int, float, float]:
    """Solve the §8.4 pricing equation for discount d, then split face into
    discount / reserve / advance.

        (1-p)F + p·rec·F - F(1-d) = F(1-d)·r·(days/365)
      ⇒ d = 1 - (1 - p·(1-rec)) / (1 + r·days/365)

    Face decomposes as: advance + reserve + discount = face, with reserve a
    grade-scaled first-loss buffer. Keeping advance = face·(1 - d - reserve_rate)
    guarantees advance + reserve ≤ face (InvoiceNFT's mint invariant).
    """
    horizon = max(days, 1) / 365.0
    expected_recovery = 1.0 - p * (1.0 - RECOVERY_RATE)
    d = 1.0 - expected_recovery / (1.0 + TARGET_IRR * horizon)
    d = min(max(d, 0.0), 0.95)

    reserve_rate = RESERVE_RATE[grade]
    advance_frac = max(1.0 - d - reserve_rate, 0.0)

    discount_bps = round(d * 10_000)
    reserve_amount = round(face * reserve_rate, 6)
    advance_amount = round(face * advance_frac, 6)
    return discount_bps, advance_amount, reserve_amount


def _shap_top5(loaded: LoadedModel, X: pd.DataFrame) -> dict[str, float]:
    sv = loaded.explainer.shap_values(X)
    # LightGBM binary: older shap returns [class0, class1]; newer returns the
    # positive-class array directly.
    if isinstance(sv, list):
        sv = sv[1]
    row = np.asarray(sv)[0]
    contrib = dict(zip(loaded.feature_names, (float(v) for v in row)))
    top = sorted(contrib.items(), key=lambda kv: abs(kv[1]), reverse=True)[:5]
    return {k: round(v, 6) for k, v in top}


def score(loaded: LoadedModel, fv: FeatureVector) -> RiskScore:
    """Run one invoice through the pipeline → calibrated, priced decision."""
    X = loaded.feature_pipeline.transform(_to_frame(fv))
    raw = float(loaded.model.predict_proba(X)[:, 1][0])
    p = float(loaded.calibrator.predict([raw])[0])
    p = min(max(p, 0.0), 1.0)

    grade = _grade(p)
    days = (fv.due_date - fv.baseline_create_date).days
    discount_bps, advance, reserve = _price(p, float(fv.invoice_amount), days, grade)

    return RiskScore(
        p_default=round(p, 6),
        risk_grade=grade,
        discount_bps=discount_bps,
        advance_amount=advance,
        reserve_amount=reserve,
        shap_values=_shap_top5(loaded, X),
        model_hash=loaded.model_hash,
        financing_days=days,
    )
