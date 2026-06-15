"""Gemini 2.5 Flash invoice extraction.

PDFs are sent natively as an inline `application/pdf` part — Gemini handles
rendering and OCR, so there is no PDF→image step. Structured output is enforced
by passing `InvoiceExtraction` as the `response_schema`, which guarantees a
parseable object back (`response.parsed`).
"""
from __future__ import annotations

import logging
import os

from google import genai
from google.genai import types

from .schema import ExtractionResult, InvoiceExtraction

logger = logging.getLogger(__name__)

# Fields the risk model can't price without. Optional fields (addresses, tax IDs,
# payment_terms) are frequently absent on legitimate invoices, so gating on them
# would over-reject; only these core fields trigger rejection on low confidence.
CORE_FIELDS = (
    "issuer_name",
    "buyer_name",
    "invoice_number",
    "due_date",
    "total_amount",
    "currency",
)

_SYSTEM_INSTRUCTION = (
    "You are an invoice data extractor. Read the attached invoice and return the "
    "structured fields defined by the schema. Extract only what is present — never "
    "invent or infer values. For any field that is absent or illegible, return an "
    "empty string with confidence 0.0. Dates must be ISO 8601 (YYYY-MM-DD). Amounts "
    "must be plain numbers without currency symbols or thousands separators. Report "
    "any inconsistencies you notice in the anomalies list."
)


def load_client() -> genai.Client:
    api_key = os.environ["GEMINI_API_KEY"]
    return genai.Client(api_key=api_key)


def _model_name() -> str:
    return os.getenv("GEMINI_MODEL", "gemini-2.5-flash")


async def extract(client: genai.Client, doc_bytes: bytes, mime_type: str) -> InvoiceExtraction:
    response = await client.aio.models.generate_content(
        model=_model_name(),
        contents=[types.Part.from_bytes(data=doc_bytes, mime_type=mime_type)],
        config=types.GenerateContentConfig(
            system_instruction=_SYSTEM_INSTRUCTION,
            response_mime_type="application/json",
            response_schema=InvoiceExtraction,
            temperature=0.0,
        ),
    )
    parsed = response.parsed
    if not isinstance(parsed, InvoiceExtraction):
        raise ValueError("Gemini returned no parseable extraction")
    return parsed


def apply_confidence_gate(extraction: InvoiceExtraction, threshold: float) -> ExtractionResult:
    low = [
        name
        for name in CORE_FIELDS
        if getattr(extraction, name).confidence < threshold
    ]
    rejected = bool(low)
    reason = (
        f"Low-confidence core fields (< {threshold}): {', '.join(low)}"
        if rejected
        else None
    )
    return ExtractionResult(
        extraction=extraction,
        low_confidence_fields=low,
        rejected=rejected,
        rejection_reason=reason,
    )
