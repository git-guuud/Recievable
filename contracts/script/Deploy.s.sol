// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

import {Script, console2} from "forge-std/Script.sol";
import {IERC20} from "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import {InvoiceNFT} from "../src/InvoiceNFT.sol";
import {ModelRegistry} from "../src/ModelRegistry.sol";
import {IssuerRegistry} from "../src/IssuerRegistry.sol";
import {PaymentOracle} from "../src/PaymentOracle.sol";
import {FactoringPool} from "../src/FactoringPool.sol";
import {MockUSDC} from "../src/MockUSDC.sol";

/// @notice Deploys the four core contracts and wires roles (design.md §5.2, Day 5).
/// @dev Env:
///        AGENT_PRIVATE_KEY  - broadcaster; becomes admin (DEFAULT_ADMIN_ROLE everywhere).
///        AGENT_ADDRESS      - hot key for the underwriting agent; gets MINTER/AGENT/
///                             REGISTRAR/SIGNER. Defaults to the deployer if unset.
///        USDC_ADDRESS       - settlement token. If unset, a MockUSDC is deployed (testnet).
contract Deploy is Script {
    function run()
        external
        returns (
            InvoiceNFT nft,
            ModelRegistry registry,
            IssuerRegistry issuers,
            PaymentOracle oracle,
            FactoringPool pool,
            address usdc
        )
    {
        uint256 pk = vm.envUint("AGENT_PRIVATE_KEY");
        address deployer = vm.addr(pk); // admin
        address agent = vm.envOr("AGENT_ADDRESS", deployer);
        address usdcEnv = vm.envOr("USDC_ADDRESS", address(0));

        vm.startBroadcast(pk);

        // Settlement token: real testnet USDC, or a mock if none configured.
        if (usdcEnv == address(0)) {
            // MOCK: no USDC_ADDRESS provided — deploy play-money USDC (design.md stack).
            MockUSDC mock = new MockUSDC();
            usdc = address(mock);
            console2.log("WARNING: deployed MockUSDC (no USDC_ADDRESS set):", usdc);
        } else {
            usdc = usdcEnv;
        }

        // Deploy order: InvoiceNFT -> ModelRegistry -> PaymentOracle -> FactoringPool.
        // Constructors already grant the agent its MINTER / REGISTRAR / AGENT / SIGNER roles;
        // `deployer` holds DEFAULT_ADMIN_ROLE so it can wire the cross-contract roles below.
        nft = new InvoiceNFT(deployer, agent);
        registry = new ModelRegistry(deployer, agent);

        // KYB registry (design.md §6.2): agent records Sumsub outcomes, gates funding.
        issuers = new IssuerRegistry(deployer, agent);

        // MOCK (design.md §7.2): v1 oracle is a 1-of-1 multisig held by the agent.
        // The contract supports N-of-M; production raises the signer set + quorum.
        address[] memory signers = new address[](1);
        signers[0] = agent;
        oracle = new PaymentOracle(deployer, signers, 1);

        pool = new FactoringPool(deployer, agent, IERC20(usdc), nft);

        // Cross-contract wiring (admin-only).
        nft.grantRole(nft.UPDATER_ROLE(), address(pool)); // pool advances invoice status
        pool.grantRole(pool.RESOLVER_ROLE(), address(oracle)); // oracle settles invoices
        oracle.setFactoringPool(address(pool));

        vm.stopBroadcast();

        console2.log("InvoiceNFT:   ", address(nft));
        console2.log("ModelRegistry:", address(registry));
        console2.log("IssuerRegistry:", address(issuers));
        console2.log("PaymentOracle:", address(oracle));
        console2.log("FactoringPool:", address(pool));
        console2.log("USDC:         ", usdc);
        console2.log("admin:        ", deployer);
        console2.log("agent:        ", agent);
    }
}
