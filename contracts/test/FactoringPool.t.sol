// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

import {Test} from "forge-std/Test.sol";
import {InvoiceNFT} from "../src/InvoiceNFT.sol";
import {FactoringPool} from "../src/FactoringPool.sol";
import {MockUSDC} from "../src/MockUSDC.sol";

contract FactoringPoolTest is Test {
    MockUSDC usdc;
    InvoiceNFT nft;
    FactoringPool pool;

    address admin = makeAddr("admin");
    address agent = makeAddr("agent");
    address resolver = makeAddr("resolver"); // RESOLVER_ROLE (oracle stand-in)
    address lp1 = makeAddr("lp1");
    address lp2 = makeAddr("lp2");
    address issuer = makeAddr("issuer");

    uint256 constant USDC1 = 1e6; // 1 USDC
    uint256 constant FACE = 100 * USDC1;
    uint256 constant ADVANCE = 80 * USDC1;
    uint256 constant RESERVE = 10 * USDC1;

    function setUp() public {
        usdc = new MockUSDC();
        nft = new InvoiceNFT(admin, agent);
        pool = new FactoringPool(admin, agent, usdc, nft);

        vm.startPrank(admin);
        nft.grantRole(nft.UPDATER_ROLE(), address(pool));
        pool.grantRole(pool.RESOLVER_ROLE(), resolver);
        vm.stopPrank();
    }

    // -- helpers -----------------------------------------------------------
    function _deposit(address lp, uint256 amount) internal {
        usdc.mint(lp, amount);
        vm.startPrank(lp);
        usdc.approve(address(pool), amount);
        pool.deposit(amount);
        vm.stopPrank();
    }

    function _mintInvoice(bytes32 pledge) internal returns (uint256 id) {
        InvoiceNFT.MintParams memory p = InvoiceNFT.MintParams({
            issuer: issuer,
            payerId: keccak256("payer"),
            pledgeHash: pledge,
            faceValue: FACE,
            advanceAmount: ADVANCE,
            reserveAmount: RESERVE,
            dueDate: uint64(block.timestamp + 30 days),
            riskGrade: InvoiceNFT.RiskGrade.B,
            discountBps: 1000,
            modelRegistryHash: keccak256("model_v1"),
            ipfsDocHash: "ipfs://doc",
            underwriterSig: hex"01"
        });
        vm.prank(agent);
        id = nft.mint(p);
    }

    function _fund(bytes32 pledge) internal returns (uint256 id) {
        id = _mintInvoice(pledge);
        // Issuer posts the reserve collateral.
        usdc.mint(issuer, RESERVE);
        vm.prank(issuer);
        usdc.approve(address(pool), RESERVE);
        vm.prank(agent);
        pool.fundInvoice(id);
    }

    // -- tests -------------------------------------------------------------
    function test_deposit_and_shares() public {
        _deposit(lp1, 1000 * USDC1);
        assertEq(pool.shares(lp1), 1000 * USDC1); // 1:1 first deposit
        assertEq(pool.totalShares(), 1000 * USDC1);
        assertEq(pool.totalAssets(), 1000 * USDC1);

        _deposit(lp2, 500 * USDC1);
        assertEq(pool.shares(lp2), 500 * USDC1); // price still 1.0
        assertEq(pool.totalAssets(), 1500 * USDC1);
    }

    function test_fund_invoice() public {
        _deposit(lp1, 1000 * USDC1);
        uint256 id = _fund(keccak256("inv1"));

        assertEq(uint8(nft.statusOf(id)), uint8(InvoiceNFT.Status.Funded));
        assertEq(usdc.balanceOf(issuer), ADVANCE); // received advance (reserve round-tripped)
        assertEq(pool.totalDeployed(), ADVANCE);
        assertEq(pool.totalReserves(), RESERVE);
        assertEq(pool.totalAssets(), 1000 * USDC1); // funding is NAV-neutral
        assertEq(pool.availableLiquidity(), 1000 * USDC1 - ADVANCE);
    }

    function test_resolve_paid() public {
        _deposit(lp1, 1000 * USDC1);
        uint256 id = _fund(keccak256("inv1"));

        // Buyer pays the face value into the pool (MOCK: out-of-band settlement).
        usdc.mint(address(pool), FACE);

        vm.prank(resolver);
        pool.resolveInvoice(id, true, FACE);

        assertEq(uint8(nft.statusOf(id)), uint8(InvoiceNFT.Status.Repaid));
        assertEq(usdc.balanceOf(issuer), ADVANCE + RESERVE); // advance + reserve returned
        assertEq(pool.totalDeployed(), 0);
        assertEq(pool.totalReserves(), 0);
        assertEq(pool.realizedYield(), FACE - ADVANCE); // 20 USDC discount
        assertEq(pool.totalAssets(), 1000 * USDC1 + (FACE - ADVANCE));
    }

    function test_resolve_defaulted_absorbs_reserve() public {
        _deposit(lp1, 1000 * USDC1);
        uint256 id = _fund(keccak256("inv1"));

        vm.prank(resolver);
        pool.resolveInvoice(id, false, 0); // buyer never paid

        assertEq(uint8(nft.statusOf(id)), uint8(InvoiceNFT.Status.Defaulted));
        assertEq(pool.totalDeployed(), 0);
        assertEq(pool.totalReserves(), 0);
        // Loss = advance - reserve; the reserve absorbed the first 10 USDC.
        assertEq(pool.realizedLoss(), ADVANCE - RESERVE);
        assertEq(pool.totalAssets(), 1000 * USDC1 - (ADVANCE - RESERVE));
        assertEq(usdc.balanceOf(issuer), ADVANCE); // issuer keeps advance, loses reserve
    }

    function test_withdraw() public {
        _deposit(lp1, 1000 * USDC1);
        vm.prank(lp1);
        uint256 got = pool.withdraw(400 * USDC1);

        assertEq(got, 400 * USDC1); // price 1.0
        assertEq(usdc.balanceOf(lp1), 400 * USDC1);
        assertEq(pool.shares(lp1), 600 * USDC1);
        assertEq(pool.totalAssets(), 600 * USDC1);
    }

    function test_withdraw_yield_accrues_to_lp() public {
        _deposit(lp1, 1000 * USDC1);
        uint256 id = _fund(keccak256("inv1"));
        usdc.mint(address(pool), FACE);
        vm.prank(resolver);
        pool.resolveInvoice(id, true, FACE);

        // NAV is now 1020 for 1000 shares; full withdrawal returns 1020.
        uint256 sh = pool.shares(lp1);
        vm.prank(lp1);
        uint256 got = pool.withdraw(sh);
        assertEq(got, 1000 * USDC1 + (FACE - ADVANCE));
    }

    function test_utilization_bps() public {
        _deposit(lp1, 1000 * USDC1);
        assertEq(pool.utilizationBps(), 0);
        _fund(keccak256("inv1"));
        // 80 deployed / 1000 assets = 800 bps
        assertEq(pool.utilizationBps(), 800);
    }

    function test_insufficient_liquidity_fund_reverts() public {
        _deposit(lp1, 50 * USDC1); // less than the 80 advance
        uint256 id = _mintInvoice(keccak256("inv1"));
        usdc.mint(issuer, RESERVE);
        vm.prank(issuer);
        usdc.approve(address(pool), RESERVE);

        vm.prank(agent);
        vm.expectRevert(
            abi.encodeWithSelector(FactoringPool.InsufficientLiquidity.selector, ADVANCE, 50 * USDC1)
        );
        pool.fundInvoice(id);
    }

    function test_insufficient_liquidity_withdraw_reverts() public {
        _deposit(lp1, 1000 * USDC1);
        _fund(keccak256("inv1")); // 80 deployed, idle = 920

        uint256 avail = pool.availableLiquidity();
        assertEq(avail, 1000 * USDC1 - ADVANCE);
        // Try to withdraw all shares (worth 1000) but only 920 is liquid.
        vm.prank(lp1);
        vm.expectRevert(
            abi.encodeWithSelector(
                FactoringPool.InsufficientLiquidity.selector, 1000 * USDC1, avail
            )
        );
        pool.withdraw(1000 * USDC1);
    }

    function test_fund_unauthorized_reverts() public {
        _deposit(lp1, 1000 * USDC1);
        uint256 id = _mintInvoice(keccak256("inv1"));
        vm.prank(lp1); // not AGENT_ROLE
        vm.expectRevert();
        pool.fundInvoice(id);
    }

    function test_resolve_not_funded_reverts() public {
        uint256 id = _mintInvoice(keccak256("inv1")); // still Pending
        vm.prank(resolver);
        vm.expectRevert(abi.encodeWithSelector(FactoringPool.InvoiceNotFunded.selector, id));
        pool.resolveInvoice(id, true, FACE);
    }
}
