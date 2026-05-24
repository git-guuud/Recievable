"""Data loading + label derivation for the risk model.

Everything dataset-specific lives here so `features.py` and `train.py` stay
dataset-agnostic. To swap datasets, repoint `DEFAULT_CSV` and adjust the column
names / label rule in this module only — the training script does not change.

Label decision (project): an invoice is `defaulted` if it was paid AFTER its due
date. Rows with a null `clear_date` are OPEN invoices (incomplete data), not
defaults — they are dropped, never labeled 0. Critical fields are never imputed;
rows missing them are dropped and the count is logged.
"""
from __future__ import annotations

import logging
from pathlib import Path

import pandas as pd

log = logging.getLogger(__name__)

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
DEFAULT_CSV = DATA_DIR / "dataset.csv"

# Source column names (HighRadius accounts-receivable export).
COL_CLEAR = "clear_date"
COL_DUE = "due_in_date"
COL_BASELINE = "baseline_create_date"
COL_POSTING = "posting_date"
COL_AMOUNT = "total_open_amount"

LABEL = "defaulted"


def parse_mixed_date(s: pd.Series) -> pd.Series:
    """Parse the dataset's two date encodings: 'YYYYMMDD[.0]' and ISO 'YYYY-MM-DD[ HH:MM:SS]'."""
    s = s.astype("string").str.strip()
    digits = s.str.split(".").str[0]
    out = pd.to_datetime(digits, format="%Y%m%d", errors="coerce")
    miss = out.isna() & s.notna()
    out.loc[miss] = pd.to_datetime(s[miss], errors="coerce")
    return out


def load_dataset(csv_path: str | Path = DEFAULT_CSV) -> pd.DataFrame:
    """Return a cleaned, labeled DataFrame ready for feature engineering.

    Adds parsed date columns (`_clear_dt`, `_due_dt`, `_baseline_dt`, `_posting_dt`),
    a numeric `_amount`, and the binary `defaulted` label. Open and unparseable
    rows are dropped with logged counts.
    """
    csv_path = Path(csv_path)
    df = pd.read_csv(csv_path, dtype=str)
    n_raw = len(df)
    log.info("loaded %d raw rows from %s", n_raw, csv_path)

    # Drop OPEN invoices (no clear_date): incomplete data, not defaults.
    open_mask = df[COL_CLEAR].isna()
    log.info("dropping %d open invoices (null %s)", int(open_mask.sum()), COL_CLEAR)
    df = df[~open_mask].copy()

    df["_clear_dt"] = parse_mixed_date(df[COL_CLEAR])
    df["_due_dt"] = parse_mixed_date(df[COL_DUE])
    df["_baseline_dt"] = parse_mixed_date(df[COL_BASELINE])
    df["_posting_dt"] = parse_mixed_date(df[COL_POSTING])
    df["_amount"] = pd.to_numeric(df[COL_AMOUNT], errors="coerce")

    # Drop rows where any field critical to label/features failed to parse.
    # No imputation — missing critical data means the row is unusable.
    critical = ["_clear_dt", "_due_dt", "_baseline_dt", "_amount"]
    bad = df[critical].isna().any(axis=1)
    if bad.any():
        log.warning("dropping %d rows with unparseable critical fields", int(bad.sum()))
    df = df[~bad].copy()

    # Label: paid strictly after the due date.
    df[LABEL] = (df["_clear_dt"] > df["_due_dt"]).astype(int)

    log.info(
        "final labeled rows: %d | default rate: %.4f",
        len(df),
        df[LABEL].mean(),
    )
    return df.reset_index(drop=True)
