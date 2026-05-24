// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

// TODO Day 5 — deploy all four contracts and wire up roles
// Order: InvoiceNFT → ModelRegistry → PaymentOracle → FactoringPool
// Role grants:
//   nft.MINTER_ROLE      → agentAddress
//   nft.UPDATER_ROLE     → address(pool)
//   pool.AGENT_ROLE      → agentAddress
//   pool.RESOLVER_ROLE   → address(oracle)
//   registry.REGISTRAR_ROLE → agentAddress
//   oracle.setFactoringPool(address(pool))
// Reads: AGENT_PRIVATE_KEY, USDC_ADDRESS, AGENT_ADDRESS from env
