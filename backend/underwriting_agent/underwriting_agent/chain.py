"""web3 wrapper for the agent's on-chain writes (design.md §5.3).

All chain mutations in the system funnel through this module, signed with the
dedicated AGENT_PRIVATE_KEY. ABIs are read from Foundry's build output
(contracts/out/) so they stay in lockstep with the deployed bytecode.

Env:
  MANTLE_SEPOLIA_RPC_URL   RPC endpoint (anvil for local e2e).
  AGENT_PRIVATE_KEY        signer; must hold MINTER_ROLE + AGENT_ROLE (+ REGISTRAR_ROLE).
  INVOICE_NFT_ADDRESS, FACTORING_POOL_ADDRESS, MODEL_REGISTRY_ADDRESS
"""
from __future__ import annotations

import json
import logging
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from eth_account import Account
from web3 import Web3
from web3.types import TxReceipt

log = logging.getLogger("underwriting_agent.chain")

_NONCE_RE = re.compile(r"next nonce (\d+)")

# IssuerRegistry.Status enum (Solidity order) <-> name.
ISSUER_STATUS = {0: "None", 1: "Pending", 2: "Approved", 3: "Rejected"}

# contracts/out/, four levels up: underwriting_agent/underwriting_agent/chain.py
# -> backend/underwriting_agent -> backend -> repo root.
_OUT_DIR = Path(__file__).resolve().parents[3] / "contracts" / "out"


def _abi(contract: str) -> list:
    path = _OUT_DIR / f"{contract}.sol" / f"{contract}.json"
    return json.loads(path.read_text())["abi"]


@dataclass
class Chain:
    w3: Web3
    account: Any
    invoice_nft: Any
    factoring_pool: Any
    model_registry: Any
    issuer_registry: Any  # None when ISSUER_REGISTRY_ADDRESS is unset (KYB gate off)


def get_web3() -> tuple[Web3, Any]:
    rpc = os.environ["MANTLE_SEPOLIA_RPC_URL"]
    w3 = Web3(Web3.HTTPProvider(rpc))
    if not w3.is_connected():
        raise ConnectionError(f"cannot reach RPC at {rpc}")
    account = Account.from_key(os.environ["AGENT_PRIVATE_KEY"])
    return w3, account


def load_contracts() -> Chain:
    w3, account = get_web3()
    nft = w3.eth.contract(
        address=Web3.to_checksum_address(os.environ["INVOICE_NFT_ADDRESS"]), abi=_abi("InvoiceNFT")
    )
    pool = w3.eth.contract(
        address=Web3.to_checksum_address(os.environ["FACTORING_POOL_ADDRESS"]), abi=_abi("FactoringPool")
    )
    registry = w3.eth.contract(
        address=Web3.to_checksum_address(os.environ["MODEL_REGISTRY_ADDRESS"]), abi=_abi("ModelRegistry")
    )

    # KYB gate is optional: only enforced once the registry is deployed + configured.
    issuer_addr = os.getenv("ISSUER_REGISTRY_ADDRESS")
    issuers = (
        w3.eth.contract(address=Web3.to_checksum_address(issuer_addr), abi=_abi("IssuerRegistry"))
        if issuer_addr
        else None
    )
    return Chain(
        w3=w3,
        account=account,
        invoice_nft=nft,
        factoring_pool=pool,
        model_registry=registry,
        issuer_registry=issuers,
    )


def _send(chain: Chain, fn) -> TxReceipt:
    """Build, sign, broadcast a state-changing call; wait for the receipt.

    Fetches a fresh "pending" nonce per call and retries on nonce-too-low using
    the exact next nonce the sequencer reports. This is required because the
    AGENT_PRIVATE_KEY is shared: the lifecycle monitor also signs with it (gas
    funding, USDC mints, oracle settlement), so a locally cached nonce drifts out
    of sync. The retry also absorbs Mantle's getTransactionCount read-replica lag.
    """
    acct = chain.account
    nonce: int | None = None
    last: Exception | None = None
    for _ in range(5):
        if nonce is None:
            nonce = chain.w3.eth.get_transaction_count(acct.address, "pending")
        tx = fn.build_transaction(
            {"from": acct.address, "nonce": nonce, "chainId": chain.w3.eth.chain_id}
        )
        signed = chain.w3.eth.account.sign_transaction(tx, acct.key)
        try:
            tx_hash = chain.w3.eth.send_raw_transaction(signed.raw_transaction)
        except Exception as e:  # noqa: BLE001 — inspect message for nonce errors
            last = e
            m = _NONCE_RE.search(str(e))
            if m:
                nonce = int(m.group(1))
                continue
            if "nonce too low" in str(e).lower() or "already known" in str(e).lower():
                time.sleep(1.5)
                nonce = chain.w3.eth.get_transaction_count(acct.address, "pending")
                continue
            raise
        receipt = chain.w3.eth.wait_for_transaction_receipt(tx_hash)
        if receipt["status"] != 1:
            raise RuntimeError(f"tx reverted: {tx_hash.hex()}")
        return receipt
    raise RuntimeError(f"tx send failed after nonce retries: {last}")


def mint_invoice_nft(chain: Chain, params: dict) -> tuple[int, str]:
    """Mint the receivable NFT. `params` keys match InvoiceNFT.MintParams order."""
    mint_params = (
        Web3.to_checksum_address(params["issuer"]),
        params["payerId"],
        params["pledgeHash"],
        params["faceValue"],
        params["advanceAmount"],
        params["reserveAmount"],
        params["dueDate"],
        params["riskGrade"],
        params["discountBps"],
        params["modelRegistryHash"],
        params["ipfsDocHash"],
        params["underwriterSig"],
    )
    receipt = _send(chain, chain.invoice_nft.functions.mint(mint_params))
    logs = chain.invoice_nft.events.InvoiceMinted().process_receipt(receipt)
    token_id = int(logs[0]["args"]["tokenId"])
    return token_id, receipt["transactionHash"].hex()


def wait_for_token(chain: Chain, token_id: int, attempts: int = 20, delay: float = 1.5) -> None:
    """Block until a freshly minted token is readable on the RPC.

    Public RPC read replicas lag the sequencer, so an eth_call (incl. the gas
    estimation inside fundInvoice) can revert UnknownToken right after a mint
    even though the mint tx is mined. Poll until the state has propagated.
    """
    for _ in range(attempts):
        try:
            chain.invoice_nft.functions.statusOf(token_id).call()
            return
        except Exception:
            time.sleep(delay)
    raise TimeoutError(f"token {token_id} not visible on RPC after {attempts} attempts")


def fund_invoice(chain: Chain, token_id: int) -> str:
    """Fund an approved invoice (requires the issuer to have approved reserve to the pool)."""
    receipt = _send(chain, chain.factoring_pool.functions.fundInvoice(token_id))
    return receipt["transactionHash"].hex()


def register_model(
    chain: Chain, model_hash: bytes, training_range: str, feature_version: int, brier_bps: int
) -> int:
    """Register the model artifact hash in ModelRegistry; returns the version id."""
    receipt = _send(
        chain,
        chain.model_registry.functions.registerModel(
            model_hash, training_range, feature_version, brier_bps
        ),
    )
    logs = chain.model_registry.events.ModelRegistered().process_receipt(receipt)
    return int(logs[0]["args"]["versionId"])


def is_issuer_approved(chain: Chain, issuer: str) -> bool:
    """KYB funding gate (design.md §6.2).

    When ISSUER_REGISTRY_ADDRESS is unset the gate is OFF — every issuer passes.
    This keeps pre-KYB deployments working; the WARNING makes the open gate loud
    rather than silent (the registry isn't broadcast to the live testnet yet).
    """
    if chain.issuer_registry is None:
        log.warning("MOCK: ISSUER_REGISTRY_ADDRESS unset — KYB gate DISABLED, approving %s", issuer)
        return True
    return bool(chain.issuer_registry.functions.isApproved(Web3.to_checksum_address(issuer)).call())


def issuer_status(chain: Chain, issuer: str) -> str:
    """On-chain KYB status name, or 'None' if the registry isn't configured."""
    if chain.issuer_registry is None:
        return "None"
    raw = int(chain.issuer_registry.functions.statusOf(Web3.to_checksum_address(issuer)).call())
    return ISSUER_STATUS.get(raw, "None")


def set_issuer_status(chain: Chain, issuer: str, status: int, applicant_id_hash: bytes) -> str:
    """Persist a KYB outcome on-chain. Requires ISSUER_REGISTRY_ADDRESS configured."""
    if chain.issuer_registry is None:
        raise RuntimeError("ISSUER_REGISTRY_ADDRESS not configured — cannot write KYB status")
    receipt = _send(
        chain,
        chain.issuer_registry.functions.setStatus(
            Web3.to_checksum_address(issuer), status, applicant_id_hash
        ),
    )
    return receipt["transactionHash"].hex()
