"""Smoke tests for the verification service.

External creds (OpenCorporates, SendGrid) and the chain are unset here, so the
MOCK fallbacks run. OpenCorporates HTTP parsing is exercised via respx.
"""
from __future__ import annotations

from datetime import date

import pytest
import respx
from fastapi.testclient import TestClient
from httpx import Response
from web3 import Web3

from verification_service import checker
from verification_service.chain import compute_pledge_hash, to_minor
from verification_service.main import app
from verification_service.schema import VerificationRequest


def _req(**over) -> VerificationRequest:
    base = dict(
        payer_name="Acme Corp",
        invoice_number="INV-001",
        invoice_amount=1000.0,
        buyer_email="buyer@example.com",
        due_date=date(2026, 12, 1),
    )
    base.update(over)
    return VerificationRequest(**base)


def test_pledge_hash_matches_agent_derivation():
    # Independently reproduce the agent's hashing to pin types/order.
    payer_id = Web3.solidity_keccak(["string"], ["Acme Corp"])
    expected = Web3.solidity_keccak(
        ["bytes32", "string", "uint256"], [payer_id, "INV-001", to_minor(1000.0)]
    )
    assert compute_pledge_hash("Acme Corp", "INV-001", 1000.0) == expected
    assert to_minor(1000.0) == 1_000_000_000


@pytest.mark.asyncio
async def test_verify_passes_with_mocks():
    result = await checker.run_verification(_req())
    assert result.passed is True
    assert result.double_pledge_clear is True
    assert result.entity_info.is_mock is True
    assert result.email_confirmation_sent is True
    assert result.confirmation_token
    assert result.pledge_hash.startswith("0x")


@pytest.mark.asyncio
async def test_confirm_and_dispute_flow():
    result = await checker.run_verification(_req())
    token = result.confirmation_token
    assert checker._CONFIRMATIONS[token]["status"] == "pending"
    assert checker.resolve_confirmation(token, "confirmed") is True
    assert checker._CONFIRMATIONS[token]["status"] == "confirmed"
    assert checker.resolve_confirmation("bogus-token", "confirmed") is False


@pytest.mark.asyncio
@respx.mock
async def test_opencorporates_parsing(monkeypatch):
    monkeypatch.setenv("OPENCORPORATES_API_KEY", "test-key")
    respx.get(checker._OPENCORP_URL).mock(
        return_value=Response(
            200,
            json={
                "results": {
                    "companies": [
                        {
                            "company": {
                                "name": "Acme Corporation",
                                "incorporation_date": "2010-06-15",
                                "jurisdiction_code": "us_de",
                                "current_status": "Active",
                                "number_of_filings": 12,
                            }
                        }
                    ]
                }
            },
        )
    )
    entity = await checker.opencorporates_lookup("Acme Corp")
    assert entity.name == "Acme Corporation"
    assert entity.jurisdiction == "us_de"
    assert entity.status == "Active"
    assert entity.is_mock is False
    assert entity.entity_age_years and entity.entity_age_years > 14


def test_health_and_confirm_endpoint():
    with TestClient(app) as client:
        assert client.get("/health").json()["status"] == "ok"
        # Unknown token returns a friendly page, not an error.
        resp = client.get("/confirm/unknown")
        assert resp.status_code == 200
        assert "Unknown" in resp.text
