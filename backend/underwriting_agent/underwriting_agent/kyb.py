"""Sumsub sandbox KYB client (design.md §6.2).

Every issuer must clear KYB before their first invoice can be funded. This module
talks to the Sumsub REST API (sandbox) to: create an applicant keyed by the
issuer's wallet, mint a WebSDK access token the frontend embeds, read review
status, and verify the inbound review webhook's signature.

The *outcome* is persisted on-chain in IssuerRegistry by the agent (the system's
sole chain writer); this module never touches the chain.

Auth: Sumsub signs every request with HMAC-SHA256 over `ts + METHOD + path + body`
using the secret key, sent alongside the app token and timestamp headers.

Env:
  SUMSUB_APP_TOKEN       app token (sandbox).
  SUMSUB_SECRET_KEY      secret used for request HMAC.
  SUMSUB_BASE_URL        API host (default https://api.sumsub.com).
  SUMSUB_LEVEL_NAME      verification level / flow name (default basic-kyb-level).
  SUMSUB_WEBHOOK_SECRET  secret used to verify inbound webhook digests.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import time
from urllib.parse import quote

import httpx

log = logging.getLogger("underwriting_agent.kyb")

BASE_URL = os.getenv("SUMSUB_BASE_URL", "https://api.sumsub.com")
APP_TOKEN = os.getenv("SUMSUB_APP_TOKEN")
SECRET_KEY = os.getenv("SUMSUB_SECRET_KEY")
LEVEL_NAME = os.getenv("SUMSUB_LEVEL_NAME", "basic-kyb-level")
WEBHOOK_SECRET = os.getenv("SUMSUB_WEBHOOK_SECRET")

# Sumsub's reviewResult.reviewAnswer values.
ANSWER_GREEN = "GREEN"
ANSWER_RED = "RED"

# Webhook digest header + algorithm map (X-Payload-Digest-Alg).
_DIGEST_ALGS = {"HMAC_SHA1_HEX": hashlib.sha1, "HMAC_SHA256_HEX": hashlib.sha256, "HMAC_SHA512_HEX": hashlib.sha512}


class SumsubNotConfigured(RuntimeError):
    pass


def is_configured() -> bool:
    return bool(APP_TOKEN and SECRET_KEY)


def _require_config() -> None:
    if not is_configured():
        raise SumsubNotConfigured(
            "SUMSUB_APP_TOKEN / SUMSUB_SECRET_KEY not set — cannot run KYB flow"
        )


def _signed_headers(method: str, path: str, body: bytes) -> dict:
    """Build the X-App-Access-* HMAC headers Sumsub requires.

    The signature covers ts + METHOD + path (incl. query string) + raw body, so
    the exact `body` bytes signed here must be the bytes put on the wire.
    """
    ts = str(int(time.time()))
    msg = ts.encode() + method.upper().encode() + path.encode() + body
    sig = hmac.new(SECRET_KEY.encode(), msg, hashlib.sha256).hexdigest()
    return {"X-App-Token": APP_TOKEN, "X-App-Access-Ts": ts, "X-App-Access-Sig": sig}


def _request(method: str, path: str, json_body: dict | None = None) -> dict:
    _require_config()
    body = b"" if json_body is None else json.dumps(json_body).encode()
    headers = _signed_headers(method, path, body)
    if json_body is not None:
        headers["Content-Type"] = "application/json"
    resp = httpx.request(method, BASE_URL + path, content=body, headers=headers, timeout=30.0)
    resp.raise_for_status()
    return resp.json() if resp.content else {}


def create_applicant(external_user_id: str, level_name: str | None = None, fixed_info: dict | None = None) -> str:
    """Create (or reuse) a Sumsub applicant keyed by the issuer wallet.

    `externalUserId` is the issuer's wallet address, so we can always resolve the
    applicant from the wallet later. If one already exists Sumsub returns 409; we
    fall back to looking it up. Returns the Sumsub applicant id.
    """
    level = level_name or LEVEL_NAME
    payload: dict = {"externalUserId": external_user_id}
    if fixed_info:
        payload["fixedInfo"] = fixed_info
    try:
        data = _request("POST", f"/resources/applicants?levelName={quote(level)}", payload)
        return data["id"]
    except httpx.HTTPStatusError as e:
        if e.response.status_code == 409:  # already exists — resolve by externalUserId
            return get_applicant_by_external_id(external_user_id)["id"]
        raise


def get_applicant_by_external_id(external_user_id: str) -> dict:
    return _request("GET", f"/resources/applicants/-;externalUserId={quote(external_user_id)}/one")


def get_review_status(applicant_id: str) -> dict:
    """Returns {reviewStatus: init|pending|completed, reviewResult: {reviewAnswer}}."""
    return _request("GET", f"/resources/applicants/{quote(applicant_id)}/status")


def create_access_token(external_user_id: str, level_name: str | None = None, ttl_secs: int = 600) -> str:
    """Mint a short-lived WebSDK token the issuer-app embeds to run the KYB flow."""
    level = level_name or LEVEL_NAME
    path = (
        f"/resources/accessTokens?userId={quote(external_user_id)}"
        f"&levelName={quote(level)}&ttlInSecs={ttl_secs}"
    )
    return _request("POST", path)["token"]


def verify_webhook(raw_body: bytes, digest_header: str | None, alg_header: str | None) -> bool:
    """Verify an inbound Sumsub webhook against SUMSUB_WEBHOOK_SECRET.

    Sumsub signs the raw payload and sends the hex digest in X-Payload-Digest
    with the algorithm in X-Payload-Digest-Alg (default HMAC_SHA256_HEX).
    """
    if not WEBHOOK_SECRET:
        log.warning("MOCK: SUMSUB_WEBHOOK_SECRET unset — webhook signature NOT verified")
        return True
    if not digest_header:
        return False
    algo = _DIGEST_ALGS.get((alg_header or "HMAC_SHA256_HEX").upper(), hashlib.sha256)
    expected = hmac.new(WEBHOOK_SECRET.encode(), raw_body, algo).hexdigest()
    return hmac.compare_digest(expected, digest_header)
