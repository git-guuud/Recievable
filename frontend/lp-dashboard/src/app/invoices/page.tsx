"use client";

import { useState } from "react";
import { CONTRACT_ADDRESSES } from "../../lib/contracts";
import { tokenUrl } from "../../lib/format";
import { useInvoices, type Invoice } from "../../lib/useInvoices";
import { GradeSquare, PageHeader, Spinner, VerifiedCheck, WalletChips, useMockWarning } from "../../components/ui";
import cal from "../../data/calibration.json";

// Mean predicted PD per grade from the model's held-out calibration — used as an
// indicative per-card PD (the chain stores only the grade, not a per-invoice PD).
const PD_BY_GRADE: Record<string, number> = Object.fromEntries(
  (cal.by_grade as { grade: string; mean_pred: number | null }[]).map((g) => [g.grade, g.mean_pred ?? 0])
);

// MOCK pools: debtor name + sector are presentational placeholders (chain stores only
// the hashed payer id), keyed by tokenId. The "why this score?" attributions below use
// the model's REAL features only — invoice amount, credit period, payment terms,
// business code, posting seasonality (see backend/risk_model/risk_model/features.py).
// Per-invoice SHAP isn't persisted, so the magnitudes are illustrative; directions
// follow the model's monotonic priors (larger amount / longer credit period → +risk).
const DEBTORS = ["Northwind Logistics", "Harbor Freight Co.", "Sierra Pacific Mfg.", "Granite State Tools", "Cascade Builders", "Meridian Foods Inc.", "Atlas Components", "Bluewater Marine"];
const SECTORS = ["logistics", "freight", "manufacturing", "industrial", "construction", "distribution", "wholesale", "marine"];
const FEATURES_BY_GRADE: Record<string, { label: string; delta: string; tone: string }[]> = {
  A: [
    { label: "Small invoice amount", delta: "−2.1", tone: "bg-risk-a text-risk-a" },
    { label: "Short credit period", delta: "−0.9", tone: "bg-risk-a text-risk-a" },
    { label: "Common payment terms", delta: "+0.4", tone: "bg-risk-c text-risk-c" },
  ],
  B: [
    { label: "Moderate invoice amount", delta: "−1.6", tone: "bg-risk-a text-risk-a" },
    { label: "Payment terms", delta: "+1.1", tone: "bg-risk-c text-risk-c" },
    { label: "Short credit period", delta: "−0.5", tone: "bg-risk-a text-risk-a" },
  ],
  C: [
    { label: "Longer credit period", delta: "+2.4", tone: "bg-risk-d text-risk-d" },
    { label: "Larger invoice amount", delta: "+0.8", tone: "bg-risk-c text-risk-c" },
    { label: "Posting seasonality", delta: "−0.6", tone: "bg-risk-a text-risk-a" },
  ],
  D: [
    { label: "Large invoice amount", delta: "+1.7", tone: "bg-risk-d text-risk-d" },
    { label: "Long credit period", delta: "+0.9", tone: "bg-risk-c text-risk-c" },
    { label: "Uncommon payment terms", delta: "+1.0", tone: "bg-risk-c text-risk-c" },
  ],
};

function usd(v: bigint): string {
  return `$${(Number(v) / 1e6).toLocaleString(undefined, { maximumFractionDigits: 0 })}`;
}

function daysToDue(dueDate: bigint): number {
  return Math.round((Number(dueDate) * 1000 - Date.now()) / 86_400_000);
}

const FILTERS = ["ALL", "A", "B", "C", "D"] as const;

export default function InvoicesPage() {
  const { invoices, isLoading } = useInvoices();
  const [filter, setFilter] = useState<(typeof FILTERS)[number]>("ALL");
  useMockWarning("Invoices — debtor/sector are placeholders; per-card attributions use real model features but illustrative magnitudes (per-invoice SHAP not persisted); net yield is illustrative");

  // Underwritten receivables: anything past Pending.
  const funded = invoices.filter((i) => i.status >= 1);
  const shown = filter === "ALL" ? funded : funded.filter((i) => i.grade === filter);

  return (
    <>
      <PageHeader
        title="Invoices in the pool"
        right={
          <>
            <div className="hidden gap-1 rounded-[9px] bg-[#F1F3EE] p-1 sm:flex">
              {FILTERS.map((f) => (
                <button
                  key={f}
                  onClick={() => setFilter(f)}
                  className={`rounded-[7px] px-2.5 py-1.5 font-mono text-[11.5px] font-semibold transition-all ${
                    filter === f ? "bg-white text-ink shadow-card" : "text-faint"
                  }`}
                >
                  {f}
                </button>
              ))}
            </div>
            <WalletChips />
          </>
        }
      />

      <div className="flex-1 animate-fade-in-up p-7">
        {isLoading && (
          <div className="flex items-center gap-2 text-sm text-muted"><Spinner /> Loading invoices from chain…</div>
        )}

        {!isLoading && funded.length === 0 && (
          <div className="rounded-[14px] border border-dashed border-line-strong bg-white/60 p-12 text-center text-sm text-faint">
            No funded invoices on-chain yet. The agent funds them as issuers accept offers.
          </div>
        )}

        {shown.length > 0 && (
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
            {shown.map((inv) => (
              <InvoiceCard key={inv.tokenId} inv={inv} />
            ))}
          </div>
        )}
      </div>
    </>
  );
}

function InvoiceCard({ inv }: { inv: Invoice }) {
  const debtor = DEBTORS[inv.tokenId % DEBTORS.length]; // MOCK
  const sector = SECTORS[inv.tokenId % SECTORS.length]; // MOCK
  const features = FEATURES_BY_GRADE[inv.grade] ?? FEATURES_BY_GRADE.B; // MOCK
  const pd = PD_BY_GRADE[inv.grade] ?? 0; // indicative: grade mean predicted PD
  const days = daysToDue(inv.dueDate);
  const markerLeft = Math.min(96, Math.max(2, (pd * 100) / 20 * 100));
  // MOCK: per-invoice net yield — annualized from the on-chain discount over remaining days.
  const netYield = days > 0 ? ((inv.discountBps / 10000) * (365 / days) * 100) : inv.discountBps / 100;

  return (
    <div className="flex flex-col gap-3.5 rounded-[14px] border border-line bg-white p-[17px]">
      <div className="flex items-start justify-between">
        <div className="flex gap-2.5">
          <GradeSquare grade={inv.grade} size={40} />
          <div>
            <a
              href={tokenUrl(CONTRACT_ADDRESSES.invoiceNFT, inv.tokenId)}
              target="_blank"
              rel="noreferrer"
              className="text-[13.5px] font-bold leading-tight text-ink transition-colors hover:text-green"
            >
              {debtor}
            </a>
            <div className="mt-0.5 font-mono text-[10.5px] text-faint">#{inv.tokenId} · {sector}</div>
          </div>
        </div>
        <VerifiedCheck />
      </div>

      <div className="flex gap-[18px]">
        <CardMetric label="FACE" value={usd(inv.faceValue)} />
        <CardMetric label="NET YIELD" value={`${netYield.toFixed(1)}%`} accent />
        <CardMetric label="MATURES" value={days >= 0 ? `${days}d` : `${Math.abs(days)}d`} red={days < 0} />
      </div>

      <div>
        <div className="relative h-[7px] rounded-[5px] [background:linear-gradient(90deg,#1E8E5A,#84A12F_28%,#C9952B_55%,#D2702E_78%,#C13B36)]">
          <div className="absolute -top-[3px] h-[13px] w-[3px] rounded-[2px] bg-ink shadow-[0_0_0_2px_#fff]" style={{ left: `${markerLeft}%` }} />
        </div>
        <div className="mt-[5px] font-mono text-[9.5px] text-faintest">
          PD {(pd * 100).toFixed(1)}% · {days >= 0 ? `${days}d` : "overdue"}
        </div>
      </div>

      <div className="border-t border-dashed border-[#E2E6DE] pt-[11px]">
        <div className="mb-2 font-mono text-[10px] tracking-[0.03em] text-faint">WHY THIS SCORE?</div>
        <div className="flex flex-col gap-[7px]">
          {features.map((f, i) => (
            <div key={i} className="flex items-center gap-2 text-[11px]">
              <span className={`h-[5px] w-[5px] rounded-full ${f.tone.split(" ")[0]}`} />
              <span className="flex-1 text-slate">{f.label}</span>
              <span className={`font-mono font-semibold ${f.tone.split(" ")[1]}`}>{f.delta}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

function CardMetric({ label, value, accent, red }: { label: string; value: string; accent?: boolean; red?: boolean }) {
  return (
    <div>
      <div className="font-mono text-[9.5px] text-faint">{label}</div>
      <div className={`mt-0.5 font-mono text-[15px] font-semibold ${accent ? "text-green" : red ? "text-[#A6332E]" : "text-ink"}`}>{value}</div>
    </div>
  );
}
