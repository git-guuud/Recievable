// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

// TODO Day 5 — on-chain registry of risk model versions
// Each entry: modelHash (sha256), trainingDataRange, featureSetVersion,
//             deployer, deployedAt, brierScoreBps, active
// Roles: REGISTRAR_ROLE (agent), DEFAULT_ADMIN_ROLE (deactivate)
// See design.md §5.2
