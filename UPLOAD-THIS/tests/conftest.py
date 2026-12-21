"""Shared test setup.

All tests use the mock AI backend (MIGRATOR_BACKEND=mock), so they run on any PC or CI
runner without a GPU or Ollama. The mock answers from the answer key and makes deliberate
mistakes on about 10% of test cases, so the self-correction loop, Zephyr mapping, quality
review and evaluation code are all exercised. Real-model results are in README.md.
"""
import os
import sys
import time
from pathlib import Path

os.environ["MIGRATOR_BACKEND"] = "mock"
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pytest  # noqa: E402

from migrator import accounts, config, pipeline  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def isolated_files(tmp_path_factory):
    """Keep test runs, accounts and logs out of the real app folder."""
    tmp = tmp_path_factory.mktemp("migrator")
    config.RUNS_DIR = tmp / "runs"
    config.RUNS_DIR.mkdir()
    accounts.USERS_FILE = tmp / "users.txt"
    accounts.ACTIVITY_FILE = tmp / "activity_log.txt"
    yield tmp


def run_job(mode, files=None, timeout=600):
    files = files or sorted(config.SAMPLE_DOCS.glob("*.docx"))
    job = pipeline.start_job(files, mode)
    start = time.time()
    while job.status in ("queued", "running"):
        assert time.time() - start < timeout, f"{mode} run timed out"
        time.sleep(0.5)
    assert job.status == "finished", job.message
    return pipeline.load_run(job.run_id) + (job.run_id,)


@pytest.fixture(scope="session")
def ai_run(isolated_files):
    """Full AI conversion of all 20 sample documents (500 test cases)."""
    return run_job("ai")


@pytest.fixture(scope="session")
def baseline_run(isolated_files):
    """Rule-based tool (the 'before' situation) on the same documents."""
    return run_job("baseline")
