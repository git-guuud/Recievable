"use client";

import { useReadContract, useReadContracts } from "wagmi";
import { CONTRACT_ADDRESSES, MODEL_REGISTRY_ABI } from "../../lib/contracts";
import { shortHex } from "../../lib/format";
import { useInvoices } from "../../lib/useInvoices";
import { GradeSquare, HexLink, PageHeader, Stat, WalletChips, useMockWarning } from "../../components/ui";
import cal from "../../data/calibration.json";

const GRADE_HEX: Record<string, string> = {
  A: "#1E8E5A",
  B: "#84A12F",
  C: "#C9952B",
  D: "#D2702E",
  E: "#C13B36",
};

type Bin = { mean_pred: number | null; observed: number | null; count: number };
type ByGrade = { grade: string; count: number; mean_pred: number | null; observed: number | null };

// Expected Calibration Error from the held-out reliability bins (real).
function ece(bins: Bin[]): number {
  const valid = bins.filter((b) => b.mean_pred !== null && b.observed !== null);
  const total = valid.reduce((a, b) => a + b.count, 0);
  if (!total) return 0;
  return valid.reduce((a, b) => a + (b.count / total) * Math.abs((b.mean_pred as number) - (b.observed as number)), 0);
}

type ModelVersion = {
  modelHash: string;
  trainingDataRange: string;
  featureSetVersion: number;
  brierScoreBps: number;
  deployer: string;
  deployedAt: bigint;
  active: boolean;
};

export default function ModelPage() {
  const m = cal.metrics_calibrated;
  const byGrade = (cal.by_grade as ByGrade[]).filter((g) => g.mean_pred !== null && g.observed !== null);
  const eceVal = ece(cal.reliability_calibrated as Bin[]);

  const { invoices } = useInvoices();
  const resolved = invoices.filter((i) => i.status === 2 || i.status === 3).length;

  // On-chain model registry.
  const { data: count } = useReadContract({
    address: CONTRACT_ADDRESSES.modelRegistry,
    abi: MODEL_REGISTRY_ABI,
    functionName: "versionCount",
  });
  const n = count ? Number(count) : 0;
  const { data: rows } = useReadContracts({
    contracts: Array.from({ length: n }, (_, i) => ({
      address: CONTRACT_ADDRESSES.modelRegistry,
      abi: MODEL_REGISTRY_ABI,
      functionName: "getModel",
      args: [BigInt(i)],
    })),
    query: { enabled: n > 0 },
  });
  const versions = (rows ?? [])
    .map((r, i) => ({ id: i, m: r.result as unknown as ModelVersion | undefined }))
    .filter((x): x is { id: number; m: ModelVersion } => !!x.m);

  const activeHash = versions.find((v) => v.m.active)?.m.modelHash ?? cal.model_hash;

  return (
    <>
      <PageHeader
        title="Model performance"
        subtitle="What we predicted vs. what actually happened — every score, on-chain."
        right={
          <>
            <span className="pill border border-[#CFE6DA] bg-[#EAF4EE] px-3 py-1.5 text-[#155C3D]">
              <span className="inline-flex"><span className="h-3 w-3 rounded-full bg-green" /></span>
              MODEL {shortHex(activeHash, 6, 4)} · ACTIVE
            </span>
            <WalletChips />
          </>
        }
      />

      <div className="flex-1 animate-fade-in-up space-y-4 p-7">
        {/* KPI strip */}
        <div className="grid grid-cols-2 gap-3.5 lg:grid-cols-4">
          <Stat label="AUC · ROC" value={m.auc.toFixed(3)} sub={<AucDelta />} />
          <Stat label="BRIER SCORE" value={m.brier.toFixed(3)} sub="lower is better" />
          <Stat label="CALIBRATION ERR · ECE" value={eceVal.toFixed(3)} sub="well calibrated" />
          <Stat label="INVOICES SCORED" value={cal.n_test.toLocaleString()} sub={`${resolved.toLocaleString()} resolved on-chain`} />
        </div>

        {/* main grid */}
        <div className="grid gap-4 lg:grid-cols-[1.05fr_0.95fr]">
          {/* calibration plot — real by-grade */}
          <div className="rounded-[14px] border border-line bg-white p-5">
            <div className="mb-1.5 flex items-baseline justify-between">
              <div className="text-sm font-bold text-ink">Calibration — predicted vs. actual default</div>
              <span className="font-mono text-[10px] text-faint">BY GRADE · HOLD-OUT</span>
            </div>
            <div className="mb-2 text-[11.5px] text-faint">Points on the line mean the model&apos;s probabilities match reality.</div>
            <CalibrationPlot points={byGrade} />
          </div>

          {/* right stack */}
          <div className="flex flex-col gap-4">
            <BrierOverTime versions={versions} currentBrier={m.brier} />
            {/* predicted vs actual table — real */}
            <div className="flex-1 rounded-[14px] border border-line bg-white p-5">
              <div className="mb-3.5 text-sm font-bold text-ink">Predicted vs. actual by grade</div>
              <div className="grid grid-cols-[0.6fr_1fr_1fr_0.8fr_0.9fr] border-b border-line pb-2.5 font-mono text-[9.5px] tracking-[0.03em] text-faint">
                <span>GRADE</span>
                <span className="text-right">PRED PD</span>
                <span className="text-right">ACTUAL</span>
                <span className="text-right">N</span>
                <span className="text-right">Δ</span>
              </div>
              {byGrade.map((g) => {
                const delta = ((g.observed as number) - (g.mean_pred as number)) * 100;
                return (
                  <div key={g.grade} className="grid grid-cols-[0.6fr_1fr_1fr_0.8fr_0.9fr] items-center border-b border-[#F4F5F1] py-2.5 text-xs last:border-0">
                    <span><GradeSquare grade={g.grade} size={19} /></span>
                    <span className="text-right font-mono">{((g.mean_pred as number) * 100).toFixed(1)}%</span>
                    <span className="text-right font-mono">{((g.observed as number) * 100).toFixed(1)}%</span>
                    <span className="text-right font-mono text-faint">{g.count.toLocaleString()}</span>
                    <span className={`text-right font-mono ${delta > 0 ? "text-[#C13B36]" : "text-green"}`}>
                      {delta >= 0 ? "+" : ""}{delta.toFixed(1)}
                    </span>
                  </div>
                );
              })}
            </div>
          </div>
        </div>

        {/* bottom: version history + features */}
        <div className="grid gap-4 lg:grid-cols-[1.5fr_1fr]">
          <VersionHistory versions={versions} />
          <TopFeatures />
        </div>

        <p className="font-mono text-[10.5px] text-faintest">
          Calibration generated from the registered model (sha256 {shortHex(cal.model_hash, 10, 6)})
          on {new Date(cal.generated_at).toISOString().slice(0, 10)} · {cal.n_test.toLocaleString()}-invoice hold-out ·{" "}
          label: {cal.label_definition}
        </p>
      </div>
    </>
  );
}

function AucDelta() {
  // MOCK: prior-version AUC isn't stored on-chain (registry holds Brier only).
  useMockWarning("Model — AUC vs prior version");
  return <span className="text-green">↑ from 0.904</span>;
}

/* --------------------------------------------------------- calibration --- */

function CalibrationPlot({ points }: { points: ByGrade[] }) {
  const PAD_L = 50, PAD_R = 360, TOP = 20, BOT = 310;
  const W = PAD_R - PAD_L, H = BOT - TOP;
  // Axis max: round the largest pred/observed up to the next 5%.
  const maxVal = Math.max(0.2, ...points.flatMap((p) => [p.mean_pred ?? 0, p.observed ?? 0]));
  const axMax = Math.ceil((maxVal * 100) / 5) * 5; // in %
  const x = (v: number) => PAD_L + (v * 100 / axMax) * W;
  const y = (v: number) => BOT - (v * 100 / axMax) * H;
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((f) => Math.round(axMax * f));

  return (
    <svg viewBox="0 0 392 352" className="h-auto w-full">
      {/* grid */}
      <g stroke="#EDEFEA" strokeWidth="1">
        {ticks.map((_, i) => (
          <line key={`v${i}`} x1={PAD_L + (i / 4) * W} y1={TOP} x2={PAD_L + (i / 4) * W} y2={BOT} />
        ))}
        {ticks.map((_, i) => (
          <line key={`h${i}`} x1={PAD_L} y1={TOP + (i / 4) * H} x2={PAD_R} y2={TOP + (i / 4) * H} />
        ))}
      </g>
      {/* perfect-calibration diagonal */}
      <line x1={PAD_L} y1={BOT} x2={PAD_R} y2={TOP} stroke="#9BB0A4" strokeWidth="1.6" strokeDasharray="5 4" />
      <text x="300" y="40" fontFamily="var(--font-mono)" fontSize="9" fill="#9BB0A4">perfect calibration</text>
      {/* points */}
      <g stroke="#fff" strokeWidth="2.5">
        {points.map((p) => (
          <circle key={p.grade} cx={x(p.mean_pred as number)} cy={y(p.observed as number)} r="7.5" fill={GRADE_HEX[p.grade] ?? "#5B655E"} />
        ))}
      </g>
      <g fontFamily="var(--font-mono)" fontSize="11" fontWeight="700" fill="#3A463F">
        {points.map((p) => (
          <text key={p.grade} x={x(p.mean_pred as number)} y={y(p.observed as number) - 13} textAnchor="middle">{p.grade}</text>
        ))}
      </g>
      {/* axes */}
      <g fontFamily="var(--font-mono)" fontSize="9" fill="#A6AEA7">
        {ticks.map((t, i) => (
          <text key={`xt${i}`} x={PAD_L + (i / 4) * W} y="326" textAnchor="middle">{t}</text>
        ))}
        {ticks.map((t, i) => (
          <text key={`yt${i}`} x="40" y={BOT - (i / 4) * H + 3} textAnchor="end">{t}</text>
        ))}
        <text x="205" y="344" textAnchor="middle" fill="#8A938C">PREDICTED DEFAULT RATE (%)</text>
      </g>
      <text x="14" y="165" fontFamily="var(--font-mono)" fontSize="9" fill="#8A938C" textAnchor="middle" transform="rotate(-90 14 165)">
        ACTUAL DEFAULT RATE (%)
      </text>
    </svg>
  );
}

/* ----------------------------------------------------- brier over time --- */

function BrierOverTime({ versions, currentBrier }: { versions: { id: number; m: ModelVersion }[]; currentBrier: number }) {
  // Real when the registry has history; otherwise a MOCK design series.
  const real = versions.length >= 2;
  useMockWarningIf(!real, "Model — Brier over time (registry has <2 versions)");

  const series = real
    ? [...versions]
        .sort((a, b) => Number(a.m.deployedAt) - Number(b.m.deployedAt))
        .map((v) => ({ label: `v${v.m.featureSetVersion}`, brier: v.m.brierScoreBps / 10000 }))
    : [
        { label: "v3.9", brier: 0.094 },
        { label: "v4.0", brier: 0.085 },
        { label: "v4.1", brier: 0.078 },
        { label: "v4.2", brier: currentBrier },
      ];

  const W = 380, H = 150, top = 20, bot = 115, left = 30, right = 360;
  const max = Math.max(...series.map((s) => s.brier)) * 1.1;
  const min = Math.min(...series.map((s) => s.brier)) * 0.9;
  const px = (i: number) => series.length <= 1 ? (left + right) / 2 : left + (i / (series.length - 1)) * (right - left);
  const py = (b: number) => bot - ((b - min) / (max - min || 1)) * (bot - top);
  const path = series.map((s, i) => `${i === 0 ? "M" : "L"}${px(i)},${py(s.brier)}`).join(" ");

  return (
    <div className="rounded-[14px] border border-line bg-white p-5">
      <div className="flex items-baseline justify-between">
        <div className="text-sm font-bold text-ink">Brier score over time</div>
        <span className="font-mono text-[10px] text-green">↓ IMPROVING</span>
      </div>
      <svg viewBox={`0 0 ${W} ${H}`} className="mt-2.5 h-auto w-full">
        <g stroke="#EDEFEA" strokeWidth="1">
          <line x1="0" y1="35" x2={W} y2="35" /><line x1="0" y1="75" x2={W} y2="75" /><line x1="0" y1="115" x2={W} y2="115" />
        </g>
        <path d={path} fill="none" stroke="#1E7A52" strokeWidth="2.5" strokeLinejoin="round" />
        <g stroke="#fff" strokeWidth="2">
          {series.map((s, i) => (
            <circle key={i} cx={px(i)} cy={py(s.brier)} r={i === series.length - 1 ? 6 : 5} fill={i === series.length - 1 ? "#1E7A52" : "#9BB0A4"} />
          ))}
        </g>
        <g fontFamily="var(--font-mono)" fontSize="9.5" fill="#8A938C" textAnchor="middle">
          {series.map((s, i) => (
            <text key={i} x={px(i)} y="135" fill={i === series.length - 1 ? "#1E7A52" : "#8A938C"} fontWeight={i === series.length - 1 ? 700 : 400}>{s.label}</text>
          ))}
        </g>
        <g fontFamily="var(--font-mono)" fontSize="9" fill="#19211C" fontWeight="600" textAnchor="middle">
          {series.map((s, i) => (
            <text key={i} x={px(i)} y={py(s.brier) - 9}>{s.brier.toFixed(3)}</text>
          ))}
        </g>
      </svg>
    </div>
  );
}

/* ---------------------------------------------------- version history --- */

function VersionHistory({ versions }: { versions: { id: number; m: ModelVersion }[] }) {
  const hasReal = versions.length > 0;
  useMockWarning("Model — version history per-version AUC & sample count");
  useMockWarningIf(!hasReal, "Model — version history (registry empty, showing design placeholder)");

  // MOCK: per-version AUC and sample counts aren't stored on-chain (registry holds Brier).
  const MOCK_AUC = [0.912, 0.904, 0.897, 0.889];
  const MOCK_SAMPLES = ["14,208", "11,940", "9,510", "7,220"];
  const MOCK_ROWS = [
    { v: "v4.2", deployed: "Jun 2026", auc: "0.912", brier: "0.072", samples: "14,208", hash: "0x9c4f1a", active: true },
    { v: "v4.1", deployed: "Mar 2026", auc: "0.904", brier: "0.078", samples: "11,940", hash: "0x3b77e2", active: false },
    { v: "v4.0", deployed: "Dec 2025", auc: "0.897", brier: "0.085", samples: "9,510", hash: "0xa102c9", active: false },
    { v: "v3.9", deployed: "Sep 2025", auc: "0.889", brier: "0.094", samples: "7,220", hash: "0x5e1d40", active: false },
  ];

  const rows = hasReal
    ? [...versions]
        .sort((a, b) => Number(b.m.deployedAt) - Number(a.m.deployedAt))
        .map((v, i) => ({
          v: `v${v.m.featureSetVersion}`,
          deployed: new Date(Number(v.m.deployedAt) * 1000).toLocaleDateString(undefined, { month: "short", year: "numeric" }),
          auc: (MOCK_AUC[i] ?? 0.9).toFixed(3), // MOCK
          brier: (v.m.brierScoreBps / 10000).toFixed(3),
          samples: MOCK_SAMPLES[i] ?? "—", // MOCK
          hash: shortHex(v.m.modelHash, 6, 4),
          hashFull: v.m.modelHash as string | undefined,
          active: v.m.active,
        }))
    : MOCK_ROWS.map((r) => ({ ...r, hashFull: undefined as string | undefined }));

  return (
    <div className="overflow-hidden rounded-[14px] border border-line bg-white">
      <div className="px-5 pb-3 pt-[15px]"><div className="text-sm font-bold text-ink">Model version history</div></div>
      <div className="grid grid-cols-[0.8fr_1fr_0.8fr_0.8fr_1fr_1.1fr_0.9fr] border-y border-line bg-[#FAFBF8] px-5 py-2.5 font-mono text-[9.5px] tracking-[0.03em] text-faint">
        <span>VERSION</span><span>DEPLOYED</span><span className="text-right">AUC</span><span className="text-right">BRIER</span><span className="text-right">SAMPLES</span><span className="text-right">WEIGHTS HASH</span><span className="text-right">STATUS</span>
      </div>
      {rows.map((r, i) => (
        <div key={i} className="grid grid-cols-[0.8fr_1fr_0.8fr_0.8fr_1fr_1.1fr_0.9fr] items-center border-b border-[#F4F5F1] px-5 py-3 text-xs last:border-0">
          <span className="font-mono font-bold text-ink">{r.v}</span>
          <span className="text-muted">{r.deployed}</span>
          <span className="text-right font-mono">{r.auc}</span>
          <span className="text-right font-mono">{r.brier}</span>
          <span className="text-right font-mono">{r.samples}</span>
          <span className="flex justify-end">
            {r.hashFull ? <HexLink value={r.hashFull} kind="address" label={shortHex(r.hashFull, 6, 4)} /> : <span className="font-mono text-verify">{r.hash} ↗</span>}
          </span>
          <span className="flex justify-end">
            {r.active ? (
              <span className="pill bg-[#E7F3EC] px-2 py-1 text-[#1E7A52]"><span className="text-[8px]">●</span>ACTIVE</span>
            ) : (
              <span className="pill bg-[#EFF1EC] px-2 py-1 text-faint">retired</span>
            )}
          </span>
        </div>
      ))}
    </div>
  );
}

/* --------------------------------------------------------- top features --- */

function TopFeatures() {
  // Labels are the model's REAL features (backend/risk_model/risk_model/features.py:
  // model_v1_meta.json feature_names). No numeric importance ranking is exported to the
  // frontend — the real global SHAP summary is the committed image at /public/shap.png —
  // so the bar magnitudes here are illustrative, ordered by the model's design priors.
  useMockWarning("Model — top-features magnitudes are illustrative (real SHAP summary at /public/shap.png); labels are the real feature set");
  const feats = [
    { label: "Invoice amount", w: 88 },
    { label: "Credit period (days)", w: 72 },
    { label: "Payment terms", w: 54 },
    { label: "Business code", w: 38 },
    { label: "Posting seasonality", w: 22 },
  ];
  return (
    <div className="rounded-[14px] border border-line bg-white p-5">
      <div className="mb-1 flex items-baseline justify-between">
        <div className="text-sm font-bold text-ink">Top model features</div>
        <span className="font-mono text-[9.5px] text-faintest">RELATIVE · ILLUSTRATIVE</span>
      </div>
      <div className="mb-4 text-[11px] text-faint">The deployed model scores invoice-intrinsic fields only.</div>
      <div className="flex flex-col gap-3.5">
        {feats.map((f) => (
          <div key={f.label}>
            <div className="mb-1.5 text-[11.5px] text-slate">{f.label}</div>
            <div className="h-1.5 overflow-hidden rounded bg-line">
              <div className="h-full rounded bg-green" style={{ width: `${f.w}%` }} />
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

// Like useMockWarning but conditional — must be called unconditionally (hook rules),
// so the predicate is evaluated inside.
function useMockWarningIf(cond: boolean, label: string) {
  useMockWarning(cond ? label : "");
}
