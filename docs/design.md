# Receivable — Design Document

**Hackathon:** The Turing Test Hackathon — Phase 2 (AI Awakening)
**Track:** AI × RWA (Exclusively Supported by Mantle Network)
**Path:** B — AI-Driven RWA Application
**Timeline:** 3 weeks
**Status:** Draft v1

---

## 0. How to use this document

The doc has two kinds of content:

- **[BUILD]** — concrete things we ship in 3 weeks. If it's marked BUILD, we write code for it.
- **[PITCH]** — things we *describe* in the submission, demo Q&A, or production architecture but do *not* implement in the hackathon. This is the production story.

If a section has neither tag, it's context.

The goal of separating these is to never spend hackathon hours on something that's only there to make the pitch credible.

---

## 1. One-line pitch

> *Receivable: the on-chain underwriting layer for SME receivables. AI prices the risk, Mantle settles the trade, and the model's track record is publicly verifiable — bringing the next billion invoices on-chain.*

---

## 2. Problem and thesis

### 2.1 The problem

SMEs globally wait 30–90 days for B2B invoice payment. This creates a working-capital gap that constrains growth. Traditional factoring exists but is expensive, slow, and only serves SMEs above a meaningful revenue bar. Banks won't underwrite a $5,000 invoice profitably — the manual cost exceeds the spread.

### 2.2 What's broken about existing solutions

**Off-chain AI-native factoring (Fundbox, Credibly, BlueVine):** AI underwriting works, but capital is captive in TradFi securitization warehouses. Locked to specific geographies (mostly US). No transparency for capital providers. The architecture cannot serve emerging-market SMEs at scale because the funding base doesn't exist there.

**On-chain RWA factoring (Centrifuge, Polytrade, Credefi):** Crypto capital is unlocked, but underwriting is *off-chain and human*. This forces large minimum check sizes, slow onboarding (weeks), and institutional-only issuers. Centrifuge pools are $5M+. Polytrade requires "legal entity in existence for at least 12 months" and an export-business profile.

**The gap:** Nobody combines AI-native underwriting (which makes small invoices economical) with on-chain settlement (which unlocks global crypto capital and creates transparent infrastructure). The intersection is where the long tail lives — and the long tail is where the volume is.

### 2.3 Our thesis

The bottleneck in on-chain invoice financing is **underwriting**, not tokenization. Tokenization has been a solved problem for 5+ years. By moving the underwriting layer on-chain — with a verifiable AI model whose predictions, decisions, and outcomes are all auditable — we unlock an issuer segment that existing players structurally cannot serve.

---

## 3. Target user (v1, deliberately narrow)

**Issuer side:** SME contractors in emerging markets (India / SEA / LatAm / Eastern Europe) who invoice large creditworthy buyers in the US/EU.

Concrete examples:
- A 5-person Mumbai design agency invoicing Google for $12,000
- A Vietnamese contract manufacturer invoicing Walmart for $40,000
- A Polish dev shop invoicing Stripe for $25,000
- A Filipino BPO team invoicing a US listed SaaS company for $18,000

**Why this segment:**
- Long-tail issuers (the wedge against Centrifuge — they're too small for institutional pools)
- Blue-chip payers (the enforcement story — credit risk is on Microsoft, not the SME)
- Cross-border (the working-capital gap is largest here — banks underserve)
- Crypto-friendly demographic (the issuer is comfortable being paid in USDC)

**Capital side:** Stablecoin holders on Mantle seeking short-duration real-world yield, plus mETH stakers wanting to stack RWA yield on top of native LST yield.

---

## 4. Competitive differentiation

This section is critical because judges will ask "how is this different from Centrifuge?"

| Dimension | Centrifuge / Polytrade | Fundbox / Credibly | **Receivable** |
|---|---|---|---|
| Capital source | Crypto | TradFi warehouses | Crypto |
| Underwriting | Off-chain, human | Off-chain, AI | **On-chain, AI** |
| Min check size | $5M+ pools, institutional issuers | $1k–$150k | **$500+ per invoice** |
| Issuer onboarding | Weeks (human KYB + legal opinion) | Days (automated KYB) | **Minutes (automated KYB + AI risk)** |
| Geographic reach | US/EU primarily | US only | **Global, emerging-market-first** |
| LP transparency | Pool-level only | None (TradFi) | **Per-invoice features, model reasoning, calibration curve** |
| Model accountability | N/A (humans) | Proprietary, opaque | **On-chain model registry, signed predictions, public track record** |

**The 30-second answer to "how is this different from Centrifuge?":**

> *"Centrifuge tokenizes invoices but underwrites them off-chain with humans, which is why their pools are institutional-only with $5M minimums. We put the underwriter itself on-chain — an AI model whose version, decisions, and prediction-vs-outcome track record are all verifiable. That cost structure lets us economically serve a $3,000 invoice from a 6-month-old design studio in Bangalore that's invoicing Google. Different segment, different architecture."*

---

## 5. System architecture

### 5.1 High-level flow

```
SME uploads invoice PDF
         ↓
   [Extraction Service]   ← Vision-LLM (Claude/GPT-4V) extracts fields
         ↓
   [Verification Service] ← Entity resolution (OpenCorporates),
                            buyer-side email confirmation,
                            double-pledge check (on-chain registry)
         ↓
   [Risk Service]         ← LightGBM model scores P(default | due date)
                            Outputs: risk grade, discount, SHAP explanation
         ↓
   [Underwriting Agent]   ← Signs decision, references ModelRegistry hash,
                            submits to chain
         ↓
   ┌─────── On Mantle ────────┐
   │  InvoiceNFT minted        │
   │  FactoringPool funds      │
   │  USDC sent to SME wallet  │
   └───────────────────────────┘
         ↓
   [Lifecycle Monitor]    ← Tracks due date, awaits payment oracle
         ↓
   Buyer pays → Oracle marks resolved → LP gets principal + yield
   Buyer doesn't pay → Recourse flow → SME reserve consumed → If gap, default flagged
```

### 5.2 Smart contracts (all on Mantle) [BUILD]

Four contracts. Keep each one minimal — total target ~600 lines of Solidity.

**`InvoiceNFT.sol`** — ERC-721 representing a tokenized receivable.

Metadata fields:
- Issuer address (SME wallet)
- Payer identifier (hashed company ID — preserves privacy, allows registry lookups)
- Face value (USDC, 6 decimals)
- Advance amount (typically 80% of face)
- Reserve amount (typically 10% of face, locked until resolution)
- Due date (unix timestamp)
- Risk grade (enum: A, B, C, D)
- Discount basis points
- IPFS pointer to encrypted invoice docs
- ModelRegistry hash of the model that underwrote it
- Underwriter signature

**`FactoringPool.sol`** — Capital pool that funds approved invoices.

Functions:
- `deposit(uint256 amount)` — LP deposits USDC, receives pool shares
- `withdraw(uint256 shares)` — pro-rata withdrawal (subject to utilization)
- `fundInvoice(uint256 invoiceId)` — agent-authorized; transfers advance to issuer
- `resolveInvoice(uint256 invoiceId, bool paid, uint256 amountReceived)` — oracle-callable; distributes proceeds
- `executeRecourse(uint256 invoiceId)` — pulls from SME reserve on default
- Tracks per-LP shares, total assets, utilization, realized yield

**`ModelRegistry.sol`** — On-chain registry of underwriting model versions.

Each registered version contains:
- Model hash (sha256 of serialized model artifact)
- Training data range
- Feature set version
- Deployer signature
- Deployment timestamp
- Calibration statistics at deploy time (Brier score on holdout)

Every underwriting decision references the model hash that produced it. This is the audit trail that lets LPs verify "the model in production today is the one whose backtest you reviewed."

**`PaymentOracle.sol`** — Marks invoices as paid/defaulted.

For v1: multisig-controlled (admin signs based on observed off-chain payment). This is *clearly labeled* as the v1 trust assumption. Production architecture (see §10) replaces this with banking-rails attestation.

### 5.3 Off-chain services [BUILD]

**Extraction service:** Python/FastAPI. Takes a PDF upload, calls a vision-LLM (Claude 3.5 Sonnet or GPT-4o), returns structured JSON: issuer, payer, amount, currency, due date, invoice number, line items. Validates the schema and flags low-confidence fields for human review (in v1, just rejects them).

**Verification service:** Python/FastAPI. Three checks:
1. OpenCorporates lookup of the payer (returns: incorporation date, jurisdiction, status, recent filings)
2. Email confirmation flow (see §6)
3. Double-pledge registry check (queries InvoiceNFT events for hash(payer + invoice_number))

**Risk service:** Python. LightGBM model + isotonic calibration. Inputs: feature vector built from extraction + verification outputs. Outputs: P(default), risk grade, discount basis points, top-5 SHAP values. The model artifact is hashed and registered in ModelRegistry on every deploy.

**Underwriting agent:** Python service that orchestrates the above and submits the final decision on-chain. Signs the decision with a dedicated agent key. Records the ModelRegistry hash in the on-chain decision.

**Lifecycle monitor:** Scheduled job. Polls for invoices nearing due date, triggers reminder emails to buyers, watches for payment events, calls `resolveInvoice` when payment is confirmed.

### 5.4 Frontends [BUILD]

**Issuer app:** Next.js. Wallet connect (Privy — matches the Mantle/RealClaw stack). Flow: upload PDF → see extracted fields → see offer (discount, advance amount, reserve, expected timeline) → accept → KYB if first time → invoice tokenized → USDC arrives in wallet → portfolio view shows status of all outstanding receivables.

**LP dashboard:** Next.js. Connect wallet → deposit USDC → see pool position, current APY (realized + projected), utilization. Drill-in views:
- Per-invoice card: risk grade, face value, due date, top SHAP features ("Why this score?")
- Model performance page: live calibration plot (predicted vs. actual default rate by risk grade), Brier score over time, model version history
- Pool composition: distribution by risk grade, by sector, by geography

The model performance page is the single most important screenshot in the submission. It's the artifact that justifies the entire pitch.

---

## 6. Fraud prevention (the invoice is real, not double-pledged)

This section answers Problem A: "how do you know the invoice isn't fake?"

### 6.1 Layered defenses

**Layer 1 — Vision-LLM extraction with confidence scoring [BUILD]**

The extraction model returns confidence scores per field. Below threshold → automatic rejection with a "please re-upload" prompt. Catches: blurry scans, fake invoices generated by bad actors who can't be bothered to make them realistic, invoices in unsupported formats.

**Layer 2 — Buyer-side email confirmation [BUILD, partial]**

The single highest-signal anti-fraud mechanism. After extraction, the system sends an email to the buyer's verified business email:

> Subject: Confirmation requested — invoice #INV-2026-0142 for $8,400
>
> Acme Corp,
>
> Your supplier ContractorXYZ has submitted invoice #INV-2026-0142 to Receivable for financing. Please confirm:
> - This invoice is genuine ✓
> - You agree to pay $8,400 on Dec 1, 2026 ✓
> - Payment instructions will route to [designated protocol account] ✓
>
> [Confirm] [Dispute]

For the hackathon: we **build this flow end-to-end with a real email being sent**, but in the demo we use a controlled buyer email (one we own) so we can demonstrate the full loop without fraud risk during judging.

**Production note [PITCH]:** v2 integrates with Plaid/Codat to pull invoices directly from the SME's accounting software (QuickBooks, Xero, Zoho Books). The SME can't fake their own books without tax consequences. This is the gold-standard fraud check and is what Fundbox does.

**Layer 3 — On-chain double-pledge registry [BUILD]**

Before underwriting, the verification service queries InvoiceNFT events for `keccak256(payer_id, invoice_number, amount)`. If a match exists in any pool, the new submission is rejected.

This is published as a public good — we explicitly position it as the **Universal Receivables Registry**. Any other on-chain factoring platform can read it. Any SME trying to double-pledge on us *and* Polytrade gets caught.

This framing matters for BGA (Blockchain for Good Alliance, a judge): we're building infrastructure, not just a product.

**Layer 4 — Behavioral fraud signals [BUILD, lightweight]**

Statistical checks at submission time:
- Invoice amount vs. issuer's historical amounts (>3σ → flag)
- Sudden volume spike (>5x weekly average → flag)
- Related-party patterns (same payer wallet showing up across multiple seemingly-unrelated SMEs)
- Template forensics on the PDF (font consistency, metadata)

For v1 we implement two of these (amount anomaly, volume anomaly). The rest is described as roadmap.

**Layer 5 — Skin in the game (the structural defense) [BUILD]**

This is the most important and the most underrated defense. The advance structure:

- SME gets 80% of face value upfront
- 10% goes into a reserve account locked to the invoice
- 10% is the protocol's fee + LP yield buffer

If the buyer pays, the SME gets the reserve back. If they don't, the reserve absorbs first-loss.

**Why this defeats most fraud:** A fraudulent SME isn't risking nothing. They've put real money in the reserve (or had it withheld from a real previous invoice's reserve release). Their wallet is KYB'd and known. Fraud requires the SME to burn their own capital plus their on-chain reputation — which is now permanent. This collapses fraud economics for all but the most elaborate schemes.

### 6.2 KYB on issuers [BUILD, basic]

Every issuer must complete KYB before their first invoice can be funded. For the hackathon: Sumsub or Persona sandbox (both free for dev). Confirms:
- Business is legally registered (returns incorporation cert)
- UBO check (ultimate beneficial owner)
- Sanctions / PEP screening
- Business email domain matches the business name

This is standard and unremarkable. We include it because production requires it; the demo shows the flow but skips the deep verification.

---

## 7. Default handling and legal enforceability

This section answers Problem B: "what if they don't pay?"

### 7.1 The honest framing

Blockchain does not enforce commercial contracts. A token does not garnish a bank account. When a buyer defaults on an invoice, recovery happens in real-world courts under commercial law. We design *around* this reality, not against it.

### 7.2 Structural defenses (engineered to minimize enforcement need)

**Recourse factoring [BUILD]**

The SME bears the credit risk. If the buyer doesn't pay, the SME is contractually obligated to repay the advance. Lower advertised yield to LPs than non-recourse, but vastly easier enforcement because:
- The SME signed up to our platform voluntarily and completed KYB
- Their wallet, identity, and business are known
- The contract is between us and them, in a jurisdiction we chose
- We never have to chase the buyer in their jurisdiction

**Reserve accounts [BUILD]**

10% of every invoice is held in reserve until resolution. Cumulative reserves from past successful invoices can be cross-collateralized: an SME with 20 successful invoices has built up a substantial buffer that absorbs occasional bad ones. This converts default management from a per-transaction problem into a portfolio-level one.

**Concentrated buyer whitelist (v1) [BUILD]**

v1 only finances invoices where the *buyer* is on a curated whitelist of large creditworthy entities — Fortune 5000-equivalent, listed corporates, governments, top-tier private companies with public credit ratings. The whitelist is on-chain (a governance-controlled list in a separate contract).

This isn't a permanent limit — it's a v1 risk control. By restricting the buyer set, we transform credit risk from "unknown SME's customer" into "the credit risk of Microsoft / Walmart / Stripe / Google paying their bills on time," which is *known and small*.

**Notification factoring [BUILD as design, mock execution]**

Industry-standard: the buyer is formally notified that the receivable has been assigned and must pay into a designated account, not the SME's own bank account.

In our architecture: the designated account is a smart contract address (via a payments processor that converts incoming fiat to USDC). The buyer pays the protocol directly. The SME never touches the funds.

For the hackathon: we mock this with a multisig-controlled oracle that marks invoices paid. **The production architecture (which we describe in the submission) replaces this with**:

[PITCH] A payment service provider partnership (candidates: Bridge, Beam, Conduit) that operates fiat receiving accounts, attests payments on-chain, and is itself the regulated entity handling the money movement. This is well-trodden territory — the rails exist.

### 7.3 Legal architecture [PITCH]

This is the production legal stack. We do not build it in the hackathon; we describe it in the submission and have answers ready for judges.

**The SPV structure**

Every serious RWA play uses this. We follow the standard:

1. A Cayman or Delaware Special Purpose Vehicle is formed.
2. The SPV is the actual legal purchaser of every receivable. Assignment of receivables is executed under standard commercial law (UCC Article 9 in the US, equivalent factoring law in other jurisdictions).
3. The SPV is bankruptcy-remote from the protocol operator.
4. The SPV contracts with a real-world *servicer* (a law firm or specialist agency) that handles collections, disputes, and recovery in each jurisdiction.
5. The on-chain `InvoiceNFT` tokens represent *economic interest* in the SPV, not direct ownership of the underlying receivable. This is a critical distinction: it keeps the tokens out of securities classification trouble in most jurisdictions and lets the SPV handle the messy legal layer.
6. The `FactoringPool` is the on-chain investment vehicle; LPs invest via the pool; the pool's economic claims flow from the SPV.

**Jurisdictional approach**

- **Issuers (SMEs):** v1 launches with issuers in India (factoring is regulated under the Factoring Regulation Act 2011, amended 2021; we'd register as an NBFC-Factor or partner with one). Expansion to Singapore, UAE, Brazil following the same playbook.
- **Buyers (the credit-risk parties):** US and EU only in v1. This is where the legal infrastructure for assignment of receivables is most mature.
- **Capital providers (LPs):** Restricted to non-US persons via on-chain geofencing in v1, to stay clear of US securities concerns. The token represents economic interest in commercial receivables, which is not a security under most analyses, but the conservative path is to exclude US persons until a formal legal opinion clears it.

**Why invoice purchases are not securities**

Standard analysis (US-centric, but similar reasoning applies in most jurisdictions): the *Reves* "family resemblance" test and the *Howey* test both come out the same way — buying a commercial receivable from a business is a *purchase of a commercial claim*, not an investment contract in a common enterprise. The legal infrastructure for this is centuries old. (We have a one-paragraph explanation ready for the submission; we don't claim to *be* a legal opinion.)

**Compliance roadmap**

- KYB on every issuer (sanctions, PEP, UBO) — built v1
- KYC on every LP (basic identity verification, sanctions check) — mocked in v1 demo, production-ready in v2
- Geofencing of LPs by jurisdiction — built v1 (simple country-block in the frontend)
- Reporting infrastructure for tax purposes (1099-equivalent in each jurisdiction) — v2
- Periodic third-party audit of the on-chain portfolio vs. SPV records — v2

### 7.4 What happens when an SME genuinely defaults (the recovery cascade)

[PITCH] Documented in the submission for judges. Order of operations:

1. **Reserve consumption** — the 10% reserve from this invoice is drawn first.
2. **Cross-invoice reserve** — if the SME has reserves locked against other live invoices, those are drawn next (in order of size, until the gap is closed).
3. **Reputation event** — a default event is written to the SME's on-chain reputation record. Their future pricing worsens; eventually they're delisted.
4. **Off-chain recourse** — the SPV's servicer pursues the SME under the recourse agreement in the SME's jurisdiction.
5. **LP loss absorption** — any uncovered gap is borne by the pool, *capped at the worst-tranche LP's pro-rata share*. v2 introduces a junior/senior tranche structure to concentrate first-loss in higher-yielding junior tranches.

For the hackathon, we implement steps 1, 2, 3 on-chain. Steps 4 and 5 are described.

---

## 8. How AI actually works (depth, not theater)

Judges from Mirana, Nansen, Allora will look for real ML. This is the "AI depth" rubric line.

### 8.1 Extraction layer

Vision-LLM (Claude 3.5 Sonnet or GPT-4o via API) with structured output. Prompted to extract:
- Issuer name, address, tax ID
- Buyer name, address, tax ID
- Invoice number
- Issue date, due date
- Total amount, currency
- Line items (description, quantity, unit price)
- Payment terms (NET 30, NET 60, etc.)

Each field has an associated confidence score. The model is prompted to flag any anomalies (e.g., date inconsistencies, mismatched arithmetic). Low-confidence extractions are rejected upfront.

This is the *right* use of an LLM — bounded extraction with structured output. Not "ask GPT for a risk score."

### 8.2 Verification layer

OpenCorporates API (free tier exists; production uses paid tier) returns:
- Incorporation date
- Jurisdiction
- Active status
- Officers and recent filings

Output: a feature vector capturing entity age, jurisdiction risk score, status flags.

### 8.3 Risk model

**Algorithm:** LightGBM with monotonic constraints (e.g., risk should monotonically increase with days-to-maturity, decrease with payer entity age).

**Output:** P(default by due date), expressed as a probability.

**Calibration:** Isotonic regression on a holdout set to ensure predicted probabilities match observed frequencies. A model that says "5%" should default 5% of the time. This is critical; uncalibrated probabilities are useless for pricing.

**Training data:** Public credit-default datasets as a proxy. Candidates ranked by relevance:
1. **HighRadius AR dataset** — real accounts-receivable invoices with payment outcomes (clear date vs. due date). Direct match to invoice factoring economics.
2. **Lending Club dataset** — consumer + small-business loans.
3. **Trade-credit datasets on Kaggle / Mendeley** — direct proxy but smaller.
4. **UCI "default of credit card clients"** — weakest fit but largest sample.

Plan: train on HighRadius AR primary, evaluate on a Kaggle trade-credit set for distribution-shift sanity check. We document this clearly — judges respect honesty about training data limitations.

**Features (target set):**
- Payer entity age (years since incorporation)
- Payer jurisdiction risk (mapped from a scoring table)
- Payer industry sector (one-hot)
- Invoice face value
- Days to maturity
- Issuer history on-platform (count of past invoices, default rate, average size)
- Issuer-payer relationship age (first invoice between this pair? 10th?)
- Macro features (current month, day of week — captures seasonality)

**Explainability:** SHAP values surfaced per-decision in the LP dashboard. "Why did this score B and not A?" answered with a stacked bar chart showing the contribution of each feature.

### 8.4 Pricing

Given P(default) = p and a target IRR for the LP pool of r, the discount d on face value F satisfies:

```
expected_return = (1 - p) * F + p * (recovery_rate * F) - F * (1 - d) = F * (1 - d) * r * (days/365)
```

Solved for d. Tunable parameters: target IRR (set by pool governance), recovery_rate (empirical, starts at a conservative 30%), protocol margin.

### 8.5 Continuous learning [PITCH for v2]

In v2, the model retrains weekly on accumulated invoice outcomes. Each retrain generates a new ModelRegistry entry with full audit trail. v1 deploys a static model and shows the framework for retraining.

---

## 9. What's actually built in 3 weeks — week by week

### Week 1: Foundations and the brain

**Goal at end of week:** Calibration plot exists, contracts deployed on Mantle testnet, one invoice tokenized end-to-end.

- Day 1: Competitive autopsy (Centrifuge docs, Polytrade prospectus). Lock in target user. Pick training dataset.
- Day 2: Train baseline risk model. Hold out 20%. Plot calibration. Iterate until calibration is acceptable on the holdout. If it isn't, switch datasets or simplify features. Do not move on until this works.
- Day 3: Feature engineering pass 2. Add monotonic constraints. Re-validate calibration.
- Day 4: `InvoiceNFT.sol`, `FactoringPool.sol`. Deploy to Mantle testnet. Verify contracts.
- Day 5: `ModelRegistry.sol`, `PaymentOracle.sol`. Register the v1 model hash on-chain.
- Day 6: Underwriting agent service. End-to-end: hand-crafted invoice JSON → model → on-chain decision → NFT mint → pool funding.
- Day 7: Buffer / fixes. End-of-week artifact: a Mantle explorer link showing one invoice tokenized and funded.

### Week 2: Real product surface

**Goal at end of week:** A stranger can land on the site, connect a wallet, upload an invoice, get an offer, see it tokenized. A second stranger can deposit capital and see their position.

- Day 8: Vision-LLM extraction service. Tested on a sample of 10 hand-collected real invoice PDFs (from public templates / Faker-generated).
- Day 9: Verification service. OpenCorporates integration. Email confirmation flow. Double-pledge registry check.
- Day 10–11: Issuer frontend. Wallet connect via Privy. Upload → extract → offer → accept → tokenize → portfolio view.
- Day 12–13: LP dashboard. Deposit / withdraw. Per-invoice cards with SHAP. Model performance page with live calibration plot (this is *the* screenshot).
- Day 14: Synthetic invoice generator. Creates realistic invoice PDFs with parameterized risk profiles. Used to seed continuous activity in Week 3.

### Week 3: Polish, continuous operation, and pitch

**Goal at end of week:** System runs 24/7 on testnet for the final 5 days, accumulating an on-chain track record. Submission ready 48h early.

- Day 15–16: Continuous operation. Cron job submits 3–5 synthetic invoices/day with varying risk. Agent underwrites, funds, simulates payment outcomes (calibrated to model's predictions to avoid embarrassing miscalibration). 25–35 invoices on-chain by submission.
- Day 17: KYB flow with Sumsub sandbox. Legal architecture writeup (the §7.3 content, polished).
- Day 18: SHAP explainability surfaced in LP dashboard. Buyer whitelist contract deployed.
- Day 19: Demo video (90 seconds). Submission writeup. README polish.
- Day 20: Buffer. Stress test the demo flow on the deployed site with a fresh wallet.
- Day 21: Submit 12+ hours before deadline.

### What we explicitly do NOT build

- No token, governance, or points system
- No mobile app
- No real banking-rails integration (mock oracle)
- No SPV (described, not built)
- No real KYC/KYB at scale (sandbox only)
- No multi-jurisdiction launch (one target market for v1)
- No secondary market for invoice NFTs (described as v2)
- No tranching (described as v2)

Each of these would dilute the focus. Each is addressed in the pitch as roadmap.

---

## 10. The submission writeup

The hackathon requires answers to three specific questions. Pre-drafted answers:

### Q1: What type of real-world asset are you bringing on-chain?

Short-duration SME trade receivables — specifically, invoices issued by emerging-market SMEs to large creditworthy buyers in developed markets. This is a ~$3 trillion global market with structural underservice in the long tail, which existing on-chain players (Centrifuge, Polytrade) cannot economically reach because their underwriting is off-chain and human. By moving underwriting on-chain via a verifiable AI model, we collapse the cost structure to serve invoices as small as $500.

### Q2: How does AI play a role?

AI is the underwriting brain, not a decorative layer. The pipeline:

1. **Extraction** — vision-LLM parses invoice PDFs into structured data with per-field confidence scoring.
2. **Verification** — entity resolution via OpenCorporates, buyer-side email confirmation, on-chain double-pledge registry check.
3. **Risk scoring** — calibrated LightGBM model produces probability of payment-by-due-date, with monotonic constraints and isotonic calibration.
4. **Pricing** — analytical formula consumes the calibrated probability and the pool's target IRR to produce a fair discount.
5. **Explainability** — SHAP values surface the top features behind every decision, viewable by LPs.

The model is registered on-chain with a content hash. Every decision references the registered model version. Calibration statistics update live as invoices resolve. The LP dashboard shows the model's track record in real time.

### Q3: How is it realized on Mantle?

Four contracts deployed on Mantle: `InvoiceNFT`, `FactoringPool`, `ModelRegistry`, `PaymentOracle`. Settlement is in USDC on Mantle. The capital pool accepts both USDC and (in v2) mETH, allowing LPs to stack invoice yield on top of native LST yield — a composition unique to Mantle's RWA-friendly architecture. The on-chain double-pledge registry is positioned as public-good infrastructure that any other Mantle (or cross-chain) factoring protocol can read.

---

## 11. Risks and honest mitigations

**Risk: Model calibration looks bad on demo day.**
*Mitigation:* Calibration is Week 1's hard gate. If we can't achieve acceptable calibration on the chosen dataset by end of Day 3, we switch datasets or simplify features. We do not proceed to Week 2 with a broken model.

**Risk: Judges ask "what about Centrifuge?" and we fumble the answer.**
*Mitigation:* Rehearsed 30-second answer in §4. Comparison table memorized.

**Risk: Demo flow breaks during live judging.**
*Mitigation:* Stress-tested on Day 20 with a fresh wallet on the live deployed site. Demo video as backup. Final 48 hours pre-deadline reserved for fixes.

**Risk: A judge from the Mantle legal/compliance side asks a deep regulatory question we can't answer.**
*Mitigation:* §7.3 is written specifically for this. We don't claim to *be* a legal opinion; we claim to *understand* the legal architecture and have spec'd the production version. Honest framing wins these conversations.

**Risk: Scope creep eats Week 3.**
*Mitigation:* §9 lists what we do *not* build. Treat it as a contract with ourselves. If a "wouldn't it be cool if" idea surfaces in Week 2 or 3, it goes into a Roadmap file, not the codebase.

---

## 12. Open questions / decisions to lock down before Day 1

- **Training dataset:** HighRadius AR is the leading candidate, but we need to verify the feature schema can be mapped to our use case. Two hours of due diligence on Day 1.
- **Vision-LLM choice:** Claude 3.5 Sonnet vs. GPT-4o for extraction. Test both on 5 sample invoices Day 1. Pick whichever has better field-level accuracy.
- **Privy vs. other wallet provider:** Privy is mentioned in RealClaw docs and likely the path of least resistance. Confirm Mantle support.
- **Mantle testnet specifics:** Sepolia bridge, USDC testnet contract address, RPC reliability. Set up Day 1.
- **Synthetic invoice generator design:** Realistic distribution of payer types, amounts, and outcomes — needs a design pass before Week 3.

---

## 13. Talking points for the live pitch (memorize)

1. **The problem in one sentence:** Existing on-chain invoice protocols can't serve a $3k invoice from a 6-month-old design studio in Bangalore because their underwriting is off-chain and human.
2. **The wedge:** We put the underwriter itself on-chain — model registry, signed decisions, public track record.
3. **The structural defenses (when asked about fraud/defaults):** Skin-in-the-game reserves, recourse to KYB'd SMEs, blue-chip buyer whitelist, double-pledge registry.
4. **The Centrifuge answer:** Different segment, different architecture. Long-tail issuers, blue-chip payers, on-chain underwriting.
5. **The Mantle answer:** Native settlement, mETH-composable capital pool, on-chain underwriting registry as public-good infrastructure.
6. **The business model:** Protocol takes a spread between SME discount and LP yield. Sustainable from day one. (Mirana cares about this.)

---

*End of design doc v1. Update as decisions are locked down in Days 1–3.*