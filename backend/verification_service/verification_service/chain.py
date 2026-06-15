"""Read-only chain access for the double-pledge check (design.md §6.1 Layer 3).

This service never signs — it only reads InvoiceNFT.isPledged — so it holds no
agent key. The pledge hash MUST be derived identically to the underwriting agent
(underwriting_agent/agent.py), or the check is meaningless: it would compute a
hash that never matches what was minted.

  payer_id   = keccak256(abi.encode(string payer_name))
  pledge_hash= keccak256(abi.encode(bytes32 payer_id, string invoice_number,
                                    uint256 face_value_minor))
  face_value_minor = round(amount_usd * 1e6)   # USDC 6 decimals
"""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path

from web3 import Web3

log = logging.getLogger("verification_service.chain")

_USDC_DECIMALS = 6
# contracts/out/, four levels up: verification_service/verification_service/chain.py
# -> backend/verification_service -> backend -> repo root.
_OUT_DIR = Path(__file__).resolve().parents[3] / "contracts" / "out"


def to_minor(usd: float) -> int:
    return int(round(usd * 10**_USDC_DECIMALS))


def compute_pledge_hash(payer_name: str, invoice_number: str, invoice_amount: float) -> bytes:
    payer_id = Web3.solidity_keccak(["string"], [payer_name])
    return Web3.solidity_keccak(
        ["bytes32", "string", "uint256"],
        [payer_id, invoice_number, to_minor(invoice_amount)],
    )


def _invoice_nft():
    """InvoiceNFT contract bound for read calls, or None if chain isn't configured."""
    rpc = os.getenv("MANTLE_SEPOLIA_RPC_URL")
    addr = os.getenv("INVOICE_NFT_ADDRESS")
    if not rpc or not addr:
        return None
    w3 = Web3(Web3.HTTPProvider(rpc))
    abi = json.loads((_OUT_DIR / "InvoiceNFT.sol" / "InvoiceNFT.json").read_text())["abi"]
    return w3.eth.contract(address=Web3.to_checksum_address(addr), abi=abi)


def is_pledged(pledge_hash: bytes) -> bool:
    """True if this pledge hash is already tokenized.

    MOCK: when MANTLE_SEPOLIA_RPC_URL / INVOICE_NFT_ADDRESS are unset (local dev,
    tests) the on-chain registry can't be read, so we report "not pledged" and
    warn loudly. This is a real anti-fraud gap when unconfigured — never ship the
    service to a live demo without the chain env set (design.md §6.1 Layer 3).
    """
    contract = _invoice_nft()
    if contract is None:
        log.warning("MOCK: chain env unset — double-pledge check SKIPPED, reporting clear")
        return False
    return bool(contract.functions.isPledged(pledge_hash).call())
