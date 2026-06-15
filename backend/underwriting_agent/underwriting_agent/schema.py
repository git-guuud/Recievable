"""Request/response models for the underwriting agent.

Day 6 scope (design.md §9): the agent takes a *structured* invoice JSON. PDF
extraction (Day 8) and verification (Day 9) are separate services that will feed
this same shape once built — `InvoiceInput` is the contract between them and here.
"""
from __future__ import annotations

from datetime import date
from typing import Literal, Optional

from pydantic import BaseModel, Field


class InvoiceInput(BaseModel):
    """A verified invoice ready to underwrite."""

    issuer_address: str = Field(..., description="SME wallet that receives the advance.")
    payer_name: str = Field(..., description="Buyer/payer legal name (hashed to payerId on-chain).")
    invoice_number: str = Field(..., description="Issuer's invoice number (part of the pledge hash).")

    invoice_amount: float = Field(..., gt=0, description="Face value, USD.")
    invoice_currency: str = "USD"
    baseline_create_date: date
    due_date: date
    posting_date: date
    business_code: str
    cust_payment_terms: str

    ipfs_doc_hash: str = Field("", description="Pointer to encrypted invoice docs (optional in v1).")


class ExtractionFieldIn(BaseModel):
    """One extracted field as produced by extraction_service (value + confidence)."""

    value: str = ""
    confidence: float = 0.0


class ExtractedInvoice(BaseModel):
    """The subset of extraction_service's `InvoiceExtraction` the adapter consumes.

    Mirrored locally (rather than importing extraction_service) so the agent does
    not pull the Gemini-dependent extraction package into its runtime. Extra keys
    in the posted JSON — line_items, addresses, tax IDs, anomalies — are ignored.
    """

    buyer_name: ExtractionFieldIn = Field(default_factory=ExtractionFieldIn)
    invoice_number: ExtractionFieldIn = Field(default_factory=ExtractionFieldIn)
    total_amount: ExtractionFieldIn = Field(default_factory=ExtractionFieldIn)
    currency: ExtractionFieldIn = Field(default_factory=ExtractionFieldIn)
    issue_date: ExtractionFieldIn = Field(default_factory=ExtractionFieldIn)
    due_date: ExtractionFieldIn = Field(default_factory=ExtractionFieldIn)
    payment_terms: ExtractionFieldIn = Field(default_factory=ExtractionFieldIn)


class UnderwriteFromExtractionRequest(BaseModel):
    """Drives the full extract -> verify -> underwrite pipeline.

    `extraction` is the body of extraction_service's ExtractionResult; `rejected`
    mirrors its top-level confidence gate. `issuer_address` (wallet, from Privy) and
    `buyer_email` (confirmation flow) are not present on the invoice document itself.
    """

    extraction: ExtractedInvoice
    rejected: bool = False
    rejection_reason: Optional[str] = None
    issuer_address: str = Field(..., description="SME wallet that receives the advance.")
    buyer_email: str = Field(..., description="Buyer business email for the confirmation flow.")


class VerifiedUnderwriteRequest(BaseModel):
    """A reviewed invoice (manual or PDF-prefilled) to verify and then underwrite.

    `invoice` is the human-confirmed InvoiceInput; `buyer_email` is needed for the
    confirmation flow and is not part of InvoiceInput itself.
    """

    invoice: InvoiceInput
    buyer_email: str = Field(..., description="Buyer business email for the confirmation flow.")


class PipelineResult(BaseModel):
    """Outcome of the orchestrated pipeline, tagged with the stage it ended at."""

    decision: Literal["funded", "declined"]
    stage: Literal["extraction", "verification", "underwriting"] = Field(
        ..., description="Pipeline stage that produced the decision."
    )
    reason: Optional[str] = None

    # Verification context. EntityInfo is surfaced here but never enters the risk
    # model (gate-only): it can block funding, but does not move the score.
    entity_name: Optional[str] = None
    entity_status: Optional[str] = None
    entity_age_years: Optional[float] = None
    entity_is_mock: Optional[bool] = None
    double_pledge_clear: Optional[bool] = None
    confirmation_token: Optional[str] = None

    # Present once scoring/minting ran (stage == "underwriting").
    underwriting: Optional["UnderwritingResult"] = None


class KybStartRequest(BaseModel):
    """Kick off (or resume) KYB for an issuer wallet (design.md §6.2)."""

    issuer_address: str = Field(..., description="SME wallet completing KYB.")
    company_name: Optional[str] = Field(None, description="Legal business name (Sumsub fixedInfo).")
    email: Optional[str] = Field(None, description="Business email (Sumsub fixedInfo).")


class KybStartResponse(BaseModel):
    issuer_address: str
    applicant_id: str
    access_token: str = Field(..., description="Short-lived Sumsub WebSDK token for the frontend.")
    level_name: str
    on_chain_status: str = Field(..., description="IssuerRegistry status after start (Pending).")


class KybStatusResponse(BaseModel):
    issuer_address: str
    on_chain_status: str  # None | Pending | Approved | Rejected
    approved: bool
    sumsub_review_status: Optional[str] = None  # init | pending | completed
    sumsub_review_answer: Optional[str] = None  # GREEN | RED


class UnderwritingResult(BaseModel):
    decision: Literal["funded", "declined"]
    reason: Optional[str] = None

    # Risk summary (echoed from risk_service).
    p_default: float
    risk_grade: str
    discount_bps: int
    advance_amount: float
    reserve_amount: float
    model_hash: str

    # On-chain results (present when decision == "funded").
    token_id: Optional[int] = None
    pledge_hash: Optional[str] = None
    mint_tx: Optional[str] = None
    fund_tx: Optional[str] = None
