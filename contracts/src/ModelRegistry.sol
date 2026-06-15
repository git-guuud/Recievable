// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

import {AccessControl} from "@openzeppelin/contracts/access/AccessControl.sol";

/// @title ModelRegistry
/// @notice On-chain registry of underwriting model versions (design.md §5.2).
/// @dev Every underwriting decision references the modelHash that produced it,
///      giving LPs an audit trail: "the model in production today is the one
///      whose backtest you reviewed." The hash is the sha256 of the serialized
///      model artifact (see backend/risk_model: model_v1.joblib).
contract ModelRegistry is AccessControl {
    /// @notice Agent service that registers new model versions on deploy.
    bytes32 public constant REGISTRAR_ROLE = keccak256("REGISTRAR_ROLE");

    struct ModelVersion {
        bytes32 modelHash; // sha256 of the serialized artifact
        string trainingDataRange; // e.g. "2019-01..2020-06 HighRadius AR"
        uint32 featureSetVersion; // bump invalidates prior hashes
        uint32 brierScoreBps; // calibration at deploy: brier * 10_000
        address deployer;
        uint64 deployedAt;
        bool active;
    }

    ModelVersion[] private _versions;
    mapping(bytes32 => bool) private _hashRegistered;

    event ModelRegistered(
        uint256 indexed versionId,
        bytes32 indexed modelHash,
        uint32 featureSetVersion,
        uint32 brierScoreBps,
        address indexed deployer
    );
    event ModelDeactivated(uint256 indexed versionId);

    error ZeroHash();
    error HashAlreadyRegistered(bytes32 modelHash);
    error UnknownVersion(uint256 versionId);
    error NoVersionsRegistered();

    /// @param admin holds DEFAULT_ADMIN_ROLE (can deactivate, manage roles).
    /// @param registrar initial holder of REGISTRAR_ROLE (the agent).
    constructor(address admin, address registrar) {
        _grantRole(DEFAULT_ADMIN_ROLE, admin);
        _grantRole(REGISTRAR_ROLE, registrar);
    }

    /// @notice Register a new model version. Hashes are unique and immutable.
    /// @return versionId index of the newly registered version.
    function registerModel(
        bytes32 modelHash,
        string calldata trainingDataRange,
        uint32 featureSetVersion,
        uint32 brierScoreBps
    ) external onlyRole(REGISTRAR_ROLE) returns (uint256 versionId) {
        if (modelHash == bytes32(0)) revert ZeroHash();
        if (_hashRegistered[modelHash]) revert HashAlreadyRegistered(modelHash);

        versionId = _versions.length;
        _versions.push(
            ModelVersion({
                modelHash: modelHash,
                trainingDataRange: trainingDataRange,
                featureSetVersion: featureSetVersion,
                brierScoreBps: brierScoreBps,
                deployer: msg.sender,
                deployedAt: uint64(block.timestamp),
                active: true
            })
        );
        _hashRegistered[modelHash] = true;

        emit ModelRegistered(versionId, modelHash, featureSetVersion, brierScoreBps, msg.sender);
    }

    /// @notice Deactivate a version (e.g. superseded or found faulty). Hash stays
    ///         reserved so it can never be re-registered.
    function deactivateModel(uint256 versionId) external onlyRole(DEFAULT_ADMIN_ROLE) {
        if (versionId >= _versions.length) revert UnknownVersion(versionId);
        _versions[versionId].active = false;
        emit ModelDeactivated(versionId);
    }

    function getModel(uint256 versionId) external view returns (ModelVersion memory) {
        if (versionId >= _versions.length) revert UnknownVersion(versionId);
        return _versions[versionId];
    }

    /// @notice Index of the most recently registered version.
    function latestVersion() public view returns (uint256) {
        if (_versions.length == 0) revert NoVersionsRegistered();
        return _versions.length - 1;
    }

    function latestModel() external view returns (ModelVersion memory) {
        return _versions[latestVersion()];
    }

    function isHashRegistered(bytes32 modelHash) external view returns (bool) {
        return _hashRegistered[modelHash];
    }

    function versionCount() external view returns (uint256) {
        return _versions.length;
    }
}
