// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

import {Test} from "forge-std/Test.sol";
import {IAccessControl} from "@openzeppelin/contracts/access/IAccessControl.sol";
import {ModelRegistry} from "../src/ModelRegistry.sol";

contract ModelRegistryTest is Test {
    ModelRegistry registry;

    address admin = makeAddr("admin");
    address agent = makeAddr("agent"); // REGISTRAR_ROLE
    address stranger = makeAddr("stranger");

    bytes32 constant HASH_A = bytes32(uint256(0xA11CE));
    bytes32 constant HASH_B = bytes32(uint256(0xB0B));

    event ModelRegistered(
        uint256 indexed versionId,
        bytes32 indexed modelHash,
        uint32 featureSetVersion,
        uint32 brierScoreBps,
        address indexed deployer
    );

    function setUp() public {
        registry = new ModelRegistry(admin, agent);
    }

    function _register(bytes32 h) internal returns (uint256) {
        vm.prank(agent);
        return registry.registerModel(h, "2019-01..2020-06 HighRadius AR", 1, 1890);
    }

    function test_register_success() public {
        vm.expectEmit(true, true, true, true);
        emit ModelRegistered(0, HASH_A, 1, 1890, agent);
        uint256 id = _register(HASH_A);

        assertEq(id, 0);
        assertEq(registry.versionCount(), 1);

        ModelRegistry.ModelVersion memory v = registry.getModel(0);
        assertEq(v.modelHash, HASH_A);
        assertEq(v.featureSetVersion, 1);
        assertEq(v.brierScoreBps, 1890);
        assertEq(v.deployer, agent);
        assertTrue(v.active);
        assertEq(v.deployedAt, uint64(block.timestamp));
    }

    function test_register_unauthorized_reverts() public {
        bytes32 role = registry.REGISTRAR_ROLE();
        vm.expectRevert(
            abi.encodeWithSelector(
                IAccessControl.AccessControlUnauthorizedAccount.selector, stranger, role
            )
        );
        vm.prank(stranger);
        registry.registerModel(HASH_A, "x", 1, 1890);
    }

    function test_register_zero_hash_reverts() public {
        vm.prank(agent);
        vm.expectRevert(ModelRegistry.ZeroHash.selector);
        registry.registerModel(bytes32(0), "x", 1, 1890);
    }

    function test_register_duplicate_hash_reverts() public {
        _register(HASH_A);
        vm.prank(agent);
        vm.expectRevert(
            abi.encodeWithSelector(ModelRegistry.HashAlreadyRegistered.selector, HASH_A)
        );
        registry.registerModel(HASH_A, "x", 2, 1500);
    }

    function test_latest_version() public {
        vm.expectRevert(ModelRegistry.NoVersionsRegistered.selector);
        registry.latestVersion();

        _register(HASH_A);
        assertEq(registry.latestVersion(), 0);

        _register(HASH_B);
        assertEq(registry.latestVersion(), 1);
        assertEq(registry.latestModel().modelHash, HASH_B);
    }

    function test_is_hash_registered() public {
        assertFalse(registry.isHashRegistered(HASH_A));
        _register(HASH_A);
        assertTrue(registry.isHashRegistered(HASH_A));
        assertFalse(registry.isHashRegistered(HASH_B));
    }

    function test_deactivate() public {
        _register(HASH_A);
        assertTrue(registry.getModel(0).active);

        vm.prank(admin);
        registry.deactivateModel(0);
        assertFalse(registry.getModel(0).active);

        // Hash stays reserved: cannot re-register even after deactivation.
        vm.prank(agent);
        vm.expectRevert(
            abi.encodeWithSelector(ModelRegistry.HashAlreadyRegistered.selector, HASH_A)
        );
        registry.registerModel(HASH_A, "x", 1, 1890);
    }

    function test_deactivate_unauthorized_reverts() public {
        _register(HASH_A);
        vm.prank(agent); // has REGISTRAR_ROLE but not DEFAULT_ADMIN_ROLE
        vm.expectRevert(
            abi.encodeWithSelector(
                IAccessControl.AccessControlUnauthorizedAccount.selector,
                agent,
                bytes32(0) // DEFAULT_ADMIN_ROLE
            )
        );
        registry.deactivateModel(0);
    }

    function test_deactivate_unknown_version_reverts() public {
        vm.prank(admin);
        vm.expectRevert(abi.encodeWithSelector(ModelRegistry.UnknownVersion.selector, uint256(0)));
        registry.deactivateModel(0);
    }

    function test_getModel_unknown_version_reverts() public {
        vm.expectRevert(abi.encodeWithSelector(ModelRegistry.UnknownVersion.selector, uint256(5)));
        registry.getModel(5);
    }
}
