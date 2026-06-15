# CLAUDE.md

## Project

**Receivable** — on-chain invoice factoring with AI underwriting on Mantle. Hackathon build, 3 weeks, hard deadline. Full spec: `./docs/design.md`. Read it at session start.

## The [BUILD] vs [PITCH] rule

Design doc tags every component as **[BUILD]** (we write code) or **[PITCH]** (submission narrative only, no code). If a task touches anything [PITCH] — SPV, banking-rails integration, secondary market, tranching, governance tokens, mobile app, real KYC at scale — stop and ask.

## Stack (locked, do not propose alternatives)

- Contracts: Solidity 0.8.24+, Foundry, OpenZeppelin v5
- Backend: Python 3.11+, FastAPI, `uv`
- ML: LightGBM, scikit-learn isotonic calibration, SHAP, joblib
- Vision-LLM: Gemini 2.5 Flash API (free tier), structured output via `response_schema`, model string pinned in `.env`. Swapped from Claude to zero out extraction cost; only OK because demo invoices are synthetic with no real PII (design §9). Revisit if real invoices flow through.
- Frontend: Next.js 14 app router, TypeScript strict, Tailwind, shadcn/ui, wagmi/viem
- Wallet: Privy
- DB: Postgres via Supabase
- Chain: Mantle Sepolia, RPC + chain ID in `.env`
- Stablecoin: testnet USDC or mock ERC-20, address in `.env`

## Repo layout (don't add top-level dirs without asking)

```
contracts/   backend/{risk_model,risk_service,extraction_service,verification_service,underwriting_agent,lifecycle_monitor}/
frontend/{issuer-app,lp-dashboard}/   docs/   infra/
```

## Working rules

- One bounded task per session. Don't cascade.
- Pause before substantial work begins so I can confirm scope.
- Sensible defaults for small ambiguities, document in a comment. Ask when consequential.
- No silent mocks. Mark with `# MOCK:` / `// MOCK:` and log a runtime warning.
- Foundry tests required for every contract function. Smoke test per backend service. Frontend tests skip unless asked.
- No speculative abstractions. Extract when there are two real callers, not before.
- Read existing code before answering questions about it. Don't speculate.
- If broken in a way you don't understand, say so. Don't paper over.

## Reproducibility (model)

Random seeds = 42 everywhere. Model artifact is content-hashed (sha256). Hash goes in `ModelRegistry.sol`. Any change to features or training invalidates the hash and requires a new registry entry — flag this explicitly when it happens.

## Security

- All on-chain writes go through the underwriting agent service. Frontend reads from chain, writes only via signed API calls.
- Agent private key in `.env`, never committed. `.env.example` shows variable names only.
- Custom errors over require strings. Reentrancy guards on fund-moving functions in `FactoringPool`.
- `PaymentOracle` is multisig-gated in v1 with explicit MOCK comment referencing design.md §7.2.
- No `tx.origin`. Admin functions never exposed to frontend.

## Stop and ask before

1. Adding a top-level directory or moving files between directories
2. Adding a dependency not in the stack table
3. Changing the interface of an already-deployed contract
4. Modifying model features/training after Week 1 ends
5. Implementing anything tagged [PITCH]
6. Real money, real PII, mainnet, real banking integration
7. Writing more than ~200 lines in one go without checkpointing

## Tone

Direct. Push back when you disagree. No AI disclaimers, no apologies for non-issues, no praise of my questions. If something is a bad idea, say so and explain why. If I'm about to do something dumb (insecure pattern, leaked key, unverified deploy, hidden mock), interrupt to flag it.