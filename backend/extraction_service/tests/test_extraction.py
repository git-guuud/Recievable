"""Smoke tests for the extraction service.

The confidence-gate logic runs offline. The live Gemini call is exercised only
when GEMINI_API_KEY is set, so CI without a key still passes.
"""
from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

from extraction_service import extractor
from extraction_service.main import app
from extraction_service.schema import ExtractionField, InvoiceExtraction


def _field(value: str, confidence: float) -> ExtractionField:
    return ExtractionField(value=value, confidence=confidence)


def _extraction(confidence: float) -> InvoiceExtraction:
    f = _field("x", confidence)
    return InvoiceExtraction(
        issuer_name=f,
        issuer_address=f,
        issuer_tax_id=f,
        buyer_name=f,
        buyer_address=f,
        buyer_tax_id=f,
        invoice_number=f,
        issue_date=_field("2026-01-01", confidence),
        due_date=_field("2026-02-01", confidence),
        total_amount=_field("1000", confidence),
        currency=_field("USD", confidence),
        payment_terms=_field("NET 30", confidence),
    )


def test_gate_accepts_high_confidence():
    result = extractor.apply_confidence_gate(_extraction(0.9), threshold=0.75)
    assert result.rejected is False
    assert result.low_confidence_fields == []
    assert result.rejection_reason is None


def test_gate_rejects_low_core_confidence():
    result = extractor.apply_confidence_gate(_extraction(0.5), threshold=0.75)
    assert result.rejected is True
    assert set(result.low_confidence_fields) == set(extractor.CORE_FIELDS)
    assert "0.75" in result.rejection_reason


def test_gate_ignores_low_optional_fields():
    extraction = _extraction(0.9)
    extraction.issuer_tax_id = _field("", 0.0)  # optional field, often absent
    extraction.payment_terms = _field("", 0.0)
    result = extractor.apply_confidence_gate(extraction, threshold=0.75)
    assert result.rejected is False


def test_health(monkeypatch):
    # Client construction needs a key but makes no network call, so a dummy works.
    monkeypatch.setenv("GEMINI_API_KEY", os.getenv("GEMINI_API_KEY", "test-key"))
    with TestClient(app) as client:
        resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


@pytest.mark.skipif(not os.getenv("GEMINI_API_KEY"), reason="no GEMINI_API_KEY")
@pytest.mark.asyncio
async def test_live_extraction_minimal_pdf():
    # Minimal one-page PDF with a tiny invoice-like text payload.
    pdf = (
        b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
        b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
        b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 200]"
        b"/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>endobj\n"
        b"4 0 obj<</Length 70>>stream\nBT /F1 12 Tf 20 150 Td "
        b"(Invoice INV-001 Total 1000 USD) Tj ET\nendstream endobj\n"
        b"5 0 obj<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>endobj\n"
        b"trailer<</Root 1 0 R>>\n%%EOF"
    )
    client = extractor.load_client()
    extraction = await extractor.extract(client, pdf, "application/pdf")
    assert isinstance(extraction, InvoiceExtraction)
