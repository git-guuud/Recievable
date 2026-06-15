"use client";

import { usePrivy } from "@privy-io/react-auth";
import Link from "next/link";
import { useReadContract } from "wagmi";
import { CONTRACT_ADDRESSES, FACTORING_POOL_ABI } from "../lib/contracts";
import { Spinner } from "../components/ui";

const STEPS = [
  { n: "01", title: "Upload & tokenize", body: "Drop an invoice. We extract the fields and mint it as an on-chain NFT carrying its full underwriting record." },
  { n: "02", title: "Get scored", body: "A calibrated ML model prices default risk instantly and returns a transparent, risk-priced offer." },
  { n: "03", title: "Get paid", body: "Accept, post your reserve, and receive a USDC advance against the receivable — settled on Mantle." },
];

function compactUsd(v?: bigint): string {
  if (v === undefined) return "—";
  const n = Number(v) / 1e6;
  if (n >= 1e6) return `$${(n / 1e6).toFixed(1)}M`;
  if (n >= 1e3) return `$${(n / 1e3).toFixed(0)}K`;
  return `$${n.toFixed(0)}`;
}

export default function Home() {
  const { ready, authenticated, login } = usePrivy();

  const { data: totalAssets } = useReadContract({
    address: CONTRACT_ADDRESSES.factoringPool,
    abi: FACTORING_POOL_ABI,
    functionName: "totalAssets",
  });
  const { data: util } = useReadContract({
    address: CONTRACT_ADDRESSES.factoringPool,
    abi: FACTORING_POOL_ABI,
    functionName: "utilizationBps",
  });
  const utilPct = util !== undefined ? Number(util as bigint) / 100 : undefined;

  return (
    <main className="flex-1 animate-fade-in-up p-8">
      {/* hero band */}
      <section className="relative overflow-hidden rounded-[20px] bg-green-forest [background-image:radial-gradient(120%_140%_at_100%_0%,#185941_0%,#0E3826_46%,#0A2C1E_100%)] px-10 py-12 text-[#EAF1EA] shadow-artboard">
        <div className="absolute inset-0 opacity-50 [background-image:linear-gradient(rgba(255,255,255,.04)_1px,transparent_1px),linear-gradient(90deg,rgba(255,255,255,.04)_1px,transparent_1px)] [background-size:34px_34px]" />
        <div className="relative">
          <span className="inline-flex items-center gap-2 rounded-full border border-[#7FB79C]/35 px-3 py-1 font-mono text-[11px] text-[#7FB79C]">
            <span className="h-1.5 w-1.5 animate-rcv-pulse rounded-full bg-[#5FB985]" />
            Live on Mantle Sepolia
          </span>
          <h1 className="mt-5 max-w-2xl text-[38px] font-extrabold leading-[1.08] tracking-tight">
            Turn unpaid invoices into <span className="text-[#7FE3AB]">working capital</span>, in minutes.
          </h1>
          <p className="mt-4 max-w-xl text-[15px] leading-relaxed text-[#B6CFC0]">
            On-chain invoice factoring with AI underwriting. Tokenize a receivable, get an instant
            risk-priced offer, and receive a USDC advance against it — no banks, no waiting.
          </p>

          <div className="mt-7 flex flex-wrap items-center gap-3">
            {!ready ? (
              <Spinner className="text-[#9BC2AC]" />
            ) : authenticated ? (
              <>
                <Link href="/submit" className="btn-primary">Submit an invoice</Link>
                <Link href="/portfolio" className="rounded-[10px] border border-[#7FB79C]/35 px-5 py-3 text-sm font-semibold text-[#EAF1EA] transition-colors hover:bg-white/5">
                  View my portfolio
                </Link>
              </>
            ) : (
              <button onClick={login} className="btn-primary">Connect wallet to start</button>
            )}
          </div>

          <div className="mt-10 flex flex-wrap gap-x-10 gap-y-4 border-t border-[#7FB79C]/20 pt-6">
            <HeroStat label="POOL ASSETS" value={`${compactUsd(totalAssets as bigint | undefined)}`} />
            <HeroStat label="UTILIZATION" value={utilPct === undefined ? "—" : `${utilPct.toFixed(1)}%`} />
            <HeroStat label="SETTLEMENT" value="On-chain" />
            <HeroStat label="NETWORK" value="Mantle" />
          </div>
        </div>
      </section>

      {/* how it works */}
      <section className="mt-8">
        <h2 className="font-mono text-[12px] font-semibold uppercase tracking-[0.04em] text-faint">How it works</h2>
        <div className="mt-4 grid gap-4 sm:grid-cols-3">
          {STEPS.map((s) => (
            <div key={s.n} className="card">
              <div className="font-mono text-[13px] font-semibold text-green">{s.n}</div>
              <h3 className="mt-3 text-base font-bold text-ink">{s.title}</h3>
              <p className="mt-2 text-sm leading-relaxed text-muted">{s.body}</p>
            </div>
          ))}
        </div>
      </section>
    </main>
  );
}

function HeroStat({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <div className="font-mono text-[22px] font-semibold text-[#EAF1EA]">{value}</div>
      <div className="mt-1 font-mono text-[11px] tracking-[0.03em] text-[#7FB79C]">{label}</div>
    </div>
  );
}
