"""The three verification checks (design.md §5.3, §8.2).

1. OpenCorporates payer lookup  -> EntityInfo (entity age, jurisdiction, status)
2. Buyer confirmation email      -> token + async confirm/dispute (highest-signal anti-fraud)
3. On-chain double-pledge check  -> reuses chain.is_pledged

External credentials (OpenCorporates, SendGrid) follow the repo convention: use
the real client when the key is set, otherwise fall back to a MOCK that warns
loudly — so the service runs in dev/test without secrets.
"""
from __future__ import annotations

import logging
import os
import secrets
from datetime import date, datetime, timezone
from typing import Optional

import httpx

from . import chain
from .schema import EntityInfo, VerificationRequest, VerificationResult

log = logging.getLogger("verification_service.checker")

_OPENCORP_URL = "https://api.opencorporates.com/v0.4/companies/search"

# In-memory confirmation store. MOCK: state is lost on restart — acceptable for
# the v1 demo (design.md §6.1 Layer 2). Production persists this in Postgres.
_CONFIRMATIONS: dict[str, dict] = {}


# ── 1. Entity resolution ────────────────────────────────────────────────────
def _entity_age_years(incorporation: Optional[date]) -> Optional[float]:
    if incorporation is None:
        return None
    return round((date.today() - incorporation).days / 365.25, 2)


async def opencorporates_lookup(payer_name: str) -> EntityInfo:
    api_token = os.getenv("OPENCORPORATES_API_KEY")
    if not api_token:
        log.warning("MOCK: OPENCORPORATES_API_KEY unset — returning synthetic entity for %r", payer_name)
        return EntityInfo(name=payer_name, status="Unknown", is_mock=True)

    params = {"q": payer_name, "api_token": api_token}
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.get(_OPENCORP_URL, params=params)
        resp.raise_for_status()
        companies = resp.json().get("results", {}).get("companies", [])

    if not companies:
        log.info("OpenCorporates: no match for %r", payer_name)
        return EntityInfo(name=payer_name, status="Unknown")

    c = companies[0].get("company", {})
    inc_raw = c.get("incorporation_date")
    incorporation = date.fromisoformat(inc_raw) if inc_raw else None
    current_status = c.get("current_status")
    if current_status:
        status = "Active" if current_status.lower() == "active" else "Inactive"
    else:
        status = "Inactive" if c.get("inactive") else "Active"
    return EntityInfo(
        name=c.get("name", payer_name),
        incorporation_date=incorporation,
        jurisdiction=c.get("jurisdiction_code"),
        status=status,
        filings_count=int(c.get("number_of_filings") or 0),
        entity_age_years=_entity_age_years(incorporation),
    )


# ── 2. Buyer confirmation email ─────────────────────────────────────────────
def _confirmation_links(token: str) -> tuple[str, str]:
    base = os.getenv("PUBLIC_BASE_URL", "http://localhost:8003").rstrip("/")
    return f"{base}/confirm/{token}", f"{base}/dispute/{token}"


def send_buyer_confirmation_email(req: VerificationRequest) -> tuple[bool, str]:
    """Create a confirmation token, store it pending, and send (or mock-log) the email."""
    token = secrets.token_urlsafe(16)
    _CONFIRMATIONS[token] = {
        "status": "pending",
        "invoice_number": req.invoice_number,
        "payer_name": req.payer_name,
        "amount": req.invoice_amount,
        "buyer_email": req.buyer_email,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    confirm_url, dispute_url = _confirmation_links(token)
    subject = f"Confirmation requested — invoice {req.invoice_number} for {req.invoice_amount} {req.invoice_currency}"
    body = (
        f"Your supplier has submitted invoice {req.invoice_number} "
        f"({req.invoice_amount} {req.invoice_currency}, due {req.due_date}) to Receivable for financing.\n\n"
        f"Confirm it is genuine: {confirm_url}\nDispute it: {dispute_url}\n"
    )

    api_key = os.getenv("SENDGRID_API_KEY")
    sender = os.getenv("SENDGRID_FROM_EMAIL")
    if not api_key or not sender:
        log.warning(
            "MOCK: SENDGRID_API_KEY/FROM unset — not sending. Would email %s:\n%s\n%s",
            req.buyer_email, subject, body,
        )
        return True, token

    try:
        from sendgrid import SendGridAPIClient
        from sendgrid.helpers.mail import Mail

        message = Mail(
            from_email=sender,
            to_emails=req.buyer_email,
            subject=subject,
            plain_text_content=body,
        )
        SendGridAPIClient(api_key).send(message)
        return True, token
    except Exception:
        log.exception("SendGrid send failed for %s", req.buyer_email)
        return False, token


def resolve_confirmation(token: str, outcome: str) -> bool:
    """Mark a token confirmed/disputed. Returns False if the token is unknown."""
    entry = _CONFIRMATIONS.get(token)
    if entry is None:
        return False
    entry["status"] = outcome
    return True


# ── 3. Double-pledge + aggregation ──────────────────────────────────────────
async def run_verification(req: VerificationRequest) -> VerificationResult:
    entity = await opencorporates_lookup(req.payer_name)

    pledge_hash = chain.compute_pledge_hash(req.payer_name, req.invoice_number, req.invoice_amount)
    double_pledge_clear = not chain.is_pledged(pledge_hash)

    email_sent, token = send_buyer_confirmation_email(req)

    # Synchronous gates only: double-pledge is hard, a known-inactive payer fails.
    # Email confirmation is async (buyer clicks later), so it can't gate here.
    failure_reason: Optional[str] = None
    if not double_pledge_clear:
        failure_reason = "invoice already pledged on-chain (double-pledge)"
    elif entity.status == "Inactive":
        failure_reason = f"payer entity is not active: {entity.name}"

    return VerificationResult(
        entity_info=entity,
        email_confirmation_sent=email_sent,
        confirmation_token=token,
        double_pledge_clear=double_pledge_clear,
        pledge_hash="0x" + pledge_hash.hex(),
        passed=failure_reason is None,
        failure_reason=failure_reason,
    )
