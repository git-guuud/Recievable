// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

// TODO Day 5 — multisig-controlled oracle that marks invoices paid/defaulted
// MOCK: v1 admin-attested; production replaces with PSP attestation — see design.md §7.2
// Functions: propose(invoiceId, paid, amount), confirm(proposalId), execute(proposalId)
// execute calls FactoringPool.resolveInvoice once quorum reached
