"""Request/response models for the risk scoring service.

`FeatureVector` mirrors the *raw, invoice-intrinsic* inputs the model was trained
on (see risk_model/features.py + data_loader.py). The service reconstructs the
derived columns the FeaturePipeline expects (`_amount`, `_due_dt`, ...) internally,
so callers never deal with the model's internal feature layout.
"""
from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field


class FeatureVector(BaseModel):
    """One invoice, described by fields known at creation time."""

    invoice_amount: float = Field(..., gt=0, description="Face value in USD (model feature + pricing F).")
    baseline_create_date: date = Field(..., description="Invoice creation date.")
    due_date: date = Field(..., description="Payment due date.")
    posting_date: date = Field(..., description="Ledger posting date (seasonality features).")
    invoice_currency: str = Field("USD", description="ISO currency code, e.g. USD/CAD.")
    business_code: str = Field(..., description="Issuer business unit / segment code.")
    cust_payment_terms: str = Field(..., description="Customer payment-terms code, e.g. NAA8.")


class RiskScore(BaseModel):
    """Calibrated decision the underwriting agent acts on."""

    p_default: float = Field(..., description="Calibrated P(paid after due date).")
    risk_grade: Literal["A", "B", "C", "D"]
    discount_bps: int = Field(..., description="Discount on face value, basis points (pool gross yield).")
    advance_amount: float = Field(..., description="USDC paid to issuer now (face - discount - reserve).")
    reserve_amount: float = Field(..., description="USDC held as issuer first-loss collateral.")
    shap_values: dict[str, float] = Field(..., description="Top-5 features by |contribution| (log-odds).")
    model_hash: str = Field(..., description="sha256 of the model artifact; matches ModelRegistry.")
    financing_days: int = Field(..., description="Capital-outstanding horizon used for pricing.")
