"""FastAPI app for the verification service (design.md §5.3).

  POST /verify          — run all three checks, return VerificationResult
  GET  /confirm/{token} — buyer confirms the invoice is genuine
  GET  /dispute/{token} — buyer disputes it
  GET  /health          — liveness

Run:  uv run serve   (or: uvicorn verification_service.main:app)
"""
from __future__ import annotations

import logging
import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse

from . import checker
from .schema import VerificationRequest, VerificationResult

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

_ALLOWED_ORIGINS = os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",")

app = FastAPI(title="Receivable Verification Service", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=_ALLOWED_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _page(message: str) -> HTMLResponse:
    return HTMLResponse(f"<html><body><h2>{message}</h2></body></html>")


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/verify", response_model=VerificationResult)
async def verify(req: VerificationRequest) -> VerificationResult:
    return await checker.run_verification(req)


@app.get("/confirm/{token}", response_class=HTMLResponse)
async def confirm(token: str) -> HTMLResponse:
    ok = checker.resolve_confirmation(token, "confirmed")
    return _page("Thank you — invoice confirmed." if ok else "Unknown or expired confirmation link.")


@app.get("/dispute/{token}", response_class=HTMLResponse)
async def dispute(token: str) -> HTMLResponse:
    ok = checker.resolve_confirmation(token, "disputed")
    return _page("Invoice disputed — financing will not proceed." if ok else "Unknown or expired confirmation link.")


def main() -> None:
    import uvicorn

    uvicorn.run(
        "verification_service.main:app",
        host=os.getenv("HOST", "0.0.0.0"),
        port=int(os.getenv("PORT", "8003")),
        reload=bool(os.getenv("RELOAD")),
    )
