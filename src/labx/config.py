"""Central configuration: model names, triage thresholds, and filesystem paths."""

from __future__ import annotations

import os
from pathlib import Path

# --- Paths -----------------------------------------------------------------
PACKAGE_DIR = Path(__file__).resolve().parent  # src/labx
ROOT_DIR = PACKAGE_DIR.parents[1]  # repo root
DATA_DIR = ROOT_DIR / "data"
SYNTHETIC_REPORTS_DIR = DATA_DIR / "synthetic_reports"
LABELS_DIR = DATA_DIR / "labels"
KB_ENTRIES_DIR = PACKAGE_DIR / "kb" / "entries"
DB_PATH = Path(os.getenv("LABX_DB_PATH", ROOT_DIR / "labx.db"))
LLM_CACHE_DIR = ROOT_DIR / ".cache" / "llm"


def _load_dotenv(path: Path) -> None:
    """Load KEY=VALUE lines from a .env file into os.environ without overriding existing vars."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        value = value.strip().strip('"').strip("'")
        if key.strip() and value:
            os.environ.setdefault(key.strip(), value)


_load_dotenv(ROOT_DIR / ".env")

# --- LLM (Groq). Placeholder model ids: verify against the Groq console. ----
EXTRACTION_MODEL = os.getenv("LABX_EXTRACTION_MODEL", "openai/gpt-oss-120b")
EXPLAIN_MODEL = os.getenv("LABX_EXPLAIN_MODEL", "openai/gpt-oss-120b")
LLM_MAX_RETRIES = 4
LLM_BACKOFF_SECONDS = 1.5
LLM_CACHE_ENABLED = os.getenv("LABX_LLM_CACHE", "0") == "1"


def groq_api_key() -> str | None:
    """Return the Groq API key from the environment, or None if unset."""
    return os.getenv("GROQ_API_KEY")


# --- Tests in scope (ids match KB entry ids) -------------------------------
TEST_IDS: tuple[str, ...] = (
    "alt",
    "ast",
    "alp",
    "bilirubin_total",
    "bilirubin_direct",
    "albumin",
    "total_protein",
    "ggt",
)
LOW_SIDE_TESTS: frozenset[str] = frozenset({"albumin", "total_protein"})

# --- Triage thresholds: conservative PLACEHOLDERS, not clinical thresholds --
# mild: outside the range by up to this multiple of the limit (low side uses 1/multiple).
MILD_MULTIPLE = 2.0
# see_doctor_promptly: per-test multiple of the limit beyond which we escalate.
SEE_DOCTOR_MULTIPLE: dict[str, float] = {test_id: 5.0 for test_id in TEST_IDS}
# Low-side tests escalate when value < ref_low / this divisor.
SEE_DOCTOR_LOW_DIVISOR: dict[str, float] = {"albumin": 3.0, "total_protein": 3.0}

# --- Generic plausibility bounds (sanity warning only, never used for triage) ---
PLAUSIBLE_BOUNDS: dict[str, tuple[float, float]] = {
    "alt": (0.0, 5000.0),
    "ast": (0.0, 5000.0),
    "alp": (0.0, 3000.0),
    "bilirubin_total": (0.0, 60.0),
    "bilirubin_direct": (0.0, 40.0),
    "albumin": (0.0, 8.0),
    "total_protein": (0.0, 15.0),
    "ggt": (0.0, 3000.0),
}

# --- Agent (follow-up questions) ---
AGENT_MAX_STEPS = 8
AGENT_MAX_PHRASE_ATTEMPTS = 2
PLANNER_MODEL = os.getenv("LABX_PLANNER_MODEL", EXPLAIN_MODEL)
AI_DEFAULT_ENABLED = os.getenv("LABX_AI_DEFAULT", "0") == "1"

# --- Extraction (PDF upload) ---
UPLOAD_MAX_MB = 5
EXTRACT_MAX_ATTEMPTS = 2
EXTRACT_MAX_CHARS = 20000

# --- AI guardrails ---
GUARD_MODEL = os.getenv("LABX_GUARD_MODEL", EXPLAIN_MODEL)
