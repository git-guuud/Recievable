# Receivable — Remaining Work

_Compiled 2026-05-25 by an auditor pass cross-checking the code, `docs/design.md`, and live on-chain
state against `STATUS.md`. This is the "what's left" list. Flaws/improvements in **already-built** code
live in the `## Audit findings` section of `STATUS.md`; items there that imply new work are cross-linked
below._

Priority key: **P0** = needed for a credible submission/demo · **P1** = strongly wanted · **P2** = roadmap/polish.
Only **[BUILD]** items are in scope; **[PITCH]** items are narrative-only (do not write code without asking).

---

## P0 — submission-blocking

### Demo flow validation (nothing here is click-tested end-to-end in a browser)
- [ ] **Issuer-app full flow in a real browser** against live Mantle Sepolia: connect (Privy) → upload PDF →
      extraction autofill → review → `Accept` (USDC reserve approve) → server-side verify → agent mint+fund →
      portfolio shows the new token. STATUS notes tsc/`next build` are clean but the PDF→prefill→verify→fund
      path was never exercised in-browser.
- [ ] **LP-dashboard full flow in a real browser** via Privy: connect → faucet → deposit → withdraw, confirm
      Pool stats refetch and Invoices/Model pages render live tokens. Only the contract calls were scripted
      with a burner key; Privy browser login was never automated/tested.
- [ ] **Privy appId** configured in both apps' env (currently a placeholder per STATUS).
- [ ] **Stress-test the demo with a fresh wallet** (design §9 Day 20) once both flows pass.
- [ ] Decide & document which RPC the demo uses (public `rpc.sepolia.mantle.xyz` showed read-replica lag that
      already caused two latent bugs — see STATUS lifecycle section).

### Submission artifacts (design §9 Day 19, §10)
- [ ] **Demo video** (~90 s).
- [ ] **Submission writeup** — final answers to Q1/Q2/Q3 (drafts in design §10). **Reconcile Q2 with the real
      model:** do not claim payer entity age / jurisdiction / sector as live model features — they are not in
      the deployed model (see STATUS audit findings). Either soften the language or label them roadmap.
- [ ] **README polish** (root + per-service run instructions; the agent must start with
      `uv run --env-file .env serve`, plain `uv run serve` leaves it degraded).

### Continuous operation (design §9 Day 15–16) — currently incomplete
- [ ] Get to the **25–35 on-chain invoices** target. Only 13 minted / 7 resolved today, via a one-time
      backfill — the 24/7 submit+resolve loop has not actually been left running. Start the scheduler and let
      it accumulate, or backfill more, before recording the final track record screenshot.
- [ ] Clean up **orphaned tokens**: 0/1/4 are stuck Pending (RPC-lag debugging artifacts), 2/3/5 are Funded
      but never resolved. Either resolve them or exclude them from the dashboard so the track record is clean.

---

## P1 — strongly wanted for a defensible pitch

### Turn on the anti-fraud controls the pitch relies on
- [ ] **Deploy `IssuerRegistry` to Mantle Sepolia and flip the KYB gate ON.** Today `ISSUER_REGISTRY_ADDRESS`
      is unset → the §6.2 KYB gate approves everyone. **Cannot just re-run `Deploy.s.sol`** — it now inserts
      IssuerRegistry between ModelRegistry and PaymentOracle, which would change the live PaymentOracle +
      FactoringPool addresses and orphan the 13-token track record. **Write a standalone `DeployIssuerRegistry.s.sol`**
      that deploys only IssuerRegistry (admin + agent), then set the env var in the agent + frontends.
- [ ] **Make the verification double-pledge check fail-closed for the demo.** `is_pledged` currently returns
      "clear" and only warns if chain env is missing — assert the chain env at startup, or treat missing env as
      a hard verification failure, so Layer-3 anti-fraud can't silently no-op.
- [ ] **Decide the buyer-confirmation story.** It currently never gates funding (async by design). Either add a
      "hold until buyer confirms" mode for at least the demo invoice, or state plainly in the writeup that v1
      treats it as informational.

### Day 17 leftovers (KYB + legal)
- [ ] **Issuer-app KYB step** — Sumsub WebSDK embed + `/kyb/start` → `/kyb/status` polling UI (backend +
      contract are done; only the frontend step is missing).
- [ ] **Legal-architecture writeup** (design §7.3) — the [PITCH] half of Day 17, for judge Q&A.

### Missing [BUILD] items from the design
- [ ] **Buyer whitelist contract** (design §7.2 [BUILD], §9 Day 18) — no contract exists. A governance-controlled
      on-chain list of creditworthy buyers, with the agent gating funding on membership. This is the enforcement
      behind the "credit risk is on Microsoft, not the SME" claim.
- [ ] **Behavioral fraud signals** (design §6.1 Layer 4 [BUILD, lightweight]) — implement the two the design
      scopes: invoice-amount anomaly (>3σ vs issuer history) and volume spike (>5× weekly avg). Nothing exists
      today. Lightest home is the agent or verification service.
- [ ] **LP geofencing** (design §7.3 "built v1 — simple country-block in frontend") — not implemented.

---

## P2 — roadmap / polish

### Data & explainability
- [ ] **Persistence layer (Supabase/Postgres).** The stack lists it but nothing uses it. Needed to: (a) store
      extraction inputs + per-invoice top-5 SHAP keyed by tokenId, (b) persist buyer-confirmation tokens
      (currently in-memory, lost on restart), (c) durable ledger.
- [ ] **Per-invoice SHAP in the LP dashboard** — depends on the store above; today only a global SHAP image is
      shown (with an honest in-UI note). Design §5.4/§8.3 wants per-decision SHAP.

### Frontend polish (design §9 Day 19–20)
- [ ] Issuer-app **visual QA pass**: spacing, mobile breakpoints, dark-theme contrast, real-data edge cases
      (long payer names, declined offers, many invoices).
- [ ] Decide whether to adopt **shadcn/ui** (in the locked stack, not installed) vs. keep the current pure-Tailwind layer.

### Robustness / hardening (from STATUS audit findings)
- [ ] **Split the single shared key.** `AGENT_PRIVATE_KEY` is admin + minter + agent + registrar + sole oracle
      signer, used by two processes. Separate agent / admin / oracle-signer keys; raise oracle quorum above
      1-of-1; serialize the shared signer to remove nonce races.
- [ ] **FactoringPool first-depositor inflation attack** — add a virtual-share offset before any real capital.
- [ ] **Pricing vs. settlement recovery mismatch** — discount formula assumes 30% recovery of face; a sampled
      default settles with reserve-only recovery. Reconcile.
- [ ] Cache the InvoiceNFT contract handle in `verification_service/chain.py` (fresh Web3 connection per call today).
- [ ] **Rotate the agent key** post-hackathon — it was pasted in chat and is treated as burned.

### Model (only if Week-1 freeze is intentionally lifted — see CLAUDE.md stop-and-ask #4)
- [ ] Customer-history aggregate features (excluded — would leak under the random split; needs temporal split
      / train-only target encoding). **Any feature/training change invalidates the model hash and requires a
      new ModelRegistry entry — flag explicitly before doing this.**

---

## Explicitly NOT building (design §9 — [PITCH] only, do not code without asking)
Token/governance/points · mobile app · real banking-rails integration (mock oracle stays) · SPV · real
KYC/KYB at scale (Sumsub sandbox only) · multi-jurisdiction launch · secondary market for invoice NFTs ·
tranching.
