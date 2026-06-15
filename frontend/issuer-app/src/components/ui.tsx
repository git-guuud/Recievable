"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { usePrivy } from "@privy-io/react-auth";
import { addressUrl, shortHex, txUrl } from "../lib/format";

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

/** Circular green/teal "verified on-chain" check mark. */
export function VerifiedCheck({ size = 15, fill = "#2E8C8C" }: { size?: number; fill?: string }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" aria-hidden>
      <circle cx="12" cy="12" r="10" fill={fill} />
      <path d="M7.5 12.5l3 3 6-6.5" stroke="#fff" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export function HexLink({
  value,
  kind,
  label,
}: {
  value: string;
  kind: "tx" | "address";
  label?: string;
}) {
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

/* =================================================================== badges == */

const GRADE_BG: Record<string, string> = {
  A: "bg-risk-a",
  B: "bg-risk-b",
  C: "bg-risk-c",
  D: "bg-risk-d",
  E: "bg-risk-e",
};

/** Solid color square carrying the grade letter. */
export function GradeSquare({ grade, size = 22 }: { grade: string; size?: number }) {
  const bg = GRADE_BG[grade] ?? "bg-faint";
  return (
    <span
      className={`inline-flex shrink-0 items-center justify-center rounded-md font-extrabold text-white ${bg}`}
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

/** Status pill — dot + UPPERCASE label, colored by tone. */
export function StatusPill({ status }: { status: string }) {
  const key = status.toLowerCase();
  const tone = STATUS_TONE[key] ?? "text-[#5B655E] bg-[#EFF1EC]";
  return (
    <span className={`pill px-2.5 py-1 ${tone}`}>
      <span className="text-[8px] leading-none">●</span>
      {status.toUpperCase()}
    </span>
  );
}

/* ==================================================================== stats == */

/** Bordered KPI tile: mono value over a mono label, optional sub line. */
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
      {sub != null && <div className="mt-0.5 font-mono text-[10.5px] text-faintest">{sub}</div>}
    </div>
  );
}

/* ================================================================ app shell == */

function MonogramR({ className = "" }: { className?: string }) {
  return (
    <span
      className={`flex items-center justify-center rounded-[9px] bg-gradient-to-b from-[#2E8C5E] to-green ${className}`}
    >
      <span className="font-extrabold text-white" style={{ fontSize: 16 }}>
        R
      </span>
    </span>
  );
}

type NavItem = { href: string; label: string; icon: React.ReactNode; mock?: boolean };

const NAV: NavItem[] = [
  {
    href: "/submit",
    label: "New advance",
    icon: (
      <path d="M12 5v14M5 12h14" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
    ),
  },
  {
    href: "/portfolio",
    label: "Portfolio",
    icon: (
      <g>
        <rect x="4" y="4" width="6.5" height="6.5" rx="1.5" stroke="currentColor" strokeWidth="1.8" />
        <rect x="13.5" y="4" width="6.5" height="6.5" rx="1.5" stroke="currentColor" strokeWidth="1.8" />
        <rect x="4" y="13.5" width="6.5" height="6.5" rx="1.5" stroke="currentColor" strokeWidth="1.8" />
        <rect x="13.5" y="13.5" width="6.5" height="6.5" rx="1.5" stroke="currentColor" strokeWidth="1.8" />
      </g>
    ),
  },
  {
    href: "/payouts",
    label: "Payouts",
    mock: true,
    icon: (
      <path
        d="M12 4v11m0 0l-4-4m4 4l4-4M5 20h14"
        stroke="currentColor"
        strokeWidth="1.8"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    ),
  },
  {
    href: "/settings",
    label: "Settings",
    mock: true,
    icon: (
      <g>
        <circle cx="12" cy="12" r="3" stroke="currentColor" strokeWidth="1.8" />
        <path
          d="M12 3v3M12 18v3M3 12h3M18 12h3M5.6 5.6l2.1 2.1M16.3 16.3l2.1 2.1M18.4 5.6l-2.1 2.1M7.7 16.3l-2.1 2.1"
          stroke="currentColor"
          strokeWidth="1.8"
          strokeLinecap="round"
        />
      </g>
    ),
  },
];

/** White issuer rail: logo, nav, wallet card. Lives in the layout. */
export function Sidebar() {
  const pathname = usePathname();
  const { ready, authenticated, login, logout, user } = usePrivy();
  const address = user?.wallet?.address;

  return (
    <aside className="sticky top-0 flex h-screen w-56 shrink-0 flex-col self-start overflow-y-auto border-r border-line bg-white px-4 py-[22px]">
      <Link href="/" className="flex items-center gap-2.5 px-2 pb-[22px]">
        <MonogramR className="h-[30px] w-[30px]" />
        <span className="text-base font-extrabold tracking-tight text-ink">Receivable</span>
      </Link>

      <nav className="flex flex-col gap-[3px]">
        {NAV.map((item) => {
          const active = pathname === item.href || pathname.startsWith(item.href + "/");
          const cls = active
            ? "bg-[#EAF4EE] text-[#155C3D] font-semibold"
            : "text-muted font-medium hover:bg-canvas2";
          const stroke = active ? "#1E7A52" : "#8A938C";
          const body = (
            <>
              <svg width="17" height="17" viewBox="0 0 24 24" fill="none" style={{ color: stroke }}>
                {item.icon}
              </svg>
              {item.label}
              {item.mock && (
                <span className="ml-auto rounded bg-canvas2 px-1.5 py-0.5 font-mono text-[8.5px] uppercase text-faintest">
                  soon
                </span>
              )}
            </>
          );
          // MOCK: Payouts/Settings are not built — render as inert items, not links.
          if (item.mock) {
            return (
              <span
                key={item.href}
                className="flex cursor-default items-center gap-[11px] rounded-[10px] px-3 py-2.5 text-sm text-faint"
                title="Not available in this build"
              >
                {body}
              </span>
            );
          }
          return (
            <Link
              key={item.href}
              href={item.href}
              className={`flex items-center gap-[11px] rounded-[10px] px-3 py-2.5 text-sm transition-colors ${cls}`}
            >
              {body}
            </Link>
          );
        })}
      </nav>

      <div className="mt-auto">
        {!ready ? (
          <Spinner className="text-faint" />
        ) : authenticated && address ? (
          <button
            onClick={logout}
            className="group flex w-full items-center gap-2.5 rounded-xl bg-canvas2 p-3 text-left"
            title="Click to disconnect"
          >
            <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-green-forest font-extrabold text-[13px] text-[#9FD9BB]">
              {address.slice(2, 4).toUpperCase()}
            </span>
            <span className="min-w-0">
              <span className="block truncate text-[12.5px] font-semibold text-ink">
                {shortHex(address)}
              </span>
              <span className="block font-mono text-[10.5px] text-faint group-hover:hidden">
                Issuer · Mantle
              </span>
              <span className="hidden font-mono text-[10.5px] text-green group-hover:block">
                Disconnect
              </span>
            </span>
          </button>
        ) : (
          <button onClick={login} className="btn-primary w-full">
            Connect wallet
          </button>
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
    <header className="sticky top-0 z-20 flex items-center justify-between gap-4 border-b border-line bg-white px-8 py-[18px]">
      <div className="min-w-0">
        <h1 className="text-xl font-extrabold tracking-tight text-ink">{title}</h1>
        {subtitle && <p className="mt-0.5 text-[13px] text-faint">{subtitle}</p>}
      </div>
      {right && <div className="flex shrink-0 items-center gap-2.5">{right}</div>}
    </header>
  );
}
