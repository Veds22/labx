import { useState } from "react";
import {
  Area,
  CartesianGrid,
  ComposedChart,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { fmt, TIER } from "../tiers";
import type { History, HistoryPoint, TestInfo } from "../types";
import TierBadge from "./TierBadge";

// Keep only points in the latest result's unit; return them and how many were dropped.
function latestUnitPoints(points: HistoryPoint[]): { kept: HistoryPoint[]; dropped: number } {
  if (points.length === 0) return { kept: [], dropped: 0 };
  const unit = points[points.length - 1].unit;
  const kept = points.filter((p) => p.unit === unit);
  return { kept, dropped: points.length - kept.length };
}

// Build chart rows with each report's own range as stacked band edges (null when no range printed).
function toRows(points: HistoryPoint[]) {
  const top = Math.max(...points.map((p) => Math.max(p.value, p.ref_high ?? 0, p.ref_low ?? 0))) * 1.15 || 1;
  return points.map((p) => {
    const none = p.ref_low == null && p.ref_high == null;
    const low = none ? null : (p.ref_low ?? 0);
    const high = none ? null : (p.ref_high ?? top);
    return { ...p, low, band: low == null || high == null ? null : Math.max(high - low, 0) };
  });
}

// One chart dot colored by its triage tier.
function TierDot(props: { cx?: number; cy?: number; payload?: HistoryPoint }) {
  const { cx, cy, payload } = props;
  if (cx == null || cy == null || !payload) return null;
  return <circle cx={cx} cy={cy} r={6} fill={TIER[payload.tier].color} stroke="#333" strokeWidth={1} />;
}

// Hover card with the date, value, tier, the report's own range and the lab.
function TrendTooltip({ active, payload }: { active?: boolean; payload?: { payload: HistoryPoint }[] }) {
  if (!active || !payload?.length) return null;
  const p = payload[0].payload;
  return (
    <div className="rounded-md border border-line bg-white p-2 text-xs shadow">
      <div className="font-medium">{p.report_date}</div>
      <div>{fmt(p.value)} {p.unit ?? ""}</div>
      <div>Tier: {TIER[p.tier].label}</div>
      <div>Range on report: {fmt(p.ref_low)} – {fmt(p.ref_high)}</div>
      <div className="text-muted">Lab: {p.lab_name ?? "not set"}</div>
    </div>
  );
}

// Line chart of one test over time with each report's range shaded behind it.
function TrendChart({ points, height = 320 }: { points: HistoryPoint[]; height?: number }) {
  const rows = toRows(points);
  return (
    <ResponsiveContainer width="100%" height={height}>
      <ComposedChart data={rows} margin={{ top: 10, right: 16, bottom: 0, left: 0 }}>
        <CartesianGrid strokeDasharray="3 3" stroke="#e2e8e6" />
        <XAxis dataKey="report_date" tick={{ fontSize: 12 }} />
        <YAxis tick={{ fontSize: 12 }} domain={[0, "auto"]} label={{ value: points[points.length - 1].unit ?? "", angle: -90, position: "insideLeft", fontSize: 12 }} />
        <Tooltip content={<TrendTooltip />} />
        <Area dataKey="low" stackId="range" stroke="none" fill="transparent" type="stepAfter" isAnimationActive={false} connectNulls={false} />
        <Area dataKey="band" stackId="range" stroke="none" fill="rgba(42,157,143,0.18)" type="stepAfter" isAnimationActive={false} connectNulls={false} />
        <Line dataKey="value" stroke="#8d99ae" strokeWidth={2} dot={<TierDot />} activeDot={false} isAnimationActive={false} />
      </ComposedChart>
    </ResponsiveContainer>
  );
}

interface Props {
  history: History;
  tests: TestInfo[];
}

// Trends tab: an all-tests overview of small charts, plus a detailed chart for one chosen test.
export default function Trends({ history, tests }: Props) {
  const withData = tests.filter((t) => history[t.id]?.length);
  const [picked, setPicked] = useState<string | null>(null);
  if (withData.length === 0) return <p className="text-sm text-muted">Save a report to see trends.</p>;

  const testId = picked && withData.some((t) => t.id === picked) ? picked : withData[0].id;
  const { kept, dropped } = latestUnitPoints(history[testId]);

  return (
    <div className="space-y-8">
      <section>
        <h2 className="mb-3 text-lg font-semibold">All tests at a glance</h2>
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {tests.map((t) => {
            const { kept: pts } = latestUnitPoints(history[t.id] ?? []);
            const last = pts[pts.length - 1];
            return (
              <button
                key={t.id}
                disabled={!last}
                onClick={() => setPicked(t.id)}
                className="rounded-lg border border-line bg-white p-3 text-left transition enabled:hover:border-brand disabled:opacity-50"
              >
                <div className="flex items-start justify-between gap-2">
                  <span className="text-sm font-medium">{t.name}</span>
                  {last && <TierBadge tier={last.tier} />}
                </div>
                {last ? (
                  <>
                    <div className="mt-1 text-xs text-muted">{fmt(last.value)} {last.unit ?? ""} · {last.report_date}</div>
                    <TrendChart points={pts} height={90} />
                  </>
                ) : (
                  <div className="mt-6 text-xs text-muted">No data</div>
                )}
              </button>
            );
          })}
        </div>
      </section>

      <section className="rounded-lg border border-line bg-white p-4">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-lg font-semibold">Trend for one test</h2>
          <select className="rounded-md border border-line px-2 py-1.5 text-sm" value={testId} onChange={(e) => setPicked(e.target.value)}>
            {withData.map((t) => (
              <option key={t.id} value={t.id}>{t.name}</option>
            ))}
          </select>
        </div>
        {kept.length === 1 && (
          <p className="mb-2 rounded-md bg-sky-50 px-3 py-2 text-sm text-sky-900">
            Add more reports to see a trend. Showing the single result and its range.
          </p>
        )}
        {dropped > 0 && <p className="mb-2 text-xs text-muted">{dropped} earlier result(s) use a different unit and are not plotted.</p>}
        <TrendChart points={kept} />
        <p className="mt-2 text-xs text-muted">Shaded band: the reference range printed on each report. Informational only.</p>
      </section>
    </div>
  );
}
