// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

import {Test} from "forge-std/Test.sol";
import {IAccessControl} from "@openzeppelin/contracts/access/IAccessControl.sol";
import {IssuerRegistry} from "../src/IssuerRegistry.sol";

contract IssuerRegistryTest is Test {
    IssuerRegistry registry;

    address admin = makeAddr("admin");
    address agent = makeAddr("agent"); // REGISTRAR_ROLE
    address stranger = makeAddr("stranger");
    address issuer = makeAddr("issuer");

    bytes32 constant APP_HASH = keccak256("sumsub-applicant-123");

    event IssuerStatusUpdated(
        address indexed issuer, IssuerRegistry.Status indexed status, bytes32 applicantIdHash
    );

    function setUp() public {
        registry = new IssuerRegistry(admin, agent);
    }

    function _approve(address who) internal {
        vm.prank(agent);
        registry.setStatus(who, IssuerRegistry.Status.Approved, APP_HASH);
    }

    function test_default_state_is_none() public view {
        assertEq(uint8(registry.statusOf(issuer)), uint8(IssuerRegistry.Status.None));
        assertFalse(registry.isApproved(issuer));
        IssuerRegistry.Issuer memory rec = registry.getIssuer(issuer);
        assertEq(uint8(rec.status), uint8(IssuerRegistry.Status.None));
        assertEq(rec.applicantIdHash, bytes32(0));
        assertEq(rec.updatedAt, 0);
    }

    function test_setStatus_approved() public {
        vm.expectEmit(true, true, true, true);
        emit IssuerStatusUpdated(issuer, IssuerRegistry.Status.Approved, APP_HASH);
        _approve(issuer);

        assertTrue(registry.isApproved(issuer));
        IssuerRegistry.Issuer memory rec = registry.getIssuer(issuer);
        assertEq(uint8(rec.status), uint8(IssuerRegistry.Status.Approved));
        assertEq(rec.applicantIdHash, APP_HASH);
        assertEq(rec.updatedAt, uint64(block.timestamp));
    }

    function test_setStatus_pending_then_approved_overwrites() public {
        vm.prank(agent);
        registry.setStatus(issuer, IssuerRegistry.Status.Pending, APP_HASH);
        assertEq(uint8(registry.statusOf(issuer)), uint8(IssuerRegistry.Status.Pending));
        assertFalse(registry.isApproved(issuer));

        _approve(issuer);
        assertTrue(registry.isApproved(issuer));
    }

    function test_setStatus_rejected_not_approved() public {
        vm.prank(agent);
        registry.setStatus(issuer, IssuerRegistry.Status.Rejected, APP_HASH);
        assertFalse(registry.isApproved(issuer));
    }

    function test_setStatus_unauthorized_reverts() public {
        bytes32 role = registry.REGISTRAR_ROLE();
        vm.expectRevert(
            abi.encodeWithSelector(
                IAccessControl.AccessControlUnauthorizedAccount.selector, stranger, role
            )
        );
        vm.prank(stranger);
        registry.setStatus(issuer, IssuerRegistry.Status.Approved, APP_HASH);
    }

    function test_setStatus_zero_issuer_reverts() public {
        vm.prank(agent);
        vm.expectRevert(IssuerRegistry.ZeroIssuer.selector);
        registry.setStatus(address(0), IssuerRegistry.Status.Approved, APP_HASH);
    }

    function test_revoke_flips_to_rejected() public {
        _approve(issuer);
        assertTrue(registry.isApproved(issuer));

        vm.warp(block.timestamp + 100);
        vm.expectEmit(true, true, true, true);
        emit IssuerStatusUpdated(issuer, IssuerRegistry.Status.Rejected, APP_HASH);
        vm.prank(admin);
        registry.revoke(issuer);

        assertFalse(registry.isApproved(issuer));
        IssuerRegistry.Issuer memory rec = registry.getIssuer(issuer);
        assertEq(uint8(rec.status), uint8(IssuerRegistry.Status.Rejected));
        // Applicant hash retained for audit; timestamp bumped.
        assertEq(rec.applicantIdHash, APP_HASH);
        assertEq(rec.updatedAt, uint64(block.timestamp));
    }

    function test_revoke_unauthorized_reverts() public {
        _approve(issuer);
        vm.prank(agent); // has REGISTRAR_ROLE but not DEFAULT_ADMIN_ROLE
        vm.expectRevert(
            abi.encodeWithSelector(
                IAccessControl.AccessControlUnauthorizedAccount.selector,
                agent,
                bytes32(0) // DEFAULT_ADMIN_ROLE
            )
        );
        registry.revoke(issuer);
    }

    function test_revoke_unknown_issuer_reverts() public {
        vm.prank(admin);
        vm.expectRevert(abi.encodeWithSelector(IssuerRegistry.UnknownIssuer.selector, issuer));
        registry.revoke(issuer);
    }
}
