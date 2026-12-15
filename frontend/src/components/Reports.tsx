import { useState } from "react";
import { api } from "../api";
import { fmt } from "../tiers";
import type { Report, TestInfo } from "../types";
import TierBadge from "./TierBadge";

interface Props {
  reports: Report[];
  tests: TestInfo[];
  onDeleted: () => void;
  onError: (message: string) => void;
}

// List of saved reports; each expands to its results table and a delete action.
export default function Reports({ reports, tests, onDeleted, onError }: Props) {
  const [confirm, setConfirm] = useState<Record<number, boolean>>({});
  const order = tests.map((t) => t.id);
  const names = Object.fromEntries(tests.map((t) => [t.id, t.name]));

  // Delete one report and tell the parent to refresh.
  async function remove(id: number) {
    try {
      await api.deleteReport(id);
      onDeleted();
    } catch (err) {
      onError((err as Error).message);
    }
  }

  if (reports.length === 0) return <p className="text-sm text-muted">No reports yet.</p>;
  return (
    <div className="space-y-3">
      {reports.map((r) => (
        <details key={r.id} className="rounded-lg border border-line bg-white">
          <summary className="cursor-pointer px-4 py-3 text-sm">
            <span className="font-medium">{r.report_date}</span>
            <span className="text-muted"> · {r.lab_name ?? "Lab not set"} · {r.source} · {r.n_results} results</span>
          </summary>
          <div className="border-t border-line px-4 py-3">
            <table className="w-full text-sm">
              <thead className="text-left text-xs uppercase tracking-wide text-muted">
                <tr>
                  <th className="py-1">Test</th>
                  <th>Value</th>
                  <th>Range on report</th>
                  <th>Tier</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {[...r.results]
                  .sort((a, b) => order.indexOf(a.test_id) - order.indexOf(b.test_id))
                  .map((x) => (
                    <tr key={x.id}>
                      <td className="py-1.5">{names[x.test_id] ?? x.test_id}</td>
                      <td>{fmt(x.value)} {x.unit ?? ""}</td>
                      <td>{fmt(x.ref_low)} – {fmt(x.ref_high)}</td>
                      <td><TierBadge tier={x.tier} /></td>
                    </tr>
                  ))}
              </tbody>
            </table>
            {r.results.some((x) => x.tier === "unknown_range") && (
              <p className="mt-2 rounded-md bg-amber-50 px-3 py-2 text-sm text-amber-900">
                Some results have no usable range. Enter the range printed on your report.
              </p>
            )}
            <div className="mt-3 flex items-center gap-3 text-sm">
              <label className="flex items-center gap-2">
                <input type="checkbox" checked={!!confirm[r.id]} onChange={(e) => setConfirm({ ...confirm, [r.id]: e.target.checked })} />
                Confirm delete
              </label>
              <button disabled={!confirm[r.id]} onClick={() => remove(r.id)} className="rounded-md bg-red-600 px-3 py-1 text-white disabled:opacity-40">
                Delete report
              </button>
            </div>
          </div>
        </details>
      ))}
    </div>
  );
}
