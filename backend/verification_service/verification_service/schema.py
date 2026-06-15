"""Request/response models for the verification service (design.md §5.3, §8.2).

Sits between extraction (Day 8) and the underwriting agent (Day 6): given a
payer and invoice identifiers, it runs entity resolution, fires the buyer
confirmation email, and checks the on-chain double-pledge registry.
"""
from __future__ import annotations

from datetime import date
from typing import Optional

from pydantic import BaseModel, Field


class VerificationRequest(BaseModel):
    payer_name: str = Field(..., description="Buyer legal name; hashed to payerId and used for entity lookup.")
    invoice_number: str = Field(..., description="Issuer's invoice number (part of the pledge hash).")
    invoice_amount: float = Field(..., gt=0, description="Face value, USD (hashed to the pledge hash as minor units).")
    buyer_email: str = Field(..., description="Buyer business email for the confirmation flow.")
    due_date: date = Field(..., description="Payment due date, shown in the confirmation email.")
    invoice_currency: str = "USD"


class EntityInfo(BaseModel):
    name: str
    incorporation_date: Optional[date] = None
    jurisdiction: Optional[str] = None
    status: str = Field("Unknown", description="Active | Inactive | Unknown.")
    filings_count: int = 0
    entity_age_years: Optional[float] = Field(None, description="Derived from incorporation_date; a risk feature.")
    is_mock: bool = Field(False, description="True when returned by the no-API-key fallback.")


class VerificationResult(BaseModel):
    entity_info: EntityInfo
    email_confirmation_sent: bool
    confirmation_token: Optional[str] = None
    double_pledge_clear: bool
    pledge_hash: str
    passed: bool
    failure_reason: Optional[str] = None
