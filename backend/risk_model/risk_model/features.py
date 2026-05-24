"""Feature engineering for the risk model.

All features here are *known at invoice creation* and *split-safe*: none derive
from `clear_date` (the label source) and none aggregate across rows, so a random
train/val/test split cannot leak the target.

Deliberately EXCLUDED for the baseline: customer payment-history aggregates
(prior-invoice count, prior late-rate). They are the strongest available signal
but leak under a random split unless target-encoded on train only or paired with
a temporal split. This is the #1 planned improvement — see design.md §8.3
(issuer history). Adding it changes the feature set and therefore invalidates the
model hash, requiring a new ModelRegistry entry.

The feature list and category vocabularies are captured in `FeaturePipeline` so
the exact same transform is reproducible inside risk_service from the saved
artifact. Any change to this list invalidates the model hash.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

# Source columns used as features.
COL_CURRENCY = "invoice_currency"
COL_BUSINESS = "business_code"
COL_TERMS = "cust_payment_terms"

# Monotonic priors (design.md §8.3): risk increases with invoice size and with
# the credit period granted (days-to-maturity analog). +1 = monotone increasing.
MONOTONE = {"invoice_amount": 1, "credit_period_days": 1}

# Cap one-hot cardinality for the high-cardinality payment-terms column.
TOP_N_TERMS = 15


@dataclass
class FeaturePipeline:
    """Stateful, serializable feature transform.

    `fit` learns only category *vocabularies* (by frequency, never using the
    label), so it is safe to fit on the training split and apply to val/test.
    """

    terms_vocab: list[str] = field(default_factory=list)
    business_vocab: list[str] = field(default_factory=list)
    currency_vocab: list[str] = field(default_factory=list)
    feature_names: list[str] = field(default_factory=list)

    def fit(self, df: pd.DataFrame) -> "FeaturePipeline":
        self.terms_vocab = (
            df[COL_TERMS].fillna("NA").value_counts().head(TOP_N_TERMS).index.tolist()
        )
        self.business_vocab = df[COL_BUSINESS].fillna("NA").value_counts().index.tolist()
        self.currency_vocab = df[COL_CURRENCY].fillna("NA").value_counts().index.tolist()
        # Realize feature_names by transforming a tiny slice.
        self.feature_names = list(self._build(df.head(1)).columns)
        return self

    def transform(self, df: pd.DataFrame) -> pd.DataFrame:
        X = self._build(df)
        # Guarantee identical column set/order across splits.
        return X.reindex(columns=self.feature_names, fill_value=0)

    def fit_transform(self, df: pd.DataFrame) -> pd.DataFrame:
        return self.fit(df).transform(df)

    def monotone_constraints(self) -> list[int]:
        return [MONOTONE.get(name, 0) for name in self.feature_names]

    # -- internal ----------------------------------------------------------
    def _build(self, df: pd.DataFrame) -> pd.DataFrame:
        out = pd.DataFrame(index=df.index)

        # Numeric, invoice-intrinsic.
        out["invoice_amount"] = df["_amount"].astype(float)
        out["credit_period_days"] = (df["_due_dt"] - df["_baseline_dt"]).dt.days.astype(float)

        # Seasonality from posting date (design.md §8.3 macro features).
        out["posting_month"] = df["_posting_dt"].dt.month.astype("float")
        out["posting_dow"] = df["_posting_dt"].dt.dayofweek.astype("float")

        # One-hot: capped payment terms.
        terms = df[COL_TERMS].fillna("NA")
        terms = terms.where(terms.isin(self.terms_vocab), other="__other__")
        for v in self.terms_vocab:
            out[f"terms_{v}"] = (terms == v).astype("int8")
        out["terms___other__"] = (terms == "__other__").astype("int8")

        # One-hot: business code.
        biz = df[COL_BUSINESS].fillna("NA")
        for v in self.business_vocab:
            out[f"biz_{v}"] = (biz == v).astype("int8")

        # One-hot: currency.
        cur = df[COL_CURRENCY].fillna("NA")
        for v in self.currency_vocab:
            out[f"cur_{v}"] = (cur == v).astype("int8")

        return out


def build_features(
    df: pd.DataFrame, pipeline: FeaturePipeline | None = None
) -> tuple[pd.DataFrame, FeaturePipeline]:
    """Convenience wrapper. If `pipeline` is given, transform only (no refit)."""
    if pipeline is None:
        pipeline = FeaturePipeline().fit(df)
    return pipeline.transform(df), pipeline
