"""FastAPI app for the underwriting agent (internal — never exposed to the frontend).

All on-chain writes funnel through here; the frontend reads chain state and calls
this service via signed API requests only (design.md security model).

  POST /underwrite       — InvoiceInput -> full pipeline -> UnderwritingResult
  POST /kyb/start        — create Sumsub applicant + WebSDK token, mark Pending
  GET  /kyb/status/{addr}— on-chain KYB status (+ live Sumsub review status)
  POST /kyb/webhook      — Sumsub review callback -> persist outcome on-chain
  GET  /health           — liveness + connected chain id + agent address

Run:  uv run serve   (or: uvicorn underwriting_agent.main:app)
"""
from __future__ import annotations

import json
import logging
import os

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from web3 import Web3

from . import agent as agentmod
from . import chain as chainmod
from . import kyb as kybmod
from .schema import (
    InvoiceInput,
    KybStartRequest,
    KybStartResponse,
    KybStatusResponse,
    PipelineResult,
    UnderwriteFromExtractionRequest,
    UnderwritingResult,
    VerifiedUnderwriteRequest,
)

log = logging.getLogger("underwriting_agent.main")

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

# The issuer-app (:3000) POSTs accepted invoices here.
_ALLOWED_ORIGINS = os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",")

app = FastAPI(title="Receivable Underwriting Agent", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=_ALLOWED_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health() -> dict:
    try:
        w3, account = chainmod.get_web3()
        return {"status": "ok", "chain_id": w3.eth.chain_id, "agent": account.address}
    except Exception as e:  # surfaced for ops; agent is useless without a chain
        return {"status": "degraded", "error": str(e)}


@app.post("/underwrite", response_model=UnderwritingResult)
def underwrite(inv: InvoiceInput) -> UnderwritingResult:
    try:
        return agentmod.underwrite(inv)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"underwriting failed: {e}") from e


@app.post("/underwrite/verified", response_model=PipelineResult)
def underwrite_verified(req: VerifiedUnderwriteRequest) -> PipelineResult:
    """Reviewed invoice -> verify -> score -> mint -> fund. The product submit path."""
    try:
        return agentmod.underwrite_verified(req.invoice, req.buyer_email)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"verified underwrite failed: {e}") from e


@app.post("/underwrite/from-extraction", response_model=PipelineResult)
def underwrite_from_extraction(req: UnderwriteFromExtractionRequest) -> PipelineResult:
    """Full pipeline: extracted invoice JSON -> verify -> score -> mint -> fund."""
    try:
        return agentmod.underwrite_from_extraction(req)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"pipeline failed: {e}") from e


def _applicant_id_hash(applicant_id: str) -> bytes:
    """keccak256 of the Sumsub applicant id — the only KYB identifier kept on-chain."""
    return Web3.keccak(text=applicant_id)


@app.post("/kyb/start", response_model=KybStartResponse)
def kyb_start(req: KybStartRequest) -> KybStartResponse:
    """Create (or resume) a Sumsub applicant for an issuer and mark them Pending."""
    try:
        issuer = Web3.to_checksum_address(req.issuer_address)
        fixed_info = {}
        if req.company_name:
            fixed_info["companyName"] = req.company_name
        applicant_id = kybmod.create_applicant(issuer, fixed_info=fixed_info or None)
        token = kybmod.create_access_token(issuer)

        chain = chainmod.load_contracts()
        if chain.issuer_registry is not None:
            chainmod.set_issuer_status(chain, issuer, 1, _applicant_id_hash(applicant_id))  # Pending
        else:
            log.warning("MOCK: ISSUER_REGISTRY_ADDRESS unset — not recording Pending on-chain")

        return KybStartResponse(
            issuer_address=issuer,
            applicant_id=applicant_id,
            access_token=token,
            level_name=kybmod.LEVEL_NAME,
            on_chain_status=chainmod.issuer_status(chain, issuer),
        )
    except kybmod.SumsubNotConfigured as e:
        raise HTTPException(status_code=503, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"kyb start failed: {e}") from e


@app.get("/kyb/status/{issuer_address}", response_model=KybStatusResponse)
def kyb_status(issuer_address: str) -> KybStatusResponse:
    try:
        issuer = Web3.to_checksum_address(issuer_address)
        chain = chainmod.load_contracts()
        on_chain = chainmod.issuer_status(chain, issuer)

        review_status = review_answer = None
        if kybmod.is_configured():
            try:
                applicant = kybmod.get_applicant_by_external_id(issuer)
                status = kybmod.get_review_status(applicant["id"])
                review_status = status.get("reviewStatus")
                review_answer = (status.get("reviewResult") or {}).get("reviewAnswer")
            except Exception as e:  # noqa: BLE001 — Sumsub is best-effort context here
                log.info("could not fetch Sumsub status for %s: %s", issuer, e)

        return KybStatusResponse(
            issuer_address=issuer,
            on_chain_status=on_chain,
            approved=(on_chain == "Approved"),
            sumsub_review_status=review_status,
            sumsub_review_answer=review_answer,
        )
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"kyb status failed: {e}") from e


@app.post("/kyb/webhook")
async def kyb_webhook(request: Request) -> dict:
    """Sumsub review callback. Verifies the digest, then writes the outcome on-chain.

    On reviewAnswer GREEN -> Approved(2); anything else -> Rejected(3).
    """
    raw = await request.body()
    if not kybmod.verify_webhook(
        raw,
        request.headers.get("x-payload-digest"),
        request.headers.get("x-payload-digest-alg"),
    ):
        raise HTTPException(status_code=401, detail="invalid webhook signature")

    payload = json.loads(raw or b"{}")
    external_user_id = payload.get("externalUserId")
    applicant_id = payload.get("applicantId", "")
    answer = (payload.get("reviewResult") or {}).get("reviewAnswer")
    if not external_user_id:
        raise HTTPException(status_code=400, detail="missing externalUserId")

    issuer = Web3.to_checksum_address(external_user_id)
    new_status = 2 if answer == kybmod.ANSWER_GREEN else 3  # Approved / Rejected (IssuerRegistry.Status)

    chain = chainmod.load_contracts()
    if chain.issuer_registry is None:
        log.warning("MOCK: ISSUER_REGISTRY_ADDRESS unset — webhook outcome not persisted on-chain")
        return {"ok": True, "persisted": False, "issuer": issuer, "answer": answer}

    tx = chainmod.set_issuer_status(chain, issuer, new_status, _applicant_id_hash(applicant_id))
    log.info("KYB %s -> %s for %s (tx=%s)", answer, chainmod.ISSUER_STATUS[new_status], issuer, tx)
    return {"ok": True, "persisted": True, "issuer": issuer, "answer": answer, "tx": tx}


def main() -> None:
    import uvicorn

    uvicorn.run("underwriting_agent.main:app", host="0.0.0.0", port=8002)


if __name__ == "__main__":
    main()
