# Receivable — Project Status

_Last updated: 2026-06-15 (frontend REDESIGN v2 — money-green "Claude Design" handoff ported to both apps;
see the two Frontend sections. Prior auditor pass 2026-05-25: see `## Audit findings` below and `REMAINING.md`.)_

On-chain invoice factoring with AI underwriting on Mantle. Hackathon build, 3-week
timeline (see `docs/design.md` §9). This file tracks what's actually done vs. what's
left. **Update after every significant task.**

## Timeline progress (design.md §9)

| Day | Task | Status |
|-----|------|--------|
| 1 | Pick dataset, lock target user, Mantle setup | partial — dataset locked (HighRadius AR) |
| 2 | Baseline risk model, calibration on holdout | **done** |
| 3 | Feature pass 2, monotonic constraints, re-validate | **done** (folded into the model build) |
| 4 | `InvoiceNFT.sol`, `FactoringPool.sol`, deploy to testnet | **done** — live on Mantle Sepolia |
| 5 | `ModelRegistry.sol`, `PaymentOracle.sol`, register model hash | **done** — deployed + model hash registered on-chain |
| 6 | Underwriting agent service (invoice JSON → model → mint → fund) | **done** — proven e2e on anvil AND live on Mantle Sepolia |
| 7 | Buffer / explorer link artifact | n/a — live testnet invoices already minted+funded |
| 8 | Vision-LLM extraction service | **done** — Gemini 2.5 Flash, `POST /extract` |
| 9 | Verification service | **done** — code complete; live anti-fraud OFF unless chain/API env set (see audit findings) |
| 10–11 | Issuer frontend | built; **not click-tested in a browser**; needs Privy appId |
| 12–13 | LP dashboard | built; read+write paths scripted via cast, **not click-tested via Privy** |
| 14 | Synthetic invoice generator (parameterized risk profiles) | **done** — PDFs + ground-truth manifest, grades verified against live model |
| 15–16 | Continuous operation (submit + resolve loops) | **partial** — code done; only a one-time backfill ran (13 minted / 7 resolved). 24/7 loop not left running; 25–35 target not met |
| 17 | KYB flow (Sumsub sandbox) + legal writeup | **partial** — IssuerRegistry + agent KYB done but **gate OFF on live** (registry not broadcast); frontend + legal writeup deferred |
| 18 | Buyer whitelist contract + SHAP surface | **not started** — no whitelist contract exists |
| 19–21 | Demo video / submission writeup / stress test | **not started** |

## Risk model — `backend/risk_model/` (DONE)

- **Stack:** uv-managed, LightGBM + scikit-learn isotonic calibration + SHAP, seeds=42 everywhere.
- **Dataset:** HighRadius accounts-receivable. After dropping rows with null `clear_date`, the modeled set
  is **40,000 rows** (24k train / 8k val / 8k test — see `model_v1_meta.json`). Label `defaulted = clear_date > due_in_date`;
  null `clear_date` rows (open/incomplete invoices) dropped and logged. No silent imputation — rows
  missing critical fields are dropped with a logged count.
- **Modules:** `data_loader.py` (CSV load + date parsing + labeling), `features.py` (`FeaturePipeline`,
  fit vocab on train only, monotonic on invoice_amount & credit_period_days), `calibrate.py` (isotonic +
  reliability/metrics/plots), `train.py` (orchestration: 60/20/20 stratified split → fit → early stopping
  on val logloss → isotonic on val → test metrics + plots → artifact).
- **Results (calibrated test set):** AUC **0.763**, Brier **0.189**, log-loss 0.561 (per `model_v1_meta.json`).
  Reliability + SHAP plots in `outputs/`.
- **Artifact:** `artifacts/model_v1.joblib`, sha256 **`a83b90ae4482b67352dcc6f07ab790c5da1e8e78727abb27b885bb2814a286c9`**
  (this hash goes into `ModelRegistry` on testnet deploy).
- **Known #1 improvement:** customer-history aggregate features deliberately excluded (leak under random
  split; would need a temporal split / train-only target encoding).

## Deployed addresses — Mantle Sepolia (chain 5003)

Deployed 2026-05-24. Admin/agent = `0xCDa8102a5eD9cbF154295D2ef62ea4AFFF47F134`. **The agent key is a
throwaway testnet key (pasted in chat — treat as burned, rotate post-hackathon).**

| Contract | Address |
|----------|---------|
| InvoiceNFT | `0x74cA2F212e2293e3a97f05f3f1d2B9953F58bf41` |
| ModelRegistry | `0x106d236c80b71e86056a7f3A1A582D13F238f192` |
| PaymentOracle | `0x19e7c6A0e6C27308609D85c754cD8d50997455DD` |
| FactoringPool | `0x00456726c43310AeDBab45444819bbc2662C587c` |
| MockUSDC | `0x2a9327B177408EFe49Df09251a8B46ec1445005e` |

Pool seeded with 2,000,000 mUSDC LP liquidity. Model hash `a83b90ae…` registered (version 0, brier 1890 bps).
Live invoices minted+funded: tokens 0–12. Tokens 6–12 were funded **and resolved** by the Day-15 lifecycle
monitor (2026-05-25): 6 Repaid + 1 Defaulted. Earlier tokens 0,1,4 are orphaned Pending (RPC-lag debugging);
2,3,5 Funded. totalAssets now ~2,043,322 mUSDC (realizedYield 36,505 / realizedLoss 3,183).
Addresses live in `backend/underwriting_agent/.env` and `frontend/issuer-app/.env.local` (both gitignored).

## Contracts — `contracts/` (CODE DONE, 48/48 tests pass)

Solidity 0.8.24, Foundry, OpenZeppelin v5. `forge build` clean; `Deploy.s.sol` simulates end-to-end.
**Five source contracts + MockUSDC.** The original four core contracts (InvoiceNFT, ModelRegistry,
PaymentOracle, FactoringPool) + MockUSDC **are broadcast** to Mantle Sepolia (see addresses above).
**`IssuerRegistry` is NOT broadcast** — and because `Deploy.s.sol` now inserts it *between* ModelRegistry
and PaymentOracle, re-running the script would assign different addresses to PaymentOracle + FactoringPool
than the live ones. Adding IssuerRegistry to the live set therefore needs a **standalone deploy script**,
not a re-run of `Deploy.s.sol` (see REMAINING.md). The KYB gate runs OFF on the live agent until then.

- **`InvoiceNFT.sol`** (9 tests) — ERC721 + AccessControl. `MINTER_ROLE`/`UPDATER_ROLE`. RiskGrade A–D,
  Status Pending→Funded→Repaid|Defaulted (validated transitions). Double-pledge guard via `_pledgedTo`.
- **`FactoringPool.sol`** (11 tests) — AccessControl + ReentrancyGuard + SafeERC20. `AGENT_ROLE`/`RESOLVER_ROLE`.
  ERC-4626-style pro-rata shares. `deposit`/`withdraw`/`fundInvoice`/`resolveInvoice`. Reserve collateral
  absorbs first loss on default. NAV math verified (funding NAV-neutral; repaid → LP yield; default → loss net of reserve).
  MOCK limitation noted: no virtual-share offset (first-depositor inflation attack unmitigated).
- **`ModelRegistry.sol`** (10 tests) — AccessControl, `REGISTRAR_ROLE`. Stores model hash + training range +
  feature-set version + Brier(bps) per version. Unique-hash enforced; admin deactivate; latest-version lookup.
- **`PaymentOracle.sol`** (9 tests) — AccessControl + ReentrancyGuard. N-of-M signer multisig
  (`propose`→`confirm`→`execute`); `execute` calls `pool.resolveInvoice` on quorum. **MOCK (design §7.2):**
  v1 source-of-truth is human signers, not PSP attestation; contract logic is real.
- **`MockUSDC.sol`** — 6-decimal ERC20, open `mint()`, clearly MOCK-commented.
- **`Deploy.s.sol`** — deploys InvoiceNFT → ModelRegistry → PaymentOracle (1-of-1 MOCK multisig) → FactoringPool;
  wires UPDATER_ROLE→pool, RESOLVER_ROLE→oracle, `setFactoringPool`. Auto-deploys MockUSDC if `USDC_ADDRESS` unset.

## Risk service — `backend/risk_service/` (DONE)

FastAPI service that serves the calibrated model. Smoke-tested end-to-end (load + `/health` + `/score`).

- **`schema.py`** — `FeatureVector` (raw invoice fields: amount, baseline/due/posting dates, currency,
  business_code, cust_payment_terms) → `RiskScore` (p_default, risk_grade, discount_bps, advance/reserve, top-5 SHAP, model_hash, financing_days).
- **`predict.py`** — `load_model()` loads the joblib bundle (model + isotonic + FeaturePipeline) and builds a
  SHAP TreeExplainer once; `score()` reconstructs the data_loader's derived columns, calibrates, grades
  (A<0.05/B<0.10/C<0.20/D), prices via §8.4 (face = advance + reserve + discount; reserve = grade-scaled
  first-loss, guaranteeing advance+reserve≤face per InvoiceNFT). Returns sha256 model_hash matching the registry.
- **`main.py`** — `/health` (returns model_hash) + `POST /score`; artifact loaded at startup via lifespan.
- **Wiring:** `risk-model` added as an editable path dependency in `pyproject.toml` so the artifact's pickled
  `FeaturePipeline` class is importable. Pricing knobs `TARGET_IRR` (0.15) / `RECOVERY_RATE` (0.30) env-tunable.

## Underwriting agent — `backend/underwriting_agent/` (DONE, proven e2e)

Orchestrator that turns a structured invoice into an on-chain funded receivable. **All on-chain writes
funnel through here**, signed with `AGENT_PRIVATE_KEY` (design security model).

- **`schema.py`** — `InvoiceInput` (issuer addr, payer name, invoice no., amount, dates, business/terms codes,
  optional ipfs hash) → `UnderwritingResult` (decision, risk summary, token_id, pledge_hash, mint/fund tx hashes).
- **`chain.py`** — web3 v7 wrapper. ABIs read from `contracts/out/`; `get_web3`/`load_contracts`,
  `mint_invoice_nft` (parses `InvoiceMinted` for tokenId), `fund_invoice`, `register_model`. Signs+broadcasts via raw txs.
- **`agent.py`** — `underwrite()`: POST `risk_service /score` → minor-unit conversion (with advance+reserve≤face
  clamp) → compute `payerId=keccak(payer)`, `pledgeHash=keccak(payerId,invoiceNo,faceMinor)` → agent signs decision
  digest → mint → fund. Optional `DECLINE_ABOVE_P` gate (off by default; risk is *priced*, not hidden).
- **`main.py`** — `/health` (chain id + agent addr) + `POST /underwrite` + `POST /underwrite/from-extraction`. Port 8002.
- **`adapter.py`** — maps extraction output (+ issuer wallet) → `InvoiceInput`. Marked defaults for the three fields a raw
  invoice can't supply: `posting_date:=issue_date`, `business_code:="UNKNOWN"` (sentinel → all biz one-hots 0),
  `cust_payment_terms` passed through verbatim (free-text "NET 30" buckets to `__other__` in the model).
- **Pipeline wired (Day 9 join):** `underwrite_from_extraction()` runs extract→verify→underwrite. Honors the extraction
  confidence gate, calls verification `/verify`, gates funding on `passed`, then scores/mints. Returns `PipelineResult`
  (decision + stage + entity context + nested `UnderwritingResult`). **EntityInfo is gate-only — surfaced but never fed to
  the risk model** (trained feature set is invoice-intrinsic; model hash frozen, no retrain). 6 smoke tests pass.
- **Proven end-to-end on a local anvil chain** (no testnet funds): deployed all contracts, seeded LP liquidity +
  issuer reserve, scored → minted tokenId 0 → funded. Verified: status Funded, NFT owned by issuer, issuer
  balance = advance − reserve net, pool NAV-neutral. Also registered the v1 model hash (`a83b90ae…`, brier 1890 bps)
  in ModelRegistry via `register_model`.

## Synthetic invoice generator — `backend/lifecycle_monitor/lifecycle_monitor/synthetic.py` (DONE, Day 14)

Generates realistic invoice **PDFs** with **parameterized risk profiles** + a ground-truth `manifest.json`.
Lives inside `lifecycle_monitor` (where the Week-3 cron will consume it). Adds **reportlab** to that
package's deps. CLI entry point `synth` (`uv run synth ...`). Seeds=42 default.

- **Honest profiles, not forged grades.** Four profiles (`prime`→A, `standard`→C, `subprime`→D,
  `distressed`→D-severe) are parameter distributions over the model's *real* one-hot vocab (payment-terms
  code is the dominant signal; amount + credit-period are the monotone nudges). Each profile was calibrated
  by probing the frozen `model_v1` artifact. The model stays source of truth: `--score` runs every invoice
  through `risk_service /score`, records the **realized** grade, and rejection-samples to hit the target
  (logged fallback if unreachable — never a fake label). All 4 grades are reachable; B is genuinely narrow
  (no B-target profile). A 20-invoice scored batch hit 20/20 target match, spread A:2/C:5/D:13 (skews D,
  honestly matching the 42% base rate).
- **Manifest records are `InvoiceInput`-shaped** so they POST straight to the agent `/underwrite` to seed
  Week-3 activity (the Day-8 extraction service is still a stub; JSON is the ground truth, PDF is the
  human/extraction artifact). Realized block carries p_default/grade/discount_bps/model_hash — the recorded
  hash matches the on-chain ModelRegistry (`a83b90ae…`).
- **PDFs** (reportlab platypus): issuer header + tax ID, BILL TO (real large-buyer payer pool), line-items
  table, totals, terms/due footer. **Line items are derived so arithmetic is exact** (sum == invoice_amount;
  verified 0 mismatches/300) — a real extraction layer flags mismatched arithmetic. Footer marks every doc
  SYNTHETIC. **MOCK** (logged at runtime): SME names / wallet addresses / payer selection are synthetic test
  data; `--issuers` reserved for real test wallets later.
- Run: `cd backend/lifecycle_monitor && uv run synth --count 20 --out ./out --seed 42 [--score] [--profile distressed]`.

## Lifecycle monitor — continuous operation (`backend/lifecycle_monitor/`, Days 15–16) (CODE DONE)

The Week-3 engine that runs the testnet 24/7 and accumulates the on-chain track record the LP Model
page reads (predicted-vs-observed default by grade). Two loops + a backfill, on APScheduler.

- **`monitor.py`** — core logic. `Settings` (pydantic-settings, reuses the agent's chain + addresses).
  `Chain` wrapper with per-signer local nonce tracking (Mantle RPC lag). **Demo issuers**: a deterministic
  set of synthetic SME wallets this process controls (`demo_issuers`, seeded → stable across runs);
  `ensure_issuer_ready` tops up MNT gas, mints the mUSDC float, and grants the pool a standing allowance
  (all idempotent) — needed because `fundInvoice` pulls the reserve *from the issuer*, and the generator's
  random addresses have no key/balance. **`submit_invoices`**: `generate_batch(--score)` → override issuer
  → POST agent `/underwrite` → record in a JSON `Ledger`. **`resolve_due`/`resolve_one`**: sweep ledger for
  invoices past their compressed maturity, sample outcome from the model's calibrated `p_default`
  (deterministic seeded Bernoulli per token), and settle via the oracle (`propose`→`execute`, agent is the
  1-of-1 signer). On a *paid* outcome it mints the face value into the pool first (MOCK: stands in for the
  buyer's out-of-band payment that `FactoringPool.resolveInvoice` assumes is already delivered).
- **`main.py`** — CLI + scheduler. `uv run --env-file .env run [--backfill N] [--no-loop] [--resolve-now]`.
  Submit job every `SUBMIT_INTERVAL_MINUTES` (funds `DAILY_INVOICE_COUNT`/tick), resolve job every
  `RESOLVE_INTERVAL_MINUTES`. **Single-worker executor** so the two jobs never race the shared agent nonce.
- **Honest design choices (both flagged in code/logs as MOCK):** (1) outcomes sampled from the model's own
  `p_default` so observed≈predicted by construction — the point of the exercise, not a cheat (design §9);
  (2) **time is compressed** — real 30–90 day due dates, but invoices resolve `MATURITY_MINUTES` after
  funding so the track record fills within the demo window.
- **Config:** `.env.example` added; `ledger.json` + `synthetic_runs/` gitignored. Added `eth-account` dep.
- **Tested:** unit smoke — imports, ABI loads, deterministic issuers, calibrated sampling (0.5002 @ p=0.5
  over 20k), ledger disk round-trip + grade tally.
- **LIVE e2e PROVEN on Mantle Sepolia (2026-05-25):** backfilled + resolved tokens 6–12 (7 invoices,
  grades A/C/D). Outcomes: 6 Repaid, 1 Defaulted — the default is the grade-D p=0.782 invoice (token 11),
  i.e. the riskiest one, as the model predicts. On-chain track record by grade: A 3/3 repaid, C 2/2 repaid,
  D 2/3 repaid (1 default). Pool moved honestly: realizedYield 36,505 mUSDC, realizedLoss 3,183 mUSDC,
  totalAssets 2,000,000 → 2,043,322. The LP dashboard Model page now reads real predicted-vs-observed data.
- **Two latent bugs found + fixed during the live run (both Mantle RPC quirks under a shared signer key):**
  1. **Shared-key nonce drift.** The monitor and the agent service both sign with `AGENT_PRIVATE_KEY`. The
     agent's `chain.py` cached its nonce locally and only counted its own txs, so the monitor's interleaved
     agent-key txs (gas/USDC mint) left it stale → mint reverted. Fixed `underwriting_agent/chain.py::_send`
     to fetch a fresh `pending` nonce per call and retry on "nonce too low" using the sequencer's reported
     next nonce (same robust pattern the monitor uses). Strictly better than blind local increment.
  2. **Oracle proposal read-lag.** `execute()`'s gas estimation (eth_call) hit a lagging read replica and
     reverted `UnknownProposal` right after `propose()` was mined (same class as the mint→fund lag that
     `wait_for_token` guards). Added `_wait_proposal_visible` to poll before executing; the resolve path now
     persists `proposal_id` + a `pool_funded` flag in the ledger so a retry reuses the proposal and never
     re-proposes or double-mints the buyer payment.
- **Deferred (not this session):** buyer reminder emails (SendGrid dep present but unused — needs mock buyer
  addresses). The old Day-15 stub mentioned `executeRecourse`, but default handling lives inside
  `resolveInvoice`; there is no separate recourse call to make.

## KYB on issuers — Day 17 (CONTRACT + BACKEND DONE; frontend deferred)

Issuer KYB gate (design §6.2): every issuer must clear KYB before any invoice funds.
Real Sumsub **sandbox** integration; on-chain approval is the source of truth.

- **`contracts/src/IssuerRegistry.sol`** (9 tests, suite now 48/48) — AccessControl + `REGISTRAR_ROLE`
  (agent). `Status {None,Pending,Approved,Rejected}` + `applicantIdHash` (keccak of the Sumsub applicant
  id — **no PII on-chain**) + `updatedAt`. `setStatus` (registrar), admin `revoke` (kill-switch →
  Rejected, retains hash), `isApproved`/`getIssuer`/`statusOf` views. Custom errors, events.
  Wired into `Deploy.s.sol` (`IssuerRegistry(deployer, agent)`); deploy sim clean. **Not broadcast** to
  Mantle Sepolia yet — the live agent runs with the gate OFF until it is.
- **Sumsub client lives in `underwriting_agent`** (colocated with the chain writer + gate; no inter-service
  hop — respects "all writes through the agent"). `kyb.py`: HMAC-SHA256 request signing (stdlib, no new
  dep), `create_applicant` (externalUserId = issuer wallet, 409→reuse), `create_access_token` (WebSDK),
  `get_review_status`, `verify_webhook` (X-Payload-Digest, sha1/256/512).
- **The gate** (`agent.py`): `underwrite()` declines (`reason="issuer has not completed KYB"`) unless
  `IssuerRegistry.isApproved(issuer)`. **Gate is opt-in via `ISSUER_REGISTRY_ADDRESS`** — when unset it's
  OFF and every issuer passes, logged as a loud MOCK warning (keeps the pre-KYB live deploy working; the
  registry isn't broadcast yet). `chain.py`: optional IssuerRegistry load + `is_issuer_approved`/
  `issuer_status`/`set_issuer_status`.
- **Endpoints** (`main.py`): `POST /kyb/start` (create applicant + WebSDK token → mark Pending on-chain),
  `GET /kyb/status/{issuer}` (on-chain status + live Sumsub review status), `POST /kyb/webhook` (verify
  digest → GREEN=Approved / else Rejected, persisted on-chain). `.env.example` written (was empty): chain
  vars + `SUMSUB_*`.
- **Smoke-tested:** request HMAC determinism, webhook verify (valid/tampered/wrong-alg), gate-disabled path
  + `set_issuer_status` guard, applicant-id keccak, status enum, schema round-trips, all 6 routes register.
- **Deferred (this session, by scope decision):** (1) issuer-app frontend KYB step + Sumsub WebSDK embed;
  (2) the §7.3 legal-architecture writeup (the other half of Day 17).

## Extraction service — `backend/extraction_service/` (DONE, Day 8)

- **Stack swap:** Vision-LLM moved from Claude 3.5 Sonnet → **Gemini 2.5 Flash** (free tier) to zero out
  API cost. CLAUDE.md + `.env.example` updated. Only OK because demo invoices are synthetic, no real PII.
- **Flow:** `POST /extract` (multipart PDF/image) → Gemini native PDF ingestion (no PDF→image step) →
  structured output via `response_schema = InvoiceExtraction` → per-field confidence + anomaly list.
- **Confidence gate:** rejects when any *core* field (issuer/buyer name, invoice number, due date, total,
  currency) is below `EXTRACTION_CONFIDENCE_THRESHOLD` (default 0.75). Optional fields (addresses, tax IDs,
  payment terms) don't gate — they're legitimately absent on many invoices.
- **Port 8002** (8001 is risk_service). Tests: 4 pass offline, live Gemini test skips without `GEMINI_API_KEY`.
- **Wired:** output now feeds the agent via `underwriting_agent/adapter.py` + `POST /underwrite/from-extraction`.

## Verification service — `backend/verification_service/` (DONE, Day 9)

- **Port 8003.** `POST /verify` runs all three checks (design §5.3, §8.2); also `GET /confirm/{token}`,
  `GET /dispute/{token}`, `GET /health`.
- **1. OpenCorporates lookup** → `EntityInfo` (incorporation date, jurisdiction, status, derived
  `entity_age_years`). Real httpx client gated on `OPENCORPORATES_API_KEY`; MOCK fallback (synthetic
  `Unknown` entity + warning) when unset. NB: OpenCorporates' free tier is gone — live lookups need a paid key.
- **2. Buyer email confirmation** (highest-signal anti-fraud, §6.1 Layer 2): token + SendGrid send,
  gated on `SENDGRID_API_KEY`/`SENDGRID_FROM_EMAIL` (mock-logs the email if unset). Confirm/dispute
  callbacks served by this service; token state is **in-memory** (MOCK — lost on restart; Postgres in prod).
- **3. Double-pledge check** (§6.1 Layer 3): read-only `InvoiceNFT.isPledged`. Pledge hash is derived
  **identically to the agent** (`chain.compute_pledge_hash` mirrors `agent.py`: keccak(string payer) →
  keccak(bytes32, string, uint256 minor-units)) — verified by a regression test. No agent key held here.
- **`passed` aggregation:** hard-fails on double-pledge; fails on a known-Inactive payer. Email confirmation
  is async (buyer clicks later) so it does **not** gate `passed` at /verify time.
- Tests: 5 pass (pledge-hash vector, mock-path verify, confirm/dispute flow, OpenCorporates parsing via
  respx, health). Live OpenCorporates/SendGrid/chain paths exercised only when creds/env are set.
- **Wired:** the agent's `underwrite_from_extraction()` calls `/verify` and gates funding on `passed`. `EntityInfo`
  is surfaced in `PipelineResult` but **gate-only — never fed to the risk model** (feature set is invoice-intrinsic).

## Frontend — issuer-app (`frontend/issuer-app/`) (BUILT + redesigned v2 + live-tested)

Next.js 14 (app router, TS strict). `npm run build` passes clean (4 app routes). **Targets Mantle Sepolia**;
invoice entry is a manual form **with optional PDF autofill** (extraction prefills, the user reviews/edits).

> **REDESIGN v2 — money-green system (2026-06-15).** Ported the "Claude Design" handoff
> (`Receivable.dc.html`) over the prior dark theme. **All backend wiring/handlers untouched; no new deps;**
> `tsc` + `next build` clean. Deviations from the mockup (by intent): kept **Mantle Sepolia** labels (mock said
> "Base"); bound real contract/calibration data instead of the mockup's hardcoded numbers.
> - **Design system** (`tailwind.config.ts` + `globals.css`): light canvas, one money-green primary, warm
>   neutrals, **A–E risk heat scale**; **Archivo + JetBrains Mono via `next/font`**; component classes
>   `.btn-*`/`.card`/`.input`/`.field-label`/`.kpi-*`/`.pill-*`.
> - **App shell:** top NavBar → **left white sidebar rail** (`Sidebar`) + sticky `PageHeader`. New primitives in
>   `components/ui.tsx`: `GradeSquare`, `StatusPill`, `VerifiedCheck`, `Stat`. (Removed `NavBar`/`Logo`/
>   `RiskGradeBadge`/`StatusBadge`.)
> - **Screens:** Submit → live **Offer panel** (grade square, PD gradient bar w/ marker, four key numbers,
>   "you receive today") and the **Funded** success state (confirmation + timeline + **Receivable NFT card** +
>   tx links); **Portfolio** (derived summary stats: advanced-outstanding, in-reserve, next-payout, on-time-rate +
>   receivables table w/ grade chips + status/overdue pills); **Home** (forest hero, live pool stats).
> - **Wiring fix:** added **FACTORING_POOL_ABI** to issuer-app (`abis.ts`/`contracts.ts`) for the header
>   pool-liquidity pill; home no longer imports the (absent) `calibration.json`/missing ABI it referenced before.
> - **MOCK (per no-silent-mocks rule):** Portfolio debtor column shows the on-chain `payerId` hash (no human name
>   on-chain — not fabricated). Offer "locked" countdown dropped (no expiry source). Otherwise issuer screens are
>   fully real-data.

- **Foundation:** `providers.tsx` (Privy + `@privy-io/wagmi` + React Query, defaultChain mantleSepolia),
  real `InvoiceNFT`/ERC20 ABIs in `lib/abis.ts` (generated from `contracts/out/`), `lib/contracts.ts` (addresses
  from `NEXT_PUBLIC_*` env), `lib/api.ts` (risk_service + agent clients), `.env.local.example`. Landing page = Privy connect.
- **Submit (`/submit`):** invoice form → `Get offer` (risk_service `/score`) → offer card → `Accept`:
  issuer approves USDC reserve to the pool (wagmi write, the only chain write the frontend does) then POSTs the
  agent `/underwrite/verified` (**verify → mint + fund**). Per the security model, all mint/fund writes go through the agent.
  - **Optional PDF autofill:** "Upload PDF to autofill" → extraction `/extract` → prefills payer/amount/currency/dates/
    invoice#; low-confidence fields get a "check" highlight, extractor anomalies surface as a banner. `business_code`/
    `posting_date`/payment-terms keep demo defaults (no clean invoice source) for the user to confirm.
  - **Verification gate (server-side):** `Accept` requires a `buyer_email`; the agent runs entity resolution +
    double-pledge + buyer-confirmation email and **declines before minting** if it fails. Result panel shows the stage,
    entity name/status/age, and double-pledge status. EntityInfo is surfaced but **never enters the risk score** (gate-only).
  - Extraction defaults to port 8002 (collides with the agent) — run it on **8004** (`PORT=8004 uv run serve`);
    `NEXT_PUBLIC_EXTRACTION_API_URL` points there. **Not yet click-tested in a browser** (tsc + next build clean only).
- **Portfolio (`/portfolio`):** reads `totalMinted()` + multicalls `getMetadata`, filters to the connected wallet,
  renders a status table (InvoiceNFT isn't enumerable, so this avoids getLogs range limits).
- **Scaffold fix:** Next 14.2 rejects `next.config.ts` → converted to `next.config.mjs`.
- **Browser flow confirmed working** (2026-05-24): connect → faucet → offer → accept → portfolio runs end-to-end
  against live Mantle Sepolia contracts.
- **UI REDESIGN DONE** (2026-05-24): full presentation overhaul — backend wiring/logic untouched, no new deps.
  - **Design system** in `globals.css` + `tailwind.config.ts`: dark fintech theme, semantic color tokens (CSS
    vars), reusable component classes (`.btn-*`, `.card`, `.input`, `.badge`, `.stat-*`), gradient backdrop,
    focus rings, fade-in animation.
  - **Shared components** `src/components/ui.tsx`: sticky `NavBar` (logo + wallet pill + connect/disconnect),
    `Spinner`, `RiskGradeBadge` (A–D color-coded), `StatusBadge`, `Stat`, `HexLink`; plus `src/lib/format.ts`
    (Mantle explorer tx/address/token URLs + hex truncation).
  - **Landing/Submit/Portfolio** rebuilt with the system: hero + how-it-works, two-column submit with sticky
    offer panel + default-probability bar, funded-result card. **Key win: tx hashes and token #s are now
    clickable Mantle explorer links** (were raw monospace strings). Loading/empty/error states throughout.
  - Built with pure Tailwind (no shadcn/ui — avoided adding deps mid-hackathon; the class layer covers it).
  - **Verified:** `tsc --noEmit` clean, `next build` clean (6 routes), dev server 200s on all routes.
- **LIVE-TEST FIXES** (2026-05-24): found + fixed while running the full stack in-browser against Mantle Sepolia.
  - **Missing PostCSS config (the big one):** the scaffold had no `postcss.config.*`, so Next never ran Tailwind —
    `@tailwind` directives shipped raw and every page rendered unstyled ("text + hyperlinks only"). The original
    inline-styled prototype never needed it; the redesign (100% Tailwind classes) exposed the gap. Added
    `postcss.config.mjs` (`tailwindcss` + `autoprefixer`). Confirmed fix: built CSS 3.2 KB → 31 KB, zero raw
    `@tailwind`, utilities + reset present. **Requires a full `next dev` restart + `.next` clear to take effect.**
  - **Accept gated on USDC balance:** `handleAccept` approved the reserve (succeeds at 0 balance) then the agent's
    `transferFrom` reverted `ERC20InsufficientBalance` → opaque 502. Now reads live `balanceOf`, shows the balance
    by the faucet, and swaps Accept for a "Get test USDC" button when balance < reserve; refetches after faucet/fund.
  - **Friendly revert decoder:** `friendlyError()` maps contract custom-error selectors to actionable text —
    `DoublePledge(bytes32,uint256)` (`0x91963c6e`) → "already financed as NFT #N; change payer/invoice#/amount"
    (pledgeHash = keccak(payer, invoice#, face) so identical resubmits collide — *correct* chain behavior, not a bug);
    `ERC20InsufficientBalance` (`0xe450d38c`) → reserve/faucet hint. All handlers route through it.
  - **Error-card layout fix:** long error text in a `<pre>` + grid `min-width:auto` stretched the column. Error now
    renders in a wrapping `<p>` (`whitespace-pre-wrap break-all`); both submit grid columns got `min-w-0`.
  - **Browser-confirmed:** styled UI renders; connect → faucet → offer → accept flow exercised against the live
    agent (hit + handled the balance and double-pledge reverts end-to-end).

## Frontend — lp-dashboard (`frontend/lp-dashboard/`) (BUILT, Days 12–13 + redesigned v2)

Next.js 14 (app router, TS strict). `npm run build` clean (4 app routes), `tsc --noEmit` clean. Runs on
**port 3001**. Targets Mantle Sepolia; `.env.local` reuses the issuer-app addresses + the ModelRegistry address.

> **REDESIGN v2 — money-green system (2026-06-15).** Same design system as issuer-app but with a
> **dark-forest sidebar rail** (investor/quant-terminal feel). All deposit/withdraw/faucet wiring + contract
> reads preserved; `tsc` + `next build` clean. **Did NOT label the pool "senior tranche"** — tranching is
> `[PITCH]` (CLAUDE.md); used neutral Mantle/wallet chips instead.
> - **Overview (`/`):** value-prop strip, KPI row (pool assets, utilization — real; AUC/Brier from
>   `calibration.json`), **allocation-by-grade derived from `useInvoices`**.
> - **Pool (`/pool`):** deposit/withdraw **tabs**, live position (shares→value, pool %), utilization card (real).
> - **Invoices (`/invoices`):** card grid from `useInvoices` (grade, face, maturity, verified badge, grade-filter
>   tabs); per-card **PD derived from the model's per-grade calibration means** (real proxy, not per-invoice).
> - **Model (`/model`) — the hero:** **custom-SVG calibration plot built from real `by_grade` predicted-vs-observed**;
>   **ECE derived** from reliability bins; **Brier-over-time from on-chain ModelRegistry** per-version `brierScoreBps`;
>   predicted-vs-actual table (real); version history (hash/deployed/Brier/active real). Recharts no longer used here.
> - **MOCK inventory** (each carries a `// MOCK:` comment + one-time `console.warn` via `useMockWarning`):
>   Overview **NAV chart**, **Net APY**, **30d delta**; Pool **current/avg APY**, **est-yearly**, **earned-all-time**,
>   **APY breakdown**; sidebar **"earned"**; Invoices per-card **debtor name / sector / net-yield**
>   (deterministic placeholders keyed by tokenId; chain holds only the hashed payer id); Model **AUC vs-prior delta**,
>   version-history **per-version AUC + sample count**. Brier-over-time and version-history fall
>   back to design placeholders **only** when the on-chain registry has <2 / 0 versions (real otherwise).
> - **Honesty fix (2026-06-15)** — resolves audit gap "model uses NONE of §8.3's headline features": the LP
>   **"Why this score?"** cards and Model **"Top features"** panel were relabeled from non-existent features
>   (payer credit, sector, DSO, entity age) to the model's **real** features — invoice amount, credit period,
>   payment terms, business code, posting seasonality (`features.py` / `model_v1_meta.json`). Per-invoice SHAP
>   isn't persisted so the **magnitudes stay illustrative** (directions follow the monotonic priors; the real
>   global SHAP summary is `public/shap.png`). **Q2 of the writeup must still be reconciled the same way.**

### Prior LP build notes (Days 12–13, dark theme — superseded by v2 above)
Tailwind CSS verified compiled (30.8 KB, no raw `@tailwind`).

- **Foundation (ported from issuer-app):** same design system (`globals.css` + `tailwind.config.ts` +
  `postcss.config.mjs`), `providers.tsx` (Privy + `@privy-io/wagmi`), `format.ts` (explorer links + `usdc`/`toMinor`),
  `chains.ts`. **LP-specific NavBar** (`components/ui.tsx`) with Pool/Invoices/Model routes + active-link state.
  `lib/abis.ts` regenerated from `contracts/out/` to add **FACTORING_POOL_ABI + MODEL_REGISTRY_ABI** (issuer-app
  only had InvoiceNFT/ERC20). `lib/useInvoices.ts` shared hook: `totalMinted()` + multicall `getMetadata` → parsed
  `Invoice[]` (used by both Invoices and Model pages). **tsconfig target bumped ES2017→ES2020** for BigInt literals.
- **Landing (`/`):** hero + live pool stats (totalAssets, utilization) + model AUC/Brier from the calibration JSON.
- **Pool (`/pool`):** live stats (totalAssets, available, deployed, utilization, realizedYield/Loss, reserves,
  totalShares) + your-position card (shares→USDC value, pool %, wallet USDC) + **deposit (approve→deposit) and
  withdraw(shares)** as DIRECT LP chain writes (the LP's own funds — not routed through the agent; the agent only
  gates mint/fund). MockUSDC faucet button. Friendly revert decoder.
- **Invoices (`/invoices`):** all underwritten receivables (status ≥ Funded) table — issuer, face, advance,
  discount, due, grade, status, explorer links. **Pool composition by risk grade** (stacked face-value bar +
  per-grade counts). Global SHAP summary image with an **honest note**: per-invoice SHAP needs stored extraction
  inputs (chain holds only the hashed payer ID); risk_service returns top-5 SHAP at underwrite time — wiring the
  extraction store is Day 8–9.
- **Model (`/model`) — THE submission screenshot:** live **Recharts reliability diagram** (calibrated vs
  uncalibrated vs ideal diagonal) from **real holdout bins**; headline Brier/AUC/LogLoss/base-rate; **on-chain
  ModelRegistry version history** (reads `versionCount()` + `getModel(i)`: hash, training range, feature-set ver,
  Brier bps, deployedAt, active); **on-chain track record** (predicted-vs-observed default by grade among resolved
  invoices, accumulates as the lifecycle monitor resolves them — honest empty state until then).
- **Calibration data (honest, real):** new `backend/risk_model/risk_model/export_calibration.py` loads the frozen
  `model_v1.joblib`, reproduces the seed-42 holdout, and dumps reliability bins + metrics + per-grade default rates
  to `outputs/calibration.json`. **Does NOT retrain or change the model hash.** Output committed into the dashboard
  at `src/data/calibration.json`; `shap.png`/`calibration.png` copied to `public/`. Grade calibration is excellent
  (e.g. grade D predicted 0.4692 vs observed 0.4693 on 6,859 invoices). Run: `uv run python -m risk_model.export_calibration`.
- **Run note:** `cd frontend/lp-dashboard && npm run dev` → http://localhost:3001 (issuer-app is on 3000).
- **LIVE-TESTED against Mantle Sepolia (2026-05-24):**
  - **Read paths verified** by running the exact contract calls each page makes via `cast`. Pool: 2,000,000 USDC
    assets / shares, 24 bps utilization, yield/loss 0. ModelRegistry version 0 = hash `a83b90ae…`, Brier 1890 bps,
    range "2019-01..2020-06 HighRadius AR", active — **the on-chain hash matches `calibration.json` exactly**, so
    the "model serving offers is the one you're reading" claim is literally true. InvoiceNFT `totalMinted`=6;
    statuses Pending(0,1,4) + Funded(2,3,5), all grade D (faces 8000/800/8000, ~50% discounts — honest grade-D
    pricing on a 42%-base-rate dataset). Invoices page shows the 3 Funded; track-record shows its empty state (none
    resolved yet).
  - **Write paths verified** with a scripted deposit→withdraw round-trip (burner key; Privy browser login can't be
    automated). `deposit(5000)` → +5,000 USDC assets, +5,000 shares (1:1); `withdraw(5000 shares)` → fully reversed,
    **net USDC delta 0**, pool back to 2,000,000. NAV math + the page's approve→deposit / withdraw calls confirmed.
  - **Bug found + fixed:** deposit reverted `ERC20InsufficientAllowance` on first try — Mantle RPC read-after-write
    lag (same quirk that orphaned tokens 0,1). `handleDeposit` now polls allowance after the approve receipt until it
    reflects before depositing. (NOT yet exercised in a real browser via Privy — only the contract calls were tested.)

## Immediate open items / next candidates

> **Note (2026-05-25 audit):** the canonical, prioritized to-do list now lives in **`REMAINING.md`**.
> The items below are the pre-audit running notes, kept for context.

1. **⚠️ REVISIT UI before submission.** Issuer-app redesign landed + live-tested in-browser (2026-05-24): full
   Tailwind design-system pass, explorer links, badges, responsive layout, balance gating, friendly revert errors.
   Still TODO:
   - Visual QA pass: spacing, mobile breakpoints, dark-theme contrast, real-data edge cases (long payer names,
     declined offers, many invoices).
   - Decide whether to adopt shadcn/ui (in the locked stack but not installed) vs. keep the current Tailwind layer.
   - **Run note:** agent needs its env loaded — start with `uv run --env-file .env serve` (plain `uv run serve`
     leaves it `degraded`: missing `MANTLE_SEPOLIA_RPC_URL`). Both backends share the `serve` entry-point name,
     so a broad `pkill -f serve` kills risk_service + agent together.
2. LP dashboard built (Days 12–13). Remaining polish before submission:
   - **In-browser live test** against Mantle Sepolia: connect → faucet → deposit → withdraw; confirm Pool stats
     refetch and the Invoices/Model pages render with the on-chain tokens (0–2). Not yet click-tested in a browser
     (routes 200 + build/tsc clean only).
   - **Per-invoice SHAP** still global-only (honest note in the UI). To make it per-card, persist the risk_service
     top-5 SHAP at underwrite time (needs the extraction/Supabase store, Day 8–9) and join by tokenId.
   - On-chain track record stays empty until invoices resolve (Repaid/Defaulted) — Week-3 continuous-operation cron.
3. **Day 8–9 join — DONE.** Extraction + verification are wired into the agent (`adapter.py`, `/underwrite/verified`,
   `/underwrite/from-extraction`) and into the issuer-app submit flow (PDF autofill + server-side verification gate).
   Remaining: **click-test the PDF→prefill→verify→fund flow in a browser** against the running services, and decide
   whether to persist extraction inputs in Supabase (would also unlock per-invoice SHAP — see item 2).

## Audit findings — flaws & improvements in what's already built (2026-05-25)

Full auditor pass cross-checking code against STATUS.md, design.md, and live on-chain state (read via
`cast` against `rpc.sepolia.mantle.xyz`). Things still *to do* are in `REMAINING.md`; this section is
defects/risks/improvements in code that already exists. Severity: **[H]** demo-blocking or
correctness/honesty risk, **[M]** worth fixing before submission, **[L]** nice-to-have.

### Verified-good (cross-checked, no action)
- **48/48 Foundry tests pass** (`forge test`); was reported as 39/39 in one header (now fixed).
- **Live on-chain state matches STATUS claims exactly.** `totalMinted=13`; statuses: 0/1/4 Pending, 2/3/5
  Funded, 6/7/8/9/10/12 Repaid, 11 Defaulted (the grade-D p=0.782 invoice — riskiest, as predicted).
  `realizedYield=36,505` mUSDC, `realizedLoss=3,183`, `totalAssets=2,043,322`. ModelRegistry `versionCount=1`,
  hash `a83b90ae…` = `model_v1_meta.json` = `calibration.json`. The "model you read is the one underwriting"
  claim is literally true on-chain.
- **Pool accounting invariant holds on-chain:** `totalAssets == balanceOf(pool) + totalDeployed − totalReserves`
  (2,043,322 = 2,041,768 + 4,914 − 3,360) and `yield − loss == share appreciation` (33,322 ≈ 33,321). No drift.
- **`ledger.json` is consistent with chain** (6 repaid, 1 defaulted) — uses keys `status`/`outcome_paid`,
  not `resolved`/`outcome`.

### Honesty gaps vs. the pitch (the ones a sharp judge could catch) — **[H]**
- **The risk model uses NONE of design §8.3's headline features.** Confirmed: `features.py` has no payer
  entity age, jurisdiction risk, industry sector, issuer history, or issuer-payer relationship age. The model
  is trained purely on invoice-intrinsic HighRadius columns (amount, credit-period, posting month/dow,
  one-hot payment-terms / business-code / currency). The submission writeup (design §8.3, §10 Q2) and any LP
  "Why this score?" copy that lists "payer entity age, jurisdiction, sector" describe features that **do not
  exist in the deployed model**. Verification produces `EntityInfo` but it is explicitly *gate-only, never fed
  to the model*. Either (a) soften the pitch language to match the real feature set, or (b) flag clearly that
  the entity features are roadmap. Do not let the dashboard claim otherwise.
- **Buyer-confirmation email never gates funding.** `underwrite_verified` sends the email but mints+funds
  immediately (`passed` ignores it, by async design). Design §6.1 calls this "the single highest-signal
  anti-fraud mechanism"; in v1 it is informational only — funds leave before any buyer confirms. Honest
  framing needed in the demo, or add a hold-for-confirmation mode.
- **`business_code` is always `UNKNOWN` for any real/extracted invoice** (adapter sentinel → all business
  one-hots 0). The synthetic generator uses real biz codes, so synthetic invoices are *in-distribution* but a
  genuinely uploaded PDF is scored slightly out-of-distribution. Fine for demo; note it.

### Anti-fraud controls that are off or absent on the live demo — **[H]/[M]**
- **[H] KYB gate is OFF in production.** `ISSUER_REGISTRY_ADDRESS` is unset on the live agent, so
  `is_issuer_approved` returns `True` for everyone (loud MOCK warning only). The §6.2 control that the pitch
  leans on is not actually enforced on testnet. Needs IssuerRegistry broadcast + env wired (REMAINING.md).
- **[H] Double-pledge check silently passes when chain env is unset.** `verification_service/chain.py::is_pledged`
  returns `False` (=clear) and only logs a warning if `MANTLE_SEPOLIA_RPC_URL`/`INVOICE_NFT_ADDRESS` are
  missing. If the verification service is started without chain env during a live demo, Layer-3 anti-fraud is a
  no-op. Make this fail-closed for the demo, or assert env at startup.
- **[M] OpenCorporates free tier is gone.** Without a paid `OPENCORPORATES_API_KEY`, entity resolution is a
  MOCK returning `Unknown`, so the "Inactive payer" gate never fires. Entity context in the UI is synthetic.
- **[M] Behavioral fraud signals (design §6.1 Layer 4, tagged [BUILD, lightweight]) are not implemented** —
  no amount-anomaly (>3σ) or volume-spike (>5×) check anywhere. design §9 Day-? scoped two of these.
- **[M] Buyer whitelist contract (design §7.2 [BUILD], §9 Day 18) does not exist.** No `Whitelist.sol`, no
  on-chain creditworthy-buyer gate. The "credit risk is on Microsoft, not the SME" story has no enforcement.
- **[M] LP geofencing (design §7.3 "built v1 — simple country-block in frontend") not implemented.**

### Architecture / robustness — **[M]/[L]**
- **[M] Single shared key = entire blast radius.** `AGENT_PRIVATE_KEY` is admin (DEFAULT_ADMIN_ROLE on every
  contract) + MINTER + AGENT + REGISTRAR + oracle SIGNER, and is used by *two processes* (agent service +
  lifecycle monitor). The N-of-M oracle is 1-of-1 with that same key, so the multisig is decorative in v1.
  Nonce races between the two processes are only mitigated by a 5-try refetch-and-retry loop in both `_send`
  implementations — fragile under load. Improvement: split agent / admin / oracle-signer keys; raise oracle
  quorum; serialize the shared signer.
- **[M] No persistence layer.** Stack lists Postgres/Supabase but nothing uses it. Confirmation tokens are
  **in-memory** (`_CONFIRMATIONS` dict — buyer confirm/dispute links die on restart), the ledger is a local
  JSON, extraction inputs are not stored. This blocks per-invoice SHAP (see below) and makes the demo
  restart-fragile.
- **[M] Per-invoice SHAP not wired.** `risk_service` returns top-5 SHAP per score, but nothing stores it
  keyed by tokenId, so the LP dashboard shows only a global SHAP image (with an honest in-UI note). Design
  §5.4/§8.3 wants per-decision SHAP. Needs the extraction/Supabase store above.
- **[L] FactoringPool first-depositor inflation attack unmitigated** (no virtual-share offset) — already
  flagged in-code as a known v1 limitation. Harden before real capital.
- **[L] Pricing recovery_rate (0.30 of face) ≠ settlement recovery.** On a sampled default the monitor sends
  `amountReceived=0`, so on-chain recovery is reserve-only (e.g. 20% for grade D), not the 30% the discount
  formula assumes. Minor pricing/settlement inconsistency.
- **[L] `verification_service/chain.py::is_pledged` opens a fresh Web3 connection on every call** — per-request
  overhead; cache the contract handle.
- **[L] Ledger cosmetic:** tokens 8 & 9 are `status=repaid` but `pool_funded=None` (the buyer-payment-mint
  flag didn't persist). On-chain accounting is sound regardless (verified), so this is cosmetic — but it means
  the idempotency flag can't be trusted as a record of whether the pool was actually funded for those two.

### Continuous-operation gap — **[M]**
- Design §9 Day 15–16 targets **25–35 invoices on-chain by submission**; only **13 minted, 7 resolved** so
  far (a one-time backfill, not a running loop). Tokens 0/1/4 are orphaned Pending and 2/3/5 are Funded but
  never resolved. The 24/7 cron has not actually been left running. See REMAINING.md.

## Notes

- Git: project is a git repo; Foundry libs vendored as submodules (`.gitmodules`). Significant work is staged
  but **uncommitted** (commit only on explicit request). `STATUS.md` itself is still untracked.
- Two benign `forge-lint` int-cast advisories in `FactoringPool` (USDC-scale, safe — left as-is).
