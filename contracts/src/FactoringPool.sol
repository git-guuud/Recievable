// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

import {IERC20} from "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import {SafeERC20} from "@openzeppelin/contracts/token/ERC20/utils/SafeERC20.sol";
import {AccessControl} from "@openzeppelin/contracts/access/AccessControl.sol";
import {ReentrancyGuard} from "@openzeppelin/contracts/utils/ReentrancyGuard.sol";
import {InvoiceNFT} from "./InvoiceNFT.sol";

/// @title FactoringPool
/// @notice LP capital pool that funds approved invoices (design.md §5.2).
/// @dev Accounting (all USDC, 6 decimals):
///        totalAssets = USDC.balanceOf(pool) + totalDeployed - totalReserves
///      - totalDeployed: advances currently outstanding (LP capital at risk, at cost).
///      - totalReserves: issuer collateral held; not an LP asset, so subtracted.
///      Recourse model (design.md §6.2): the issuer posts `reserveAmount` as
///      collateral at funding. On repayment it is returned; on default it stays in
///      the pool and absorbs the first loss before LP principal is touched.
contract FactoringPool is AccessControl, ReentrancyGuard {
    using SafeERC20 for IERC20;

    bytes32 public constant AGENT_ROLE = keccak256("AGENT_ROLE"); // funds approved invoices
    bytes32 public constant RESOLVER_ROLE = keccak256("RESOLVER_ROLE"); // PaymentOracle

    IERC20 public immutable usdc;
    InvoiceNFT public immutable invoiceNFT;

    mapping(address => uint256) public shares;
    uint256 public totalShares;
    uint256 public totalDeployed; // outstanding advances
    uint256 public totalReserves; // issuer collateral held
    uint256 public realizedYield; // cumulative LP gains from repaid invoices
    uint256 public realizedLoss; // cumulative LP losses from defaults (net of reserve)

    event Deposited(address indexed lp, uint256 amount, uint256 sharesMinted);
    event Withdrawn(address indexed lp, uint256 sharesBurned, uint256 amount);
    event InvoiceFunded(uint256 indexed tokenId, address indexed issuer, uint256 advance, uint256 reserve);
    event InvoiceResolved(uint256 indexed tokenId, bool paid, uint256 amountReceived, int256 lpPnl);

    error ZeroAmount();
    error ZeroShares();
    error InsufficientLiquidity(uint256 requested, uint256 available);
    error InsufficientShares(uint256 requested, uint256 held);
    error InvoiceNotPending(uint256 tokenId);
    error InvoiceNotFunded(uint256 tokenId);

    constructor(address admin, address agent, IERC20 _usdc, InvoiceNFT _invoiceNFT) {
        _grantRole(DEFAULT_ADMIN_ROLE, admin);
        _grantRole(AGENT_ROLE, agent);
        usdc = _usdc;
        invoiceNFT = _invoiceNFT;
    }

    /// @notice Total LP-owned assets (idle cash + outstanding advances, excl. issuer collateral).
    function totalAssets() public view returns (uint256) {
        return usdc.balanceOf(address(this)) + totalDeployed - totalReserves;
    }

    /// @notice Idle USDC available to fund advances or honor withdrawals.
    function availableLiquidity() public view returns (uint256) {
        return usdc.balanceOf(address(this)) - totalReserves;
    }

    /// @notice Capital deployed as a fraction of total assets, in basis points.
    function utilizationBps() external view returns (uint256) {
        uint256 ta = totalAssets();
        if (ta == 0) return 0;
        return (totalDeployed * 10_000) / ta;
    }

    /// @notice Deposit USDC, receive pro-rata pool shares.
    /// @dev MOCK/known-limitation: no virtual-share offset, so the canonical
    ///      first-depositor inflation attack is not mitigated. Acceptable for v1
    ///      testnet; harden before any real capital.
    function deposit(uint256 amount) external nonReentrant returns (uint256 sharesMinted) {
        if (amount == 0) revert ZeroAmount();
        uint256 ta = totalAssets(); // before the incoming transfer
        sharesMinted = totalShares == 0 ? amount : (amount * totalShares) / ta;
        if (sharesMinted == 0) revert ZeroShares();

        shares[msg.sender] += sharesMinted;
        totalShares += sharesMinted;
        usdc.safeTransferFrom(msg.sender, address(this), amount);

        emit Deposited(msg.sender, amount, sharesMinted);
    }

    /// @notice Burn shares, withdraw pro-rata USDC. Limited to idle liquidity.
    function withdraw(uint256 sharesToBurn) external nonReentrant returns (uint256 amount) {
        if (sharesToBurn == 0) revert ZeroShares();
        uint256 held = shares[msg.sender];
        if (sharesToBurn > held) revert InsufficientShares(sharesToBurn, held);

        amount = (sharesToBurn * totalAssets()) / totalShares;
        uint256 avail = availableLiquidity();
        if (amount > avail) revert InsufficientLiquidity(amount, avail);

        shares[msg.sender] = held - sharesToBurn;
        totalShares -= sharesToBurn;
        usdc.safeTransfer(msg.sender, amount);

        emit Withdrawn(msg.sender, sharesToBurn, amount);
    }

    /// @notice Fund an approved invoice: pull issuer reserve as collateral, advance the rest.
    function fundInvoice(uint256 tokenId) external nonReentrant onlyRole(AGENT_ROLE) {
        InvoiceNFT.Invoice memory inv = invoiceNFT.getMetadata(tokenId);
        if (inv.status != InvoiceNFT.Status.Pending) revert InvoiceNotPending(tokenId);

        uint256 avail = availableLiquidity();
        if (inv.advanceAmount > avail) revert InsufficientLiquidity(inv.advanceAmount, avail);

        totalDeployed += inv.advanceAmount;
        totalReserves += inv.reserveAmount;
        invoiceNFT.updateStatus(tokenId, InvoiceNFT.Status.Funded);

        // Interactions last. Reserve is pulled in before the advance goes out.
        usdc.safeTransferFrom(inv.issuer, address(this), inv.reserveAmount);
        usdc.safeTransfer(inv.issuer, inv.advanceAmount);

        emit InvoiceFunded(tokenId, inv.issuer, inv.advanceAmount, inv.reserveAmount);
    }

    /// @notice Record an invoice outcome and settle. Restricted to the oracle.
    /// @param paid whether the buyer paid; `amountReceived` is assumed already
    ///        delivered to the pool out-of-band (MOCK v1 — design.md §7.2).
    /// @dev Repaid: reserve returned to issuer, surplus over the advance is LP yield.
    ///      Defaulted: reserve is retained and absorbs the loss first (recourse).
    function resolveInvoice(uint256 tokenId, bool paid, uint256 amountReceived)
        external
        nonReentrant
        onlyRole(RESOLVER_ROLE)
    {
        InvoiceNFT.Invoice memory inv = invoiceNFT.getMetadata(tokenId);
        if (inv.status != InvoiceNFT.Status.Funded) revert InvoiceNotFunded(tokenId);

        uint256 advance = inv.advanceAmount;
        uint256 reserve = inv.reserveAmount;
        totalDeployed -= advance;
        totalReserves -= reserve;

        int256 lpPnl;
        if (paid) {
            // amountReceived (>= advance for a healthy invoice) sits in the pool;
            // the reserve collateral is returned to the issuer.
            uint256 yield = amountReceived > advance ? amountReceived - advance : 0;
            realizedYield += yield;
            lpPnl = int256(yield);
            invoiceNFT.updateStatus(tokenId, InvoiceNFT.Status.Repaid);
            usdc.safeTransfer(inv.issuer, reserve);
        } else {
            // Reserve is kept (already in pool balance) and offsets the unpaid advance.
            uint256 recovered = amountReceived + reserve;
            uint256 loss = advance > recovered ? advance - recovered : 0;
            realizedLoss += loss;
            lpPnl = -int256(loss);
            invoiceNFT.updateStatus(tokenId, InvoiceNFT.Status.Defaulted);
        }

        emit InvoiceResolved(tokenId, paid, amountReceived, lpPnl);
    }
}
