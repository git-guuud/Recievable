"""Pydantic models for invoice extraction.

`InvoiceExtraction` doubles as the Gemini `response_schema`, so every field must
be expressible in Gemini's structured-output subset (objects, arrays, scalars).
Field descriptions are sent to the model as part of the schema, so they double as
extraction instructions — keep them precise.
"""
from __future__ import annotations

from pydantic import BaseModel, Field


class ExtractionField(BaseModel):
    value: str = Field(
        description="Extracted value as plain text. Empty string if the field is "
        "absent from the document."
    )
    confidence: float = Field(
        ge=0.0,
        le=1.0,
        description="0..1 confidence in the extracted value. Use 0.0 when the field "
        "is absent or illegible — do not guess.",
    )


class LineItem(BaseModel):
    description: str
    quantity: float = Field(description="Quantity; 0 if not stated.")
    unit_price: float = Field(description="Unit price in the invoice currency; 0 if not stated.")
    total: float = Field(description="Line total in the invoice currency; 0 if not stated.")


class InvoiceExtraction(BaseModel):
    issuer_name: ExtractionField
    issuer_address: ExtractionField
    issuer_tax_id: ExtractionField
    buyer_name: ExtractionField
    buyer_address: ExtractionField
    buyer_tax_id: ExtractionField
    invoice_number: ExtractionField
    issue_date: ExtractionField = Field(description="Issue date as ISO 8601 (YYYY-MM-DD).")
    due_date: ExtractionField = Field(description="Payment due date as ISO 8601 (YYYY-MM-DD).")
    total_amount: ExtractionField = Field(description="Invoice total as a plain number, no currency symbol or thousands separators.")
    currency: ExtractionField = Field(description="ISO 4217 currency code, e.g. USD.")
    payment_terms: ExtractionField = Field(description="e.g. NET 30, NET 60.")
    line_items: list[LineItem] = Field(
        default_factory=list,
        description="Every line item on the invoice.",
    )
    anomalies: list[str] = Field(
        default_factory=list,
        description="Inconsistencies you notice: arithmetic that doesn't sum, "
        "due date before issue date, mismatched currencies, signs of tampering.",
    )


class ExtractionResult(BaseModel):
    extraction: InvoiceExtraction
    low_confidence_fields: list[str]
    rejected: bool
    rejection_reason: str | None = None
