"""FastAPI app exposing the calibrated risk model.

  POST /score   — FeatureVector -> RiskScore
  GET  /health  — liveness + loaded model hash

The artifact is loaded once at startup (model + calibrator + feature pipeline +
SHAP explainer) from RISK_MODEL_PATH (default: backend/risk_model/artifacts/).

Run:  uv run serve   (or: uvicorn risk_service.main:app)
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from . import predict
from .schema import FeatureVector, RiskScore

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

# Browser clients (issuer-app on :3000) call this directly for instant offers.
_ALLOWED_ORIGINS = os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",")

_STATE: dict[str, predict.LoadedModel] = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    _STATE["model"] = predict.load_model()
    yield
    _STATE.clear()


app = FastAPI(title="Receivable Risk Service", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_ALLOWED_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health() -> dict:
    loaded = _STATE.get("model")
    return {
        "status": "ok" if loaded else "loading",
        "model_hash": loaded.model_hash if loaded else None,
    }


@app.post("/score", response_model=RiskScore)
def score(fv: FeatureVector) -> RiskScore:
    return predict.score(_STATE["model"], fv)


def main() -> None:
    import uvicorn

    uvicorn.run("risk_service.main:app", host="0.0.0.0", port=8001)


if __name__ == "__main__":
    main()
