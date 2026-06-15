"""Lifecycle monitor entry point (design.md §9, Day 15-16).

Drives continuous testnet operation: periodically submits synthetic invoices
through the underwriting agent and resolves matured ones via the PaymentOracle,
accumulating the on-chain track record the LP dashboard reads.

Run:
    uv run --env-file .env run                  # start the scheduler loop
    uv run --env-file .env run --backfill 25    # seed 25 invoices now, then loop
    uv run --env-file .env run --backfill 25 --no-loop   # seed-and-exit
    uv run --env-file .env run --resolve-now    # one resolution sweep, then exit

Jobs (cadence env-tunable, see monitor.Settings):
    submit  every SUBMIT_INTERVAL_MINUTES  — fund DAILY_INVOICE_COUNT invoices
    resolve every RESOLVE_INTERVAL_MINUTES — settle invoices past compressed maturity
"""
from __future__ import annotations

import argparse
import logging

from apscheduler.executors.pool import ThreadPoolExecutor
from apscheduler.schedulers.blocking import BlockingScheduler

from . import monitor as mon

log = logging.getLogger("lifecycle_monitor.main")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    ap = argparse.ArgumentParser(description="Receivable lifecycle monitor (Day 15-16 continuous op).")
    ap.add_argument("--backfill", type=int, default=0,
                    help="submit N invoices immediately before starting the loop")
    ap.add_argument("--no-loop", action="store_true", help="with --backfill: seed and exit (no scheduler)")
    ap.add_argument("--resolve-now", action="store_true", help="run one resolution sweep and exit")
    args = ap.parse_args()

    s = mon.Settings()
    log.warning("MOCK: continuous-operation engine — synthetic invoices, controlled demo issuers, "
                "compressed maturity, outcomes sampled from the model's calibrated p_default.")

    chain = mon.get_chain(s)
    log.info("connected chain_id=%d agent=%s", chain.w3.eth.chain_id, chain.account.address)
    ledger = mon.Ledger(s.ledger_path)

    if args.resolve_now:
        n = mon.resolve_due(chain, s, ledger)
        log.info("resolution sweep done: %d invoice(s) processed", n)
        return

    if args.backfill:
        log.info("backfilling %d invoices...", args.backfill)
        funded = mon.submit_invoices(chain, s, ledger, args.backfill)
        log.info("backfill complete: %d/%d funded", funded, args.backfill)
        if args.no_loop:
            return

    # Single worker so the submit and resolve jobs never run concurrently — both
    # sign with the agent key and share a locally tracked nonce, which is not
    # thread-safe. Serializing them avoids nonce races.
    sched = BlockingScheduler(timezone="UTC", executors={"default": ThreadPoolExecutor(1)})
    sched.add_job(
        lambda: mon.submit_invoices(chain, s, ledger, s.daily_invoice_count),
        "interval", minutes=s.submit_interval_minutes, id="submit", max_instances=1, coalesce=True,
    )
    sched.add_job(
        lambda: mon.resolve_due(chain, s, ledger),
        "interval", minutes=s.resolve_interval_minutes, id="resolve", max_instances=1, coalesce=True,
    )
    log.info("scheduler started: submit every %dm (%d/tick), resolve every %dm (maturity %dm). Ctrl-C to stop.",
             s.submit_interval_minutes, s.daily_invoice_count, s.resolve_interval_minutes, s.maturity_minutes)
    try:
        sched.start()
    except (KeyboardInterrupt, SystemExit):
        log.info("shutting down scheduler")


if __name__ == "__main__":
    main()
