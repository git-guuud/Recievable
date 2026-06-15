// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

import {Test} from "forge-std/Test.sol";
import {IAccessControl} from "@openzeppelin/contracts/access/IAccessControl.sol";
import {PaymentOracle, IResolvablePool} from "../src/PaymentOracle.sol";

/// @dev Records the last resolveInvoice call so we can assert the oracle forwarded correctly.
contract StubPool is IResolvablePool {
    uint256 public lastInvoiceId;
    bool public lastPaid;
    uint256 public lastAmount;
    uint256 public callCount;

    function resolveInvoice(uint256 tokenId, bool paid, uint256 amountReceived) external {
        lastInvoiceId = tokenId;
        lastPaid = paid;
        lastAmount = amountReceived;
        callCount++;
    }
}

contract PaymentOracleTest is Test {
    PaymentOracle oracle;
    StubPool poolStub;

    address admin = makeAddr("admin");
    address signer1 = makeAddr("signer1");
    address signer2 = makeAddr("signer2");
    address signer3 = makeAddr("signer3");
    address stranger = makeAddr("stranger");

    uint256 constant INVOICE = 7;
    uint256 constant AMOUNT = 100e6;

    function _deploy(uint256 quorum) internal {
        address[] memory signers = new address[](3);
        signers[0] = signer1;
        signers[1] = signer2;
        signers[2] = signer3;
        oracle = new PaymentOracle(admin, signers, quorum);
        poolStub = new StubPool();
        vm.prank(admin);
        oracle.setFactoringPool(address(poolStub));
    }

    function test_constructor_invalid_quorum_reverts() public {
        address[] memory signers = new address[](2);
        signers[0] = signer1;
        signers[1] = signer2;
        vm.expectRevert(PaymentOracle.InvalidQuorum.selector);
        new PaymentOracle(admin, signers, 3); // quorum > signers
        vm.expectRevert(PaymentOracle.InvalidQuorum.selector);
        new PaymentOracle(admin, signers, 0);
    }

    function test_propose_confirm_execute() public {
        _deploy(2);

        vm.prank(signer1);
        uint256 id = oracle.propose(INVOICE, true, AMOUNT);
        assertEq(id, 0);
        assertEq(oracle.getProposal(id).confirmations, 1);

        vm.prank(signer2);
        oracle.confirm(id);
        assertEq(oracle.getProposal(id).confirmations, 2);

        vm.prank(signer1);
        oracle.execute(id);

        assertTrue(oracle.getProposal(id).executed);
        assertEq(poolStub.callCount(), 1);
        assertEq(poolStub.lastInvoiceId(), INVOICE);
        assertTrue(poolStub.lastPaid());
        assertEq(poolStub.lastAmount(), AMOUNT);
    }

    function test_double_confirm_reverts() public {
        _deploy(2);
        vm.prank(signer1);
        uint256 id = oracle.propose(INVOICE, true, AMOUNT); // proposer already counted

        vm.prank(signer1);
        vm.expectRevert(
            abi.encodeWithSelector(PaymentOracle.AlreadyConfirmed.selector, id, signer1)
        );
        oracle.confirm(id);
    }

    function test_execute_without_quorum_reverts() public {
        _deploy(2);
        vm.prank(signer1);
        uint256 id = oracle.propose(INVOICE, true, AMOUNT); // 1 confirmation, quorum 2

        vm.prank(signer1);
        vm.expectRevert(
            abi.encodeWithSelector(PaymentOracle.QuorumNotReached.selector, uint32(1), uint256(2))
        );
        oracle.execute(id);
        assertEq(poolStub.callCount(), 0);
    }

    function test_pool_not_set_reverts() public {
        // Deploy WITHOUT wiring a pool, quorum 1 so a single proposer reaches quorum.
        address[] memory signers = new address[](1);
        signers[0] = signer1;
        oracle = new PaymentOracle(admin, signers, 1);

        vm.prank(signer1);
        uint256 id = oracle.propose(INVOICE, false, 0);

        vm.prank(signer1);
        vm.expectRevert(PaymentOracle.PoolNotSet.selector);
        oracle.execute(id);
    }

    function test_execute_twice_reverts() public {
        _deploy(1);
        vm.prank(signer1);
        uint256 id = oracle.propose(INVOICE, true, AMOUNT);
        vm.prank(signer1);
        oracle.execute(id);

        vm.prank(signer1);
        vm.expectRevert(abi.encodeWithSelector(PaymentOracle.AlreadyExecuted.selector, id));
        oracle.execute(id);
    }

    function test_confirm_unknown_proposal_reverts() public {
        _deploy(2);
        vm.prank(signer1);
        vm.expectRevert(abi.encodeWithSelector(PaymentOracle.UnknownProposal.selector, uint256(0)));
        oracle.confirm(0);
    }

    function test_propose_unauthorized_reverts() public {
        _deploy(2);
        bytes32 role = oracle.SIGNER_ROLE();
        vm.expectRevert(
            abi.encodeWithSelector(
                IAccessControl.AccessControlUnauthorizedAccount.selector, stranger, role
            )
        );
        vm.prank(stranger);
        oracle.propose(INVOICE, true, AMOUNT);
    }

    function test_setPool_unauthorized_reverts() public {
        _deploy(2);
        vm.expectRevert(
            abi.encodeWithSelector(
                IAccessControl.AccessControlUnauthorizedAccount.selector, stranger, bytes32(0)
            )
        );
        vm.prank(stranger);
        oracle.setFactoringPool(address(poolStub));
    }
}
