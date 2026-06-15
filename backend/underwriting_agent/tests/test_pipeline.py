"""Smoke tests for the extract -> verify -> underwrite wiring.

The adapter is pure and tested directly. The orchestration is tested with the
verification HTTP call and the underwrite/chain step stubbed out, so no network
or RPC is required.
"""
from __future__ import annotations

from datetime import date

import pytest

from underwriting_agent import adapter
from underwriting_agent import agent as agentmod
from underwriting_agent.schema import (
    ExtractedInvoice,
    ExtractionFieldIn,
    InvoiceInput,
    UnderwriteFromExtractionRequest,
    UnderwritingResult,
)

ISSUER = "0x" + "11" * 20


def _f(value: str, conf: float = 0.99) -> ExtractionFieldIn:
    return ExtractionFieldIn(value=value, confidence=conf)


def _extraction(**over) -> ExtractedInvoice:
    base = dict(
        buyer_name=_f("Acme Corp"),
        invoice_number=_f("INV-001"),
        total_amount=_f("1000.00"),
        currency=_f("usd"),
        issue_date=_f("2026-01-10"),
        due_date=_f("2026-02-09"),
        payment_terms=_f("NET 30"),
    )
    base.update(over)
    return ExtractedInvoice(**base)


def _req(**over) -> UnderwriteFromExtractionRequest:
    base = dict(extraction=_extraction(), issuer_address=ISSUER, buyer_email="buyer@example.com")
    base.update(over)
    return UnderwriteFromExtractionRequest(**base)


# ── adapter ──────────────────────────────────────────────────────────────────
def test_adapter_maps_fields_and_marked_defaults():
    inv = adapter.to_invoice_input(_extraction(), ISSUER)
    assert inv.payer_name == "Acme Corp"
    assert inv.invoice_number == "INV-001"
    assert inv.invoice_amount == 1000.0
    assert inv.invoice_currency == "USD"  # normalized
    assert inv.baseline_create_date == date(2026, 1, 10)
    assert inv.due_date == date(2026, 2, 9)
    # Marked defaults (no source on a raw invoice).
    assert inv.posting_date == inv.baseline_create_date
    assert inv.business_code == adapter.DEFAULT_BUSINESS_CODE
    assert inv.cust_payment_terms == "NET 30"  # passed through verbatim


def test_adapter_strips_thousands_separator():
    inv = adapter.to_invoice_input(_extraction(total_amount=_f("12,500.50")), ISSUER)
    assert inv.invoice_amount == 12500.50


def test_adapter_rejects_missing_required_field():
    with pytest.raises(ValueError):
        adapter.to_invoice_input(_extraction(total_amount=_f("", 0.0)), ISSUER)


# ── orchestration ──────────────────────────────────────────────────────────────
def test_pipeline_declines_on_rejected_extraction():
    res = agentmod.underwrite_from_extraction(
        _req(rejected=True, rejection_reason="low-confidence core fields: total_amount")
    )
    assert res.decision == "declined"
    assert res.stage == "extraction"
    assert res.underwriting is None


def test_pipeline_declines_when_verification_fails(monkeypatch):
    monkeypatch.setattr(
        agentmod,
        "_verify",
        lambda inv, email: {
            "entity_info": {
                "name": "Acme Corp",
                "status": "Inactive",
                "entity_age_years": None,
                "is_mock": False,
            },
            "double_pledge_clear": True,
            "confirmation_token": "tok",
            "passed": False,
            "failure_reason": "payer entity is not active: Acme Corp",
        },
    )
    res = agentmod.underwrite_from_extraction(_req())
    assert res.decision == "declined"
    assert res.stage == "verification"
    assert res.entity_status == "Inactive"
    assert res.underwriting is None


def test_pipeline_underwrites_when_verification_passes(monkeypatch):
    monkeypatch.setattr(
        agentmod,
        "_verify",
        lambda inv, email: {
            "entity_info": {
                "name": "Acme Corp",
                "status": "Unknown",
                "entity_age_years": 12.5,
                "is_mock": True,
            },
            "double_pledge_clear": True,
            "confirmation_token": "tok",
            "passed": True,
            "failure_reason": None,
        },
    )
    fake = UnderwritingResult(
        decision="funded",
        p_default=0.04,
        risk_grade="A",
        discount_bps=120,
        advance_amount=900.0,
        reserve_amount=50.0,
        model_hash="abc",
        token_id=1,
        pledge_hash="0xdead",
        mint_tx="0x1",
        fund_tx="0x2",
    )
    captured: dict = {}

    def _fake_underwrite(inv, chain=None):
        captured["inv"] = inv
        return fake

    monkeypatch.setattr(agentmod, "underwrite", _fake_underwrite)

    res = agentmod.underwrite_from_extraction(_req())
    assert res.decision == "funded"
    assert res.stage == "underwriting"
    assert res.entity_age_years == 12.5  # surfaced, gate-only — not fed to the model
    assert res.underwriting is fake
    # The verified, adapted invoice reached underwrite().
    assert captured["inv"].payer_name == "Acme Corp"
    assert captured["inv"].issuer_address == ISSUER


def _invoice() -> InvoiceInput:
    return InvoiceInput(
        issuer_address=ISSUER,
        payer_name="Acme Corp",
        invoice_number="INV-001",
        invoice_amount=1000.0,
        invoice_currency="USD",
        baseline_create_date=date(2026, 1, 10),
        due_date=date(2026, 2, 9),
        posting_date=date(2026, 1, 10),
        business_code="CA02",
        cust_payment_terms="CA10",
    )


def test_verified_underwrite_gates_on_verification(monkeypatch):
    monkeypatch.setattr(
        agentmod,
        "_verify",
        lambda inv, email: {
            "entity_info": {"name": "Acme Corp", "status": "Inactive", "is_mock": False},
            "double_pledge_clear": True,
            "passed": False,
            "failure_reason": "payer entity is not active: Acme Corp",
        },
    )
    res = agentmod.underwrite_verified(_invoice(), "buyer@example.com")
    assert res.decision == "declined"
    assert res.stage == "verification"


def test_verified_underwrite_forwards_buyer_email(monkeypatch):
    seen = {}
    monkeypatch.setattr(
        agentmod,
        "_verify",
        lambda inv, email: seen.update(email=email)
        or {"entity_info": {}, "passed": True, "double_pledge_clear": True},
    )
    monkeypatch.setattr(
        agentmod,
        "underwrite",
        lambda inv, chain=None: UnderwritingResult(
            decision="funded",
            p_default=0.04,
            risk_grade="A",
            discount_bps=120,
            advance_amount=900.0,
            reserve_amount=50.0,
            model_hash="abc",
        ),
    )
    res = agentmod.underwrite_verified(_invoice(), "buyer@example.com")
    assert res.decision == "funded"
    assert seen["email"] == "buyer@example.com"
