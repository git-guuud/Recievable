// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

import {Test} from "forge-std/Test.sol";
import {IAccessControl} from "@openzeppelin/contracts/access/IAccessControl.sol";
import {InvoiceNFT} from "../src/InvoiceNFT.sol";

contract InvoiceNFTTest is Test {
    InvoiceNFT nft;

    address admin = makeAddr("admin");
    address agent = makeAddr("agent"); // MINTER_ROLE
    address updater = makeAddr("updater"); // UPDATER_ROLE (pool/oracle stand-in)
    address issuer = makeAddr("issuer");
    address stranger = makeAddr("stranger");

    bytes32 constant PAYER = keccak256("ACME Corp");
    bytes32 constant PLEDGE = keccak256("ACME-INV-001-100000000");
    bytes32 constant MODEL_HASH = keccak256("model_v1");

    function setUp() public {
        nft = new InvoiceNFT(admin, agent);
        bytes32 updaterRole = nft.UPDATER_ROLE();
        vm.prank(admin);
        nft.grantRole(updaterRole, updater);
    }

    function _params(bytes32 pledge) internal view returns (InvoiceNFT.MintParams memory) {
        return InvoiceNFT.MintParams({
            issuer: issuer,
            payerId: PAYER,
            pledgeHash: pledge,
            faceValue: 100_000000, // 100 USDC (6dp)
            advanceAmount: 80_000000,
            reserveAmount: 10_000000,
            dueDate: uint64(block.timestamp + 30 days),
            riskGrade: InvoiceNFT.RiskGrade.B,
            discountBps: 1000,
            modelRegistryHash: MODEL_HASH,
            ipfsDocHash: "ipfs://QmDoc",
            underwriterSig: hex"deadbeef"
        });
    }

    function _mint(bytes32 pledge) internal returns (uint256) {
        vm.prank(agent);
        return nft.mint(_params(pledge));
    }

    function test_mint_success() public {
        uint256 id = _mint(PLEDGE);
        assertEq(id, 0);
        assertEq(nft.ownerOf(id), issuer);
        assertEq(nft.totalMinted(), 1);
        assertTrue(nft.isPledged(PLEDGE));

        InvoiceNFT.Invoice memory inv = nft.getMetadata(id);
        assertEq(inv.issuer, issuer);
        assertEq(inv.faceValue, 100_000000);
        assertEq(inv.advanceAmount, 80_000000);
        assertEq(inv.modelRegistryHash, MODEL_HASH);
        assertEq(uint8(inv.status), uint8(InvoiceNFT.Status.Pending));
        assertEq(uint8(inv.riskGrade), uint8(InvoiceNFT.RiskGrade.B));
    }

    function test_mint_double_pledge_reverts() public {
        uint256 first = _mint(PLEDGE);
        vm.prank(agent);
        vm.expectRevert(
            abi.encodeWithSelector(InvoiceNFT.DoublePledge.selector, PLEDGE, first)
        );
        nft.mint(_params(PLEDGE));
    }

    function test_mint_unauthorized_reverts() public {
        bytes32 role = nft.MINTER_ROLE();
        vm.expectRevert(
            abi.encodeWithSelector(
                IAccessControl.AccessControlUnauthorizedAccount.selector, stranger, role
            )
        );
        vm.prank(stranger);
        nft.mint(_params(PLEDGE));
    }

    function test_mint_advance_plus_reserve_exceeds_face_reverts() public {
        InvoiceNFT.MintParams memory p = _params(PLEDGE);
        p.advanceAmount = 95_000000;
        p.reserveAmount = 10_000000; // 105 > 100 face
        vm.prank(agent);
        vm.expectRevert(InvoiceNFT.AdvancePlusReserveExceedsFace.selector);
        nft.mint(p);
    }

    function test_updateStatus_pending_to_funded() public {
        uint256 id = _mint(PLEDGE);
        vm.prank(updater);
        nft.updateStatus(id, InvoiceNFT.Status.Funded);
        assertEq(uint8(nft.statusOf(id)), uint8(InvoiceNFT.Status.Funded));
    }

    function test_updateStatus_invalid_transition_reverts() public {
        uint256 id = _mint(PLEDGE); // Pending
        // Pending -> Repaid is not allowed (must fund first).
        vm.prank(updater);
        vm.expectRevert(
            abi.encodeWithSelector(
                InvoiceNFT.InvalidStatusTransition.selector,
                InvoiceNFT.Status.Pending,
                InvoiceNFT.Status.Repaid
            )
        );
        nft.updateStatus(id, InvoiceNFT.Status.Repaid);
    }

    function test_updateStatus_terminal_is_final() public {
        uint256 id = _mint(PLEDGE);
        vm.startPrank(updater);
        nft.updateStatus(id, InvoiceNFT.Status.Funded);
        nft.updateStatus(id, InvoiceNFT.Status.Repaid);
        vm.expectRevert(
            abi.encodeWithSelector(
                InvoiceNFT.InvalidStatusTransition.selector,
                InvoiceNFT.Status.Repaid,
                InvoiceNFT.Status.Defaulted
            )
        );
        nft.updateStatus(id, InvoiceNFT.Status.Defaulted);
        vm.stopPrank();
    }

    function test_updateStatus_unauthorized_reverts() public {
        uint256 id = _mint(PLEDGE);
        bytes32 role = nft.UPDATER_ROLE();
        vm.expectRevert(
            abi.encodeWithSelector(
                IAccessControl.AccessControlUnauthorizedAccount.selector, stranger, role
            )
        );
        vm.prank(stranger);
        nft.updateStatus(id, InvoiceNFT.Status.Funded);
    }

    function test_getMetadata_not_found_reverts() public {
        vm.expectRevert(abi.encodeWithSelector(InvoiceNFT.UnknownToken.selector, uint256(99)));
        nft.getMetadata(99);
    }
}
