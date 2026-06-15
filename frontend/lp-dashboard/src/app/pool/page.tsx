"use client";

import { usePrivy } from "@privy-io/react-auth";
import { useAccount, usePublicClient, useReadContract, useWriteContract } from "wagmi";
import { useState } from "react";
import { CONTRACT_ADDRESSES, ERC20_ABI, FACTORING_POOL_ABI } from "../../lib/contracts";
import { toMinor, usdc } from "../../lib/format";
import { HexLink, PageHeader, Spinner, WalletChips, useMockWarning } from "../../components/ui";

const pool = { address: CONTRACT_ADDRESSES.factoringPool, abi: FACTORING_POOL_ABI } as const;

function friendlyError(e: unknown): string {
  const raw = String(e);
  if (/User rejected|rejected the request|denied/i.test(raw)) return "Transaction rejected in wallet.";
  if (/e450d38c/i.test(raw)) return "Insufficient USDC balance. Use “Get test USDC” first.";
  const m = raw.match(/(0x[0-9a-fA-F]{8})/);
  return m ? `Transaction reverted (${m[1]}).` : raw.slice(0, 300);
}

function compactUsd(v?: bigint): string {
  if (v === undefined) return "—";
  const n = Number(v) / 1e6;
  if (n >= 1e6) return `$${(n / 1e6).toFixed(2)}M`;
  if (n >= 1e3) return `$${(n / 1e3).toFixed(1)}K`;
  return `$${n.toFixed(0)}`;
}

export default function PoolPage() {
  const { authenticated, login } = usePrivy();
  const { address } = useAccount();
  const publicClient = usePublicClient();
  const { writeContractAsync } = useWriteContract();

  const totalAssets = useReadContract({ ...pool, functionName: "totalAssets" });
  const totalShares = useReadContract({ ...pool, functionName: "totalShares" });
  const available = useReadContract({ ...pool, functionName: "availableLiquidity" });
  const util = useReadContract({ ...pool, functionName: "utilizationBps" });
  const deployed = useReadContract({ ...pool, functionName: "totalDeployed" });

  const myShares = useReadContract({
    ...pool,
    functionName: "shares",
    args: address ? [address] : undefined,
    query: { enabled: !!address },
  });
  const myBalance = useReadContract({
    address: CONTRACT_ADDRESSES.usdc,
    abi: ERC20_ABI,
    functionName: "balanceOf",
    args: address ? [address] : undefined,
    query: { enabled: !!address },
  });

  const [tab, setTab] = useState<"deposit" | "withdraw">("deposit");
  const [depositAmt, setDepositAmt] = useState("");
  const [withdrawShares, setWithdrawShares] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [txHash, setTxHash] = useState<string | null>(null);

  const ta = (totalAssets.data as bigint | undefined) ?? BigInt(0);
  const ts = (totalShares.data as bigint | undefined) ?? BigInt(0);
  const shareBal = (myShares.data as bigint | undefined) ?? BigInt(0);
  const bal = (myBalance.data as bigint | undefined) ?? BigInt(0);
  const deployedV = (deployed.data as bigint | undefined) ?? BigInt(0);
  const availV = (available.data as bigint | undefined) ?? BigInt(0);

  const myValue = ts > BigInt(0) ? (shareBal * ta) / ts : BigInt(0);
  const sharePct = ts > BigInt(0) ? (Number(shareBal) / Number(ts)) * 100 : 0;
  const utilPct = util.data !== undefined ? Number(util.data as bigint) / 100 : 0;

  // Preview share/value out for the active tab.
  const depMinor = toMinor(Number(depositAmt) || 0);
  const sharesOut = ts > BigInt(0) && ta > BigInt(0) ? (depMinor * ts) / ta : depMinor;
  // The withdraw field is entered in human rUSDC (shares are 6-decimal, 1:1 at genesis),
  // so scale to raw share units the same way deposits scale USDC — matching the displayed
  // "You hold" / "You receive" figures. (Was read as raw units → off by 1e6.)
  const wdShares = withdrawShares.trim() === "" ? BigInt(0) : toMinor(Number(withdrawShares) || 0);
  const valueOut = ts > BigInt(0) ? (wdShares * ta) / ts : BigInt(0);

  function refetchAll() {
    [totalAssets, totalShares, available, util, deployed, myShares, myBalance].forEach((q) => q.refetch());
  }

  // Mantle's load-balanced RPC lags after a write — an immediate re-read can hit a
  // replica still serving pre-tx state, so the balance "doesn't update". Poll the
  // wallet balance until it actually moves (or we give up), then refresh every query.
  // Shared query keys mean this also updates the sidebar position card.
  async function settleAndRefresh(prevBalance: bigint) {
    if (publicClient && address) {
      for (let i = 0; i < 12; i++) {
        const now = (await publicClient.readContract({
          address: CONTRACT_ADDRESSES.usdc,
          abi: ERC20_ABI,
          functionName: "balanceOf",
          args: [address],
        })) as bigint;
        if (now !== prevBalance) break;
        await new Promise((r) => setTimeout(r, 1500));
      }
    }
    refetchAll();
  }

  async function handleFaucet() {
    if (!address || !publicClient) return;
    setError(null);
    setTxHash(null);
    setBusy("Minting test USDC…");
    try {
      const hash = await writeContractAsync({
        address: CONTRACT_ADDRESSES.usdc,
        abi: ERC20_ABI,
        functionName: "mint",
        args: [address, toMinor(100000)],
      });
      await publicClient.waitForTransactionReceipt({ hash });
      await settleAndRefresh(bal);
    } catch (e) {
      setError(friendlyError(e));
    } finally {
      setBusy(null);
    }
  }

  async function handleDeposit() {
    if (!address || !publicClient) return;
    const amt = Number(depositAmt);
    if (!amt || amt <= 0) return setError("Enter a deposit amount.");
    const minor = toMinor(amt);
    if (minor > bal) return setError("Deposit exceeds your USDC balance. Use “Get test USDC”.");
    setError(null);
    setTxHash(null);
    try {
      // LP deposits are direct pool interactions (the LP's own funds) — not routed
      // through the agent. Approve the pool, then deposit.
      const allowance = (await publicClient.readContract({
        address: CONTRACT_ADDRESSES.usdc,
        abi: ERC20_ABI,
        functionName: "allowance",
        args: [address, CONTRACT_ADDRESSES.factoringPool],
      })) as bigint;
      if (allowance < minor) {
        setBusy("Approving USDC…");
        const approveHash = await writeContractAsync({
          address: CONTRACT_ADDRESSES.usdc,
          abi: ERC20_ABI,
          functionName: "approve",
          args: [CONTRACT_ADDRESSES.factoringPool, minor],
        });
        await publicClient.waitForTransactionReceipt({ hash: approveHash });
        // Mantle RPC has read-after-write lag: even after the approve receipt, a
        // load-balanced read node may briefly still report the old allowance, so
        // deposit's gas estimation reverts with ERC20InsufficientAllowance. Poll
        // until the new allowance is visible before depositing.
        for (let i = 0; i < 10; i++) {
          const a = (await publicClient.readContract({
            address: CONTRACT_ADDRESSES.usdc,
            abi: ERC20_ABI,
            functionName: "allowance",
            args: [address, CONTRACT_ADDRESSES.factoringPool],
          })) as bigint;
          if (a >= minor) break;
          await new Promise((r) => setTimeout(r, 1500));
        }
      }
      setBusy("Depositing…");
      const hash = await writeContractAsync({ ...pool, functionName: "deposit", args: [minor] });
      await publicClient.waitForTransactionReceipt({ hash });
      setTxHash(hash);
      setDepositAmt("");
      await settleAndRefresh(bal);
    } catch (e) {
      setError(friendlyError(e));
    } finally {
      setBusy(null);
    }
  }

  async function handleWithdraw() {
    if (!address || !publicClient) return;
    if (wdShares <= BigInt(0)) return setError("Enter an amount of rUSDC to withdraw.");
    if (wdShares > shareBal + BigInt(2)) return setError("You don't hold that many rUSDC.");
    // Clamp so a MAX value with float rounding can't exceed the on-chain balance.
    const burn = wdShares > shareBal ? shareBal : wdShares;
    setError(null);
    setTxHash(null);
    try {
      setBusy("Withdrawing…");
      const hash = await writeContractAsync({ ...pool, functionName: "withdraw", args: [burn] });
      await publicClient.waitForTransactionReceipt({ hash });
      setTxHash(hash);
      setWithdrawShares("");
      await settleAndRefresh(bal);
    } catch (e) {
      setError(friendlyError(e));
    } finally {
      setBusy(null);
    }
  }

  if (!authenticated) {
    return (
      <>
        <PageHeader title="Pool" right={<WalletChips />} />
        <div className="flex flex-1 items-center justify-center p-8">
          <div className="card max-w-md text-center">
            <h2 className="text-lg font-extrabold text-ink">Connect your wallet</h2>
            <p className="mt-2 text-sm text-muted">Connect to deposit USDC and view your pool position.</p>
            <button onClick={login} className="btn-primary mx-auto mt-6">Connect wallet</button>
          </div>
        </div>
      </>
    );
  }

  return (
    <>
      <PageHeader title="Pool" right={<WalletChips />} />

      <div className="flex flex-1 animate-fade-in-up flex-wrap gap-5 p-7 lg:flex-nowrap">
        {/* deposit / withdraw card */}
        <div className="flex w-full shrink-0 flex-col rounded-[16px] border border-line bg-white p-[22px] lg:w-[380px]">
          <div className="mb-5 flex rounded-[10px] bg-[#F1F3EE] p-1">
            {(["deposit", "withdraw"] as const).map((t) => (
              <button
                key={t}
                onClick={() => { setTab(t); setError(null); }}
                className={`flex-1 rounded-lg py-2.5 text-[13.5px] capitalize transition-all ${
                  tab === t ? "bg-white font-bold text-ink shadow-card" : "font-semibold text-faint"
                }`}
              >
                {t}
              </button>
            ))}
          </div>

          {tab === "deposit" ? (
            <>
              <label className="field-label">Amount</label>
              <div className="mt-2 flex items-center rounded-[11px] border border-green px-[15px] py-3 ring-[3px] ring-green/10 focus-within:ring-green/20">
                <span className="font-mono text-[22px] text-faint">$</span>
                <input
                  inputMode="decimal"
                  placeholder="0"
                  value={depositAmt}
                  onChange={(e) => setDepositAmt(e.target.value)}
                  className="ml-1 w-full border-none font-mono text-[22px] font-semibold text-ink outline-none placeholder:text-faintest"
                />
                <span className="flex items-center gap-1.5 font-mono text-xs font-semibold text-slate">
                  <span className="h-[18px] w-[18px] rounded-full bg-gradient-to-br from-[#2E8C8C] to-[#5FB985]" />
                  USDC
                </span>
              </div>
              <div className="mt-2 flex justify-between font-mono text-[11px] text-faint">
                <span>Wallet: {usdc(bal)} USDC</span>
                <button onClick={() => setDepositAmt(String(Number(bal) / 1e6))} className="font-semibold text-green">MAX</button>
              </div>
              <div className="mt-[18px] flex flex-col gap-[11px] border-t border-line pt-4">
                <PreviewRow k="You receive" v={`${usdc(sharesOut)} rUSDC`} />
                <PreviewRow k="Current APY" v={<MockApy />} accent />
                <PreviewRow k="Est. yearly" v={<MockYearly amt={Number(depositAmt) || 0} />} />
              </div>
              <button onClick={handleDeposit} disabled={!!busy} className="btn-primary mt-auto w-full !py-3.5 text-[15px]">
                {busy === "Approving USDC…" || busy === "Depositing…" ? <><Spinner /> {busy}</> : `Deposit ${depositAmt || "0"} USDC`}
              </button>
            </>
          ) : (
            <>
              <label className="field-label">Amount</label>
              <div className="mt-2 flex items-center rounded-[11px] border border-green px-[15px] py-3 ring-[3px] ring-green/10 focus-within:ring-green/20">
                <input
                  inputMode="numeric"
                  placeholder="0"
                  value={withdrawShares}
                  onChange={(e) => setWithdrawShares(e.target.value)}
                  className="w-full border-none font-mono text-[22px] font-semibold text-ink outline-none placeholder:text-faintest"
                />
                <span className="font-mono text-xs font-semibold text-slate">rUSDC</span>
              </div>
              <div className="mt-2 flex justify-between font-mono text-[11px] text-faint">
                <span>You hold: {usdc(shareBal)} rUSDC</span>
                <button onClick={() => setWithdrawShares(String(Number(shareBal) / 1e6))} className="font-semibold text-green">MAX</button>
              </div>
              <div className="mt-[18px] flex flex-col gap-[11px] border-t border-line pt-4">
                <PreviewRow k="You receive" v={`${usdc(valueOut)} USDC`} />
                <PreviewRow k="Available now" v={`${usdc(availV)} USDC`} />
              </div>
              <button onClick={handleWithdraw} disabled={!!busy} className="btn-primary mt-auto w-full !py-3.5 text-[15px]">
                {busy === "Withdrawing…" ? <><Spinner /> Withdrawing…</> : "Withdraw"}
              </button>
            </>
          )}

          <div className="mt-2.5 text-center font-mono text-[10.5px] text-faintest">
            No lockup · withdraw subject to liquidity ·{" "}
            <button onClick={handleFaucet} disabled={!!busy} className="font-semibold text-green">Get test USDC</button>
          </div>

          {error && (
            <p className="mt-3 whitespace-pre-wrap break-words rounded-[9px] border border-[#E7C7C4] bg-[#F7E6E4] px-3 py-2 text-xs text-[#A6332E]">{error}</p>
          )}
          {txHash && (
            <p className="mt-3 flex items-center gap-2 rounded-[9px] border border-[#CFE6DA] bg-[#EAF4EE] px-3 py-2 text-xs text-green">
              Confirmed · <HexLink value={txHash} kind="tx" />
            </p>
          )}
        </div>

        {/* right column */}
        <div className="flex min-w-0 flex-1 flex-col gap-4">
          {/* position row */}
          <div className="grid grid-cols-2 gap-[18px] rounded-[14px] border border-line bg-white p-5 lg:grid-cols-4">
            <MiniStat label="YOUR BALANCE" value={`$${usdc(myValue)}`} />
            <MiniStat label="POOL SHARE" value={`${sharePct.toFixed(2)}%`} />
            <MiniStat label="EARNED · ALL TIME" value={<MockEarned value={myValue} />} accent />
            <MiniStat label="AVG APY" value={<MockAvgApy />} />
          </div>

          {/* utilization + apy breakdown */}
          <div className="grid flex-1 gap-4 lg:grid-cols-2">
            <div className="flex flex-col rounded-[14px] border border-line bg-white p-5">
              <div className="text-[13px] font-bold text-ink">Utilization</div>
              <div className="mt-3.5 font-mono text-[34px] font-semibold text-ink">{utilPct.toFixed(1)}%</div>
              <div className="mt-0.5 text-xs text-faint">{compactUsd(deployedV)} deployed of {compactUsd(ta)}</div>
              <div className="mt-4 h-2.5 overflow-hidden rounded-md bg-line">
                <div className="h-full bg-gradient-to-r from-risk-a to-green" style={{ width: `${Math.min(100, utilPct)}%` }} />
              </div>
              <div className="mt-auto flex justify-between pt-4 font-mono text-[11px] text-faint">
                <span>● {compactUsd(availV)} idle</span>
                <span className="text-green">target 75–85%</span>
              </div>
            </div>

            <ApyBreakdown />
          </div>
        </div>
      </div>
    </>
  );
}

/* ----------------------------------------------------------------- pieces -- */

function PreviewRow({ k, v, accent }: { k: string; v: React.ReactNode; accent?: boolean }) {
  return (
    <div className="flex items-center justify-between text-[12.5px]">
      <span className="text-muted">{k}</span>
      <span className={`font-mono font-semibold ${accent ? "text-green" : "text-ink"}`}>{v}</span>
    </div>
  );
}

function MiniStat({ label, value, accent }: { label: string; value: React.ReactNode; accent?: boolean }) {
  return (
    <div>
      <div className="font-mono text-[10.5px] text-faint">{label}</div>
      <div className={`mt-1.5 font-mono text-[22px] font-semibold ${accent ? "text-green" : "text-ink"}`}>{value}</div>
    </div>
  );
}

// MOCK: no APY computation exists; the pool exposes lifetime $ yield only.
function MockApy() { useMockWarning("Pool — current APY"); return <>9.6%</>; }
function MockAvgApy() { useMockWarning("Pool — avg APY"); return <>9.4%</>; }
function MockYearly({ amt }: { amt: number }) {
  useMockWarning("Pool — est. yearly");
  return <>+${(amt * 0.096).toLocaleString(undefined, { maximumFractionDigits: 0 })}</>;
}
function MockEarned({ value }: { value: bigint }) {
  // MOCK: per-LP cost basis isn't tracked on-chain, so realized earnings are a placeholder.
  useMockWarning("Pool — earned all-time");
  const e = Number(value) / 1e6 * 0.025;
  return <>+${e.toLocaleString(undefined, { maximumFractionDigits: 0 })}</>;
}

function ApyBreakdown() {
  // MOCK: the gross-yield / expected-loss / fee breakdown has no backend source.
  useMockWarning("Pool — APY breakdown");
  return (
    <div className="flex flex-col rounded-[14px] border border-line bg-white p-5">
      <div className="text-[13px] font-bold text-ink">APY breakdown</div>
      <div className="mt-4 flex flex-col gap-3">
        <BreakRow k="Gross invoice yield" v="+12.8%" />
        <BreakRow k="Expected loss (model)" v="−2.1%" red />
        <BreakRow k="Protocol fee" v="−1.1%" red />
        <div className="h-px bg-line" />
        <div className="flex items-center justify-between text-[13.5px]">
          <span className="font-bold text-ink">Net APY</span>
          <span className="font-mono text-base font-bold text-green">9.6%</span>
        </div>
      </div>
    </div>
  );
}

function BreakRow({ k, v, red }: { k: string; v: string; red?: boolean }) {
  return (
    <div className="flex items-center justify-between text-[12.5px]">
      <span className="text-muted">{k}</span>
      <span className={`font-mono font-semibold ${red ? "text-[#A6332E]" : "text-ink"}`}>{v}</span>
    </div>
  );
}
