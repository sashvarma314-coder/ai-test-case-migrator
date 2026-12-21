"""
Settings for the AI Test Case Migrator.

Most things you may want to change are here.
Settings can also be overridden with environment variables (see README).
"""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SAMPLE_DIR = ROOT / "sample_data"
SAMPLE_DOCS = SAMPLE_DIR / "documents"
GROUND_TRUTH = SAMPLE_DIR / "ground_truth.json"
RUNS_DIR = ROOT / "runs"
UPLOAD_DIR = ROOT / "uploads"

# ---------------------------------------------------------------- user accounts (demo login)
# Accounts are saved in users.txt, activity in activity_log.txt (both in the project folder).
MAX_USERS = int(os.environ.get("MIGRATOR_MAX_USERS", "10"))

# ---------------------------------------------------------------- AI model
# Ollama runs the AI model locally on the laptop (no internet, no login).
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434")
MODEL = os.environ.get("MIGRATOR_MODEL", "qwen2.5:7b")
# Other models that also work well: "llama3.1:8b", "qwen2.5:14b" (slower, needs more memory)
NUM_CTX = int(os.environ.get("MIGRATOR_NUM_CTX", "8192"))       # context window (tokens)
WORKERS = int(os.environ.get("MIGRATOR_WORKERS", "4"))          # test cases processed in parallel
MAX_RETRIES = int(os.environ.get("MIGRATOR_MAX_RETRIES", "1"))  # self-correction attempts
REQUEST_TIMEOUT = int(os.environ.get("MIGRATOR_TIMEOUT", "300"))  # seconds per AI request
# "ollama" = real AI.  "mock" = test-only fake AI used by the developers' automated tests.
BACKEND = os.environ.get("MIGRATOR_BACKEND", "ollama")

# ---------------------------------------------------------------- Zephyr Scale rules
ZEPHYR_PRIORITIES = ["High", "Normal", "Low"]          # Zephyr Scale default priorities
ZEPHYR_STATUSES = ["Draft", "Approved", "Deprecated"]  # Zephyr Scale default statuses
DEFAULT_STATUS = "Draft"

# Source wording -> Zephyr priority (case-insensitive). Add new words here.
PRIORITY_MAP = {
    "highest": "High", "high": "High", "blocker": "High", "critical": "High", "p0": "High", "p1": "High",
    "medium": "Normal", "normal": "Normal", "major": "Normal", "p2": "Normal",
    "low": "Low", "lowest": "Low", "minor": "Low", "trivial": "Low", "p3": "Low", "p4": "Low",
}
# Source wording -> Zephyr status (case-insensitive). Anything unknown becomes DEFAULT_STATUS.
STATUS_MAP = {
    "done": "Approved", "approved": "Approved", "ready": "Approved", "ready for test": "Approved",
    "closed": "Approved", "released": "Approved",
    "draft": "Draft", "to do": "Draft", "open": "Draft", "in progress": "Draft",
    "under review": "Draft", "in review": "Draft", "new": "Draft",
    "deprecated": "Deprecated", "obsolete": "Deprecated", "retired": "Deprecated",
}

# Put the step's test data inside the Zephyr "Step" text (safe for every Zephyr version).
MERGE_TEST_DATA_INTO_STEP = True
CSV_ENCODING = "utf-8-sig"   # UTF-8 with BOM so Excel also opens it correctly
CSV_DELIMITER = ","

# ---------------------------------------------------------------- Reference figures for the comparison page
# From an earlier improvement project (20+ Word documents, 500+ test cases)
REFERENCE_MANUAL_MINUTES = 3360      # manual conversion: about 7 working days
REFERENCE_RULE_TOOL_MINUTES = 480    # rule-based tool: about 1 working day
REVIEW_MINUTES_PER_FLAGGED_CASE = 2.0   # assumption: human check of each flagged test case
