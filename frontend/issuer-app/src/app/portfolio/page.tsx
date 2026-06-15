"use client";

import { usePrivy } from "@privy-io/react-auth";
import { useAccount, useReadContract, useReadContracts } from "wagmi";
import Link from "next/link";
import { CONTRACT_ADDRESSES, INVOICE_NFT_ABI } from "../../lib/contracts";
import { GradeSquare, PageHeader, Spinner, StatusPill, Stat } from "../../components/ui";
import { shortHex, tokenUrl } from "../../lib/format";

const GRADES = ["A", "B", "C", "D"];
const STATUS = ["Pending", "Funded", "Repaid", "Defaulted"];

function usd(v: bigint): string {
  return `$${(Number(v) / 1e6).toLocaleString(undefined, { maximumFractionDigits: 0 })}`;
}

function shortDate(ts: bigint): string {
  return new Date(Number(ts) * 1000).toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

type Inv = {
  issuer: string;
  payerId: string;
  faceValue: bigint;
  advanceAmount: bigint;
  reserveAmount: bigint;
  dueDate: bigint;
  riskGrade: number;
  status: number;
};

export default function PortfolioPage() {
  const { authenticated, login } = usePrivy();
  const { address } = useAccount();

  const { data: total } = useReadContract({
    address: CONTRACT_ADDRESSES.invoiceNFT,
    abi: INVOICE_NFT_ABI,
    functionName: "totalMinted",
  });

  const count = total ? Number(total) : 0;
  const { data: metas, isLoading } = useReadContracts({
    contracts: Array.from({ length: count }, (_, i) => ({
      address: CONTRACT_ADDRESSES.invoiceNFT,
      abi: INVOICE_NFT_ABI,
      functionName: "getMetadata",
      args: [BigInt(i)],
    })),
    query: { enabled: count > 0 && !!address },
  });

  if (!authenticated) {
    return (
      <>
        <PageHeader title="Portfolio" subtitle="Every invoice you've financed and what's still outstanding." />
        <div className="flex flex-1 items-center justify-center p-8">
          <div className="card max-w-md text-center">
            <h2 className="text-lg font-extrabold text-ink">Connect your wallet</h2>
            <p className="mt-2 text-sm text-muted">Connect to view the receivables you&apos;ve tokenized.</p>
            <button onClick={login} className="btn-primary mx-auto mt-6">Connect wallet</button>
          </div>
        </div>
      </>
    );
  }

  // Keep only invoices issued by the connected wallet, with their tokenId.
  const mine = (metas ?? [])
    .map((r, i) => ({ tokenId: i, inv: r.result as unknown as Inv | undefined }))
    .filter((x): x is { tokenId: number; inv: Inv } => !!x.inv && x.inv.issuer.toLowerCase() === address!.toLowerCase());

  const now = Date.now() / 1000;
  const isOutstanding = (s: number) => s === 1; // Funded = advanced, awaiting payment
  const advancedOutstanding = mine.filter((x) => isOutstanding(x.inv.status)).reduce((a, x) => a + x.inv.advanceAmount, BigInt(0));
  const inReserve = mine.filter((x) => isOutstanding(x.inv.status)).reduce((a, x) => a + x.inv.reserveAmount, BigInt(0));

  // Next payout = soonest-due still-outstanding invoice; reserve releases at repayment.
  const upcoming = mine
    .filter((x) => isOutstanding(x.inv.status))
    .sort((a, b) => Number(a.inv.dueDate) - Number(b.inv.dueDate))[0];

  // On-time rate among resolved (Repaid vs Defaulted) invoices.
  const resolved = mine.filter((x) => x.inv.status === 2 || x.inv.status === 3);
  const repaid = resolved.filter((x) => x.inv.status === 2).length;
  const onTimeRate = resolved.length ? (repaid / resolved.length) * 100 : null;

  function statusLabel(inv: Inv): string {
    if (inv.status === 1 && Number(inv.dueDate) < now) return "Overdue";
    return STATUS[inv.status] ?? "Unknown";
  }

  return (
    <>
      <PageHeader
        title="Portfolio"
        subtitle="Every invoice you've financed and what's still outstanding."
        right={
          <Link href="/submit" className="btn-primary btn-sm">+ New advance</Link>
        }
      />

      <div className="flex-1 animate-fade-in-up space-y-5 bg-canvas2 p-8">
        {/* summary stats */}
        <div className="grid grid-cols-2 gap-3.5 lg:grid-cols-4">
          <Stat label="ADVANCED · OUTSTANDING" value={usd(advancedOutstanding)} />
          <Stat label="IN RESERVE" value={usd(inReserve)} />
          <Stat
            label="NEXT PAYOUT"
            value={upcoming ? usd(upcoming.inv.reserveAmount) : "—"}
            sub={upcoming ? `${shortDate(upcoming.inv.dueDate)} · net of fee` : "nothing outstanding"}
            accent={!!upcoming}
          />
          <Stat
            label="ON-TIME RATE"
            value={onTimeRate === null ? "—" : `${onTimeRate.toFixed(1)}%`}
            sub={onTimeRate === null ? "no resolved invoices" : `${repaid}/${resolved.length} repaid`}
          />
        </div>

        {isLoading && (
          <div className="flex items-center gap-2 text-sm text-muted"><Spinner /> Loading from chain…</div>
        )}

        {!isLoading && mine.length === 0 && (
          <div className="flex flex-col items-center justify-center rounded-[14px] border border-dashed border-line-strong bg-white/60 p-12 text-center">
            <p className="text-sm text-muted">No invoices yet.</p>
            <Link href="/submit" className="btn-primary mt-4">Submit your first invoice</Link>
          </div>
        )}

        {mine.length > 0 && (
          <div className="overflow-hidden rounded-[14px] border border-line bg-white">
            {/* header row */}
            <div className="grid grid-cols-[1.1fr_1.5fr_0.7fr_1fr_1fr_1fr_1fr] border-b border-line bg-[#FAFBF8] px-5 py-3 font-mono text-[10.5px] tracking-[0.03em] text-faint">
              <span>INVOICE</span>
              <span>DEBTOR</span>
              <span>GRADE</span>
              <span className="text-right">FACE</span>
              <span className="text-right">ADVANCED</span>
              <span className="text-right">MATURITY</span>
              <span className="text-right">STATUS</span>
            </div>
            {mine.map(({ tokenId, inv }) => {
              const label = statusLabel(inv);
              const overdue = label === "Overdue";
              return (
                <div
                  key={tokenId}
                  className="grid grid-cols-[1.1fr_1.5fr_0.7fr_1fr_1fr_1fr_1fr] items-center border-b border-[#F1F3EE] px-5 py-[15px] text-[13px] last:border-0"
                >
                  <a
                    href={tokenUrl(CONTRACT_ADDRESSES.invoiceNFT, tokenId)}
                    target="_blank"
                    rel="noreferrer"
                    className="font-mono font-semibold text-ink transition-colors hover:text-green"
                  >
                    #{tokenId}
                  </a>
                  {/* Human debtor name is not stored on-chain — show the on-chain payer id. */}
                  <span className="truncate pr-2 font-mono text-slate" title={inv.payerId}>
                    {shortHex(inv.payerId, 8, 4)}
                  </span>
                  <span><GradeSquare grade={GRADES[inv.riskGrade] ?? "?"} /></span>
                  <span className="text-right font-mono">{usd(inv.faceValue)}</span>
                  <span className="text-right font-mono">{usd(inv.advanceAmount)}</span>
                  <span className={`text-right font-mono ${overdue ? "text-[#A6332E]" : "text-muted"}`}>
                    {inv.status === 2 ? "— paid" : shortDate(inv.dueDate)}
                  </span>
                  <span className="flex justify-end"><StatusPill status={label} /></span>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </>
  );
}
