import { useCallback, useEffect, useState } from "react";
import { api } from "./api";
import Chat from "./components/Chat";
import ManualEntry from "./components/ManualEntry";
import PdfUpload from "./components/PdfUpload";
import Reports from "./components/Reports";
import Sidebar from "./components/Sidebar";
import Trends from "./components/Trends";
import type { History, Member, Report, TestInfo } from "./types";

const DISCLAIMER = "Informational only. Not a diagnosis. Talk to your doctor about your results.";
const TABS = ["Add report", "Upload PDF", "Saved reports", "Trends", "Ask"] as const;
type Tab = (typeof TABS)[number];

// App shell: loads family, tests and the selected person's data, and switches between the tabs.
export default function App() {
  const [members, setMembers] = useState<Member[]>([]);
  const [tests, setTests] = useState<TestInfo[]>([]);
  const [aiAvailable, setAiAvailable] = useState(false);
  const [uploadMaxMb, setUploadMaxMb] = useState(5);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [reports, setReports] = useState<Report[]>([]);
  const [history, setHistory] = useState<History>({});
  const [tab, setTab] = useState<Tab>("Add report");
  const [flash, setFlash] = useState<{ kind: "ok" | "err"; text: string } | null>(null);
  const [offline, setOffline] = useState(false);

  // Show a message that clears itself after a few seconds.
  const notify = useCallback((kind: "ok" | "err", text: string) => {
    setFlash({ kind, text });
    window.setTimeout(() => setFlash(null), 5000);
  }, []);

  // Reload the family list and keep (or choose) a valid selection.
  const loadMembers = useCallback(async (selectId?: number) => {
    const list = await api.members();
    setMembers(list);
    setSelectedId((cur) => selectId ?? (list.some((m) => m.id === cur) ? cur : (list[0]?.id ?? null)));
  }, []);

  // Reload the selected person's reports and chart history.
  const loadData = useCallback(async (id: number | null) => {
    if (id == null) {
      setReports([]);
      setHistory({});
      return;
    }
    const [r, h] = await Promise.all([api.reports(id), api.history(id)]);
    setReports(r);
    setHistory(h);
  }, []);

  // One-time load of static data, with a clear message if the API is not running.
  useEffect(() => {
    Promise.all([api.tests(), api.config(), loadMembers()])
      .then(([t, c]) => {
        setTests(t);
        setAiAvailable(c.ai_available);
        setUploadMaxMb(c.upload_max_mb);
      })
      .catch(() => setOffline(true));
  }, [loadMembers]);

  // Refresh data whenever the selected person changes.
  useEffect(() => {
    loadData(selectedId).catch((e) => notify("err", (e as Error).message));
  }, [selectedId, loadData, notify]);

  const selected = members.find((m) => m.id === selectedId);

  return (
    <div className="flex min-h-screen flex-col md:flex-row">
      <Sidebar
        members={members}
        selectedId={selectedId}
        onSelect={setSelectedId}
        onError={(t) => notify("err", t)}
        onChanged={(text, id) => {
          notify("ok", text);
          loadMembers(id).catch((e) => notify("err", (e as Error).message));
        }}
      />
      <main className="flex-1 p-5 md:p-8">
        <p className="mb-4 rounded-md bg-amber-50 px-3 py-2 text-sm text-amber-900">{DISCLAIMER}</p>
        {offline && (
          <p role="alert" className="mb-4 rounded-md bg-red-50 px-3 py-2 text-sm text-red-800">
            Can't reach the labx API. Start it with <code>uv run uvicorn api:app --port 8000</code>.
          </p>
        )}
        {flash && (
          <p role="status" className={`mb-4 rounded-md px-3 py-2 text-sm ${flash.kind === "ok" ? "bg-emerald-50 text-emerald-900" : "bg-red-50 text-red-800"}`}>
            {flash.text}
          </p>
        )}

        {!selected ? (
          <p className="text-muted">Add a family member in the sidebar to begin.</p>
        ) : (
          <>
            <h2 className="mb-4 text-2xl font-semibold tracking-tight">{selected.name}</h2>
            <nav className="mb-6 flex gap-1 border-b border-line" role="tablist">
              {TABS.map((t) => (
                <button
                  key={t}
                  role="tab"
                  aria-selected={tab === t}
                  onClick={() => setTab(t)}
                  className={`-mb-px border-b-2 px-4 py-2 text-sm font-medium ${tab === t ? "border-brand text-brand-dark" : "border-transparent text-muted hover:text-ink"}`}
                >
                  {t}
                </button>
              ))}
            </nav>
            {tab === "Add report" && (
              <ManualEntry
                key={selected.id}
                memberId={selected.id}
                tests={tests}
                onSaved={() => {
                  notify("ok", "Report saved.");
                  loadData(selected.id);
                  setTab("Saved reports");
                }}
              />
            )}
            {tab === "Upload PDF" && (
              <PdfUpload
                key={selected.id}
                memberId={selected.id}
                tests={tests}
                aiAvailable={aiAvailable}
                uploadMaxMb={uploadMaxMb}
                onSaved={() => {
                  notify("ok", "PDF report saved.");
                  loadData(selected.id);
                  setTab("Saved reports");
                }}
              />
            )}
            {tab === "Saved reports" && (
              <Reports
                reports={reports}
                tests={tests}
                onError={(t) => notify("err", t)}
                onDeleted={() => {
                  notify("ok", "Report deleted.");
                  loadData(selected.id);
                }}
              />
            )}
            {tab === "Trends" && <Trends history={history} tests={tests} />}
            {tab === "Ask" && <Chat key={selected.id} memberId={selected.id} aiAvailable={aiAvailable} />}
          </>
        )}
      </main>
    </div>
  );
}
