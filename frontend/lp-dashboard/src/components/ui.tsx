"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { usePrivy } from "@privy-io/react-auth";
import { useAccount, usePublicClient, useReadContract, useWriteContract } from "wagmi";
import { CONTRACT_ADDRESSES, ERC20_ABI, FACTORING_POOL_ABI } from "../lib/contracts";
import { addressUrl, shortHex, toMinor, txUrl, usdc } from "../lib/format";

/* ============================================================== primitives == */

export function Spinner({ className = "" }: { className?: string }) {
  return (
    <svg className={`h-4 w-4 animate-spin ${className}`} viewBox="0 0 24 24" fill="none" aria-hidden>
      <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
      <path className="opacity-90" fill="currentColor" d="M4 12a8 8 0 018-8v4a4 4 0 00-4 4H4z" />
    </svg>
  );
}

function ExternalIcon() {
  return (
    <svg className="h-3 w-3 shrink-0 opacity-70" viewBox="0 0 24 24" fill="none" aria-hidden>
      <path
        d="M14 5h5v5M19 5l-8 8M12 5H7a2 2 0 00-2 2v10a2 2 0 002 2h10a2 2 0 002-2v-5"
        stroke="currentColor"
        strokeWidth="1.8"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

export function VerifiedCheck({ size = 15, fill = "#2E8C8C" }: { size?: number; fill?: string }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" aria-hidden>
      <circle cx="12" cy="12" r="10" fill={fill} />
      <path d="M7.5 12.5l3 3 6-6.5" stroke="#fff" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export function HexLink({ value, kind, label }: { value: string; kind: "tx" | "address"; label?: string }) {
  const href = kind === "tx" ? txUrl(value) : addressUrl(value);
  return (
    <a
      href={href}
      target="_blank"
      rel="noreferrer"
      className="inline-flex items-center gap-1.5 font-mono text-xs text-verify transition-colors hover:text-green"
      title={value}
    >
      {label ?? shortHex(value)}
      <ExternalIcon />
    </a>
  );
}

/* ----------------------------------------------------------------- mocks --- */
// Some design panels have no on-chain/backend data source. Per project rules we
// never ship silent mocks: each such panel carries a `// MOCK:` comment and calls
// this once at runtime so a mocked surface is visible in the console.
const warned = new Set<string>();
export function useMockWarning(label: string) {
  useEffect(() => {
    if (!label || warned.has(label)) return;
    warned.add(label);
    // eslint-disable-next-line no-console
    console.warn(`[MOCK] ${label} — placeholder data, no backend/on-chain source.`);
  }, [label]);
}

/* =================================================================== badges == */

const GRADE_BG: Record<string, string> = {
  A: "bg-risk-a",
  B: "bg-risk-b",
  C: "bg-risk-c",
  D: "bg-risk-d",
  E: "bg-risk-e",
};

export function GradeSquare({ grade, size = 22 }: { grade: string; size?: number }) {
  const bg = GRADE_BG[grade] ?? "bg-faint";
  return (
    <span
      className={`inline-flex shrink-0 items-center justify-center font-extrabold text-white ${bg}`}
      style={{ width: size, height: size, fontSize: size * 0.55, borderRadius: size * 0.28 }}
    >
      {grade}
    </span>
  );
}

const STATUS_TONE: Record<string, string> = {
  funded: "text-[#1E7A52] bg-[#E7F3EC]",
  pending: "text-[#8A6A12] bg-[#F7F0DE]",
  overdue: "text-[#A6332E] bg-[#F7E6E4]",
  defaulted: "text-[#A6332E] bg-[#F7E6E4]",
  repaid: "text-[#5B655E] bg-[#EFF1EC]",
};

export function StatusPill({ status }: { status: string }) {
  const tone = STATUS_TONE[status.toLowerCase()] ?? "text-[#5B655E] bg-[#EFF1EC]";
  return (
    <span className={`pill px-2.5 py-1 ${tone}`}>
      <span className="text-[8px] leading-none">●</span>
      {status.toUpperCase()}
    </span>
  );
}

/* ==================================================================== stats == */

export function Stat({
  label,
  value,
  sub,
  accent = false,
}: {
  label: string;
  value: React.ReactNode;
  sub?: React.ReactNode;
  accent?: boolean;
}) {
  return (
    <div className="rounded-[13px] border border-line bg-white px-[18px] py-4">
      <div className="kpi-label">{label}</div>
      <div className={`kpi-value ${accent ? "text-green" : ""}`}>{value}</div>
      {sub != null && <div className="mt-0.5 font-mono text-[11px] text-faintest">{sub}</div>}
    </div>
  );
}

/* ================================================================ app shell == */

type NavItem = { href: string; label: string; icon: React.ReactNode; mock?: boolean };

const NAV: NavItem[] = [
  {
    href: "/",
    label: "Overview",
    icon: <path d="M4 13h7V4H4zM13 9h7V4h-7zM13 20h7v-9h-7zM4 20h7v-5H4z" stroke="currentColor" strokeWidth="1.7" />,
  },
  {
    href: "/pool",
    label: "Pool",
    icon: <path d="M3 7h18M3 12h18M3 17h18" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" />,
  },
  {
    href: "/invoices",
    label: "Invoices",
    icon: (
      <g>
        <rect x="4" y="4" width="7" height="7" rx="1.4" stroke="currentColor" strokeWidth="1.7" />
        <rect x="13" y="4" width="7" height="7" rx="1.4" stroke="currentColor" strokeWidth="1.7" />
        <rect x="4" y="13" width="7" height="7" rx="1.4" stroke="currentColor" strokeWidth="1.7" />
        <rect x="13" y="13" width="7" height="7" rx="1.4" stroke="currentColor" strokeWidth="1.7" />
      </g>
    ),
  },
  {
    href: "/model",
    label: "Model",
    icon: <path d="M4 18l5-6 4 3 6-8" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />,
  },
  {
    href: "/activity",
    label: "Activity",
    mock: true,
    icon: (
      <g>
        <path d="M12 8v4l3 2" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" />
        <circle cx="12" cy="12" r="8.5" stroke="currentColor" strokeWidth="1.7" />
      </g>
    ),
  },
];

function PositionCard() {
  const { address } = useAccount();
  useMockWarning("LP sidebar — 'earned' figure");

  const totalAssets = useReadContract({ address: CONTRACT_ADDRESSES.factoringPool, abi: FACTORING_POOL_ABI, functionName: "totalAssets" });
  const totalShares = useReadContract({ address: CONTRACT_ADDRESSES.factoringPool, abi: FACTORING_POOL_ABI, functionName: "totalShares" });
  const myShares = useReadContract({
    address: CONTRACT_ADDRESSES.factoringPool,
    abi: FACTORING_POOL_ABI,
    functionName: "shares",
    args: address ? [address] : undefined,
    query: { enabled: !!address },
  });

  const ta = (totalAssets.data as bigint | undefined) ?? BigInt(0);
  const ts = (totalShares.data as bigint | undefined) ?? BigInt(0);
  const sh = (myShares.data as bigint | undefined) ?? BigInt(0);
  const value = ts > BigInt(0) ? (sh * ta) / ts : BigInt(0);
  // MOCK: per-LP cost basis is not tracked on-chain, so realized "earned" is a placeholder.
  const earned = value > BigInt(0) ? Number(value) / 1e6 * 0.025 : 0;

  return (
    <div className="rounded-[12px] border border-[#7FB79C]/16 bg-[#7FB79C]/10 p-[13px]">
      <div className="font-mono text-[10px] tracking-[0.03em] text-[#7FB79C]">YOUR POSITION</div>
      <div className="mt-1.5 font-mono text-[19px] font-semibold text-[#EAF1EA]">${usdc(value)}</div>
      <div className="mt-0.5 font-mono text-[11px] text-[#9FD9BB]">
        +${earned.toLocaleString(undefined, { maximumFractionDigits: 0 })} earned
      </div>
    </div>
  );
}

/** Dark-forest LP rail: logo, nav, live position card. Lives in the layout. */
export function Sidebar() {
  const pathname = usePathname();
  const { ready, authenticated, login } = usePrivy();

  return (
    <aside className="sticky top-0 flex h-screen w-[218px] shrink-0 flex-col self-start overflow-y-auto bg-green-forest2 px-3.5 py-[22px] text-[#C8DECF]">
      <Link href="/" className="flex items-center gap-2.5 px-2 pb-6">
        <span className="flex h-[30px] w-[30px] items-center justify-center rounded-[9px] bg-gradient-to-b from-[#5FB985] to-[#2E8C5E]">
          <span className="text-base font-extrabold text-[#06281A]">R</span>
        </span>
        <span className="text-base font-extrabold tracking-tight text-[#EAF1EA]">Receivable</span>
      </Link>

      <nav className="flex flex-col gap-0.5">
        {NAV.map((item) => {
          const active = item.href === "/" ? pathname === "/" : pathname === item.href || pathname.startsWith(item.href + "/");
          const cls = active
            ? "bg-[#7FB79C]/14 text-[#EAF1EA] font-semibold"
            : "text-[#9BC2AC] font-medium hover:bg-[#7FB79C]/8";
          const stroke = active ? "#9FD9BB" : "#6FA88F";
          const body = (
            <>
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" style={{ color: stroke }}>{item.icon}</svg>
              {item.label}
              {item.mock && (
                <span className="ml-auto rounded bg-[#7FB79C]/12 px-1.5 py-0.5 font-mono text-[8.5px] uppercase text-[#7FB79C]">
                  soon
                </span>
              )}
            </>
          );
          // MOCK: Activity is not built — inert item, not a link.
          if (item.mock) {
            return (
              <span key={item.href} className="flex cursor-default items-center gap-[11px] rounded-[10px] px-3 py-2.5 text-[13.5px] text-[#6FA88F]" title="Not available in this build">
                {body}
              </span>
            );
          }
          return (
            <Link key={item.href} href={item.href} className={`flex items-center gap-[11px] rounded-[10px] px-3 py-2.5 text-[13.5px] transition-colors ${cls}`}>
              {body}
            </Link>
          );
        })}
      </nav>

      <div className="mt-auto">
        {!ready ? (
          <Spinner className="text-[#7FB79C]" />
        ) : authenticated ? (
          <PositionCard />
        ) : (
          <button onClick={login} className="btn-primary w-full">Connect wallet</button>
        )}
      </div>
    </aside>
  );
}

/** Sticky page header inside the main column: title + subtitle + right slot. */
export function PageHeader({
  title,
  subtitle,
  right,
}: {
  title: string;
  subtitle?: string;
  right?: React.ReactNode;
}) {
  return (
    <header className="sticky top-0 z-20 flex items-center justify-between gap-4 border-b border-line bg-white px-7 py-[18px]">
      <div className="min-w-0">
        <h1 className="text-[19px] font-extrabold tracking-tight text-ink">{title}</h1>
        {subtitle && <p className="mt-0.5 text-[12.5px] text-faint">{subtitle}</p>}
      </div>
      {right && <div className="flex shrink-0 items-center gap-2.5">{right}</div>}
    </header>
  );
}

/** Wallet + network status chips (+ testnet faucet) for page headers. */
export function WalletChips() {
  const { authenticated, login, logout } = usePrivy();
  const { address } = useAccount();
  const publicClient = usePublicClient();
  const { writeContractAsync } = useWriteContract();
  const queryClient = useQueryClient();
  const [busy, setBusy] = useState(false);

  // Test-only: MockUSDC has an open mint, so an LP can fund a deposit from a fresh wallet.
  async function faucet() {
    if (!address || !publicClient) return;
    setBusy(true);
    try {
      const hash = await writeContractAsync({
        address: CONTRACT_ADDRESSES.usdc,
        abi: ERC20_ABI,
        functionName: "mint",
        args: [address, toMinor(100000)],
      });
      await publicClient.waitForTransactionReceipt({ hash });
      // Refresh every on-chain read (wallet balance, pool stats) across the dashboard.
      await queryClient.invalidateQueries();
    } catch (e) {
      // eslint-disable-next-line no-console
      console.error("Faucet mint failed:", e);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      {authenticated && address && (
        <button onClick={faucet} disabled={busy} className="btn-secondary btn-sm">
          {busy ? <><Spinner /> Minting…</> : "Get test USDC"}
        </button>
      )}
      <span className="pill-onchain">
        <span className="h-[7px] w-[7px] animate-rcv-pulse rounded-full bg-verify" />
        MANTLE SEPOLIA
      </span>
      {authenticated && address ? (
        <button
          onClick={logout}
          className="inline-flex items-center gap-2 rounded-full border border-line-strong bg-white px-3 py-1.5 font-mono text-xs text-ink transition-colors hover:border-faint/60"
          title="Click to disconnect"
        >
          <span className="h-[18px] w-[18px] rounded-full bg-gradient-to-br from-[#5FB985] to-[#2E8C8C]" />
          {shortHex(address)}
        </button>
      ) : (
        <button onClick={login} className="btn-secondary btn-sm">Connect wallet</button>
      )}
    </>
  );
}
