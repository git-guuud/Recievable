# TODO Day 6 — orchestrator
# underwrite(pdf_bytes, issuer_address) → UnderwritingResult
#   1. POST pdf to extraction_service /extract
#   2. POST extracted data to verification_service /verify  (reject if not passed)
#   3. Build FeatureVector, POST to risk_service /score
#   4. Sign decision hash with AGENT_PRIVATE_KEY (eth_account)
#   5. Call chain.mint_invoice_nft(metadata, pledge_key) → token_id
#   6. Call chain.fund_invoice(token_id)
#   7. Return UnderwritingResult with token_id, tx hashes, score summary
