"use client";

import { usePrivy } from "@privy-io/react-auth";
import { useAccount, usePublicClient, useReadContract, useWriteContract } from "wagmi";
import Link from "next/link";
import { useState } from "react";
import {
  extractInvoice,
  getOffer,
  submitUnderwrite,
  toMinor,
  type InvoiceForm,
  type PipelineResult,
  type RiskScore,
} from "../../lib/api";
import { CONTRACT_ADDRESSES, ERC20_ABI, FACTORING_POOL_ABI } from "../../lib/contracts";
import { GradeSquare, HexLink, PageHeader, Spinner, VerifiedCheck } from "../../components/ui";

// Defaults chosen from the model's training vocabulary so the demo always scores.
const INITIAL: InvoiceForm = {
  payer_name: "ACME Corp",
  invoice_number: "INV-001",
  invoice_amount: 8000,
  invoice_currency: "USD",
  baseline_create_date: "2020-03-02",
  due_date: "2020-04-01",
  posting_date: "2020-03-02",
  business_code: "CA02",
  cust_payment_terms: "CA10",
  buyer_email: "ap@acme-corp.com",
};

// [form key, label, input type, full-width?]
const FIELDS: [keyof InvoiceForm, string, "text" | "number" | "date" | "email", boolean][] = [
  ["payer_name", "Debtor / customer", "text", true],
  ["buyer_email", "Buyer email", "email", true],
  ["invoice_number", "Invoice #", "text", false],
  ["invoice_amount", "Face value (USD)", "number", false],
  ["baseline_create_date", "Issue date", "date", false],
  ["due_date", "Due date", "date", false],
  ["invoice_currency", "Currency", "text", false],
  ["posting_date", "Posting date", "date", false],
  ["business_code", "Business code", "text", false],
  ["cust_payment_terms", "Payment terms", "text", false],
];

const GRADE_DESC: Record<string, string> = {
  A: "Very low risk",
  B: "Low-moderate",
  C: "Moderate",
  D: "Elevated",
  E: "High risk",
};

function compactUsd(v?: bigint): string {
  if (v === undefined) return "—";
  const n = Number(v) / 1e6;
  if (n >= 1e6) return `$${(n / 1e6).toFixed(1)}M`;
  if (n >= 1e3) return `$${(n / 1e3).toFixed(0)}K`;
  return `$${n.toFixed(0)}`;
}

function shortDate(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? "—"
    : d.toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

function daysBetween(a: string, b: string): number | null {
  const d1 = new Date(a).getTime();
  const d2 = new Date(b).getTime();
  if (Number.isNaN(d1) || Number.isNaN(d2)) return null;
  return Math.round((d2 - d1) / 86_400_000);
}

// Turn a raw chain/agent error into something an issuer can act on. The agent
// bubbles contract reverts as opaque 502s carrying the ABI-encoded error data;
// we match the known custom-error selectors and explain them.
function friendlyError(e: unknown): string {
  const raw = String(e);

  // DoublePledge(bytes32 pledgeHash, uint256 existingTokenId)
  const dp = raw.match(/91963c6e[0-9a-f]{64}([0-9a-f]{64})/i);
  if (dp) {
    const tokenId = parseInt(dp[1], 16);
    return `This exact invoice is already financed on-chain as NFT #${tokenId}. The pledge hash is derived from payer + invoice number + face value — change one of those to factor a different receivable.`;
  }

  // ERC20InsufficientBalance(address, uint256 balance, uint256 needed)
  if (/e450d38c/i.test(raw)) {
    return "Insufficient USDC to post the reserve. Use “Get test USDC” above, then accept.";
  }

  return raw;
}

// Surfaces the verification context the agent returns (entity resolution + double-pledge).
// EntityInfo is shown for transparency; it gates funding but never enters the risk score.
function VerificationNote({ result }: { result: PipelineResult }) {
  if (result.entity_name == null && result.double_pledge_clear == null) return null;
  return (
    <div className="mt-4 space-y-1.5 border-t border-line pt-4 text-xs">
      <p className="field-label">Verification</p>
      {result.entity_name && (
        <div className="flex items-center justify-between gap-3">
          <span className="text-faint">Payer</span>
          <span className="text-right text-ink">
            {result.entity_name}
            {result.entity_status ? ` · ${result.entity_status}` : ""}
            {result.entity_is_mock ? " (unverified)" : ""}
          </span>
        </div>
      )}
      {result.entity_age_years != null && (
        <div className="flex items-center justify-between">
          <span className="text-faint">Entity age</span>
          <span className="text-ink">{result.entity_age_years.toFixed(1)} yrs</span>
        </div>
      )}
      {result.double_pledge_clear != null && (
        <div className="flex items-center justify-between">
          <span className="text-faint">Double-pledge</span>
          <span className={result.double_pledge_clear ? "text-green" : "text-[#A6332E]"}>
            {result.double_pledge_clear ? "clear" : "already pledged"}
          </span>
        </div>
      )}
      {result.confirmation_token && (
        <p className="pt-1 text-faint">Buyer confirmation email sent.</p>
      )}
    </div>
  );
}

export default function SubmitPage() {
  const { authenticated, login } = usePrivy();
  const { address } = useAccount();
  const publicClient = usePublicClient();
  const { writeContractAsync } = useWriteContract();

  // Connected wallet's USDC balance — needed to post the reserve collateral.
  const { data: usdcBalanceRaw, refetch: refetchBalance } = useReadContract({
    address: CONTRACT_ADDRESSES.usdc,
    abi: ERC20_ABI,
    functionName: "balanceOf",
    args: address ? [address] : undefined,
    query: { enabled: !!address },
  });
  const usdcBalance = usdcBalanceRaw ? Number(usdcBalanceRaw) / 1e6 : 0;

  // Live pool liquidity for the header pill (the advance is funded by the pool).
  const { data: availableRaw } = useReadContract({
    address: CONTRACT_ADDRESSES.factoringPool,
    abi: FACTORING_POOL_ABI,
    functionName: "availableLiquidity",
  });

  const [form, setForm] = useState<InvoiceForm>(INITIAL);
  const [offer, setOffer] = useState<RiskScore | null>(null);
  const [result, setResult] = useState<PipelineResult | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  // Fields the extractor flagged low-confidence, plus any inconsistencies it noticed.
  const [lowConf, setLowConf] = useState<Set<keyof InvoiceForm>>(new Set());
  const [anomalies, setAnomalies] = useState<string[]>([]);
  // Metadata about an uploaded invoice file, for the "uploaded" step card.
  const [uploaded, setUploaded] = useState<{ name: string; size: number; ms: number } | null>(null);

  function set<K extends keyof InvoiceForm>(key: K, value: InvoiceForm[K]) {
    setForm((f) => ({ ...f, [key]: value }));
    setOffer(null);
    setResult(null);
    setLowConf((prev) => {
      if (!prev.has(key)) return prev;
      const next = new Set(prev);
      next.delete(key); // user edited it — clear the "check this" flag
      return next;
    });
  }

  // Optional: extract a PDF/image into the form. Pure prefill — the user reviews and
  // edits before submitting. business_code / posting_date / payment-terms have no
  // clean invoice source, so the user confirms those.
  async function handleExtract(file: File) {
    setError(null);
    setBusy("Reading invoice…");
    const t0 = performance.now();
    try {
      const r = await extractInvoice(file);
      setForm((f) => ({ ...f, ...r.prefill }));
      setLowConf(new Set(r.lowConfidenceKeys));
      setAnomalies(r.anomalies);
      setOffer(null);
      setResult(null);
      setUploaded({ name: file.name, size: file.size, ms: performance.now() - t0 });
      if (r.rejected) {
        setError(
          `Low extraction confidence${r.rejectionReason ? `: ${r.rejectionReason}` : ""}. ` +
            "Review the highlighted fields before submitting."
        );
      }
    } catch (e) {
      setError(friendlyError(e));
    } finally {
      setBusy(null);
    }
  }

  async function handleOffer() {
    setError(null);
    setBusy("Scoring…");
    try {
      setOffer(await getOffer(form));
    } catch (e) {
      setError(friendlyError(e));
    } finally {
      setBusy(null);
    }
  }

  // Test-only: MockUSDC has an open mint, so a fresh wallet can fund its reserve.
  async function handleFaucet() {
    if (!address || !publicClient) return;
    setError(null);
    setBusy("Minting test USDC…");
    try {
      const hash = await writeContractAsync({
        address: CONTRACT_ADDRESSES.usdc,
        abi: ERC20_ABI,
        functionName: "mint",
        args: [address, toMinor(10000)],
      });
      await publicClient.waitForTransactionReceipt({ hash });
      await refetchBalance();
    } catch (e) {
      setError(friendlyError(e));
    } finally {
      setBusy(null);
    }
  }

  async function handleAccept() {
    if (!offer || !address || !publicClient) return;
    setError(null);
    // Verification emails the buyer a confirmation request, so the address is required.
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(form.buyer_email)) {
      setError("Enter the buyer's email — we send them a confirmation request as part of verification.");
      return;
    }
    // Guard: the agent's reserve transferFrom reverts if the wallet can't cover it.
    if (usdcBalance < offer.reserve_amount) {
      setError(
        `Insufficient USDC: this offer needs a ${offer.reserve_amount.toLocaleString()} USDC reserve, ` +
          `but your wallet holds ${usdcBalance.toLocaleString()}. Use “Get test USDC” above, then accept.`
      );
      return;
    }
    try {
      // 1. Issuer posts the reserve collateral: approve the pool to pull it.
      setBusy("Approving USDC reserve…");
      const hash = await writeContractAsync({
        address: CONTRACT_ADDRESSES.usdc,
        abi: ERC20_ABI,
        functionName: "approve",
        args: [CONTRACT_ADDRESSES.factoringPool, toMinor(offer.reserve_amount)],
      });
      await publicClient.waitForTransactionReceipt({ hash });

      // 2. Agent signs, mints the NFT, and funds the advance.
      setBusy("Tokenizing & funding…");
      setResult(await submitUnderwrite(form, address));
      await refetchBalance();
    } catch (e) {
      setError(friendlyError(e));
    } finally {
      setBusy(null);
    }
  }

  if (!authenticated) {
    return (
      <>
        <PageHeader title="New advance" subtitle="Upload an invoice, review the details, and accept your offer." />
        <div className="flex flex-1 items-center justify-center p-8">
          <div className="card max-w-md text-center">
            <h2 className="text-lg font-extrabold text-ink">Connect your wallet</h2>
            <p className="mt-2 text-sm text-muted">
              You need a connected wallet to submit an invoice and receive an advance.
            </p>
            <button onClick={login} className="btn-primary mx-auto mt-6">
              Connect wallet
            </button>
          </div>
        </div>
      </>
    );
  }

  const funded = result?.decision === "funded" && result.underwriting;
  const declined = result && result.decision === "declined";

  return (
    <>
      <PageHeader
        title="New advance"
        subtitle="Upload an invoice, review the details, and accept your offer."
        right={
          <>
            <span className="pill-onchain">
              <span className="h-[7px] w-[7px] animate-rcv-pulse rounded-full bg-verify" />
              POOL LIQUIDITY · {compactUsd(availableRaw as bigint | undefined)} FREE
            </span>
            <button onClick={handleFaucet} disabled={!!busy} className="btn-secondary btn-sm">
              Get test USDC
            </button>
          </>
        }
      />

      {funded ? (
        <FundedView result={result!} form={form} />
      ) : (
        <div className="flex-1 animate-fade-in-up bg-canvas2 p-8">
          <div className="flex flex-wrap gap-6 lg:flex-nowrap">
            {/* form column */}
            <div className="flex min-w-0 flex-1 flex-col gap-[18px]">
              {/* step 1 — upload */}
              <div className="card">
                <div className="mb-3.5 flex items-center gap-2.5">
                  <StepNo n={1} done={!!uploaded} />
                  <span className="text-sm font-bold text-ink">
                    {uploaded ? "Invoice uploaded" : "Upload an invoice"}
                  </span>
                  {uploaded && (
                    <span className="ml-auto font-mono text-[11px] font-semibold text-green">
                      ✓ AUTOFILLED
                    </span>
                  )}
                </div>
                {uploaded ? (
                  <div className="flex items-center gap-3.5 rounded-[11px] border border-line bg-canvas2 px-3.5 py-3">
                    <div className="h-[52px] w-[42px] shrink-0 rounded-md border border-line-strong [background:repeating-linear-gradient(135deg,#E1E5DD,#E1E5DD_4px,#EDEFEA_4px,#EDEFEA_8px)]" />
                    <div className="min-w-0 flex-1">
                      <div className="truncate font-mono text-[13.5px] font-semibold text-ink">{uploaded.name}</div>
                      <div className="mt-0.5 text-[11.5px] text-faint">
                        {(uploaded.size / 1024).toFixed(0)} KB · parsed in {(uploaded.ms / 1000).toFixed(1)}s
                      </div>
                    </div>
                    <label className="btn-secondary btn-sm cursor-pointer">
                      Replace
                      <input type="file" accept="application/pdf,image/*" className="hidden" disabled={!!busy}
                        onChange={(e) => { const f = e.target.files?.[0]; if (f) handleExtract(f); e.target.value = ""; }} />
                    </label>
                  </div>
                ) : (
                  <label className="flex cursor-pointer flex-col items-center justify-center gap-2 rounded-[11px] border border-dashed border-line-strong bg-canvas2 px-4 py-7 text-center transition-colors hover:border-green/50">
                    {busy === "Reading invoice…" ? (
                      <span className="flex items-center gap-2 text-sm text-muted"><Spinner /> Reading…</span>
                    ) : (
                      <>
                        <span className="text-sm font-semibold text-ink">Drop a PDF to autofill</span>
                        <span className="text-[12px] text-faint">or fill the fields below manually</span>
                      </>
                    )}
                    <input type="file" accept="application/pdf,image/*" className="hidden" disabled={!!busy}
                      onChange={(e) => { const f = e.target.files?.[0]; if (f) handleExtract(f); e.target.value = ""; }} />
                  </label>
                )}
              </div>

              {/* step 2 — review */}
              <div className="card">
                <div className="mb-[18px] flex items-center gap-2.5">
                  <StepNo n={2} />
                  <span className="text-sm font-bold text-ink">Review details</span>
                </div>
                <div className="grid grid-cols-1 gap-x-[18px] gap-y-4 sm:grid-cols-2">
                  {FIELDS.map(([key, label, type, full]) => {
                    const flagged = lowConf.has(key);
                    const isDue = key === "due_date";
                    const dueDays = isDue ? daysBetween(form.baseline_create_date, form.due_date) : null;
                    return (
                      <label key={key} className={`flex flex-col gap-[7px] ${full ? "sm:col-span-2" : ""}`}>
                        <span className="field-label">
                          {label}
                          {flagged && (
                            <span className="ml-2 text-[10px] font-semibold uppercase text-[#C9952B]">check</span>
                          )}
                        </span>
                        <div className="relative">
                          <input
                            type={type}
                            value={String(form[key])}
                            onChange={(e) =>
                              set(key, (type === "number" ? Number(e.target.value) : e.target.value) as never)
                            }
                            className={`${type === "text" ? "input" : "input-mono"} ${
                              flagged ? "border-[#C9952B]/60 ring-[3px] ring-[#C9952B]/20" : ""
                            } ${isDue && dueDays != null ? "pr-20" : ""}`}
                          />
                          {isDue && dueDays != null && (
                            <span className="absolute right-3 top-1/2 -translate-y-1/2 font-mono text-[10.5px] font-semibold text-green">
                              {dueDays} DAYS
                            </span>
                          )}
                        </div>
                      </label>
                    );
                  })}
                </div>

                {anomalies.length > 0 && (
                  <div className="mt-4 flex items-start gap-2.5 rounded-[9px] border border-[#EDE2C2] bg-[#FBF6E8] px-3.5 py-2.5 text-xs leading-relaxed text-[#8A6A12]">
                    <svg width="15" height="15" viewBox="0 0 24 24" fill="none" className="mt-0.5 shrink-0">
                      <path d="M12 8v5M12 16.5v.5" stroke="#C9952B" strokeWidth="2" strokeLinecap="round" />
                      <circle cx="12" cy="12" r="9" stroke="#C9952B" strokeWidth="1.6" />
                    </svg>
                    <div>
                      <p className="font-semibold">Extractor flagged {anomalies.length} anomaly(ies):</p>
                      <ul className="mt-1 list-inside list-disc space-y-0.5">
                        {anomalies.map((a, i) => <li key={i}>{a}</li>)}
                      </ul>
                    </div>
                  </div>
                )}

                <div className="mt-5 flex items-center gap-3">
                  <button onClick={handleOffer} disabled={!!busy} className="btn-primary">
                    {busy === "Scoring…" ? <><Spinner /> Scoring</> : "Get an offer"}
                  </button>
                  {busy && busy !== "Scoring…" && (
                    <span className="inline-flex items-center gap-2 text-sm text-muted"><Spinner /> {busy}</span>
                  )}
                </div>

                {error && (
                  <p className="mt-4 whitespace-pre-wrap break-words rounded-[9px] border border-[#E7C7C4] bg-[#F7E6E4] px-3.5 py-2.5 text-xs leading-relaxed text-[#A6332E]">
                    {error}
                  </p>
                )}
              </div>
            </div>

            {/* offer panel */}
            <div className="w-full shrink-0 lg:sticky lg:top-24 lg:w-[392px] lg:self-start">
              {declined ? (
                <DeclinedCard result={result!} />
              ) : offer ? (
                <OfferPanel
                  offer={offer}
                  form={form}
                  address={address}
                  usdcBalance={usdcBalance}
                  busy={busy}
                  onAccept={handleAccept}
                  onFaucet={handleFaucet}
                />
              ) : (
                <div className="flex min-h-[300px] flex-col items-center justify-center rounded-[16px] border border-dashed border-line-strong bg-white/50 p-8 text-center">
                  <div className="flex h-12 w-12 items-center justify-center rounded-full border border-line bg-canvas2 text-faint">
                    <svg className="h-5 w-5" viewBox="0 0 24 24" fill="none" aria-hidden>
                      <path d="M12 1v22M17 5H9.5a3.5 3.5 0 100 7h5a3.5 3.5 0 110 7H6" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
                    </svg>
                  </div>
                  <p className="mt-4 text-sm text-muted">Your risk-priced offer appears here once the invoice is scored.</p>
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </>
  );
}

/* ----------------------------------------------------------------- pieces -- */

function StepNo({ n, done }: { n: number; done?: boolean }) {
  return (
    <span className="flex h-[22px] w-[22px] items-center justify-center rounded-full bg-green text-xs font-bold text-white">
      {done ? "✓" : n}
    </span>
  );
}

function OfferPanel({
  offer,
  form,
  address,
  usdcBalance,
  busy,
  onAccept,
  onFaucet,
}: {
  offer: RiskScore;
  form: InvoiceForm;
  address?: string;
  usdcBalance: number;
  busy: string | null;
  onAccept: () => void;
  onFaucet: () => void;
}) {
  const pd = offer.p_default;
  const markerLeft = Math.min(100, Math.max(2, (pd * 100) / 20 * 100));
  const feeUsd = (form.invoice_amount * offer.discount_bps) / 10000;
  const advancePct = form.invoice_amount > 0 ? (offer.advance_amount / form.invoice_amount) * 100 : 0;
  const needFaucet = usdcBalance < offer.reserve_amount;

  return (
    <div className="animate-fade-in-up overflow-hidden rounded-[16px] border border-line-strong bg-white shadow-raise">
      <div className="flex items-center justify-between bg-green-forest px-[22px] py-[18px] text-[#EAF1EA]">
        <div>
          <div className="font-mono text-[12px] tracking-[0.04em] text-[#9BC2AC]">YOUR OFFER</div>
          <div className="mt-0.5 text-base font-bold">Ready to fund</div>
        </div>
        <span className="inline-flex items-center gap-1.5 rounded-full border border-[#7FB79C]/30 bg-[#7FB79C]/15 px-2.5 py-1.5 font-mono text-[10.5px] font-semibold text-[#9FD9BB]">
          <VerifiedCheck size={12} fill="#5FB985" />
          MODEL {offer.model_hash.slice(0, 6)}…{offer.model_hash.slice(-4)}
        </span>
      </div>

      <div className="p-[22px]">
        <div className="mb-[18px] flex items-center gap-3.5">
          <GradeSquare grade={offer.risk_grade} size={58} />
          <div>
            <div className="text-[13px] font-semibold text-muted">
              Risk grade {offer.risk_grade} · {GRADE_DESC[offer.risk_grade] ?? "—"}
            </div>
            <div className="mt-0.5 text-xs text-faint">
              Default probability{" "}
              <span className="font-mono font-semibold text-ink">{(pd * 100).toFixed(1)}%</span> over{" "}
              {offer.financing_days} days
            </div>
          </div>
        </div>

        {/* PD gradient bar */}
        <div className="mb-[22px]">
          <div className="relative h-2.5 rounded-md [background:linear-gradient(90deg,#1E8E5A,#84A12F_28%,#C9952B_55%,#D2702E_78%,#C13B36)]">
            <div
              className="absolute -top-[5px] h-5 w-1 rounded-[3px] bg-ink shadow-[0_0_0_3px_#fff]"
              style={{ left: `${markerLeft}%` }}
            />
          </div>
          <div className="mt-[7px] flex justify-between font-mono text-[9.5px] text-faintest">
            <span>0%</span>
            <span>SAFER ← PD → RISKIER</span>
            <span>20%+</span>
          </div>
        </div>

        {/* four key numbers */}
        <div className="mb-[18px] grid grid-cols-2 gap-px overflow-hidden rounded-[12px] border border-line bg-line">
          <KeyNum label="ADVANCE AMOUNT" value={`$${offer.advance_amount.toLocaleString()}`} sub={`${advancePct.toFixed(0)}% of face`} accent />
          <KeyNum label="RESERVE HELD" value={`$${offer.reserve_amount.toLocaleString()}`} sub="released at repayment" />
          <KeyNum label="DISCOUNT / FEE" value={`$${feeUsd.toLocaleString(undefined, { maximumFractionDigits: 0 })}`} sub={`${(offer.discount_bps / 100).toFixed(2)}% · all-in`} />
          <KeyNum label="DAYS TO MATURITY" value={String(offer.financing_days)} sub={`due ${shortDate(form.due_date)}`} />
        </div>

        {/* you receive today */}
        <div className="mb-4 flex items-center justify-between rounded-[12px] border border-[#CFE6DA] bg-[#EAF4EE] px-4 py-[15px]">
          <div>
            <div className="text-xs font-semibold text-muted">You receive today</div>
            <div className="mt-0.5 font-mono text-[10.5px] text-faint">
              to {address ? `${address.slice(0, 6)}…${address.slice(-4)}` : "—"} · ~30s
            </div>
          </div>
          <div className="font-mono text-[26px] font-bold text-green-deep">${offer.advance_amount.toLocaleString()}</div>
        </div>

        {needFaucet ? (
          <button onClick={onFaucet} disabled={!!busy} className="btn-secondary w-full">
            {busy === "Minting test USDC…" ? <><Spinner /> Minting…</> : `Get test USDC — need $${offer.reserve_amount.toLocaleString()} reserve`}
          </button>
        ) : (
          <button onClick={onAccept} disabled={!!busy} className="btn-primary w-full !py-3.5 text-[15px]">
            {busy ? <><Spinner /> {busy}</> : "Accept offer & get funded"}
          </button>
        )}
        <div className="mt-2.5 text-center font-mono text-[11px] text-faintest">
          You post a ${offer.reserve_amount.toLocaleString()} reserve · USDC on Mantle Sepolia
        </div>
      </div>
    </div>
  );
}

function KeyNum({ label, value, sub, accent }: { label: string; value: string; sub: string; accent?: boolean }) {
  return (
    <div className="bg-white px-4 py-[15px]">
      <div className="kpi-label">{label}</div>
      <div className={`mt-1.5 font-mono text-xl font-semibold ${accent ? "text-green" : "text-ink"}`}>{value}</div>
      <div className="mt-0.5 text-[10.5px] text-faintest">{sub}</div>
    </div>
  );
}

function DeclinedCard({ result }: { result: PipelineResult }) {
  return (
    <div className="card animate-fade-in-up">
      <h2 className="text-base font-bold text-[#A6332E]">Declined</h2>
      <p className="mt-0.5 font-mono text-[11px] uppercase tracking-wide text-faint">at {result.stage}</p>
      <p className="mt-2 text-sm text-muted">{result.reason}</p>
      <VerificationNote result={result} />
    </div>
  );
}

/* ------------------------------------------------------- Issuer-02 funded -- */

function FundedView({ result, form }: { result: PipelineResult; form: InvoiceForm }) {
  const u = result.underwriting!;
  return (
    <div className="flex flex-1 animate-fade-in-up items-center justify-center bg-canvas2 p-8">
      <div className="flex max-w-4xl flex-wrap items-stretch gap-8 lg:flex-nowrap">
        {/* left: confirmation */}
        <div className="flex flex-1 flex-col justify-center">
          <div className="mb-5 flex h-14 w-14 items-center justify-center rounded-[16px] border border-[#CFE6DA] bg-[#EAF4EE]">
            <VerifiedCheck size={30} fill="#1E7A52" />
          </div>
          <div className="font-mono text-[13px] font-bold tracking-[0.04em] text-green">FUNDED</div>
          <h2 className="mt-1.5 text-[34px] font-extrabold leading-[1.05] tracking-tight text-ink">
            ${u.advance_amount.toLocaleString()} is on its
            <br />
            way to your wallet.
          </h2>
          <p className="mt-3.5 max-w-sm text-[14.5px] leading-relaxed text-muted">
            Invoice {form.invoice_number} has been tokenized and added to the pool. Your reserve of $
            {u.reserve_amount.toLocaleString()} unlocks when {form.payer_name} pays.
          </p>

          {/* timeline */}
          <div className="mt-6 flex flex-col">
            <TimelineRow done first>
              <div className="text-[13px] font-semibold text-ink">Advance sent · ${u.advance_amount.toLocaleString()}</div>
              <div className="font-mono text-[11.5px] text-faint">Just now</div>
            </TimelineRow>
            <TimelineRow>
              <div className="text-[13px] font-semibold text-muted">{form.payer_name} pays invoice</div>
              <div className="font-mono text-[11.5px] text-faint">Expected {shortDate(form.due_date)}</div>
            </TimelineRow>
            <TimelineRow last>
              <div className="text-[13px] font-semibold text-muted">Reserve released · ${u.reserve_amount.toLocaleString()}</div>
              <div className="font-mono text-[11.5px] text-faint">net of fee, to your wallet</div>
            </TimelineRow>
          </div>
        </div>

        {/* right: NFT card + tx links */}
        <div className="flex w-full shrink-0 flex-col gap-3.5 lg:w-80">
          <div className="overflow-hidden rounded-[18px] border border-line-strong shadow-raise">
            <div className="relative h-44 overflow-hidden bg-green-forest [background-image:radial-gradient(120%_130%_at_100%_0%,#1B5C42,#0E3826_60%,#082218)] p-5 text-[#EAF1EA]">
              <div className="absolute inset-0 [background-image:linear-gradient(rgba(255,255,255,.05)_1px,transparent_1px),linear-gradient(90deg,rgba(255,255,255,.05)_1px,transparent_1px)] [background-size:26px_26px]" />
              <div className="relative flex items-start justify-between">
                <div>
                  <div className="font-mono text-[10.5px] tracking-[0.04em] text-[#9BC2AC]">RECEIVABLE NFT</div>
                  <div className="mt-1.5 font-mono text-[22px] font-semibold">#{u.token_id}</div>
                </div>
                <GradeSquare grade={u.risk_grade} size={42} />
              </div>
              <div className="relative mt-8 flex gap-6">
                <NftStat label="FACE" value={`$${form.invoice_amount.toLocaleString()}`} />
                <NftStat label="MATURES" value={shortDate(form.due_date)} />
                <NftStat label="PD" value={`${(u.p_default * 100).toFixed(1)}%`} />
              </div>
            </div>
            <div className="bg-white px-[18px] py-3.5">
              <Row k="DEBTOR" v={form.payer_name} />
              <Row k="OWNER" v={`Pool ${CONTRACT_ADDRESSES.factoringPool.slice(0, 4)}…${CONTRACT_ADDRESSES.factoringPool.slice(-2)}`} mono />
            </div>
          </div>

          {/* tx links */}
          <div className="rounded-[14px] border border-line bg-white p-1.5">
            <TxRow label="Advance transfer" dot="#1E7A52" hash={u.fund_tx} />
            <div className="mx-3 h-px bg-line" />
            <TxRow label="NFT mint" dot="#84A12F" hash={u.mint_tx} />
          </div>

          {result.entity_name != null || result.double_pledge_clear != null ? (
            <div className="card !p-4">
              <VerificationNote result={result} />
            </div>
          ) : null}

          <Link href="/portfolio" className="btn-secondary w-full">View in portfolio</Link>
        </div>
      </div>
    </div>
  );
}

function TimelineRow({ children, done, first, last }: { children: React.ReactNode; done?: boolean; first?: boolean; last?: boolean }) {
  return (
    <div className="flex items-start gap-3">
      <div className="flex flex-col items-center">
        <div
          className={`h-[13px] w-[13px] rounded-full border-2 ${
            done ? "border-green bg-green shadow-[0_0_0_1px_#1E7A52]" : "border-[#C9CFC6] bg-white"
          }`}
          style={first ? { borderColor: "#fff", boxShadow: "0 0 0 1px #1E7A52", background: "#1E7A52" } : undefined}
        />
        {!last && <div className="h-[30px] w-0.5 bg-line-strong" />}
      </div>
      <div className="-mt-[3px]">{children}</div>
    </div>
  );
}

function NftStat({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <div className="font-mono text-[9.5px] text-[#7FB79C]">{label}</div>
      <div className="mt-1 font-mono text-[15px] font-semibold">{value}</div>
    </div>
  );
}

function Row({ k, v, mono }: { k: string; v: string; mono?: boolean }) {
  return (
    <div className="flex items-center justify-between py-1 text-[11.5px] first:pt-0">
      <span className="font-mono text-faint">{k}</span>
      <span className={`font-semibold text-ink ${mono ? "font-mono" : ""}`}>{v}</span>
    </div>
  );
}

function TxRow({ label, dot, hash }: { label: string; dot: string; hash: string | null }) {
  return (
    <div className="flex items-center justify-between rounded-[9px] px-3 py-2.5">
      <span className="flex items-center gap-2.5">
        <span className="h-[7px] w-[7px] rounded-full" style={{ background: dot }} />
        <span className="text-[12.5px] font-semibold text-ink">{label}</span>
      </span>
      {hash ? <HexLink value={hash} kind="tx" /> : <span className="font-mono text-[11px] text-faint">—</span>}
    </div>
  );
}
