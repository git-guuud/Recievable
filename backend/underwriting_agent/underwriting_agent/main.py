# TODO Day 6 — FastAPI app (internal — not exposed to frontend directly)
# POST /underwrite  — accepts raw invoice PDF + issuer address, runs full pipeline, submits on-chain
# GET  /health
# All on-chain writes go through this service; frontend never calls chain directly
