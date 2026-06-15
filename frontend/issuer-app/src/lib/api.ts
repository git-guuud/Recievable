// Clients for the three backend services. The frontend never writes to chain for
// minting/funding — it asks risk_service for an offer, optionally asks the
// extraction service to prefill the form from a PDF, and routes the accept through
// the underwriting agent (which holds the only on-chain-write key and runs
// verification server-side before minting).

const AGENT_URL = process.env.NEXT_PUBLIC_AGENT_API_URL ?? "http://localhost:8002";
const RISK_URL = process.env.NEXT_PUBLIC_RISK_API_URL ?? "http://localhost:8001";
// Extraction defaults to 8002 server-side (collides with the agent), so it must run
// on a distinct port — start it with `PORT=8004 uv run serve`.
const EXTRACTION_URL = process.env.NEXT_PUBLIC_EXTRACTION_API_URL ?? "http://localhost:8004";

export interface InvoiceForm {
  payer_name: string;
  invoice_number: string;
  invoice_amount: number;
  invoice_currency: string;
  baseline_create_date: string; // YYYY-MM-DD
  due_date: string;
  posting_date: string;
  business_code: string;
  cust_payment_terms: string;
  buyer_email: string;
}

export interface RiskScore {
  p_default: number;
  risk_grade: string;
  discount_bps: number;
  advance_amount: number;
  reserve_amount: number;
  shap_values: Record<string, number>;
  model_hash: string;
  financing_days: number;
}

export interface UnderwritingResult {
  decision: "funded" | "declined";
  reason: string | null;
  p_default: number;
  risk_grade: string;
  discount_bps: number;
  advance_amount: number;
  reserve_amount: number;
  model_hash: string;
  token_id: number | null;
  pledge_hash: string | null;
  mint_tx: string | null;
  fund_tx: string | null;
}

/** Result of the verify -> score -> mint pipeline (POST /underwrite/verified). */
export interface PipelineResult {
  decision: "funded" | "declined";
  stage: "extraction" | "verification" | "underwriting";
  reason: string | null;
  entity_name: string | null;
  entity_status: string | null;
  entity_age_years: number | null;
  entity_is_mock: boolean | null;
  double_pledge_clear: boolean | null;
  confirmation_token: string | null;
  underwriting: UnderwritingResult | null;
}

async function postJson<T>(url: string, body: unknown): Promise<T> {
  const res = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) {
    const detail = await res.text().catch(() => "");
    throw new Error(`${res.status} ${res.statusText}: ${detail}`);
  }
  return res.json() as Promise<T>;
}

/** Instant offer: score the invoice without committing anything on-chain. */
export function getOffer(form: InvoiceForm): Promise<RiskScore> {
  return postJson<RiskScore>(`${RISK_URL}/score`, {
    invoice_amount: form.invoice_amount,
    baseline_create_date: form.baseline_create_date,
    due_date: form.due_date,
    posting_date: form.posting_date,
    invoice_currency: form.invoice_currency,
    business_code: form.business_code,
    cust_payment_terms: form.cust_payment_terms,
  });
}

/**
 * Accept: agent verifies (entity / double-pledge / buyer email) then, if it passes,
 * signs, mints the NFT, and funds the advance. Returns a stage-tagged PipelineResult.
 */
export function submitUnderwrite(
  form: InvoiceForm,
  issuerAddress: string
): Promise<PipelineResult> {
  return postJson<PipelineResult>(`${AGENT_URL}/underwrite/verified`, {
    invoice: {
      issuer_address: issuerAddress,
      payer_name: form.payer_name,
      invoice_number: form.invoice_number,
      invoice_amount: form.invoice_amount,
      invoice_currency: form.invoice_currency,
      baseline_create_date: form.baseline_create_date,
      due_date: form.due_date,
      posting_date: form.posting_date,
      business_code: form.business_code,
      cust_payment_terms: form.cust_payment_terms,
      ipfs_doc_hash: "",
    },
    buyer_email: form.buyer_email,
  });
}

// ── Extraction (optional PDF prefill) ────────────────────────────────────────
interface ExtractionField {
  value: string;
  confidence: number;
}

interface ExtractionResult {
  extraction: {
    buyer_name: ExtractionField;
    invoice_number: ExtractionField;
    total_amount: ExtractionField;
    currency: ExtractionField;
    issue_date: ExtractionField;
    due_date: ExtractionField;
    payment_terms: ExtractionField;
    anomalies: string[];
  };
  low_confidence_fields: string[];
  rejected: boolean;
  rejection_reason: string | null;
}

// Extraction field name -> form key (fields the model/form actually consumes).
const EXTRACTION_TO_FORM: Record<string, keyof InvoiceForm> = {
  buyer_name: "payer_name",
  invoice_number: "invoice_number",
  total_amount: "invoice_amount",
  currency: "invoice_currency",
  issue_date: "baseline_create_date",
  due_date: "due_date",
  payment_terms: "cust_payment_terms",
};

export interface ExtractionPrefill {
  /** Partial form values to merge in; the user reviews/edits before submitting. */
  prefill: Partial<InvoiceForm>;
  /** Form keys whose extraction confidence was low — flag these for review. */
  lowConfidenceKeys: (keyof InvoiceForm)[];
  /** Inconsistencies the extractor flagged (arithmetic, dates, tampering). */
  anomalies: string[];
  rejected: boolean;
  rejectionReason: string | null;
}

/**
 * Upload an invoice PDF/image and map the extraction onto form fields. Pure prefill:
 * `business_code` and `posting_date` have no source on a raw invoice (left for the
 * user), and `cust_payment_terms` comes back as free text that won't match the
 * model's vocabulary — so the user should confirm these before submitting.
 */
export async function extractInvoice(file: File): Promise<ExtractionPrefill> {
  const fd = new FormData();
  fd.append("file", file);
  const res = await fetch(`${EXTRACTION_URL}/extract`, { method: "POST", body: fd });
  if (!res.ok) {
    const detail = await res.text().catch(() => "");
    throw new Error(`${res.status} ${res.statusText}: ${detail}`);
  }
  const data = (await res.json()) as ExtractionResult;
  const e = data.extraction;

  const prefill: Partial<InvoiceForm> = {};
  if (e.buyer_name.value) prefill.payer_name = e.buyer_name.value;
  if (e.invoice_number.value) prefill.invoice_number = e.invoice_number.value;
  const amount = Number(e.total_amount.value.replace(/,/g, ""));
  if (e.total_amount.value && !Number.isNaN(amount)) prefill.invoice_amount = amount;
  if (e.currency.value) prefill.invoice_currency = e.currency.value.toUpperCase();
  if (e.issue_date.value) {
    prefill.baseline_create_date = e.issue_date.value;
    prefill.posting_date = e.issue_date.value; // no posting date on an invoice
  }
  if (e.due_date.value) prefill.due_date = e.due_date.value;
  if (e.payment_terms.value) prefill.cust_payment_terms = e.payment_terms.value;

  const lowConfidenceKeys = data.low_confidence_fields
    .map((name) => EXTRACTION_TO_FORM[name])
    .filter((k): k is keyof InvoiceForm => Boolean(k));

  return {
    prefill,
    lowConfidenceKeys,
    anomalies: e.anomalies ?? [],
    rejected: data.rejected,
    rejectionReason: data.rejection_reason,
  };
}

export const USDC_DECIMALS = 6;

/** Convert a USDC amount (human units) to integer minor units as bigint. */
export function toMinor(usd: number): bigint {
  return BigInt(Math.round(usd * 10 ** USDC_DECIMALS));
}
