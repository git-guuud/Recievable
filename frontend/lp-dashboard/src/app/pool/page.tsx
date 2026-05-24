// TODO Day 12-13 — Pool stats + deposit/withdraw
// Stats: totalAssets, utilization%, LP position (shares → USDC value), current APY estimate
// Deposit: approve USDC → deposit(amount)
// Withdraw: withdraw(shares)
// Reads via wagmi; writes via underwriting agent API (frontend never writes chain directly)
// Wait — LP deposit/withdraw are direct pool interactions, not via agent. These are safe to call directly.
export default function PoolPage() {
  return <main>TODO: pool</main>;
}
