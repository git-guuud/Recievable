"use client";

import Link from "next/link";
import { useReadContract } from "wagmi";
import { CONTRACT_ADDRESSES, FACTORING_POOL_ABI } from "../lib/contracts";
import { PageHeader, Stat, WalletChips, useMockWarning } from "../components/ui";
import { useInvoices, GRADES } from "../lib/useInvoices";
import cal from "../data/calibration.json";

function compactUsd(v?: bigint): string {
  if (v === undefined) return "—";
  const n = Number(v) / 1e6;
  if (n >= 1e6) return `$${(n / 1e6).toFixed(2)}M`;
  if (n >= 1e3) return `$${(n / 1e3).toFixed(1)}K`;
  return `$${n.toFixed(0)}`;
}

const GRADE_BAR: Record<string, string> = {
  A: "bg-risk-a",
  B: "bg-risk-b",
  C: "bg-risk-c",
  D: "bg-risk-d",
  E: "bg-risk-e",
};

export default function OverviewPage() {
  const totalAssets = useReadContract({ address: CONTRACT_ADDRESSES.factoringPool, abi: FACTORING_POOL_ABI, functionName: "totalAssets" });
  const util = useReadContract({ address: CONTRACT_ADDRESSES.factoringPool, abi: FACTORING_POOL_ABI, functionName: "utilizationBps" });
  const { invoices } = useInvoices();

  const utilPct = util.data !== undefined ? Number(util.data as bigint) / 100 : 0;

  // Allocation by grade — derived from on-chain invoice face values.
  const totalFace = invoices.reduce((a, i) => a + Number(i.faceValue), 0) / 1e6;
  const alloc = GRADES.map((g) => {
    const sum = invoices.filter((i) => i.grade === g).reduce((a, i) => a + Number(i.faceValue), 0) / 1e6;
    return { grade: g, usd: sum, pct: totalFace > 0 ? (sum / totalFace) * 100 : 0 };
  });

  return (
    <>
      <PageHeader title="Pool overview" right={<WalletChips />} />

      <div className="flex-1 animate-fade-in-up space-y-[18px] p-7">
        {/* value-prop strip */}
        <div className="flex flex-wrap items-center justify-between gap-5 rounded-[14px] bg-gradient-to-r from-green-forest to-[#15523A] px-6 py-5 text-[#EAF1EA]">
          <div className="max-w-xl">
            <div className="text-[18px] font-bold tracking-tight">Earn real-world yield, underwritten by a model you can verify.</div>
            <div className="mt-1.5 text-[12.5px] text-[#9BC2AC]">
              Every advance is priced by an on-chain risk model with a public, predicted-vs-actual track record.
            </div>
          </div>
          <Link href="/pool" className="rounded-[10px] bg-[#9FD9BB] px-[22px] py-3 text-sm font-bold text-[#06281A] transition-colors hover:bg-[#8ECBA9]">
            Deposit USDC
          </Link>
        </div>

        {/* KPI row */}
        <div className="grid grid-cols-2 gap-3.5 lg:grid-cols-4">
          <Stat label="POOL ASSETS" value={compactUsd(totalAssets.data as bigint | undefined)} sub={<MockDelta>↑ 3.1% / 30d</MockDelta>} />
          <NetApyStat />
          <div className="rounded-[13px] border border-line bg-white px-[18px] py-4">
            <div className="kpi-label">UTILIZATION</div>
            <div className="kpi-value">{utilPct.toFixed(1)}%</div>
            <div className="mt-2.5 h-[5px] overflow-hidden rounded-[3px] bg-line">
              <div className="h-full bg-green" style={{ width: `${Math.min(100, utilPct)}%` }} />
            </div>
          </div>
          <Stat label="MODEL AUC" value={cal.metrics_calibrated.auc.toFixed(3)} sub={`Brier ${cal.metrics_calibrated.brier.toFixed(3)}`} />
        </div>

        {/* charts row */}
        <div className="grid gap-4 lg:grid-cols-[1.55fr_1fr]">
          <NavChart />
          {/* allocation by grade — derived */}
          <div className="flex flex-col rounded-[14px] border border-line bg-white p-5">
            <div className="text-[13.5px] font-bold text-ink">Allocation by grade</div>
            {totalFace > 0 ? (
              <>
                <div className="mt-4 flex h-[13px] overflow-hidden rounded-[7px]">
                  {alloc.map((a) => a.pct > 0 && <div key={a.grade} className={GRADE_BAR[a.grade]} style={{ width: `${a.pct}%` }} />)}
                </div>
                <div className="mt-[18px] flex flex-col gap-[11px]">
                  {alloc.map((a) => (
                    <div key={a.grade} className="flex items-center gap-2.5 text-xs">
                      <span className={`h-2.5 w-2.5 rounded-[3px] ${GRADE_BAR[a.grade]}`} />
                      <span className="flex-1 text-slate">Grade {a.grade}</span>
                      <span className="font-mono font-semibold text-ink">{a.pct.toFixed(0)}%</span>
                      <span className="w-14 text-right font-mono text-faint">{compactUsd(BigInt(Math.round(a.usd * 1e6)))}</span>
                    </div>
                  ))}
                </div>
              </>
            ) : (
              <div className="mt-4 flex flex-1 items-center justify-center rounded-[10px] border border-dashed border-line-strong bg-canvas2 px-4 py-10 text-center text-sm text-faint">
                No invoices in the pool yet — allocation fills in as receivables are financed.
              </div>
            )}
          </div>
        </div>
      </div>
    </>
  );
}

function MockDelta({ children }: { children: React.ReactNode }) {
  // MOCK: 30-day deltas need historical NAV, which isn't stored anywhere yet.
  useMockWarning("Overview — pool-assets 30d delta");
  return <span className="text-green">{children}</span>;
}

function NetApyStat() {
  // MOCK: no APY/yield-rate computation exists; the pool only exposes lifetime $ yield.
  useMockWarning("Overview — Net APY");
  return <Stat label="NET APY" value="9.6%" sub="30d trailing" accent />;
}

function NavChart() {
  // MOCK: there is no historical NAV time series on-chain or in the backend.
  useMockWarning("Overview — Pool NAV chart");
  return (
    <div className="flex flex-col rounded-[14px] border border-line bg-white p-5">
      <div className="flex items-baseline justify-between">
        <div className="text-[13.5px] font-bold text-ink">Pool NAV</div>
        <div className="font-mono text-[11px] text-faint">90D · USDC</div>
      </div>
      <div className="relative mt-3.5 flex-1">
        <svg viewBox="0 0 600 200" preserveAspectRatio="none" className="h-full w-full" style={{ minHeight: 180 }}>
          <defs>
            <linearGradient id="navfill" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0" stopColor="#1E7A52" stopOpacity="0.22" />
              <stop offset="1" stopColor="#1E7A52" stopOpacity="0" />
            </linearGradient>
          </defs>
          <line x1="0" y1="50" x2="600" y2="50" stroke="#EDEFEA" strokeWidth="1" />
          <line x1="0" y1="100" x2="600" y2="100" stroke="#EDEFEA" strokeWidth="1" />
          <line x1="0" y1="150" x2="600" y2="150" stroke="#EDEFEA" strokeWidth="1" />
          <path d="M0,165 L50,158 L100,162 L150,140 L200,132 L250,138 L300,112 L350,104 L400,92 L450,76 L500,70 L550,52 L600,40 L600,200 L0,200 Z" fill="url(#navfill)" />
          <path d="M0,165 L50,158 L100,162 L150,140 L200,132 L250,138 L300,112 L350,104 L400,92 L450,76 L500,70 L550,52 L600,40" fill="none" stroke="#1E7A52" strokeWidth="2.5" strokeLinejoin="round" strokeLinecap="round" />
          <circle cx="600" cy="40" r="4" fill="#1E7A52" stroke="#fff" strokeWidth="2" />
        </svg>
      </div>
      <div className="mt-2 flex justify-between font-mono text-[9.5px] text-faintest">
        <span>MAR</span><span>APR</span><span>MAY</span><span>JUN</span>
      </div>
    </div>
  );
}
