"""Underwriting orchestrator (design.md §5.1, Day 6).

Flow:  invoice JSON -> risk_service /score -> sign decision -> mint NFT -> fund pool.

Extraction (Day 8) and verification (Day 9) are separate services that will run
*before* this step and produce the `InvoiceInput`. They are not wired yet; the
agent currently takes already-structured, already-verified invoice data.

Every on-chain decision carries the ModelRegistry hash of the model that produced
it (audit trail) plus the agent's signature over the decision terms.
"""
from __future__ import annotations

import logging
import os
from datetime import datetime, time, timezone

import httpx
from eth_account import Account
from eth_account.messages import encode_defunct
from web3 import Web3

from . import adapter
from . import chain as chainmod
from .schema import (
    InvoiceInput,
    PipelineResult,
    UnderwriteFromExtractionRequest,
    UnderwritingResult,
)

log = logging.getLogger("underwriting_agent.agent")

RISK_SERVICE_URL = os.getenv("RISK_SERVICE_URL", "http://localhost:8001")
VERIFICATION_SERVICE_URL = os.getenv("VERIFICATION_SERVICE_URL", "http://localhost:8003")

# Optional hard-decline gate. Disabled by default: risk is *priced* (low advance,
# high discount) rather than hidden, per the v1 thesis. Set DECLINE_ABOVE_P to a
# float in (0,1] to refuse to fund invoices above that calibrated default prob.
_DECLINE_ABOVE_P = os.getenv("DECLINE_ABOVE_P")
DECLINE_ABOVE_P = float(_DECLINE_ABOVE_P) if _DECLINE_ABOVE_P else None

_GRADE_ENUM = {"A": 0, "B": 1, "C": 2, "D": 3}
_USDC_DECIMALS = 6


def _to_minor(usd: float) -> int:
    return int(round(usd * 10**_USDC_DECIMALS))


def _score(inv: InvoiceInput) -> dict:
    payload = {
        "invoice_amount": inv.invoice_amount,
        "baseline_create_date": inv.baseline_create_date.isoformat(),
        "due_date": inv.due_date.isoformat(),
        "posting_date": inv.posting_date.isoformat(),
        "invoice_currency": inv.invoice_currency,
        "business_code": inv.business_code,
        "cust_payment_terms": inv.cust_payment_terms,
    }
    resp = httpx.post(f"{RISK_SERVICE_URL}/score", json=payload, timeout=30.0)
    resp.raise_for_status()
    return resp.json()


def _verify(inv: InvoiceInput, buyer_email: str) -> dict:
    payload = {
        "payer_name": inv.payer_name,
        "invoice_number": inv.invoice_number,
        "invoice_amount": inv.invoice_amount,
        "buyer_email": buyer_email,
        "due_date": inv.due_date.isoformat(),
        "invoice_currency": inv.invoice_currency,
    }
    resp = httpx.post(f"{VERIFICATION_SERVICE_URL}/verify", json=payload, timeout=30.0)
    resp.raise_for_status()
    return resp.json()


def _sign_decision(account, fields: dict) -> bytes:
    """Agent signs a keccak digest over the binding decision terms."""
    digest = Web3.solidity_keccak(
        ["address", "bytes32", "uint256", "uint256", "uint256", "uint64", "uint8", "uint16", "bytes32"],
        [
            fields["issuer"],
            fields["payerId"],
            fields["faceValue"],
            fields["advanceAmount"],
            fields["reserveAmount"],
            fields["dueDate"],
            fields["riskGrade"],
            fields["discountBps"],
            fields["modelRegistryHash"],
        ],
    )
    signed = Account.sign_message(encode_defunct(digest), account.key)
    return bytes(signed.signature)


def underwrite(inv: InvoiceInput, chain: chainmod.Chain | None = None) -> UnderwritingResult:
    score = _score(inv)
    p = float(score["p_default"])
    log.info("scored invoice %s: p_default=%.4f grade=%s", inv.invoice_number, p, score["risk_grade"])

    base = dict(
        p_default=p,
        risk_grade=score["risk_grade"],
        discount_bps=int(score["discount_bps"]),
        advance_amount=float(score["advance_amount"]),
        reserve_amount=float(score["reserve_amount"]),
        model_hash=score["model_hash"],
    )

    if DECLINE_ABOVE_P is not None and p > DECLINE_ABOVE_P:
        log.info("declining: p_default %.4f > gate %.4f", p, DECLINE_ABOVE_P)
        return UnderwritingResult(
            decision="declined", reason=f"p_default {p:.4f} exceeds gate {DECLINE_ABOVE_P:.4f}", **base
        )

    if chain is None:
        chain = chainmod.load_contracts()

    # KYB gate (design.md §6.2): an issuer must clear KYB before any invoice funds.
    issuer_addr = Web3.to_checksum_address(inv.issuer_address)
    if not chainmod.is_issuer_approved(chain, issuer_addr):
        log.info("declining: issuer %s has not completed KYB", issuer_addr)
        return UnderwritingResult(
            decision="declined", reason="issuer has not completed KYB", **base
        )

    # Minor-unit amounts. Clamp the boundary so advance+reserve can never exceed
    # face (InvoiceNFT.AdvancePlusReserveExceedsFace) after independent rounding.
    face_minor = _to_minor(inv.invoice_amount)
    reserve_minor = _to_minor(score["reserve_amount"])
    advance_minor = _to_minor(score["advance_amount"])
    if advance_minor + reserve_minor > face_minor:
        advance_minor = face_minor - reserve_minor

    payer_id = Web3.solidity_keccak(["string"], [inv.payer_name])
    pledge_hash = Web3.solidity_keccak(
        ["bytes32", "string", "uint256"], [payer_id, inv.invoice_number, face_minor]
    )
    model_hash_bytes = bytes.fromhex(score["model_hash"])

    fields = dict(
        issuer=issuer_addr,
        payerId=payer_id,
        pledgeHash=pledge_hash,
        faceValue=face_minor,
        advanceAmount=advance_minor,
        reserveAmount=reserve_minor,
        dueDate=int(datetime.combine(inv.due_date, time(), timezone.utc).timestamp()),
        riskGrade=_GRADE_ENUM[score["risk_grade"]],
        discountBps=int(score["discount_bps"]),
        modelRegistryHash=model_hash_bytes,
        ipfsDocHash=inv.ipfs_doc_hash,
    )
    fields["underwriterSig"] = _sign_decision(chain.account, fields)

    token_id, mint_tx = chainmod.mint_invoice_nft(chain, fields)
    log.info("minted invoice NFT tokenId=%d (tx=%s)", token_id, mint_tx)
    chainmod.wait_for_token(chain, token_id)  # let the mint propagate to RPC read replicas
    fund_tx = chainmod.fund_invoice(chain, token_id)
    log.info("funded tokenId=%d (tx=%s)", token_id, fund_tx)

    return UnderwritingResult(
        decision="funded",
        token_id=token_id,
        pledge_hash="0x" + pledge_hash.hex(),
        mint_tx=mint_tx,
        fund_tx=fund_tx,
        **base,
    )


def underwrite_verified(
    inv: InvoiceInput, buyer_email: str, chain: chainmod.Chain | None = None
) -> PipelineResult:
    """Verify a reviewed invoice, then (if it passes) score/sign/mint/fund.

    Verification runs here server-side so it can't be skipped by a client. EntityInfo
    can *gate* funding but never enters the risk model — the trained feature set is
    invoice-intrinsic only. The buyer-confirmation email fires exactly once, here.
    """
    v = _verify(inv, buyer_email)
    entity = v.get("entity_info") or {}
    ctx = dict(
        entity_name=entity.get("name"),
        entity_status=entity.get("status"),
        entity_age_years=entity.get("entity_age_years"),
        entity_is_mock=entity.get("is_mock"),
        double_pledge_clear=v.get("double_pledge_clear"),
        confirmation_token=v.get("confirmation_token"),
    )
    if not v.get("passed"):
        return PipelineResult(
            decision="declined",
            stage="verification",
            reason=v.get("failure_reason") or "verification failed",
            **ctx,
        )

    result = underwrite(inv, chain=chain)
    return PipelineResult(
        decision=result.decision,
        stage="underwriting",
        reason=result.reason,
        underwriting=result,
        **ctx,
    )


def underwrite_from_extraction(
    req: UnderwriteFromExtractionRequest, chain: chainmod.Chain | None = None
) -> PipelineResult:
    """Orchestrate extract -> verify -> underwrite for one invoice.

    Extraction happens upstream; this honors its confidence gate, maps the output to
    an InvoiceInput, then defers to `underwrite_verified` for the verify/score/mint.
    """
    if req.rejected:
        return PipelineResult(
            decision="declined",
            stage="extraction",
            reason=req.rejection_reason or "extraction rejected: low-confidence core fields",
        )

    inv = adapter.to_invoice_input(req.extraction, req.issuer_address)
    return underwrite_verified(inv, req.buyer_email, chain=chain)
