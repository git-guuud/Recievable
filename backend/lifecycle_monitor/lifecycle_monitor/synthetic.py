"""Synthetic invoice generator (design.md §9, Day 14).

Produces realistic invoice PDFs with *parameterized risk profiles*, plus a
machine-readable ground-truth manifest. The manifest records are shaped exactly
like the underwriting agent's `InvoiceInput`, so they can be POSTed straight to
`/underwrite` to seed Week-3 continuous activity — the PDF is the human/extraction
artifact, the JSON is the ground truth that drives the pipeline today (the Day-8
extraction service is still a stub).

Risk profiles are NOT faked grades. Each profile is a parameter distribution
(payment-terms code, amount, credit period, business code, currency) that was
*calibrated against the live model* to bias toward a target grade. Payment-terms
code is the dominant signal in the trained model; amount and credit period are the
monotone nudges. The model remains the source of truth: with `--score`, every
invoice is scored through `risk_service` and its REALIZED grade is recorded, and
profiles with a target grade use rejection sampling to actually land in range
(falling back with a logged warning, never a forged label).

MOCK: SME issuer names, payer selection, and issuer wallet addresses are synthetic
test data. This generator exists to exercise the system on testnet, not to
represent real businesses. A runtime warning is logged on every run.

CLI:
    uv run synth --count 20 --out ./synthetic_invoices --seed 42
    uv run synth --count 20 --out ./out --score        # label + target-match via risk_service
    uv run synth --count 5  --profile distressed --out ./out
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Callable, Optional

log = logging.getLogger("lifecycle_monitor.synthetic")

# --- Risk profiles -----------------------------------------------------------
# Term/biz codes are drawn from the model's real one-hot vocabularies (anything
# outside them collapses to the model's "__other__" bucket). The pd ranges in the
# comments are what the frozen model_v1 artifact returns for that term across the
# amount/credit-period spans below — i.e. the basis for each profile's target.


@dataclass(frozen=True)
class RiskProfile:
    name: str
    target_grade: Optional[str]            # None = "whatever the model says"
    mix_weight: float                      # sampling weight in a mixed batch
    terms: tuple[tuple[str, float], ...]   # (code, weight)
    business_codes: tuple[tuple[str, float], ...]
    currency: str
    amount_lo: float
    amount_hi: float
    cp_days: tuple[int, ...]               # candidate credit-period lengths


PROFILES: dict[str, RiskProfile] = {
    # Grade A: NAM4 sits at ~0.00-0.02 across the whole amount/cp span.
    "prime": RiskProfile(
        name="prime", target_grade="A", mix_weight=0.15,
        terms=(("NAM4", 1.0),),
        business_codes=(("U001", 1.0),),
        currency="USD", amount_lo=1_000, amount_hi=40_000, cp_days=(15, 30, 45),
    ),
    # Grades B/C: NAC6/NAH4/NAAX live ~0.07-0.25; B is the narrow 0.05-0.10 band
    # (rarely hit offline — use --score for target matching).
    "standard": RiskProfile(
        name="standard", target_grade="C", mix_weight=0.30,
        terms=(("NAC6", 1.0), ("NAH4", 1.0), ("NAAX", 0.8), ("NAGD", 0.6)),
        business_codes=(("U001", 1.0),),
        currency="USD", amount_lo=2_000, amount_hi=60_000, cp_days=(15, 30, 45, 60),
    ),
    # Grade D, moderate: the bread-and-butter terms (~0.32-0.50).
    "subprime": RiskProfile(
        name="subprime", target_grade="D", mix_weight=0.35,
        terms=(("NAA8", 1.0), ("CA10", 0.6), ("NA32", 0.6)),
        business_codes=(("U001", 1.0), ("U013", 0.3)),
        currency="USD", amount_lo=5_000, amount_hi=90_000, cp_days=(30, 45, 60, 90),
    ),
    # Grade D, severe (~0.50-1.00): worst terms, riskier business units, some CAD.
    "distressed": RiskProfile(
        name="distressed", target_grade="D", mix_weight=0.20,
        terms=(("NAD1", 1.0), ("NAU5", 1.0), ("NA10", 0.8), ("NAD5", 0.8), ("NAG2", 0.5)),
        business_codes=(("CA02", 1.0), ("U013", 0.5), ("U002", 0.3)),
        currency="USD", amount_lo=10_000, amount_hi=120_000, cp_days=(60, 90, 120, 150),
    ),
}

# Realistic large-buyer payer names (the creditworthy counterparties an SME factors
# against). Cosmetic + hashed to payerId on-chain; not a model feature.
PAYERS: tuple[str, ...] = (
    "Walmart Inc.", "Costco Wholesale Corporation", "The Kroger Co.",
    "Target Corporation", "Sysco Corporation", "Albertsons Companies, Inc.",
    "C&S Wholesale Grocers, LLC", "US Foods Holding Corp.", "BJ's Wholesale Club",
    "Publix Super Markets, Inc.", "McLane Company, Inc.", "Performance Food Group",
)

# SME issuer name parts (the small suppliers raising the invoices).
_SME_ADJ = ("Summit", "Cedar", "Harbor", "Ironwood", "Brightline", "Northgate",
            "Vantage", "Meridian", "Crestline", "Atlas", "Riverstone", "Beacon")
_SME_NOUN = ("Logistics", "Foods", "Packaging", "Distributors", "Supply",
             "Industrial", "Components", "Provisions", "Freight", "Manufacturing")
_SME_SUFFIX = ("LLC", "Inc.", "Co.", "Corp.")

_STREETS = ("Industrial Pkwy", "Commerce Dr", "Warehouse Rd", "Logistics Ln",
            "Distribution Way", "Market St", "Foundry Ave")
_CITIES = (("Columbus", "OH"), ("Memphis", "TN"), ("Reno", "NV"), ("Fresno", "CA"),
           ("Newark", "NJ"), ("Dallas", "TX"), ("Atlanta", "GA"), ("Chicago", "IL"))


# --- Drawing helpers ---------------------------------------------------------

def _weighted(rng: random.Random, items: tuple[tuple[str, float], ...]) -> str:
    codes = [c for c, _ in items]
    weights = [w for _, w in items]
    return rng.choices(codes, weights=weights, k=1)[0]


def _sme_name(rng: random.Random) -> str:
    return f"{rng.choice(_SME_ADJ)} {rng.choice(_SME_NOUN)} {rng.choice(_SME_SUFFIX)}"


def _address(rng: random.Random) -> str:
    city, st = rng.choice(_CITIES)
    return f"{rng.randint(100, 9899)} {rng.choice(_STREETS)}, {city}, {st} {rng.randint(10000, 99999)}"


def _mock_wallet(rng: random.Random) -> str:
    # MOCK: a synthetic test-wallet address. The advance is sent here on-chain;
    # for seeding we don't custody it. Override with --issuers for real test wallets.
    return "0x" + "".join(rng.choice("0123456789abcdef") for _ in range(40))


_TAX_ID = lambda rng: f"{rng.randint(10, 99)}-{rng.randint(1000000, 9999999)}"


def _line_items(rng: random.Random, target: float) -> list[dict]:
    """Build 2-5 line items whose totals sum *exactly* to the returned amount.

    The invoice amount is derived FROM the items (not the reverse) so the PDF
    arithmetic is always internally consistent — a real extraction layer flags
    mismatched arithmetic, so synthetic docs must not contain it.
    """
    k = rng.randint(2, 5)
    # Split the target into k positive parts.
    cuts = sorted(rng.uniform(0.1, 1.0) for _ in range(k))
    weights = [cuts[0]] + [cuts[i] - cuts[i - 1] for i in range(1, k)]
    wsum = sum(weights) or 1.0
    items: list[dict] = []
    descriptors = rng.sample(_ITEM_DESCRIPTIONS, k)
    for i in range(k):
        part = max(target * weights[i] / wsum, 50.0)
        qty = rng.choice((1, 1, 2, 3, 4, 5, 10, 12, 24))
        unit_price = round(part / qty, 2)
        if unit_price <= 0:
            unit_price = 0.01
        line_total = round(qty * unit_price, 2)
        items.append({
            "description": descriptors[i],
            "quantity": qty,
            "unit_price": unit_price,
            "line_total": line_total,
        })
    return items


_ITEM_DESCRIPTIONS = (
    "Freight & logistics services — bulk pallet shipment",
    "Corrugated packaging units (bulk)",
    "Industrial components, grade A",
    "Warehousing & handling, monthly",
    "Raw material supply — lot delivery",
    "Contract manufacturing run",
    "Cold-chain distribution service",
    "Replacement parts kit",
    "Wholesale provisions — case lot",
    "Equipment lease & maintenance",
)


# --- Invoice construction ----------------------------------------------------

def make_invoice(
    rng: random.Random,
    profile: RiskProfile,
    as_of: date,
    seq: int,
) -> dict:
    """Build one ground-truth invoice record (InvoiceInput fields + PDF extras)."""
    items = _line_items(rng, rng.uniform(profile.amount_lo, profile.amount_hi))
    amount = round(sum(it["line_total"] for it in items), 2)

    cp = rng.choice(profile.cp_days)
    baseline = as_of - timedelta(days=rng.randint(0, 10))
    posting = baseline + timedelta(days=rng.randint(0, 3))
    due = baseline + timedelta(days=cp)

    issuer_name = _sme_name(rng)
    payer_name = rng.choice(PAYERS)
    invoice_number = f"INV-{baseline.year}-{seq:05d}"

    return {
        # --- InvoiceInput contract (fed to the agent / risk service) ---
        "issuer_address": _mock_wallet(rng),
        "payer_name": payer_name,
        "invoice_number": invoice_number,
        "invoice_amount": amount,
        "invoice_currency": profile.currency,
        "baseline_create_date": baseline.isoformat(),
        "due_date": due.isoformat(),
        "posting_date": posting.isoformat(),
        "business_code": _weighted(rng, profile.business_codes),
        "cust_payment_terms": _weighted(rng, profile.terms),
        "ipfs_doc_hash": "",
        # --- PDF / demo extras (not part of InvoiceInput) ---
        "_meta": {
            "profile": profile.name,
            "target_grade": profile.target_grade,
            "credit_period_days": cp,
            "issuer_name": issuer_name,
            "issuer_address_lines": _address(rng),
            "issuer_tax_id": _TAX_ID(rng),
            "payer_address_lines": _address(rng),
            "line_items": items,
        },
    }


def _feature_vector(inv: dict) -> dict:
    """Project an invoice record onto risk_service's FeatureVector schema."""
    return {
        "invoice_amount": inv["invoice_amount"],
        "baseline_create_date": inv["baseline_create_date"],
        "due_date": inv["due_date"],
        "posting_date": inv["posting_date"],
        "invoice_currency": inv["invoice_currency"],
        "business_code": inv["business_code"],
        "cust_payment_terms": inv["cust_payment_terms"],
    }


# --- PDF rendering -----------------------------------------------------------

def render_pdf(inv: dict, path: Path) -> None:
    """Render a realistic single-page invoice PDF for `inv` to `path`."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import LETTER
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import inch
    from reportlab.platypus import (
        SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle)

    m = inv["_meta"]
    cur = inv["invoice_currency"]
    sym = "$" if cur in ("USD", "CAD") else ""

    def money(x: float) -> str:
        return f"{sym}{x:,.2f} {cur}"

    styles = getSampleStyleSheet()
    h_company = ParagraphStyle("co", parent=styles["Title"], fontSize=18, spaceAfter=2)
    small = ParagraphStyle("sm", parent=styles["Normal"], fontSize=8, textColor=colors.grey)
    label = ParagraphStyle("lb", parent=styles["Normal"], fontSize=8,
                           textColor=colors.grey, spaceAfter=1)
    body = ParagraphStyle("bd", parent=styles["Normal"], fontSize=9, leading=12)

    doc = SimpleDocTemplate(
        str(path), pagesize=LETTER,
        leftMargin=0.75 * inch, rightMargin=0.75 * inch,
        topMargin=0.7 * inch, bottomMargin=0.7 * inch,
        title=f"Invoice {inv['invoice_number']}", author=m["issuer_name"],
    )

    elements: list = []

    # Header: issuer block (left) + INVOICE + meta (right), as a 2-col table.
    issuer_block = [
        Paragraph(m["issuer_name"], h_company),
        Paragraph(m["issuer_address_lines"], small),
        Paragraph(f"Tax ID: {m['issuer_tax_id']}", small),
    ]
    meta_rows = [
        ["INVOICE", ""],
        ["Invoice #", inv["invoice_number"]],
        ["Issue date", inv["baseline_create_date"]],
        ["Due date", inv["due_date"]],
        ["Terms", f"{m['credit_period_days']} days ({inv['cust_payment_terms']})"],
        ["Business unit", inv["business_code"]],
    ]
    meta_tbl = Table(meta_rows, colWidths=[1.1 * inch, 1.7 * inch])
    meta_tbl.setStyle(TableStyle([
        ("SPAN", (0, 0), (1, 0)),
        ("FONTSIZE", (0, 0), (1, 0), 16),
        ("FONTNAME", (0, 0), (1, 0), "Helvetica-Bold"),
        ("TEXTCOLOR", (0, 0), (1, 0), colors.HexColor("#2563eb")),
        ("FONTSIZE", (0, 1), (-1, -1), 8),
        ("TEXTCOLOR", (0, 1), (0, -1), colors.grey),
        ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 8),
    ]))
    header = Table([[issuer_block, meta_tbl]], colWidths=[3.6 * inch, 3.0 * inch])
    header.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
    elements += [header, Spacer(1, 0.3 * inch)]

    # Bill-to.
    elements += [
        Paragraph("BILL TO", label),
        Paragraph(f"<b>{inv['payer_name']}</b>", body),
        Paragraph(m["payer_address_lines"], small),
        Spacer(1, 0.25 * inch),
    ]

    # Line-items table.
    rows = [["Description", "Qty", "Unit price", "Amount"]]
    for it in m["line_items"]:
        rows.append([
            it["description"], str(it["quantity"]),
            money(it["unit_price"]), money(it["line_total"]),
        ])
    rows.append(["", "", "Total due", money(inv["invoice_amount"])])

    tbl = Table(rows, colWidths=[3.7 * inch, 0.6 * inch, 1.2 * inch, 1.3 * inch])
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e293b")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -2), [colors.white, colors.HexColor("#f1f5f9")]),
        ("LINEABOVE", (0, -1), (-1, -1), 1, colors.HexColor("#1e293b")),
        ("FONTNAME", (2, -1), (-1, -1), "Helvetica-Bold"),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    elements += [tbl, Spacer(1, 0.4 * inch)]

    # Footer.
    elements += [
        Paragraph(
            f"Payment due by {inv['due_date']} ({m['credit_period_days']} days, "
            f"terms code {inv['cust_payment_terms']}). Remit in {cur}.", body),
        Spacer(1, 0.15 * inch),
        Paragraph(
            "SYNTHETIC TEST INVOICE — generated for Receivable testnet seeding. "
            "Not a real commercial document.", small),
    ]

    doc.build(elements)


# --- Scoring hook (optional) -------------------------------------------------

def make_scorer(base_url: str) -> Callable[[dict], dict]:
    """Return a fn that scores one invoice via risk_service `/score`."""
    import httpx

    client = httpx.Client(base_url=base_url, timeout=30.0)

    def _score(inv: dict) -> dict:
        resp = client.post("/score", json=_feature_vector(inv))
        resp.raise_for_status()
        return resp.json()

    return _score


# --- Batch generation --------------------------------------------------------

def generate_batch(
    count: int,
    out_dir: Path,
    seed: int = 42,
    profile_name: Optional[str] = None,
    as_of: Optional[date] = None,
    scorer: Optional[Callable[[dict], dict]] = None,
    max_resample: int = 12,
) -> list[dict]:
    """Generate `count` invoices (PDF + manifest record) into `out_dir`.

    If `profile_name` is given, every invoice uses it; otherwise profiles are
    drawn by their mix weights. When `scorer` is supplied, each invoice is scored
    and labeled with its realized grade, and profiles with a `target_grade` use
    rejection sampling to land in range (logged fallback if unreachable).
    """
    rng = random.Random(seed)
    as_of = as_of or date.today()
    out_dir.mkdir(parents=True, exist_ok=True)
    pdf_dir = out_dir / "pdfs"
    pdf_dir.mkdir(exist_ok=True)

    if profile_name and profile_name not in PROFILES:
        raise SystemExit(f"unknown profile {profile_name!r}; choose from {list(PROFILES)}")

    profile_pool = [PROFILES[profile_name]] if profile_name else list(PROFILES.values())
    profile_weights = [1.0] if profile_name else [p.mix_weight for p in profile_pool]

    records: list[dict] = []
    for i in range(count):
        profile = rng.choices(profile_pool, weights=profile_weights, k=1)[0]
        inv = make_invoice(rng, profile, as_of, seq=i + 1)

        realized = None
        if scorer is not None:
            inv, realized = _score_with_target(rng, profile, as_of, i + 1, scorer, max_resample)

        pdf_path = pdf_dir / f"{inv['invoice_number']}.pdf"
        render_pdf(inv, pdf_path)

        rec = {k: v for k, v in inv.items() if k != "_meta"}
        rec["pdf_path"] = str(pdf_path.relative_to(out_dir))
        rec["profile"] = profile.name
        rec["target_grade"] = profile.target_grade
        if realized is not None:
            rec["realized"] = {
                "p_default": realized["p_default"],
                "risk_grade": realized["risk_grade"],
                "discount_bps": realized["discount_bps"],
                "model_hash": realized["model_hash"],
            }
        records.append(rec)
        log.info("generated %s [%s%s] -> %s", inv["invoice_number"], profile.name,
                 f" -> {realized['risk_grade']}" if realized else "", pdf_path.name)

    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(json.dumps({
        "generated_at": as_of.isoformat(),
        "seed": seed,
        "count": len(records),
        "scored": scorer is not None,
        "invoices": records,
    }, indent=2))
    log.info("wrote manifest with %d invoices -> %s", len(records), manifest_path)

    if scorer is not None:
        _log_grade_summary(records)
    return records


def _score_with_target(rng, profile, as_of, seq, scorer, max_resample):
    """Score; if profile has a target grade, resample until it matches."""
    inv = make_invoice(rng, profile, as_of, seq)
    realized = scorer(inv)
    if profile.target_grade is None:
        return inv, realized
    tries = 0
    while realized["risk_grade"] != profile.target_grade and tries < max_resample:
        inv = make_invoice(rng, profile, as_of, seq)
        realized = scorer(inv)
        tries += 1
    if realized["risk_grade"] != profile.target_grade:
        log.warning(
            "%s: profile %r target grade %s not reached after %d tries "
            "(got %s, p=%.3f) — recording realized grade, not forging the label",
            inv["invoice_number"], profile.name, profile.target_grade,
            max_resample, realized["risk_grade"], realized["p_default"])
    return inv, realized


def _log_grade_summary(records: list[dict]) -> None:
    from collections import Counter
    grades = Counter(r["realized"]["risk_grade"] for r in records if "realized" in r)
    matched = sum(1 for r in records if r.get("target_grade") == r.get("realized", {}).get("risk_grade"))
    log.info("realized grade distribution: %s", dict(sorted(grades.items())))
    log.info("target-grade match: %d/%d", matched, len(records))


# --- CLI ---------------------------------------------------------------------

def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    log.warning("MOCK: generating SYNTHETIC test invoices (fake SMEs / wallets / payers) "
                "for testnet seeding — not real commercial documents.")

    ap = argparse.ArgumentParser(description="Receivable synthetic invoice generator (Day 14).")
    ap.add_argument("--count", type=int, default=10, help="number of invoices to generate")
    ap.add_argument("--out", type=Path, default=Path("synthetic_invoices"), help="output directory")
    ap.add_argument("--seed", type=int, default=42, help="RNG seed (reproducibility)")
    ap.add_argument("--profile", choices=list(PROFILES), default=None,
                    help="force a single risk profile (default: mix by weight)")
    ap.add_argument("--as-of", type=date.fromisoformat, default=None,
                    help="anchor date YYYY-MM-DD for invoice dating (default: today)")
    ap.add_argument("--score", action="store_true",
                    help="score each invoice via risk_service + rejection-sample to target grade")
    ap.add_argument("--risk-url", default=os.getenv("RISK_SERVICE_URL", "http://localhost:8001"),
                    help="risk_service base URL (used with --score)")
    args = ap.parse_args()

    scorer = make_scorer(args.risk_url) if args.score else None
    generate_batch(
        count=args.count, out_dir=args.out, seed=args.seed,
        profile_name=args.profile, as_of=args.as_of, scorer=scorer,
    )


if __name__ == "__main__":
    main()
