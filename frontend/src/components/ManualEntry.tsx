import { useState } from "react";
import { api } from "../api";
import type { ResultInput, TestInfo } from "../types";

const cell = "w-full rounded-md border border-line bg-white px-2 py-1.5 text-sm outline-none focus:border-brand";
type Row = { value: string; unit: string; low: string; high: string };

// Convert a text field to a number, or null when empty.
const num = (s: string): number | null => (s.trim() === "" ? null : Number(s));

interface Props {
  memberId: number;
  tests: TestInfo[];
  onSaved: () => void;
}

// Manual entry form: values plus the range printed on the report, classified server-side on save.
export default function ManualEntry({ memberId, tests, onSaved }: Props) {
  const today = new Date().toISOString().slice(0, 10);
  const [date, setDate] = useState(today);
  const [lab, setLab] = useState("");
  const [rows, setRows] = useState<Record<string, Row>>({});
  const [allowOdd, setAllowOdd] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  // Read one row, defaulting the unit to the test's first variant.
  const row = (t: TestInfo): Row => rows[t.id] ?? { value: "", unit: t.unit_variants[0] ?? "", low: "", high: "" };
  // Update a single field of one row.
  const set = (t: TestInfo, patch: Partial<Row>) => setRows({ ...rows, [t.id]: { ...row(t), ...patch } });

  // Validate, send the entered values and reset the form on success.
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    const results: ResultInput[] = tests
      .filter((t) => row(t).value.trim() !== "")
      .map((t) => ({
        test_id: t.id,
        value: Number(row(t).value),
        unit: row(t).unit || null,
        ref_low: num(row(t).low),
        ref_high: num(row(t).high),
      }));
    if (results.length === 0) return setError("Enter at least one value.");
    if (results.some((r) => Number.isNaN(r.value) || r.value < 0)) return setError("Values must be non-negative numbers.");
    setBusy(true);
    try {
      await api.addReport(memberId, { report_date: date, lab_name: lab.trim() || null, results, allow_implausible: allowOdd });
      setRows({});
      setLab("");
      setAllowOdd(false);
      onSaved();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="text-sm">
          <span className="mb-1 block text-muted">Report date</span>
          <input className={cell} type="date" max={today} value={date} onChange={(e) => setDate(e.target.value)} required />
        </label>
        <label className="text-sm">
          <span className="mb-1 block text-muted">Lab name (optional)</span>
          <input className={cell} value={lab} onChange={(e) => setLab(e.target.value)} />
        </label>
      </div>
      <p className="text-sm text-muted">Enter each value with the reference range printed on your report.</p>

      <div className="overflow-x-auto rounded-lg border border-line bg-white">
        <table className="w-full min-w-[640px] text-sm">
          <thead className="bg-paper text-left text-xs uppercase tracking-wide text-muted">
            <tr>
              <th className="px-3 py-2">Test</th>
              <th className="px-3 py-2">Value</th>
              <th className="px-3 py-2">Unit</th>
              <th className="px-3 py-2">Range low</th>
              <th className="px-3 py-2">Range high</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {tests.map((t) => (
              <tr key={t.id}>
                <td className="px-3 py-2 font-medium">{t.name}</td>
                <td className="px-3 py-2">
                  <input className={cell} type="number" min={0} step="any" value={row(t).value} onChange={(e) => set(t, { value: e.target.value })} aria-label={`${t.name} value`} />
                </td>
                <td className="px-3 py-2">
                  <select className={cell} value={row(t).unit} onChange={(e) => set(t, { unit: e.target.value })} aria-label={`${t.name} unit`}>
                    {(t.unit_variants.length ? t.unit_variants : [""]).map((u) => (
                      <option key={u}>{u}</option>
                    ))}
                  </select>
                </td>
                <td className="px-3 py-2">
                  <input className={cell} type="number" min={0} step="any" value={row(t).low} onChange={(e) => set(t, { low: e.target.value })} aria-label={`${t.name} range low`} />
                </td>
                <td className="px-3 py-2">
                  <input className={cell} type="number" min={0} step="any" value={row(t).high} onChange={(e) => set(t, { high: e.target.value })} aria-label={`${t.name} range high`} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={allowOdd} onChange={(e) => setAllowOdd(e.target.checked)} />
        Save even if a value looks implausible
      </label>
      {error && <p role="alert" className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-800">{error}</p>}
      <button disabled={busy} className="rounded-md bg-brand px-4 py-2 text-sm font-medium text-white hover:bg-brand-dark disabled:opacity-50">
        {busy ? "Saving…" : "Save report"}
      </button>
    </form>
  );
}
