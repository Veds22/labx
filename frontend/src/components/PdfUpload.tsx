import { useRef, useState } from "react";
import { api } from "../api";
import type { ExtractedReport, ResultInput, TestInfo } from "../types";

const cell = "w-full rounded-md border border-line bg-white px-2 py-1.5 text-sm outline-none focus:border-brand";

type ReviewRow = {
  keep: boolean;
  rawName: string;
  testId: string;
  value: string;
  unit: string;
  low: string;
  high: string;
  lowConfidence: boolean;
};

interface Props {
  memberId: number;
  tests: TestInfo[];
  aiAvailable: boolean;
  uploadMaxMb: number;
  onSaved: () => void;
}

const field = (value: string | number | null): string => (value == null ? "" : String(value));
const optionalNumber = (value: string): number | null => (value.trim() ? Number(value) : null);
const today = () => new Date().toISOString().slice(0, 10);

function reviewRows(report: ExtractedReport): ReviewRow[] {
  return report.results.map((result) => ({
    keep: true,
    rawName: result.raw_name,
    testId: result.test_id ?? "",
    value: field(result.value),
    unit: result.unit ?? "",
    low: field(result.ref_low),
    high: field(result.ref_high),
    lowConfidence: result.low_confidence,
  }));
}

// Consent-gated PDF extraction followed by an editable, explicit-save review.
export default function PdfUpload({ memberId, tests, aiAvailable, uploadMaxMb, onSaved }: Props) {
  const [file, setFile] = useState<File | null>(null);
  const [consent, setConsent] = useState(false);
  const [report, setReport] = useState<ExtractedReport | null>(null);
  const [reportDate, setReportDate] = useState("");
  const [labName, setLabName] = useState("");
  const [rows, setRows] = useState<ReviewRow[]>([]);
  const [allowImplausible, setAllowImplausible] = useState(false);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [trace, setTrace] = useState<string[]>([]);
  const fileInput = useRef<HTMLInputElement>(null);

  async function extract(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setTrace([]);
    if (!file) return setError("Choose a PDF file.");
    if (!consent) return setError("Consent is required before sending report text to Groq.");
    if (file.size > uploadMaxMb * 1024 * 1024) {
      return setError(`PDFs must be no larger than ${uploadMaxMb} MB.`);
    }

    setBusy(true);
    setStatus("Uploading PDF and extracting values...");
    setReport(null);
    try {
      const outcome = await api.extractPdf(memberId, file, consent);
      setTrace(outcome.trace);
      if (outcome.error || !outcome.report) {
        setError(outcome.error ?? "No report data was extracted.");
        setStatus("");
        return;
      }
      setReport(outcome.report);
      setReportDate(outcome.report.report_date ?? today());
      setLabName(outcome.report.lab_name ?? "");
      setRows(reviewRows(outcome.report));
      setStatus("Extraction complete. Nothing is saved until you confirm.");
    } catch (err) {
      setError((err as Error).message);
      setStatus("");
    } finally {
      setBusy(false);
    }
  }

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    const kept = rows.filter((row) => row.keep);
    if (!kept.length) return setError("Keep at least one result.");
    if (kept.some((row) => !row.testId || !row.value.trim())) {
      return setError("Choose a test and enter a value for each kept row, or uncheck that row.");
    }
    if (new Set(kept.map((row) => row.testId)).size !== kept.length) {
      return setError("A test appears more than once. Correct or uncheck the duplicate row.");
    }

    const results: ResultInput[] = kept.map((row) => ({
      test_id: row.testId,
      value: Number(row.value),
      unit: row.unit.trim() || null,
      ref_low: optionalNumber(row.low),
      ref_high: optionalNumber(row.high),
    }));
    if (results.some((result) => !Number.isFinite(result.value) || result.value < 0)) {
      return setError("Values must be non-negative numbers.");
    }
    if (results.some((result) =>
      [result.ref_low, result.ref_high].some((value) => value != null && (!Number.isFinite(value) || value < 0))
    )) {
      return setError("Reference ranges must be non-negative numbers.");
    }

    setBusy(true);
    setStatus("Saving reviewed report...");
    try {
      await api.addReport(memberId, {
        report_date: reportDate,
        lab_name: labName.trim() || null,
        results,
        allow_implausible: allowImplausible,
        source: "pdf",
      });
      setReport(null);
      setRows([]);
      setFile(null);
      setConsent(false);
      setAllowImplausible(false);
      if (fileInput.current) fileInput.current.value = "";
      setStatus("");
      onSaved();
    } catch (err) {
      setError((err as Error).message);
      setStatus("");
    } finally {
      setBusy(false);
    }
  }

  function updateRow(index: number, patch: Partial<ReviewRow>) {
    setRows((current) => current.map((row, i) => (i === index ? { ...row, ...patch } : row)));
  }

  return (
    <section className="space-y-4">
      <div>
        <h3 className="text-lg font-semibold">Upload a text PDF</h3>
        <p className="text-sm text-muted">
          Maximum {uploadMaxMb} MB. Scans and photos are not supported. Nothing is saved until you review and confirm.
        </p>
      </div>

      {!aiAvailable && (
        <p className="rounded-md bg-amber-50 px-3 py-2 text-sm text-amber-900">
          PDF extraction is unavailable without GROQ_API_KEY. You can enter results manually.
        </p>
      )}
      <form onSubmit={extract} className="space-y-3 rounded-lg border border-line bg-white p-4">
        <label className="block text-sm">
          <span className="mb-1 block text-muted">Report PDF</span>
          <input
            ref={fileInput}
            type="file"
            accept=".pdf,application/pdf"
            disabled={!aiAvailable || busy}
            onChange={(e) => {
              setFile(e.target.files?.[0] ?? null);
              setConsent(false);
              setReport(null);
              setRows([]);
              setAllowImplausible(false);
              setError(null);
              setTrace([]);
              setStatus("");
            }}
          />
        </label>
        {file && <p className="text-xs text-muted">{file.name} · {(file.size / (1024 * 1024)).toFixed(2)} MB</p>}
        <label className={`flex items-start gap-2 text-sm ${aiAvailable ? "" : "opacity-50"}`}>
          <input
            type="checkbox"
            checked={consent}
            disabled={!aiAvailable || busy}
            onChange={(e) => setConsent(e.target.checked)}
          />
          <span>I understand the report text is sent to Groq to extract values.</span>
        </label>
        <button
          type="submit"
          disabled={!aiAvailable || busy || !file || !consent}
          className="rounded-md bg-brand px-4 py-2 text-sm font-medium text-white disabled:opacity-50"
        >
          {busy ? "Reading PDF..." : "Read PDF"}
        </button>
      </form>

      {status && (
        <div role="status" aria-live="polite" className="space-y-2 text-sm text-muted">
          <p>{status}</p>
          {busy && (
            <div role="progressbar" aria-label="PDF processing" className="h-1 overflow-hidden rounded bg-line">
              <div className="h-full w-1/3 animate-pulse rounded bg-brand" />
            </div>
          )}
        </div>
      )}
      {error && <p role="alert" className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-800">{error}</p>}
      {trace.length > 0 && (
        <details className="text-xs text-muted">
          <summary className="cursor-pointer">Extraction details</summary>
          <p className="mt-1">{trace.join(" → ")}</p>
        </details>
      )}

      {report && (
        <form onSubmit={save} className="space-y-4">
          <div className="rounded-lg border border-line bg-white p-4">
            <h4 className="font-semibold">Review before saving</h4>
            <p className="text-sm text-muted">Check every extracted field. Low-confidence rows need a second look.</p>
            {rows.length === 0 && (
              <p role="alert" className="mt-2 text-sm text-red-800">
                No result rows were extracted. Enter values manually instead.
              </p>
            )}
            {report.report_date == null && (
              <p className="mt-2 rounded-md bg-amber-50 px-3 py-2 text-sm text-amber-900">
                No report date was found. Confirm or change the date below.
              </p>
            )}
            {rows.some((row) => row.lowConfidence) && (
              <p className="mt-2 rounded-md bg-amber-50 px-3 py-2 text-sm text-amber-900">
                Some rows need review. Confirm the test, value, unit and range against the PDF.
              </p>
            )}
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            <label className="text-sm">
              <span className="mb-1 block text-muted">Report date</span>
              <input
                className={cell}
                type="date"
                max={today()}
                required
                value={reportDate}
                onChange={(e) => setReportDate(e.target.value)}
              />
            </label>
            <label className="text-sm">
              <span className="mb-1 block text-muted">Lab name (optional)</span>
              <input className={cell} value={labName} onChange={(e) => setLabName(e.target.value)} />
            </label>
          </div>

          <div className="overflow-x-auto rounded-lg border border-line bg-white">
            <table className="w-full min-w-[980px] text-sm">
              <thead className="bg-paper text-left text-xs uppercase tracking-wide text-muted">
                <tr>
                  <th className="px-3 py-2">Keep</th>
                  <th className="px-3 py-2">As printed</th>
                  <th className="px-3 py-2">Test</th>
                  <th className="px-3 py-2">Value</th>
                  <th className="px-3 py-2">Unit</th>
                  <th className="px-3 py-2">Range low</th>
                  <th className="px-3 py-2">Range high</th>
                  <th className="px-3 py-2">Review</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {rows.map((row, index) => (
                  <tr key={`${row.rawName}-${index}`}>
                    <td className="px-3 py-2">
                      <input
                        type="checkbox"
                        checked={row.keep}
                        aria-label={`Keep ${row.rawName}`}
                        onChange={(e) => updateRow(index, { keep: e.target.checked })}
                      />
                    </td>
                    <td className="px-3 py-2">{row.rawName}</td>
                    <td className="px-3 py-2">
                      <select
                        className={cell}
                        value={row.testId}
                        aria-label={`${row.rawName} test`}
                        onChange={(e) => updateRow(index, { testId: e.target.value })}
                      >
                        <option value="">Choose test</option>
                        {tests.map((test) => <option key={test.id} value={test.id}>{test.name}</option>)}
                      </select>
                    </td>
                    <td className="px-3 py-2">
                      <input
                        className={cell}
                        type="number"
                        min={0}
                        step="any"
                        value={row.value}
                        aria-label={`${row.rawName} value`}
                        onChange={(e) => updateRow(index, { value: e.target.value })}
                      />
                    </td>
                    <td className="px-3 py-2">
                      <input
                        className={cell}
                        value={row.unit}
                        aria-label={`${row.rawName} unit`}
                        onChange={(e) => updateRow(index, { unit: e.target.value })}
                      />
                    </td>
                    <td className="px-3 py-2">
                      <input
                        className={cell}
                        type="number"
                        min={0}
                        step="any"
                        value={row.low}
                        aria-label={`${row.rawName} range low`}
                        onChange={(e) => updateRow(index, { low: e.target.value })}
                      />
                    </td>
                    <td className="px-3 py-2">
                      <input
                        className={cell}
                        type="number"
                        min={0}
                        step="any"
                        value={row.high}
                        aria-label={`${row.rawName} range high`}
                        onChange={(e) => updateRow(index, { high: e.target.value })}
                      />
                    </td>
                    <td className="px-3 py-2">
                      {row.lowConfidence ? <span className="font-medium text-amber-800">Check row</span> : "Review"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={allowImplausible}
              onChange={(e) => setAllowImplausible(e.target.checked)}
            />
            Save even if a value looks implausible
          </label>
          <button
            type="submit"
            disabled={busy || !rows.some((row) => row.keep)}
            className="rounded-md bg-brand px-4 py-2 text-sm font-medium text-white disabled:opacity-50"
          >
            {busy ? "Saving..." : "Confirm and save"}
          </button>
        </form>
      )}
    </section>
  );
}
