# Receivable

**The on-chain underwriting layer for SME receivables.** AI prices the risk, Mantle settles the trade, and the model's track record is publicly verifiable — bringing the long tail of B2B invoices on-chain.

> Hackathon build on **Mantle Sepolia** (chain `5003`). Testnet only — no real money, no real PII. Living status in [`STATUS.md`](./STATUS.md); remaining work in [`REMAINING.md`](./REMAINING.md); full spec in [`docs/design.md`](./docs/design.md).

---

## The problem

Small businesses wait 30–90 days to get paid on B2B invoices, and the financing that could bridge that gap doesn't reach them:

- **Banks and TradFi factoring** can't profitably underwrite a $5,000 invoice — the manual cost exceeds the spread, so the long tail is shut out.
- **On-chain RWA factoring** (Centrifuge, Polytrade, Credefi) unlocks crypto capital but still underwrites **off-chain and by hand**, forcing $5M+ pools, weeks of onboarding, and institutional-only issuers.

Nobody combines **AI-native underwriting** (which makes small invoices economical) with **on-chain settlement** (which unlocks global crypto capital and makes the whole thing auditable). That intersection — e.g. a 5-person Mumbai design agency invoicing Google for $12,000 — is where the volume lives and where Receivable plays.

**Thesis:** the bottleneck in on-chain invoice financing is *underwriting*, not tokenization. Tokenization has been solved for years. By moving the underwriting layer on-chain — with a calibrated AI model whose predictions, decisions, and realized outcomes are all auditable — we serve an issuer segment existing players structurally cannot.

---

## What it is

Two user-facing apps over a set of off-chain services and on-chain contracts:

- **Issuers** (SMEs) upload an invoice, get an instant risk-priced offer, post a small reserve, and receive a USDC advance — settled on Mantle.
- **LPs** deposit USDC into a factoring pool to earn short-duration real-world yield, and can **audit the underwriter**: the model version, every invoice's score, and the predicted-vs-actual default track record are all on-chain or reproducible from a committed artifact.

The differentiator is **radical transparency**: the model hash registered on-chain in `ModelRegistry` is byte-identical to the artifact behind the public calibration data — so "the model you're reading is the one underwriting your capital" is literally true and verifiable.

---

## How it works (end-to-end flow)

```
Issuer ──upload PDF──▶ Extraction (Gemini) ──fields+confidence──▶ Issuer reviews
                                                                       │
                                                                  Risk service
                                                            (calibrated PD → grade → price)
                                                                       │
Issuer accepts ──approve USDC reserve──▶ Underwriting Agent ──▶ Verification
                                          (the only on-chain     (entity resolution,
                                           write key)             double-pledge, buyer email)
                                                 │ pass
                                                 ▼
                          InvoiceNFT.mint  +  FactoringPool funds advance ──USDC──▶ Issuer wallet
                                                 │
LPs deposit USDC ──▶ FactoringPool       Lifecycle monitor ──resolves via PaymentOracle──▶ Repaid / Defaulted
                       (NAV, yield/loss)                                                  (updates pool NAV)
```

1. **Extract** — issuer uploads an invoice PDF/image; the extraction service returns structured fields with per-field confidence (optional — the form also accepts manual entry).
2. **Score** — the risk service returns a calibrated probability of default, an A–E grade, and a price (discount/fee, advance amount, first-loss reserve, financing horizon).
3. **Accept & verify** — the issuer approves the USDC reserve to the pool, then the underwriting agent runs server-side verification (entity resolution, on-chain double-pledge check, buyer-confirmation email) and **declines before minting** if it fails.
4. **Tokenize & fund** — on pass, the agent (sole holder of the on-chain write key) mints an `InvoiceNFT` carrying the full underwriting record and funds the advance from the `FactoringPool`.
5. **Earn & resolve** — LPs deposit/withdraw USDC; the lifecycle monitor resolves invoices through the `PaymentOracle` (Repaid/Defaulted), updating pool NAV, realized yield, and realized loss.

All on-chain writes route through the agent. The frontends read from chain and write only via signed API calls — they never hold the agent key.

---

## Components

### Smart contracts — `contracts/` (Solidity 0.8.24, Foundry, OpenZeppelin v5)

| Contract | Role |
|----------|------|
| `InvoiceNFT` | ERC-721 carrying each invoice's underwriting record (face value, advance, reserve, due date, grade, discount, model hash); enforces an anti-**double-pledge** check via a `keccak(payer, invoice#, face)` pledge hash. |
| `FactoringPool` | LP deposits/withdraws (shares ↔ USDC NAV), funds advances, holds grade-scaled **first-loss issuer reserves**, tracks realized yield/loss. Reentrancy-guarded on fund-moving paths; custom errors. |
| `ModelRegistry` | On-chain registry of model versions (sha256 hash, training range, feature-set version, Brier). Every underwriting decision references the version that priced it. |
| `PaymentOracle` | Resolves invoice payment outcomes. **Multisig-gated (MOCK, 1-of-1 in v1)** — see `docs/design.md` §7.2. |
| `IssuerRegistry` | KYB allow-list for issuers. **Built, but the gate is OFF on the live demo** (registry not broadcast) — see Honest limitations. |

`forge test` — 48/48 passing.

### Off-chain services — `backend/` (Python 3.11, FastAPI, `uv`)

| Service | What it does |
|---------|--------------|
| `risk_model/` | Training + calibration pipeline (LightGBM + isotonic calibration + SHAP, seeds=42). Produces the frozen `model_v1.joblib` and `export_calibration.py`, which reproduces the seed-42 holdout and dumps reliability bins / metrics / per-grade default rates (does **not** retrain or change the hash). |
| `risk_service/` | `POST /score` → calibrated PD, A–E grade, price, top-5 SHAP, and the model hash. |
| `extraction_service/` | Vision-LLM invoice extraction via **Gemini 2.5 Flash** (structured output), `POST /extract`, with per-field confidence and anomaly flags. |
| `verification_service/` | Anti-fraud: entity resolution, on-chain double-pledge check, buyer-confirmation email. |
| `underwriting_agent/` | Orchestrates verify → score → mint → fund; holds the **only** on-chain write key. `POST /underwrite/verified`, `/underwrite/from-extraction`. |
| `lifecycle_monitor/` | Continuous operation: synthetic-invoice generation + submit/resolve loops that drive invoices to Repaid/Defaulted via the oracle. |

### Frontends — `frontend/` (Next.js 14 app router, TypeScript strict, Tailwind, wagmi/viem, Privy)

- **`issuer-app/`** (port 3000) — Submit (upload → review → live offer → accept), Funded success (tokenized NFT + tx links), Portfolio.
- **`lp-dashboard/`** (port 3001) — Overview, Pool (deposit/withdraw), Invoices grid, and the **Model performance** page (calibration plot, Brier-over-time, predicted-vs-actual by grade, on-chain version history) — the artifact that justifies the pitch.

Design language: a light "money-green" system (Archivo + JetBrains Mono), white rail for the issuer app, dark-forest rail for the LP "quant terminal."

---

## The AI model (depth, not theater)

- **Data:** HighRadius accounts-receivable, ~40,000 modeled rows. Label: `defaulted = clear_date > due_in_date`; rows with null `clear_date` (open invoices) are dropped and logged — no silent imputation.
- **Model:** LightGBM with monotonic constraints (risk increases with invoice amount and credit period), **isotonic calibration** on a held-out set so a "5%" really defaults ~5% of the time.
- **Quality (calibrated, on the held-out test set):** AUC ≈ 0.91, Brier ≈ 0.072. Grade-level calibration is tight (e.g. grade D predicted 0.4692 vs observed 0.4693).
- **Features (real, invoice-intrinsic only):** invoice amount, credit period (days), posting month/day-of-week, and one-hot payment terms / business code / currency. **No payer entity age, jurisdiction, sector, or issuer history** — those are roadmap, not in the deployed model.
- **Verifiability:** the model artifact is content-hashed (sha256); the hash registered in `ModelRegistry` matches `model_v1_meta.json` and the dashboard's `calibration.json` exactly. The seeds are fixed at 42; any feature/training change invalidates the hash and requires a new registry entry.

---

## Tech stack

- **Contracts:** Solidity 0.8.24+, Foundry, OpenZeppelin v5
- **Backend:** Python 3.11+, FastAPI, `uv`
- **ML:** LightGBM, scikit-learn isotonic calibration, SHAP, joblib
- **Vision-LLM:** Gemini 2.5 Flash (structured output)
- **Frontend:** Next.js 14, TypeScript, Tailwind, wagmi/viem
- **Wallet:** Privy
- **Chain:** Mantle Sepolia · **Stablecoin:** MockUSDC (testnet)

---

## Repo layout

```
contracts/                          Foundry project (src/, test/, script/Deploy.s.sol)
backend/
  risk_model/                       training + calibration export
  risk_service/                     /score
  extraction_service/               /extract (Gemini)
  verification_service/             entity / double-pledge / buyer email
  underwriting_agent/               verify → mint → fund (holds the write key)
  lifecycle_monitor/                synthetic invoices + resolve loops
frontend/
  issuer-app/                       SME app (port 3000)
  lp-dashboard/                     LP app (port 3001)
docs/design.md                      full spec (BUILD vs PITCH tags)
infra/
```

---

## Running it locally

**Prereqs:** `uv` (Python), Node 18+, Foundry. Copy each `.env.example` / `.env.local.example` and fill in: contract addresses (`NEXT_PUBLIC_*`), Mantle RPC + chain id, the agent private key (backend), a Gemini API key (extraction), and a **Privy app id** (frontends).

```bash
# Contracts
cd contracts && forge test                       # 48/48
# (deploy with script/Deploy.s.sol against Mantle Sepolia)

# Backend services (each in its own shell). The agent's /underwrite/verified path
# calls verification (:8003) then risk (:8001), so both must be up before Accept.
cd backend/risk_service         && uv run serve                                       # :8001
cd backend/verification_service && uv run --env-file ../underwriting_agent/.env serve  # :8003  (no own .env; reuse the agent's for chain access)
cd backend/underwriting_agent   && uv run --env-file .env serve                        # :8002  (needs --env-file)
cd backend/extraction_service   && PORT=8004 uv run --env-file .env serve              # :8004  (needs --env-file; 8002 collides with the agent)

# Frontends
cd frontend/issuer-app  && npm run dev          # http://localhost:3000
cd frontend/lp-dashboard && npm run dev          # http://localhost:3001
```

> Services read secrets/addresses straight from the environment (they don't self-load `.env`), so the **agent and extraction service must start with `--env-file .env`** — plain `uv run serve` leaves the agent `degraded` (missing `MANTLE_SEPOLIA_RPC_URL`) and makes extraction crash on boot (`KeyError: 'GEMINI_API_KEY'`). The **verification service has no `.env` of its own** — start it with `--env-file ../underwriting_agent/.env` so its on-chain double-pledge check works (without chain env it still boots but silently treats every invoice as un-pledged). If the agent returns `502 … Connection refused` on Accept, a downstream service (verification `:8003` or risk `:8001`) isn't up. Note several services share the `serve` entry-point name, so `pkill -f serve` kills all of them.

---

## Deployed addresses — Mantle Sepolia (chain `5003`)

| Contract | Address |
|----------|---------|
| InvoiceNFT | `0x74cA2F212e2293e3a97f05f3f1d2B9953F58bf41` |
| ModelRegistry | `0x106d236c80b71e86056a7f3A1A582D13F238f192` |
| PaymentOracle | `0x19e7c6A0e6C27308609D85c754cD8d50997455DD` |
| FactoringPool | `0x00456726c43310AeDBab45444819bbc2662C587c` |
| MockUSDC | `0x2a9327B177408EFe49Df09251a8B46ec1445005e` |

Pool seeded with 2,000,000 mUSDC. Model version 0 registered (hash `a83b90ae…`). Live invoices minted + funded (tokens 0–12), with 6 Repaid + 1 Defaulted resolved by the lifecycle monitor.

---

## Honest limitations (what's real vs. mocked)

Transparency is the pitch, so we're explicit about the seams:

- **Testnet only.** MockUSDC, a throwaway agent key (rotate post-hackathon), no real money or PII.
- **Model features are invoice-intrinsic only** — payer entity age / jurisdiction / sector are **roadmap, not deployed**. UI and writeup are worded to match.
- **`PaymentOracle` is a mock 1-of-1 "multisig"** in v1 (design §7.2).
- **KYB gate is OFF on the live demo** (`IssuerRegistry` deployed in code but not broadcast/wired) — it currently approves everyone with a loud runtime warning.
- **Buyer-confirmation email is informational** in v1 — it's sent but does not yet hold funding.
- **Some LP dashboard panels are illustrative placeholders** (pool NAV-over-time, APY figures, per-card debtor name/sector/net-yield) because there is no backend/on-chain source for them; each is marked `// MOCK:` in code and logs a one-time runtime warning. Calibration, version history, predicted-vs-actual, utilization, pool stats, and allocation-by-grade are **real**.
- **No persistence layer yet** — confirmation tokens are in-memory and the ledger is local JSON.

## Roadmap / not built (narrative-only in this build)

Per `docs/design.md` §9, these are **[PITCH]** (intentionally not coded): SPV / legal entity, real banking-rails integration, secondary market for invoice NFTs, tranching, governance/points token, mobile app, multi-jurisdiction launch, and real KYC/KYB at scale. Near-term **[BUILD]** items (see `REMAINING.md`): turn the KYB gate on, buyer-whitelist contract, behavioral fraud signals, per-invoice SHAP via a persistence layer.

---

*Built for a hackathon. Not audited. Do not use with real funds.*
