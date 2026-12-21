"""
Command-line conversion (no web page needed).

  python tools/run_batch.py ai        -> AI converter on all sample documents
  python tools/run_batch.py baseline  -> rule-based tool on all sample documents
  python tools/run_batch.py ai 2      -> AI converter on the first 2 documents only
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from migrator import config, pipeline  # noqa: E402

mode = sys.argv[1] if len(sys.argv) > 1 else "ai"
files = sorted(config.SAMPLE_DOCS.glob("*.docx"))
if len(sys.argv) > 2:
    files = files[: int(sys.argv[2])]
job = pipeline.start_job(files, mode)
shown = 0
while job.status in ("queued", "running"):
    time.sleep(1)
    for line in job.log[shown:]:
        print(line)
    shown = len(job.log)
for line in job.log[shown:]:
    print(line)
if job.status != "finished":
    print("FAILED:", job.message)
    sys.exit(1)
summary, _, ev = pipeline.load_run(job.run_id)
print(f"\nRun saved: runs/{job.run_id}")
print(f"Test cases: {summary['test_cases']}  |  time: {summary['duration_seconds']} s  |  needs review: {summary['needs_review']}")
if ev:
    print(f"Found: {ev['found_rate']}%  |  field accuracy: {ev['field_accuracy']}%  |  perfect test cases: {ev['perfect_rate']}%")
    for k, v in ev["fields"].items():
        print(f"   {k:28s} {v}%")
    print("Quality issues found (seeded / found / false alarms):")
    for k, v in ev["issue_detection"].items():
        print(f"   {k:18s} {v['seeded']:3d} / {v['found']:3d} / {v['false_alarms']}")
