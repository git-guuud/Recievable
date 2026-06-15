"""Map extraction + verification output onto the agent's InvoiceInput (design.md §5.1, §9).

Extraction (Gemini) and verification (entity resolution, buyer email, double-pledge)
are upstream services; this module is the seam where their outputs become the
structured, verified invoice the underwriter scores and mints.

Three FeatureVector inputs have no clean source on a raw invoice, so they take
marked defaults here (logged at runtime, per the no-silent-mocks rule):

  * posting_date       — invoices carry an issue date, not a ledger posting date,
                         so we reuse issue_date. Only affects seasonality features.
  * business_code      — an issuer business-unit code from the training set; a real
                         invoice has no equivalent, so we send a sentinel that matches
                         no learned category (every business one-hot stays 0).
  * cust_payment_terms — extracted free text ("NET 30") will not match the HighRadius-derived
                         vocabulary and buckets to "__other__" in the model. We pass it
                         through verbatim rather than fabricate a training-set code.
"""
from __future__ import annotations

import logging
from datetime import date

from .schema import ExtractedInvoice, ExtractionFieldIn, InvoiceInput

log = logging.getLogger("underwriting_agent.adapter")

# MOCK: no real invoice carries the training set's issuer business-unit code. A
# sentinel matching no learned vocab keeps every business one-hot at 0 rather than
# fabricating a segment (design.md §8.3 business_code feature).
DEFAULT_BUSINESS_CODE = "UNKNOWN"


def _require(field: ExtractionFieldIn, name: str) -> str:
    value = (field.value or "").strip()
    if not value:
        raise ValueError(f"extraction missing required field: {name}")
    return value


def _amount(raw: str) -> float:
    amount = float(raw.replace(",", ""))
    if amount <= 0:
        raise ValueError(f"invoice amount must be positive, got {amount}")
    return amount


def to_invoice_input(ext: ExtractedInvoice, issuer_address: str) -> InvoiceInput:
    """Build a verified InvoiceInput from extracted fields + the issuer wallet."""
    invoice_amount = _amount(_require(ext.total_amount, "total_amount"))
    baseline = date.fromisoformat(_require(ext.issue_date, "issue_date"))
    due = date.fromisoformat(_require(ext.due_date, "due_date"))

    terms = (ext.payment_terms.value or "").strip() or "NA"
    currency = (ext.currency.value or "").strip().upper() or "USD"

    log.warning(
        "MOCK defaults: posting_date:=issue_date(%s), business_code:=%r, "
        "cust_payment_terms passed through as %r (buckets to __other__ if unknown)",
        baseline,
        DEFAULT_BUSINESS_CODE,
        terms,
    )

    return InvoiceInput(
        issuer_address=issuer_address,
        payer_name=_require(ext.buyer_name, "buyer_name"),
        invoice_number=_require(ext.invoice_number, "invoice_number"),
        invoice_amount=invoice_amount,
        invoice_currency=currency,
        baseline_create_date=baseline,
        due_date=due,
        posting_date=baseline,  # MOCK: see module docstring.
        business_code=DEFAULT_BUSINESS_CODE,  # MOCK: see module docstring.
        cust_payment_terms=terms,
    )
