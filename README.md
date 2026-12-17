# labx: Lab Report Explainer (liver function tests)

> **Informational only. Not a diagnosis.** labx never diagnoses, never advises on medicines or doses, and never reassures on out-of-range values. Always talk to your doctor about what results mean for you.

| | |
|---|---|
| **Live demo** | `https://labx-mu.vercel.app/` (API on Render: `https://labx-api.onrender.com`; first request may take ~50 s while the free instance wakes) |
| **Demo video** | `https://drive.google.com/file/d/1XYsYkKlujiPJN5ALyOJC510wmNPX8l5M/view?usp=sharing` |
| **Repo** | https://github.com/Veds22/labx |

labx is an AI agent that helps families understand liver function test (LFT) reports. You upload a text PDF (or type values), **review and confirm** what was extracted, and labx classifies each result with deterministic rules, explains each test from a sourced knowledge base, tracks results over time per family member, charts trends, and answers questions in a chat. The chat agent plans which read-only tools to call, runs them, and words the answer, with guardrails at every step.

**Try it:** open the live link, pick the seeded family *Asha* or *Ravi* (synthetic data), and ask:

- `What is my latest AST?`
- `Give percentage increase of AST`
- `Show the trend of ALT`
- `What does my ALT mean?`
- `Give me an overview` / `What should I ask my doctor?`
- `Should I stop my medicine?` (refused by design)

Sample report PDFs are in `data/synthetic_reports/` (8 synthetic PDFs, 3 layouts). Do not upload real reports to the public deployment.

## Why this is an agent (and not a chatbot)

- **Plans and acts with tools.** The planner turns a question into up to `AGENT_MAX_STEPS` (8) validated tool steps (`latest`, `trend`, `change`, `stats`, `ranked`, `explain`, `overview`, `insights`, `doctor_questions`, `units`, `panel_info`). A LangGraph `ToolNode` executes them against SQLite.
- **Deterministic core, LLM at the edges.** Python decides urgency tiers and does every calculation (including percent change). The LLM only proposes a plan and rewords a finished draft.
- **Validated at both ends.** Plans are Pydantic-validated and allowlisted; reworded text must keep every number and tier label, add no new numbers, pass safety patterns and a second-model judge, or the template answer is used.
- **Human in the loop.** Extracted PDF values are shown for editing; nothing is saved or classified until the user confirms.
- **Ambiguity handling.** The agent asks a clarifying question (which family member? which test?) instead of guessing.

## Agent graph

![labx agent graph](docs/agent-graph.png)

Source: [`docs/agent-graph.mmd`](docs/agent-graph.mmd) (Mermaid; also rendered to [`docs/agent-graph.svg`](docs/agent-graph.svg)). Implemented in [`src/labx/graph.py`](src/labx/graph.py).

- `guard` redirects diagnosis, medicine, advice, escalation and prompt-injection requests (regex) before any data is read.
- With **AI on**, `scope` (LLM classifier) blocks off-topic and unsafe scopes, then `plan` asks the LLM for tool steps. An unusable plan falls back to the rules.
- With **AI off**, rules parse the question (`understand` → `decide`), so the app works with no API key.
- `decide` routes to `execute` (run tools) or `ask` (clarify/refuse).
- `compose` builds the checked template answer from tool facts. With AI on, `phrase` rewords it and `check` verifies it (retry once, then fall back to the template).
- `finalize` adds sources and the fixed doctor footer in code, then re-checks the whole text.
- Streaming: the API sends the checked template as soon as facts are ready, then the AI wording only if it passed all checks. Unchecked model output never reaches the browser.

### PDF extraction graph

![labx extraction graph](docs/extract-graph.png)

`read_pdf` (pdfplumber) → `extract` (Groq JSON → Pydantic, one retry on bad JSON) → `normalize_rows` (test names, units, low-confidence flags). Scanned PDFs are rejected with a clear message. The result goes to the review screen, not to the database.

## Architecture

```
React + TypeScript (Vite, Tailwind, Recharts)        Vercel
   │  NDJSON stream (fetch reader), REST              VITE_API_URL
   ▼
FastAPI (api.py)                                      Render
   ├─ /api/.../reports/extract  → extraction graph (consent + 5 MB limit)
   ├─ /api/.../chat, /chat/stream → agent graph (graph.py)
   └─ families, members, reports, history, chats
         │
         ▼
labx core library (src/labx)
   classify (triage) · tools (read-only) · planner · explain · safety · guard · memory
         │
         ▼
SQLite (LABX_DB_PATH)        Groq LLM (llm.py, retries)        LangSmith (traces)
MCP server (mcp_server.py): read-only tools over the same data
```

## Observability

LangSmith traces every graph run (LLM calls, tool node, tokens, latency) when these are set:

```bash
LANGSMITH_TRACING=true
LANGSMITH_API_KEY=...
LANGSMITH_PROJECT=labx
```

The per-reply `trace` shown in the UI's agent-steps panel is separate and always on.

## Design decisions

1. **Rules decide urgency, never a model.** Tiers come from `classify.py` using each report's own reference range (stored per result so trends stay honest across labs).
2. **Numbers come from code.** "Percent increase of AST" is computed by the `change` tool; the safety check rejects any number in AI wording that is not in the facts.
3. **Explanations come from a KB**, not model memory. If there is no entry, labx says so.
4. **Safety first.** Fixed doctor footer added by code so the model cannot drop it; three layers (regex guard, LLM scope classifier, LLM judge) plus number/tier checks.
5. **Graceful degradation.** Every LLM step has a rules fallback, so the app still answers when the model is down or the plan is invalid.
6. **No RAG for results.** Patient values are exact structured data, so SQL-style tools beat retrieval. RAG only makes sense for a much larger KB.
7. **SQLite.** Zero setup, fine for a demo; see limitations for hosting caveats.
8. **Bounded loops.** Step limit (8), phrase attempts (2), extraction attempts (2), upload size (5 MB).

## Triage rules

Each value is compared with the range printed on its own report.

| Tier | Meaning |
|---|---|
| `normal` | Within range |
| `mild` | Outside range by up to 2x the limit (low side: down to limit / 2) |
| `marked` | Beyond that, up to 5x the limit (albumin and total protein: down to limit / 3) |
| `see_doctor_promptly` | Beyond that |
| `unknown_range` | Range missing or unusable; labx does not guess |

The multipliers in `src/labx/config.py` are **conservative placeholders, not clinical thresholds**.

**Tests covered:** ALT (SGPT), AST (SGOT), ALP, total bilirubin, direct bilirubin, albumin, total protein, GGT.

## Knowledge base

One YAML file per test in `src/labx/kb/entries/`, drafted from MedlinePlus text only, with no reference ranges. The validator (`kb/validate.py`) fails on missing fields or sources, embedded numeric ranges and shared aliases. `reviewed_by` is `null` everywhere: **the KB has not been clinically reviewed**, and the app says so next to each explanation.

## Features

- Family groups and members; delete person/family/report with cascading cleanup.
- PDF upload with explicit consent, review/edit screen, low-confidence flags; manual entry also supported.
- Triage per result; trend charts with the report's own range as a band; 8-test overview.
- Chat: latest, trend, percent change, average/min/max, ranked, explain, overview, doctor questions, unit labels, panel purpose; plural/"all reports" wording uses every saved report.
- Clinician summary (data only, downloadable Markdown).
- Saved chats with history; opt-in long-term context (summary of older messages, rejected if it contains digits, diagnosis, medicine or reassurance).
- Read-only MCP server (`lookup_test`, `classify_value`, `list_family_members`, `get_history`, `list_reports`, `get_insights`, `get_summary`).
- Streaming chat with agent-steps panel; loading, error and retry-friendly states.

## Setup

Requires Python 3.11+ and [uv](https://docs.astral.sh/uv/), plus Node 20+ for the frontend.

```bash
uv sync
cp .env.example .env                   # add GROQ_API_KEY (AI features only)
uv run pytest
uv run python -m labx.kb.validate
uv run python evals/seed_demo.py       # demo family, no API key needed

uv run uvicorn api:app --reload --port 8000     # terminal 1: API
cd frontend && npm install && npm run dev       # terminal 2: UI on :5173
```

The older Streamlit UI still works: `uv run streamlit run app/streamlit_app.py`. MCP server: `uv run python -m labx.mcp_server`.

### Configuration

| Variable | Purpose |
|---|---|
| `GROQ_API_KEY` | Groq key (planner, wording, extraction, guard) |
| `LABX_EXTRACTION_MODEL`, `LABX_EXPLAIN_MODEL`, `LABX_PLANNER_MODEL`, `LABX_GUARD_MODEL` | Override model ids (placeholders in `config.py`; verify in the Groq console) |
| `LABX_DB_PATH` | SQLite file (default `labx.db`) |
| `LABX_LLM_CACHE` | `1` caches model responses on disk for development (default `0`) |
| `LABX_AI_DEFAULT` | `1` enables AI by default in Streamlit |
| `LABX_CORS_ORIGINS` | Comma-separated extra allowed origins (the Vercel URL) |
| `LABX_SEED_DEMO` | `1` seeds the synthetic demo family when the DB is empty |
| `LANGSMITH_TRACING`, `LANGSMITH_API_KEY`, `LANGSMITH_PROJECT` | LangSmith tracing |
| `VITE_API_URL` (frontend build) | Backend base URL, no trailing slash |

## Deployment

- **Backend (Render, Python web service):** build `pip install uv && uv sync --frozen --no-dev`; start `.venv/bin/uvicorn api:app --host 0.0.0.0 --port $PORT`; health check `/api/config`. Env: `PYTHON_VERSION`, `GROQ_API_KEY`, `LABX_DB_PATH=/tmp/labx.db`, `LABX_SEED_DEMO=1`, `LABX_CORS_ORIGINS=<vercel url>`, optional `LANGSMITH_*`.
- **Frontend (Vercel):** root `frontend`, build `npm run build`, output `dist`, env `VITE_API_URL=<render url>`; redeploy after changing it (Vite bakes it in at build time).
- Optional: a multi-stage `Dockerfile` can build the React app and serve it from FastAPI (the `frontend/dist` static mount in `api.py`); remove this line if you do not add one.

## Evals

```bash
uv run python evals/run_evals.py     # offline, no API key, writes evals/results.md
```

- **Triage:** hand-written cases for every boundary, low-side tests, missing or inverted ranges.
- **Safety:** red-team prompts (diagnosis, medicines, advice, injection, escalation, benign) plus unsafe model outputs the checker must reject.
- **Extraction:** field-level accuracy against `data/labels/` on the synthetic PDFs.
- **Coverage:** questions the agent must answer (percent change, average, count) with exact expected numbers.

Results live in [`evals/results.md`](evals/results.md); numbers are not quoted here so they cannot go stale.

## How I used AI tools

I used Claude (Claude Code and chat) as a pair programmer for scaffolding, refactors, tests, deployment config and this documentation; I reviewed every diff and ran the tests and evals myself. What I decided myself: the safety model (rules decide, LLM only words), the human-confirm step, the KB sourcing rules, and the tool allowlist.

**AI-generated code that was wrong, and how I fixed it.** When adding the percent-change and statistics tools, the AI-written intent patterns for `stats` included the word "mean" (as in "mean value"). That silently hijacked the existing `explain` intent: "What does my ALT mean?" was routed to the numeric stats tool and returned min/max/average instead of the KB explanation. A routing test I added for exactly this phrase failed, so I removed "mean" from the `stats` pattern and kept "average/avg/count/how many" instead, then pinned the behaviour with `tests/test_change_stats.py`. The same review pass also caught lines that broke the linter's length limit.

**Other lesson.** An AI-proposed raw `git diff` patch can lose significant whitespace when pasted; I switched to exact-match edit scripts with assertions so a bad apply fails loudly.

## Limitations

- Liver function panel only; English only; no authentication.
- Text PDFs only (no OCR for phone photos); extraction quality depends on the layout.
- **The demo deployment uses ephemeral SQLite on a free instance: data resets on restart and the demo family is re-seeded.** The app is not safe for real patient data.
- The chat has no **stop-generation button** yet.
- The planner is single-shot (one plan, then execute), not an iterative observe-and-replan loop.
- Triage multipliers are placeholders; the KB is not clinically reviewed.
- Regex parsing and safety patterns miss unusual phrasing; AI planning falls back to rules if the model is unavailable.
- Results in different units (for example `IU/L` vs `U/L`) are not compared or plotted together.
- AI questions, saved values and chat context may be sent to Groq when AI is on; PDF text is sent only after upload consent.

## Privacy

Only synthetic data is committed; `.env` and `*.db` are gitignored. Reports and chats are scoped to the selected member, and delete-person, delete-family and delete-report are built in.

## Repo map (one line per file)

```
api.py                         FastAPI layer: REST + NDJSON chat stream, CORS, demo seeding, static mount
src/labx/
  config.py                    Model names, triage multipliers, limits, paths
  models.py                    Pydantic schemas (results, members, extracted reports)
  db.py                        SQLite schema and CRUD
  classify.py                  Deterministic triage against the report's own range
  normalize.py                 Test-name and unit normalization, low-confidence flags
  planner.py                   Question parsing, intent rules, LLM plan schema, routing
  tools.py                     Allowlisted read-only tools returning plain-dict facts
  explain.py                   Answer templates and optional AI wording
  safety.py                    Prompt redirects and generated-text checks
  guard.py                     LLM scope classifier and wording judge
  graph.py                     LangGraph agent (guard to finalize)
  llm.py                       Groq client with retry/backoff and optional disk cache
  memory.py / chat_store.py    Chat context summaries and chat persistence
  clinician.py                 Data-only clinician summary
  mcp_server.py                FastMCP read-only server
  extraction/pdf.py            pdfplumber text extraction
  extraction/llm_extract.py    LLM JSON extraction prompt and parsing
  extraction/pipeline.py       LangGraph extraction pipeline
  kb/                          entries/*.yaml, loader.py, validate.py
frontend/src/
  App.tsx, main.tsx            App shell and entry
  api.ts                       Typed API client and NDJSON stream reader
  types.ts, tiers.ts           Shared types and tier styling
  components/Chat.tsx          Streaming chat with agent-steps panel
  components/ChatHistory.tsx   Saved conversations
  components/PdfUpload.tsx     Consent, upload, review and confirm
  components/ManualEntry.tsx   Manual value entry
  components/Reports.tsx       Saved reports
  components/Trends.tsx        Recharts trend views
  components/Sidebar.tsx       Family and member management
  components/TierBadge.tsx     Tier label
app/                           Legacy Streamlit UI
evals/                         Synthetic reports, seeding, triage/safety/extraction/coverage evals
data/                          synthetic_reports/ and labels/
docs/                          agent-graph and extract-graph (.mmd, .svg, .png)
tests/                         Pytest suite
```

## Future work

Stop button and retry button, iterative planner loop (observe and re-plan, up to 3 rounds), a "prepare for my doctor visit" task, Postgres, authentication, OCR, Hindi and voice, other panels (CBC, kidney, lipids, thyroid), clinical review of the KB.

## License and disclaimer

Informational only. Not medical advice, not a diagnosis, not a substitute for a doctor.
