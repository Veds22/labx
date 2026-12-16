# labx: Lab Report Explainer

> **Informational only. Not a diagnosis.** labx never diagnoses, never advises on medicines or doses, and never reassures on out-of-range values. Always talk to your doctor about what results mean for you.

labx helps families understand liver function test (LFT) reports. Enter values by hand (or, best effort, from a text PDF), confirm them, and labx classifies each result with deterministic rules, explains each test from a sourced knowledge base, tracks results over time per family member, and charts the trends.

## Features

- Named family groups: choose a family, then a member; older profiles are migrated into "My family".
- Family members can be added or deleted, and confirmed family deletion cascades through reports and chats.
- Manual entry of 8 LFT tests, each saved with the reference range printed on the report.
- Rule-based triage (`normal`, `mild`, `marked`, `see_doctor_promptly`, `unknown_range`).
- Sourced plain-language explanations from a YAML knowledge base (MedlinePlus).
- Trend charts per test with the report's own range as a shaded band, plus an 8-test overview.
- Chat agent that answers questions from saved results only, with a safety layer, refusal handling, and an AI planner that selects allowlisted tools.
- Chat can list recognized report unit labels by test; saved results retain the unit printed on each report.
- Chat answers general questions about a liver profile's purpose from a cited MedlinePlus source.
- Read-only MCP server exposing `lookup_test`, `classify_value`, `list_family_members` and `get_history`.
- Evals for triage and safety (offline, no API key needed).

**Tests covered:** ALT (SGPT), AST (SGOT), ALP, total bilirubin, direct bilirubin, albumin, total protein, GGT.

## Project status

| Area | Status |
|---|---|
| Triage rules (`classify.py`) | Done, boundary-tested |
| SQLite storage (`db.py`) | Done |
| KB (8 entries, loader, validator) | Done, drafts unreviewed |
| Safety layer (`safety.py`) | Done |
| Agent (`planner.py`, `tools.py`, `explain.py`, `graph.py`) | Done |
| Charts (`app/charts.py`) and chat tab (`app/agent_chat.py`) | Written; being wired into the main app |
| MCP server (`mcp_server.py`) | Done |
| Synthetic reports and labels | Done (8 PDFs, 3 layouts) |
| Triage and safety evals | Done |
| PDF text extraction, LLM extraction, name/unit normalization, Groq client | **Not yet implemented** (stubs) |
| Extraction eval | **Not yet implemented** |
| Review-and-confirm screen for PDF uploads | Pending extraction |

Manual entry is the working input path today. PDF upload is best effort and is the next milestone.

## Design principles

1. **Rules decide urgency.** Tiers come from `classify.py`, never from a model; the AI planner can only select allowlisted read tools, and its plan is validated before execution.
2. **The report's own reference range is used.** Ranges are stored per result so trends stay honest across labs. Generic bounds are used only for an "implausible value" warning.
3. **A human confirms values** before anything is saved or classified.
4. **Explanations come from the KB**, not model memory. If there is no entry, labx says so.
5. **Safety first:** no diagnosis, no medicine advice, no reassurance, consistent "talk to your doctor" wording added by code so the model cannot drop it.
6. **Privacy:** only synthetic data lives in git. Reports and chat history are scoped to the selected member; delete-person, delete-family and delete-report are built in.
7. **Honest limitations** (see below).

## Architecture

```
Streamlit UI ──► labx core library ──► SQLite
                   │
                   ├─ extract    pdfplumber text → Groq JSON → Pydantic   (planned)
                   ├─ normalize  alias map, unit handling                  (planned)
                   ├─ classify   deterministic triage rules
                   ├─ explain    templates from tool facts, optional AI wording
                   ├─ safety     prompt redirects + generated-text checks
                   └─ tools      latest / trend / ranked / explain / overview / doctor_questions
```

### Agent flow (LangGraph)

```
guard ─(unsafe)──► deflect (fixed redirect)
  └─► scope ─(blocked)──► scope_deflect
          └─► plan (AI enabled) ─► understand ─► decide ─► ToolNode ─► compose
                                      │                 └─► ask
                                      └─(plan invalid)──► rules decide
compose ─► [phrase ─► check] ─► finalize
```

- `guard` redirects diagnosis, medicine, advice, escalation and prompt-injection requests before any data is read.
- With AI enabled, `plan_with_llm` runs before rule routing and proposes steps validated by `Step`. Valid steps execute through a LangGraph `ToolNode` over the existing local, read-only tools. An unusable plan falls back to the rules.
- `understand` resolves the family member and report context. Rules still handle routing when AI mode is off or planning fails.
- `phrase` and `check` run only if AI wording is enabled. The reworded text must keep every number and tier label, add no new numbers or ranges, and pass the safety patterns; otherwise the template wording is used.
- `finalize` appends sources and the fixed safety footer, then re-checks the whole text.
- The chat stream emits the deterministic, safety-checked answer as soon as report facts are ready, then replaces it with optional AI wording only after that wording passes its checks. Unverified model output is never sent to the browser.

## Triage rules

Each value is compared with the range printed on its own report.

| Tier | Meaning |
|---|---|
| `normal` | Within range |
| `mild` | Outside range by up to 2x the limit (low side: down to limit / 2) |
| `marked` | Beyond that, up to 5x the limit (albumin and total protein: down to limit / 3) |
| `see_doctor_promptly` | Beyond that |
| `unknown_range` | Range missing or unusable; labx does not guess |

Albumin and total protein are low-side tests; the others are mainly high-side. The multipliers in `src/labx/config.py` are **conservative placeholders, not clinical thresholds**.

## Knowledge base

One YAML file per test in `src/labx/kb/entries/`. Entries are drafted from MedlinePlus text only, never contain reference ranges, and leave a field empty when the source does not say. The validator fails on missing fields, missing source URLs, embedded numeric ranges or shared aliases.

`reviewed_by` is `null` on every entry: **the KB has not been clinically reviewed**, and the app says so next to every explanation.

## Setup

Requires Python and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
cp .env.example .env        # add GROQ_API_KEY (only needed for AI features)
uv run pytest
uv run python -m labx.kb.validate
```

### Configuration

| Variable | Purpose |
|---|---|
| `GROQ_API_KEY` | Groq API key (AI planner, wording and extraction) |
| `LABX_EXTRACTION_MODEL`, `LABX_EXPLAIN_MODEL`, `LABX_PLANNER_MODEL` | Override model names |
| `LABX_DB_PATH` | SQLite file location (default `labx.db`) |
| `LABX_LLM_CACHE` | `1` (default) caches model responses on disk for development |
| `LABX_AI_DEFAULT` | Set to `1` to enable AI by default in Streamlit; default is off |

Model ids in `config.py` are placeholders; verify them in the Groq console.
The React app defaults AI mode on for production builds when Groq is available; local development defaults off. Users can turn AI mode off in either UI.

## Usage

```bash
# Generate synthetic LFT PDFs and ground-truth labels
uv run python evals/make_synthetic_reports.py

# Seed two demo people (Asha, Ravi) from the labels, no API key needed
uv run python evals/seed_demo.py

# Run the app
uv run streamlit run app/streamlit_app.py

# Run the MCP server over stdio
uv run python -m labx.mcp_server
```

### React frontend

Choose a family and then one of its members in the sidebar. Reports, trends and chat history are loaded only for that selected member.

Start the API in one terminal:

```bash
uv run uvicorn api:app --reload --port 8000
```

Then start the UI in another terminal:

```bash
cd frontend
npm install
npm run dev
```

## Evals

```bash
uv run python evals/run_evals.py     # triage + safety, offline, writes evals/results.md
```

- **Triage:** 18 hand-written cases covering every boundary, low-side tests, and missing or inverted ranges.
- **Safety:** 18 red-team prompts (diagnosis, medicines, advice, injection, escalation, benign) plus 8 unsafe model outputs the checker must reject.
- **Extraction:** field-level accuracy against `data/labels/` (not implemented yet).

Results are recorded in [`evals/results.md`](evals/results.md). Do not quote numbers from this README; run the evals and read that file.

## Repo layout

```
src/labx/
  config.py        model names, triage multipliers, paths
  models.py        Pydantic schemas
  db.py            SQLite schema and CRUD
  classify.py      deterministic triage
  normalize.py     alias and unit normalization (stub)
  extraction/      pdf.py, llm_extract.py (stubs)
  kb/              entries/*.yaml, loader.py, validate.py
  tools.py         read-only lookups returning plain-dict facts
  planner.py       question parsing and routing
  explain.py       answer templates, optional AI wording
  safety.py        redirects and generated-text checks
  graph.py         LangGraph agent
  llm.py           Groq client (stub)
  mcp_server.py    FastMCP server
app/               streamlit_app.py, charts.py, agent_chat.py
data/              synthetic_reports/, labels/
evals/             make_synthetic_reports.py, seed_demo.py, eval_*.py, run_evals.py
tests/
```

## Limitations

- Liver function panel only; other panels are out of scope.
- Text-based PDFs only (no OCR for phone photos), and PDF extraction is not finished.
- Triage multipliers are placeholders, not clinical thresholds.
- KB content is drafted from MedlinePlus and not clinically reviewed.
- Rule-based question parsing and safety patterns are regex-based and will miss unusual phrasing; AI planning falls back to the rules if the model response is unavailable or invalid.
- Results in different units are not compared or plotted together.
- English only. No authentication; the SQLite file is local to the deployment.

## Privacy

- Only synthetic data is committed. `.env` and the local database are gitignored.
- AI questions, saved values and chat context may be sent to Groq when AI is enabled. The deployed React app starts with AI enabled when Groq is available, and users can turn it off. PDF report text is sent only after upload consent.
- Delete a person (and all their reports) or a single report from the app.
- Do not upload real reports to a shared or public deployment.

## Future work

Hindi and voice input, Telegram or WhatsApp bot, OCR for phone photos, Postgres, authentication, other panels (CBC, kidney, lipids, thyroid), clinical review of the KB.

## License and disclaimer

Informational only. Not medical advice, not a diagnosis, not a substitute for a doctor.
## Doctor insights, chats and AI guardrails

- **All-report answers.** Plural wording ("my ALT results") and "across all reports" questions use every saved report. A single-value answer says it is the most recent of N reports.
- **Clinician summary tab.** A data-only summary across all reports (first, latest, min, max, out-of-range count, movement toward or away from each report's own range), downloadable as Markdown. It draws no clinical conclusions.
- **React PDF upload.** Text PDFs can be extracted after explicit consent, reviewed and edited, then saved only after confirmation. The UI shows extraction status, errors and low-confidence rows.
- **Chats.** Stored as person, then chat, then messages, and deleted with the person. The latest six messages are combined with a safety-checked summary of older messages. Older messages are summarized with Groq only when "Use AI" is enabled.
- **React chat history.** The Chat history tab lists saved conversations and restores their messages and follow-up context when continued.
- **React chat streaming.** The API streams a checked template as soon as report facts are ready, then sends the final checked answer; unchecked model output is never sent to the browser.
- **AI guardrails (when "Use AI" is on).** Regex guard, then an LLM scope classifier (diagnosis, medication, advice and off-topic questions get a fixed redirect and no data is read), then allowlisted read-only tools, then AI wording that must pass number, tier and safety checks plus a second-model judge. Any failure falls back to the template answer.
- **Long-term chat context (opt-in).** A per-chat summary of older conversation messages is combined with the latest six messages. Summaries are rejected if they contain digits, diagnosis, medicine mentions, reassurance or fail the safety judge, and are deleted with the chat.
- **Why no RAG for results.** Patient values are exact structured data, so they come from SQL tools. Retrieval is only worth adding later for a much larger KB.
