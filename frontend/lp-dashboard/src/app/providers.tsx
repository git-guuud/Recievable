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

const queryClient = new QueryClient();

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
