// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

import {ERC20} from "@openzeppelin/contracts/token/ERC20/ERC20.sol";

/// @title MockUSDC
/// @notice MOCK: 6-decimal ERC-20 standing in for testnet USDC (design.md stack:
///         "testnet USDC or mock ERC-20"). Open `mint` — NEVER deploy to mainnet.
/// @dev Emits MockMint on every mint so it is obvious in logs/explorer that this
///      is play-money, not real USDC.
contract MockUSDC is ERC20 {
    event MockMint(address indexed to, uint256 amount);

    constructor() ERC20("Mock USDC", "mUSDC") {}

    function decimals() public pure override returns (uint8) {
        return 6;
    }

    /// @notice MOCK: anyone can mint test tokens.
    function mint(address to, uint256 amount) external {
        _mint(to, amount);
        emit MockMint(to, amount);
    }
}
