"""Continuous-operation engine for Receivable (design.md §9, Day 15-16).

Runs the testnet 24/7: generate synthetic invoices, push them through the
underwriting agent (mint + fund), then later resolve each one paid/defaulted.
This is what accumulates the on-chain track record the LP dashboard reads
(predicted-vs-observed default by grade).

Two honest design choices, both flagged where they bite:

  * Payment outcomes are sampled from the *model's own* calibrated p_default
    (a seeded Bernoulli draw, deterministic per token). The on-chain observed
    default rate by grade therefore tracks the model's prediction by
    construction — that is the point, not a cheat: it's how we avoid an
    embarrassingly miscalibrated demo while keeping the model the source of
    truth (design.md §9, Day 15-16).

  * Time is COMPRESSED. Real invoices mature in 30-90 days; the demo runs for
    days. Each funded invoice is resolved a configurable few minutes after
    funding instead of on its real due date. Logged as MOCK on every resolve.

MOCK (logged at runtime): the demo issuers are synthetic wallets this process
controls. It mints play-money mUSDC to them, has them approve the pool, and on a
"paid" outcome it mints the face value into the pool to stand in for the buyer's
real-world payment (which the FactoringPool assumes is delivered out-of-band,
see resolveInvoice in FactoringPool.sol). None of this is real money.
"""
from __future__ import annotations

import json
import logging
import os
import random
import re
import time as _time
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

import httpx
from eth_account import Account
from pydantic_settings import BaseSettings, SettingsConfigDict
from web3 import Web3

from .synthetic import PROFILES, generate_batch, make_scorer

log = logging.getLogger("lifecycle_monitor.monitor")

# contracts/out/, mirroring underwriting_agent.chain: monitor.py is at
# backend/lifecycle_monitor/lifecycle_monitor/monitor.py.
_OUT_DIR = Path(__file__).resolve().parents[3] / "contracts" / "out"
_USDC_DECIMALS = 6
_GRADES = ("A", "B", "C", "D")


def _abi(contract: str) -> list:
    return json.loads((_OUT_DIR / f"{contract}.sol" / f"{contract}.json").read_text())["abi"]


def _to_minor(usd: float) -> int:
    return int(round(usd * 10**_USDC_DECIMALS))


# --- Config ------------------------------------------------------------------


class Settings(BaseSettings):
    """Runtime config. Reuses the same chain + addresses as the underwriting agent."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    mantle_sepolia_rpc_url: str
    agent_private_key: str  # admin + AGENT_ROLE + oracle SIGNER_ROLE (1-of-1 mock multisig)

    invoice_nft_address: str
    factoring_pool_address: str
    payment_oracle_address: str
    usdc_address: str

    agent_url: str = "http://localhost:8002"
    risk_service_url: str = "http://localhost:8001"

    # Demo-issuer pool (synthetic SME wallets this process controls).
    demo_issuer_seed: str = "receivable-demo-issuer"
    demo_issuer_count: int = 5
    issuer_usdc_float: float = 500_000.0  # mUSDC minted per issuer up front (covers many reserves)
    issuer_gas_stipend: float = 0.02  # native MNT topped up to each issuer for approve txs

    # Cadence + time compression.
    seed: int = 42
    daily_invoice_count: int = 4  # invoices per submit tick
    submit_interval_minutes: int = 60
    resolve_interval_minutes: int = 5
    maturity_minutes: int = 15  # compressed stand-in for the 30-90 day real due window

    ledger_path: Path = Path("ledger.json")


# --- Chain wrapper -----------------------------------------------------------


_NONCE_RE = re.compile(r"next nonce (\d+)")


@dataclass
class Chain:
    w3: Web3
    account: Any  # the agent/admin/signer key
    invoice_nft: Any
    factoring_pool: Any
    payment_oracle: Any
    usdc: Any

    def _next_nonce(self, address: str) -> int:
        return self.w3.eth.get_transaction_count(Web3.to_checksum_address(address), "pending")

    def send(self, account, fn) -> Any:
        """Build, sign, broadcast a contract call from `account`; wait for the receipt."""
        return self._send_with_nonce(account, lambda nonce: fn.build_transaction(
            {"from": account.address, "nonce": nonce, "chainId": self.w3.eth.chain_id}
        ))

    def send_value(self, account, to: str, wei: int) -> Any:
        return self._send_with_nonce(account, lambda nonce: {
            "from": account.address,
            "to": Web3.to_checksum_address(to),
            "value": wei,
            "nonce": nonce,
            "chainId": self.w3.eth.chain_id,
            "gas": 21_000,
            "gasPrice": self.w3.eth.gas_price,
        })

    def _send_with_nonce(self, account, build) -> Any:
        """Fetch a fresh nonce per send and retry on nonce-too-low.

        The agent key is shared: the agent *service* also signs with it during
        /underwrite, so we cannot track this nonce locally. We fetch "pending"
        before each send and, if the sequencer rejects it as too low, retry with
        the exact next nonce it reports.
        """
        nonce: int | None = None
        last: Exception | None = None
        for _ in range(5):
            if nonce is None:
                nonce = self._next_nonce(account.address)
            try:
                return self._sign_send(account, build(nonce))
            except Exception as e:  # noqa: BLE001 — inspect message for nonce errors
                last = e
                m = _NONCE_RE.search(str(e))
                if m:
                    nonce = int(m.group(1))
                elif "nonce too low" in str(e).lower() or "already known" in str(e).lower():
                    _time.sleep(1.5)
                    nonce = self._next_nonce(account.address)
                else:
                    raise
        raise RuntimeError(f"send failed after nonce retries: {last}")

    def _sign_send(self, account, tx) -> Any:
        signed = self.w3.eth.account.sign_transaction(tx, account.key)
        tx_hash = self.w3.eth.send_raw_transaction(signed.raw_transaction)
        receipt = self.w3.eth.wait_for_transaction_receipt(tx_hash)
        if receipt["status"] != 1:
            raise RuntimeError(f"tx reverted: {tx_hash.hex()}")
        return receipt


def get_chain(s: Settings) -> Chain:
    w3 = Web3(Web3.HTTPProvider(s.mantle_sepolia_rpc_url))
    if not w3.is_connected():
        raise ConnectionError(f"cannot reach RPC at {s.mantle_sepolia_rpc_url}")
    account = Account.from_key(s.agent_private_key)
    return Chain(
        w3=w3,
        account=account,
        invoice_nft=w3.eth.contract(address=Web3.to_checksum_address(s.invoice_nft_address), abi=_abi("InvoiceNFT")),
        factoring_pool=w3.eth.contract(
            address=Web3.to_checksum_address(s.factoring_pool_address), abi=_abi("FactoringPool")
        ),
        payment_oracle=w3.eth.contract(
            address=Web3.to_checksum_address(s.payment_oracle_address), abi=_abi("PaymentOracle")
        ),
        usdc=w3.eth.contract(address=Web3.to_checksum_address(s.usdc_address), abi=_abi("MockUSDC")),
    )


# --- Demo issuers ------------------------------------------------------------


def demo_issuers(s: Settings) -> list[Any]:
    """Deterministic set of synthetic SME wallets this process controls.

    MOCK: derived from a fixed seed so they are stable across runs (the NFT
    portfolio stays coherent). Real test wallets would replace these.
    """
    accts = []
    for i in range(s.demo_issuer_count):
        key = Web3.solidity_keccak(["string", "uint256"], [s.demo_issuer_seed, i])
        accts.append(Account.from_key(key))
    return accts


def ensure_issuer_ready(chain: Chain, s: Settings, issuer) -> None:
    """Top up gas, mint mUSDC float, and grant the pool a standing allowance — idempotent.

    Each step is skipped when already satisfied, so this is cheap to call before
    every submission and safe to re-run across process restarts.
    """
    w3 = chain.w3
    # 1) Gas stipend so the issuer can sign its own approve tx.
    stipend_wei = w3.to_wei(s.issuer_gas_stipend, "ether")
    if w3.eth.get_balance(issuer.address) < stipend_wei // 2:
        chain.send_value(chain.account, issuer.address, stipend_wei)
        log.info("MOCK: funded demo issuer %s with %s MNT gas", issuer.address, s.issuer_gas_stipend)

    # 2) mUSDC float (agent key mints — open MockUSDC.mint).
    float_minor = _to_minor(s.issuer_usdc_float)
    if chain.usdc.functions.balanceOf(issuer.address).call() < float_minor // 2:
        chain.send(chain.account, chain.usdc.functions.mint(issuer.address, float_minor))
        log.info("MOCK: minted %s mUSDC to demo issuer %s", s.issuer_usdc_float, issuer.address)

    # 3) Standing allowance to the pool (reserve is pulled from the issuer at funding).
    pool = chain.factoring_pool.address
    if chain.usdc.functions.allowance(issuer.address, pool).call() < float_minor // 2:
        chain.send(issuer, chain.usdc.functions.approve(pool, 2**256 - 1))
        log.info("issuer %s approved pool for mUSDC", issuer.address)


# --- Ledger ------------------------------------------------------------------


class Ledger:
    """Local JSON record of funded invoices and their (compressed) resolution schedule.

    The chain stores grade + status but not p_default; we persist p_default here
    so the resolution outcome can be sampled from the model's calibrated number.
    """

    def __init__(self, path: Path):
        self.path = path
        self.data: dict[str, dict] = {}
        if path.exists():
            self.data = json.loads(path.read_text()).get("invoices", {})

    def save(self) -> None:
        self.path.write_text(json.dumps({"invoices": self.data}, indent=2))

    def add(self, rec: dict) -> None:
        self.data[str(rec["token_id"])] = rec
        self.save()

    def has_token(self, token_id: int) -> bool:
        return str(token_id) in self.data

    def due_for_resolution(self, now: datetime) -> list[dict]:
        return [
            r for r in self.data.values()
            if r["status"] == "funded" and datetime.fromisoformat(r["resolve_at"]) <= now
        ]

    def mark_resolved(self, token_id: int, paid: bool, tx: str) -> None:
        r = self.data[str(token_id)]
        r["status"] = "repaid" if paid else "defaulted"
        r["outcome_paid"] = paid
        r["resolve_tx"] = tx
        self.save()

    def grade_tally(self) -> dict[str, dict[str, int]]:
        out = {g: {"resolved": 0, "defaulted": 0} for g in _GRADES}
        for r in self.data.values():
            if r["status"] in ("repaid", "defaulted"):
                g = r["risk_grade"]
                out.setdefault(g, {"resolved": 0, "defaulted": 0})
                out[g]["resolved"] += 1
                out[g]["defaulted"] += int(r["status"] == "defaulted")
        return out


# --- Submission --------------------------------------------------------------


def submit_invoices(chain: Chain, s: Settings, ledger: Ledger, count: int, as_of: Optional[date] = None) -> int:
    """Generate `count` synthetic invoices, fund them via the agent, record in the ledger.

    Returns the number successfully funded. Profiles are scored through
    risk_service (honest realized grades); each invoice's issuer is overridden to
    a controlled demo wallet so the pool can pull the reserve at funding.
    """
    issuers = demo_issuers(s)
    scorer = make_scorer(s.risk_service_url)
    rng = random.Random()  # fresh entropy per batch so invoice numbers don't collide across runs

    out_dir = Path(os.getenv("SYNTH_OUT_DIR", "./synthetic_runs")) / datetime.now().strftime("%Y%m%d-%H%M%S")
    records = generate_batch(
        count=count, out_dir=out_dir, seed=rng.randint(0, 2**31),
        as_of=as_of or date.today(), scorer=scorer,
    )

    agent = httpx.Client(base_url=s.agent_url, timeout=120.0)
    funded = 0
    for rec in records:
        issuer = rng.choice(issuers)
        ensure_issuer_ready(chain, s, issuer)
        payload = {k: rec[k] for k in (
            "payer_name", "invoice_number", "invoice_amount", "invoice_currency",
            "baseline_create_date", "due_date", "posting_date", "business_code",
            "cust_payment_terms", "ipfs_doc_hash",
        )}
        payload["issuer_address"] = issuer.address  # MOCK: controlled demo wallet

        try:
            resp = agent.post("/underwrite", json=payload)
            resp.raise_for_status()
            result = resp.json()
        except Exception as e:
            log.error("underwrite failed for %s: %s", rec["invoice_number"], e)
            continue

        if result.get("decision") != "funded" or result.get("token_id") is None:
            log.warning("invoice %s not funded: %s", rec["invoice_number"], result.get("reason"))
            continue

        token_id = int(result["token_id"])
        now = datetime.now(timezone.utc)
        ledger.add({
            "token_id": token_id,
            "invoice_number": rec["invoice_number"],
            "issuer": issuer.address,
            "p_default": float(result["p_default"]),
            "risk_grade": result["risk_grade"],
            "face_minor": _to_minor(rec["invoice_amount"]),
            "due_date": rec["due_date"],
            "funded_at": now.isoformat(),
            "resolve_at": (now + timedelta(minutes=s.maturity_minutes)).isoformat(),
            "status": "funded",
            "outcome_paid": None,
            "resolve_tx": None,
            "mint_tx": result.get("mint_tx"),
            "fund_tx": result.get("fund_tx"),
        })
        funded += 1
        log.info("funded token=%d grade=%s p=%.3f (resolves in %dm)",
                 token_id, result["risk_grade"], float(result["p_default"]), s.maturity_minutes)
    return funded


# --- Resolution --------------------------------------------------------------


def _outcome_paid(seed: int, token_id: int, p_default: float) -> bool:
    """Deterministic Bernoulli draw on the model's calibrated p_default."""
    draw = random.Random(f"{seed}:{token_id}").random()
    return draw >= p_default  # default with probability p_default


def _wait_proposal_visible(chain: Chain, proposal_id: int, attempts: int = 20, delay: float = 1.5) -> None:
    """Block until a freshly created proposal is readable on the RPC.

    Mantle read replicas lag the sequencer, so execute()'s gas estimation (an
    eth_call) can revert UnknownProposal right after propose() is mined. Poll the
    proposal until the state has propagated — mirrors chain.wait_for_token.
    """
    for _ in range(attempts):
        try:
            chain.payment_oracle.functions.getProposal(proposal_id).call()
            return
        except Exception:
            _time.sleep(delay)
    raise TimeoutError(f"proposal {proposal_id} not visible on RPC after {attempts} attempts")


def resolve_one(chain: Chain, s: Settings, ledger: Ledger, rec: dict) -> None:
    """Resolve a single funded invoice: sample outcome, settle via the oracle.

    Idempotent under retry: the proposal id and the pool-funding mint are recorded
    in the ledger, so a re-run after a mid-flight failure reuses the existing
    proposal rather than re-proposing or double-minting the buyer payment.
    """
    token_id = int(rec["token_id"])
    # Skip if the chain already moved past Funded (e.g. a prior partial run).
    status = chain.invoice_nft.functions.statusOf(token_id).call()
    if status != 1:  # InvoiceNFT.Status.Funded
        log.warning("token %d not Funded on-chain (status=%d); marking ledger resolved", token_id, status)
        ledger.mark_resolved(token_id, paid=(status == 2), tx="")
        return

    paid = _outcome_paid(s.seed, token_id, rec["p_default"])
    amount_received = int(rec["face_minor"]) if paid else 0
    log.warning("MOCK: resolving token=%d as %s (compressed time; outcome sampled from p=%.3f)",
                token_id, "PAID" if paid else "DEFAULTED", rec["p_default"])

    # propose (idempotent: reuse if a prior attempt already created one).
    proposal_id = rec.get("proposal_id")
    if proposal_id is None:
        receipt = chain.send(chain.account, chain.payment_oracle.functions.propose(token_id, paid, amount_received))
        logs = chain.payment_oracle.events.ProposalCreated().process_receipt(receipt)
        proposal_id = int(logs[0]["args"]["proposalId"])
        rec["proposal_id"] = proposal_id
        ledger.save()

    # MOCK: stand in for the buyer's real-world payment. resolveInvoice assumes
    # amountReceived is already in the pool, so mint it there once (flagged so a
    # retry never double-mints).
    if paid and not rec.get("pool_funded"):
        chain.send(chain.account, chain.usdc.functions.mint(chain.factoring_pool.address, amount_received))
        rec["pool_funded"] = True
        ledger.save()

    # Agent is the 1-of-1 signer (quorum=1), so the proposer's own confirmation
    # already reaches quorum — execute directly once the proposal is visible.
    _wait_proposal_visible(chain, proposal_id)
    exec_receipt = chain.send(chain.account, chain.payment_oracle.functions.execute(proposal_id))

    ledger.mark_resolved(token_id, paid, exec_receipt["transactionHash"].hex())
    log.info("resolved token=%d -> %s (tx=%s)", token_id, "Repaid" if paid else "Defaulted",
             exec_receipt["transactionHash"].hex())


def resolve_due(chain: Chain, s: Settings, ledger: Ledger) -> int:
    """Resolve every ledger invoice past its compressed maturity. Returns count resolved."""
    due = ledger.due_for_resolution(datetime.now(timezone.utc))
    for rec in due:
        try:
            resolve_one(chain, s, ledger, rec)
        except Exception as e:
            log.error("resolve failed for token %s: %s", rec.get("token_id"), e)
    return len(due)
