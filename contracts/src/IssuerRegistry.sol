// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

import {AccessControl} from "@openzeppelin/contracts/access/AccessControl.sol";

/// @title IssuerRegistry
/// @notice On-chain KYB status for issuers (SMEs) — design.md §6.2.
/// @dev Every issuer must pass KYB before their first invoice can be funded.
///      The actual verification (legal registration, UBO, sanctions/PEP, email
///      domain) runs off-chain against the Sumsub sandbox; the underwriting
///      agent (the sole on-chain writer in the system) records the outcome here.
///      This contract is the source of truth the agent's funding gate reads.
///
///      No PII lives on-chain. We store only `applicantIdHash` = keccak256 of the
///      Sumsub applicant id, which lets us prove "this wallet's KYB maps to that
///      Sumsub record" without leaking the identifier itself.
contract IssuerRegistry is AccessControl {
    /// @notice The underwriting agent service, which writes KYB outcomes.
    bytes32 public constant REGISTRAR_ROLE = keccak256("REGISTRAR_ROLE");

    /// @dev None: never started KYB. Pending: applicant created, under review.
    ///      Approved: cleared, may be funded. Rejected: failed review.
    enum Status {
        None,
        Pending,
        Approved,
        Rejected
    }

    struct Issuer {
        Status status;
        bytes32 applicantIdHash; // keccak256 of the Sumsub applicant id (no PII)
        uint64 updatedAt;
    }

    mapping(address => Issuer) private _issuers;

    event IssuerStatusUpdated(
        address indexed issuer, Status indexed status, bytes32 applicantIdHash
    );

    error ZeroIssuer();
    error UnknownIssuer(address issuer);

    /// @param admin holds DEFAULT_ADMIN_ROLE (manage roles, revoke).
    /// @param registrar initial holder of REGISTRAR_ROLE (the agent).
    constructor(address admin, address registrar) {
        _grantRole(DEFAULT_ADMIN_ROLE, admin);
        _grantRole(REGISTRAR_ROLE, registrar);
    }

    /// @notice Record a KYB outcome for an issuer. Idempotent — overwrites the
    ///         issuer's current record (status transitions are the off-chain
    ///         KYB provider's concern, not enforced here).
    function setStatus(address issuer, Status status, bytes32 applicantIdHash)
        external
        onlyRole(REGISTRAR_ROLE)
    {
        if (issuer == address(0)) revert ZeroIssuer();
        _issuers[issuer] =
            Issuer({status: status, applicantIdHash: applicantIdHash, updatedAt: uint64(block.timestamp)});
        emit IssuerStatusUpdated(issuer, status, applicantIdHash);
    }

    /// @notice Admin kill-switch: revoke a previously approved issuer (e.g. a
    ///         sanctions hit surfaced after approval). Keeps the applicant hash
    ///         for audit; flips status to Rejected.
    function revoke(address issuer) external onlyRole(DEFAULT_ADMIN_ROLE) {
        Issuer storage rec = _issuers[issuer];
        if (rec.status == Status.None) revert UnknownIssuer(issuer);
        rec.status = Status.Rejected;
        rec.updatedAt = uint64(block.timestamp);
        emit IssuerStatusUpdated(issuer, Status.Rejected, rec.applicantIdHash);
    }

    /// @notice The funding gate: true iff the issuer has cleared KYB.
    function isApproved(address issuer) external view returns (bool) {
        return _issuers[issuer].status == Status.Approved;
    }

    function getIssuer(address issuer) external view returns (Issuer memory) {
        return _issuers[issuer];
    }

    function statusOf(address issuer) external view returns (Status) {
        return _issuers[issuer].status;
    }
}
