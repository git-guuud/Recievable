"""FastAPI app for Gemini invoice extraction.

  POST /extract  — multipart PDF (or image) upload -> ExtractionResult
  GET  /health   — liveness + configured model

Run:  uv run serve   (or: uvicorn extraction_service.main:app)
"""
from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from . import extractor
from .schema import ExtractionResult

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
logger = logging.getLogger(__name__)

_ALLOWED_ORIGINS = os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",")
_ACCEPTED_MIME_PREFIXES = ("application/pdf", "image/")

_STATE: dict[str, object] = {}


def _threshold() -> float:
    return float(os.getenv("EXTRACTION_CONFIDENCE_THRESHOLD", "0.75"))


@asynccontextmanager
async def lifespan(app: FastAPI):
    _STATE["client"] = extractor.load_client()
    yield
    _STATE.clear()


app = FastAPI(title="Receivable Extraction Service", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_ALLOWED_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "model": os.getenv("GEMINI_MODEL", "gemini-2.5-flash")}


@app.post("/extract", response_model=ExtractionResult)
async def extract(file: UploadFile = File(...)) -> ExtractionResult:
    mime = file.content_type or "application/pdf"
    if not mime.startswith(_ACCEPTED_MIME_PREFIXES):
        raise HTTPException(status_code=415, detail=f"Unsupported content type: {mime}")

    doc_bytes = await file.read()
    if not doc_bytes:
        raise HTTPException(status_code=400, detail="Empty upload")

    try:
        extraction = await extractor.extract(_STATE["client"], doc_bytes, mime)
    except Exception:
        logger.exception("Extraction failed")
        raise HTTPException(status_code=502, detail="Extraction failed")

    return extractor.apply_confidence_gate(extraction, _threshold())


def main() -> None:
    import uvicorn

    uvicorn.run(
        "extraction_service.main:app",
        host=os.getenv("HOST", "0.0.0.0"),
        port=int(os.getenv("PORT", "8002")),
        reload=bool(os.getenv("RELOAD")),
    )
