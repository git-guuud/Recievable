// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

// TODO Day 4 — LP capital pool that funds approved invoices
// Functions: deposit, withdraw, fundInvoice, resolveInvoice, executeRecourse
// Roles: AGENT_ROLE (mints + funds), RESOLVER_ROLE (PaymentOracle)
// Reentrancy guards on all fund-moving functions
// See design.md §5.2
