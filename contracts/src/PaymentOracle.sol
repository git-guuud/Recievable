// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

import {AccessControl} from "@openzeppelin/contracts/access/AccessControl.sol";
import {ReentrancyGuard} from "@openzeppelin/contracts/utils/ReentrancyGuard.sol";

/// @dev Minimal surface of FactoringPool the oracle needs (avoids a hard import cycle).
interface IResolvablePool {
    function resolveInvoice(uint256 tokenId, bool paid, uint256 amountReceived) external;
}

/// @title PaymentOracle
/// @notice Marks invoices paid/defaulted and settles them via FactoringPool (design.md §5.2).
/// @dev MOCK (design.md §7.2): v1 is an N-of-M signer multisig attesting to off-chain
///      payment. Production replaces this with banking-rails / PSP attestation. The
///      contract logic (propose -> confirm -> execute on quorum) is real; only the
///      *source of truth* (human signers vs. a payment processor) is the mock part.
contract PaymentOracle is AccessControl, ReentrancyGuard {
    bytes32 public constant SIGNER_ROLE = keccak256("SIGNER_ROLE");

    struct Proposal {
        uint256 invoiceId;
        uint256 amountReceived;
        uint32 confirmations;
        bool paid;
        bool executed;
        address proposer;
    }

    IResolvablePool public pool;
    uint256 public immutable quorum;

    Proposal[] private _proposals;
    mapping(uint256 => mapping(address => bool)) public confirmedBy;

    event FactoringPoolSet(address indexed pool);
    event ProposalCreated(
        uint256 indexed proposalId, uint256 indexed invoiceId, bool paid, uint256 amountReceived, address indexed proposer
    );
    event Confirmed(uint256 indexed proposalId, address indexed signer, uint32 confirmations);
    event Executed(uint256 indexed proposalId, uint256 indexed invoiceId, bool paid);

    error PoolNotSet();
    error InvalidQuorum();
    error UnknownProposal(uint256 proposalId);
    error AlreadyConfirmed(uint256 proposalId, address signer);
    error AlreadyExecuted(uint256 proposalId);
    error QuorumNotReached(uint32 confirmations, uint256 quorum);

    /// @param admin DEFAULT_ADMIN_ROLE (sets pool, manages signers).
    /// @param signers initial SIGNER_ROLE holders.
    /// @param _quorum confirmations required to execute (1 <= quorum <= signers.length).
    constructor(address admin, address[] memory signers, uint256 _quorum) {
        if (_quorum == 0 || _quorum > signers.length) revert InvalidQuorum();
        _grantRole(DEFAULT_ADMIN_ROLE, admin);
        for (uint256 i = 0; i < signers.length; i++) {
            _grantRole(SIGNER_ROLE, signers[i]);
        }
        quorum = _quorum;
    }

    function setFactoringPool(address _pool) external onlyRole(DEFAULT_ADMIN_ROLE) {
        pool = IResolvablePool(_pool);
        emit FactoringPoolSet(_pool);
    }

    /// @notice Open a settlement proposal. The proposer's confirmation counts as the first.
    function propose(uint256 invoiceId, bool paid, uint256 amountReceived)
        external
        onlyRole(SIGNER_ROLE)
        returns (uint256 proposalId)
    {
        proposalId = _proposals.length;
        _proposals.push(
            Proposal({
                invoiceId: invoiceId,
                amountReceived: amountReceived,
                confirmations: 1,
                paid: paid,
                executed: false,
                proposer: msg.sender
            })
        );
        confirmedBy[proposalId][msg.sender] = true;
        emit ProposalCreated(proposalId, invoiceId, paid, amountReceived, msg.sender);
        emit Confirmed(proposalId, msg.sender, 1);
    }

    /// @notice Add a signer confirmation to an open proposal.
    function confirm(uint256 proposalId) external onlyRole(SIGNER_ROLE) {
        Proposal storage p = _get(proposalId);
        if (p.executed) revert AlreadyExecuted(proposalId);
        if (confirmedBy[proposalId][msg.sender]) revert AlreadyConfirmed(proposalId, msg.sender);
        confirmedBy[proposalId][msg.sender] = true;
        p.confirmations += 1;
        emit Confirmed(proposalId, msg.sender, p.confirmations);
    }

    /// @notice Execute once quorum is reached: settles the invoice on the pool.
    function execute(uint256 proposalId) external nonReentrant onlyRole(SIGNER_ROLE) {
        Proposal storage p = _get(proposalId);
        if (p.executed) revert AlreadyExecuted(proposalId);
        if (p.confirmations < quorum) revert QuorumNotReached(p.confirmations, quorum);
        if (address(pool) == address(0)) revert PoolNotSet();

        p.executed = true;
        pool.resolveInvoice(p.invoiceId, p.paid, p.amountReceived);
        emit Executed(proposalId, p.invoiceId, p.paid);
    }

    function getProposal(uint256 proposalId) external view returns (Proposal memory) {
        return _get(proposalId);
    }

    function proposalCount() external view returns (uint256) {
        return _proposals.length;
    }

    function _get(uint256 proposalId) private view returns (Proposal storage) {
        if (proposalId >= _proposals.length) revert UnknownProposal(proposalId);
        return _proposals[proposalId];
    }
}
