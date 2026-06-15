// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

import {ERC721} from "@openzeppelin/contracts/token/ERC721/ERC721.sol";
import {AccessControl} from "@openzeppelin/contracts/access/AccessControl.sol";

/// @title InvoiceNFT
/// @notice ERC-721 representing a tokenized trade receivable (design.md §5.2).
/// @dev Doubles as the Universal Receivables Registry (design.md §6 Layer 3): the
///      double-pledge guard rejects any second tokenization of the same
///      keccak256(payerId, invoiceNumber, faceValue), computed off-chain by the agent.
contract InvoiceNFT is ERC721, AccessControl {
    bytes32 public constant MINTER_ROLE = keccak256("MINTER_ROLE"); // underwriting agent
    bytes32 public constant UPDATER_ROLE = keccak256("UPDATER_ROLE"); // FactoringPool + PaymentOracle

    enum RiskGrade {
        A,
        B,
        C,
        D
    }

    /// @dev Lifecycle: Pending -> Funded -> (Repaid | Defaulted). Terminal states are final.
    enum Status {
        Pending,
        Funded,
        Repaid,
        Defaulted
    }

    struct Invoice {
        address issuer;
        bytes32 payerId; // hashed payer identifier (privacy)
        uint256 faceValue; // USDC, 6 decimals
        uint256 advanceAmount; // paid to issuer on funding
        uint256 reserveAmount; // collateral, released on repayment / consumed on default
        uint64 dueDate; // unix timestamp
        RiskGrade riskGrade;
        uint16 discountBps;
        Status status;
        bytes32 modelRegistryHash; // model that underwrote this invoice
        string ipfsDocHash; // pointer to encrypted invoice docs
        bytes underwriterSig; // agent signature over the decision
    }

    struct MintParams {
        address issuer;
        bytes32 payerId;
        bytes32 pledgeHash; // keccak256(payerId, invoiceNumber, faceValue)
        uint256 faceValue;
        uint256 advanceAmount;
        uint256 reserveAmount;
        uint64 dueDate;
        RiskGrade riskGrade;
        uint16 discountBps;
        bytes32 modelRegistryHash;
        string ipfsDocHash;
        bytes underwriterSig;
    }

    uint256 private _nextId;
    mapping(uint256 => Invoice) private _invoices;
    mapping(bytes32 => uint256) private _pledgedTo; // pledgeHash => tokenId+1 (0 = unpledged)

    event InvoiceMinted(
        uint256 indexed tokenId,
        address indexed issuer,
        bytes32 indexed payerId,
        uint256 faceValue,
        RiskGrade riskGrade,
        bytes32 pledgeHash
    );
    event StatusUpdated(uint256 indexed tokenId, Status from, Status to);

    error DoublePledge(bytes32 pledgeHash, uint256 existingTokenId);
    error UnknownToken(uint256 tokenId);
    error InvalidStatusTransition(Status from, Status to);
    error ZeroIssuer();
    error ZeroFaceValue();
    error AdvancePlusReserveExceedsFace();

    constructor(address admin, address minter) ERC721("Receivable Invoice", "INV") {
        _grantRole(DEFAULT_ADMIN_ROLE, admin);
        _grantRole(MINTER_ROLE, minter);
    }

    /// @notice Mint a new tokenized receivable. Reverts if its pledge hash already exists.
    function mint(MintParams calldata p) external onlyRole(MINTER_ROLE) returns (uint256 tokenId) {
        if (p.issuer == address(0)) revert ZeroIssuer();
        if (p.faceValue == 0) revert ZeroFaceValue();
        if (p.advanceAmount + p.reserveAmount > p.faceValue) revert AdvancePlusReserveExceedsFace();

        uint256 existing = _pledgedTo[p.pledgeHash];
        if (existing != 0) revert DoublePledge(p.pledgeHash, existing - 1);

        tokenId = _nextId++;
        _invoices[tokenId] = Invoice({
            issuer: p.issuer,
            payerId: p.payerId,
            faceValue: p.faceValue,
            advanceAmount: p.advanceAmount,
            reserveAmount: p.reserveAmount,
            dueDate: p.dueDate,
            riskGrade: p.riskGrade,
            discountBps: p.discountBps,
            status: Status.Pending,
            modelRegistryHash: p.modelRegistryHash,
            ipfsDocHash: p.ipfsDocHash,
            underwriterSig: p.underwriterSig
        });
        _pledgedTo[p.pledgeHash] = tokenId + 1;

        _safeMint(p.issuer, tokenId);
        emit InvoiceMinted(tokenId, p.issuer, p.payerId, p.faceValue, p.riskGrade, p.pledgeHash);
    }

    /// @notice Advance the invoice lifecycle. Restricted to FactoringPool / PaymentOracle.
    function updateStatus(uint256 tokenId, Status newStatus) external onlyRole(UPDATER_ROLE) {
        _requireExists(tokenId);
        Status current = _invoices[tokenId].status;
        if (!_validTransition(current, newStatus)) {
            revert InvalidStatusTransition(current, newStatus);
        }
        _invoices[tokenId].status = newStatus;
        emit StatusUpdated(tokenId, current, newStatus);
    }

    function getMetadata(uint256 tokenId) external view returns (Invoice memory) {
        _requireExists(tokenId);
        return _invoices[tokenId];
    }

    function statusOf(uint256 tokenId) external view returns (Status) {
        _requireExists(tokenId);
        return _invoices[tokenId].status;
    }

    function isPledged(bytes32 pledgeHash) external view returns (bool) {
        return _pledgedTo[pledgeHash] != 0;
    }

    function totalMinted() external view returns (uint256) {
        return _nextId;
    }

    function supportsInterface(bytes4 interfaceId)
        public
        view
        override(ERC721, AccessControl)
        returns (bool)
    {
        return super.supportsInterface(interfaceId);
    }

    // -- internal ----------------------------------------------------------
    function _requireExists(uint256 tokenId) internal view {
        if (_ownerOf(tokenId) == address(0)) revert UnknownToken(tokenId);
    }

    function _validTransition(Status from, Status to) internal pure returns (bool) {
        if (from == Status.Pending) return to == Status.Funded;
        if (from == Status.Funded) return to == Status.Repaid || to == Status.Defaulted;
        return false; // Repaid / Defaulted are terminal
    }
}
