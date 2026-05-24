// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

// TODO Day 4 — ERC-721 tokenized trade receivable
// Fields: issuer, payerIdentifier (hashed), faceValue, advanceAmount, reserveAmount,
//         dueDate, riskGrade, discountBps, ipfsDocHash, modelRegistryHash, underwriterSig, status
// Roles: MINTER_ROLE (agent), UPDATER_ROLE (FactoringPool + PaymentOracle)
// See design.md §5.2
