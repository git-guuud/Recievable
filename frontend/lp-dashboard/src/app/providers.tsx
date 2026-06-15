"use client";

import { PrivyProvider } from "@privy-io/react-auth";
import { WagmiProvider, createConfig } from "@privy-io/wagmi";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { http } from "wagmi";
import { mantleSepolia } from "../lib/chains";

const wagmiConfig = createConfig({
  chains: [mantleSepolia],
  transports: { [mantleSepolia.id]: http() },
});

// Chain reads hit Mantle's load-balanced public RPC, which has read-replica lag.
// React Query's default refetch-on-window-focus made dashboard values visibly flicker
// between replica snapshots every time the tab regained focus. Read on mount and on
// explicit refetch/invalidate (faucet/deposit/withdraw still call those) — not on focus.
const queryClient = new QueryClient({
  defaultOptions: {
    queries: { refetchOnWindowFocus: false, staleTime: 30_000 },
  },
});

export function Providers({ children }: { children: React.ReactNode }) {
  const appId = process.env.NEXT_PUBLIC_PRIVY_APP_ID;

  // Privy requires an appId; surface a clear message instead of a cryptic crash
  // when the env var is missing (common before secrets are wired).
  if (!appId) {
    return (
      <div style={{ padding: 24, fontFamily: "monospace" }}>
        NEXT_PUBLIC_PRIVY_APP_ID is not set — add it to .env.local to enable wallet connect.
      </div>
    );
  }

  return (
    <PrivyProvider
      appId={appId}
      config={{
        defaultChain: mantleSepolia,
        supportedChains: [mantleSepolia],
        embeddedWallets: { createOnLogin: "users-without-wallets" },
      }}
    >
      <QueryClientProvider client={queryClient}>
        <WagmiProvider config={wagmiConfig}>{children}</WagmiProvider>
      </QueryClientProvider>
    </PrivyProvider>
  );
}
