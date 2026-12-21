"""
Run a conversion job (AI or rule-based) on a set of Word files and save the results.

Each run is saved in  runs/<run_id>/ :
  results.json          every converted test case (with source text and issues)
  zephyr_import.csv     file to import into Zephyr Scale
  review.xlsx           review workbook (import sheet + quality issues + summary)
  summary.json          totals, timing, quality and accuracy figures
"""
import json
import threading
import time
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

from . import baseline, config, quality, zephyr
from .docx_reader import read_docx
from .evaluate import evaluate, load_truth
from .extractor import extract_case
from .llm import get_client
from .models import Issue, TestCase
from .splitter import split_blocks, split_with_ai


class Job:
    def __init__(self, files, mode, workers=None, label="", user=None):
        self.user = user
        self.id = uuid.uuid4().hex[:8]
        self.files = [Path(f) for f in files]
        self.mode = mode
        self.workers = workers or config.WORKERS
        self.label = label
        self.total = 0
        self.done = 0
        self.status = "queued"       # queued | running | finished | failed
        self.message = ""
        self.log = []
        self.run_id = None
        self.started = None
        self.finished = None
        self._lock = threading.Lock()

    def add_log(self, msg):
        with self._lock:
            self.log.append(f"{datetime.now().strftime('%H:%M:%S')}  {msg}")
            self.log = self.log[-300:]

    def to_dict(self):
        elapsed = (self.finished or time.time()) - self.started if self.started else 0
        eta = None
        if self.done and self.total and self.status == "running":
            eta = elapsed / self.done * (self.total - self.done)
        return {"id": self.id, "mode": self.mode, "status": self.status, "total": self.total, "done": self.done,
                "message": self.message, "log": self.log[-60:], "run_id": self.run_id,
                "elapsed": round(elapsed, 1), "eta": round(eta, 1) if eta is not None else None}


JOBS = {}


def start_job(files, mode, workers=None, label="", user=None):
    job = Job(files, mode, workers, label, user)
    JOBS[job.id] = job
    threading.Thread(target=_run_job, args=(job,), daemon=True).start()
    return job


def _run_job(job):
    job.status, job.started = "running", time.time()
    try:
        if job.mode == "ai":
            cases = _run_ai(job)
        else:
            cases = _run_baseline(job)
        job.message = "Checking quality and creating the Zephyr file..."
        job.add_log(job.message)
        run_id = save_run(cases, job)
        job.run_id = run_id
        job.status, job.finished = "finished", time.time()
        job.message = "Finished"
        job.add_log(f"Finished: {len(cases)} test cases in {job.finished - job.started:.0f} s")
    except Exception as e:
        job.status, job.finished = "failed", time.time()
        job.message = str(e)
        job.add_log("ERROR: " + str(e))
        traceback.print_exc()


def _run_baseline(job):
    job.total = len(job.files)
    cases = []
    for f in job.files:
        job.message = f"Reading {f.name}"
        found = baseline.convert_file(f)
        cases.extend(found)
        job.done += 1
        job.add_log(f"{f.name}: {len(found)} test cases" + ("" if found else "  <- layout not supported, skipped"))
    return cases


def _run_ai(job):
    llm = get_client()
    if hasattr(llm, "health"):
        h = llm.health()
        if not h["running"] or not h["model_ready"]:
            raise RuntimeError(h["message"])
    job.message = "Loading AI model..."
    job.add_log(f"AI model: {getattr(llm, 'model', 'mock')}  |  parallel workers: {job.workers}")
    if hasattr(llm, "warm_up"):
        llm.warm_up()
    tasks = []   # (file_index, chunk_index, chunk, context, file)
    for fi, f in enumerate(job.files):
        blocks = read_docx(f)
        context, chunks = split_blocks(blocks)
        if not chunks:
            job.add_log(f"{f.name}: no clear test case titles - asking AI to find them")
            context, chunks = split_with_ai(blocks, llm)
        job.add_log(f"{f.name}: {len(chunks)} test cases found")
        for ch in chunks:
            tasks.append((fi, ch.index, ch, context, f))
    job.total = len(tasks)
    results = {}
    job.message = "AI is converting test cases..."

    stop = {"reason": None}

    def work(t):
        fi, ci, ch, context, f = t
        if stop["reason"]:     # Ollama is down - do not wait for every remaining test case
            c = TestCase(name=ch.title, source_document=f.name, source_text=ch.text, method="ai")
            c.issues.append(Issue("not_converted", "error", f"Not converted: {stop['reason']}"))
            return (fi, ci), c
        try:
            return (fi, ci), extract_case(llm, ch.text, context, f.name)
        except Exception as e:
            if "Could not reach Ollama" in str(e) and not stop["reason"]:
                stop["reason"] = "Ollama stopped responding. Restart the Ollama app and run again."
                job.add_log("ERROR: " + stop["reason"])
            c = TestCase(name=ch.title, source_document=f.name, source_text=ch.text, method="ai")
            c.issues.append(Issue("not_converted", "error", f"AI could not convert this test case: {e}"))
            return (fi, ci), c

    with ThreadPoolExecutor(max_workers=job.workers) as ex:
        futures = [ex.submit(work, t) for t in tasks]
        for fut in as_completed(futures):
            k, case = fut.result()
            results[k] = case
            job.done += 1
            if case.attempts > 1:
                job.add_log(f"{case.source_key or case.name[:40]}: AI corrected itself (attempt {case.attempts})")
            if job.done % 25 == 0 or job.done == job.total:
                job.add_log(f"{job.done}/{job.total} test cases converted")
    return [results[k] for k in sorted(results)]


# ------------------------------------------------------------------ saving / loading
def save_run(cases, job=None, mode=None, files=None):
    mode = mode or job.mode
    files = files or [str(f) for f in job.files]
    if mode == "ai":
        pairs = quality.review(cases)
    else:   # the rule-based tool has no quality review - only Zephyr import errors are recorded
        pairs = []
        for c in cases:
            c.issues = zephyr.validate(c)
    qsum = quality.summarize(cases)
    run_id = datetime.now().strftime("%Y%m%d-%H%M%S") + f"_{mode}"
    d = config.RUNS_DIR / run_id
    d.mkdir(parents=True, exist_ok=True)
    duration = (time.time() - job.started) if job and job.started else 0
    names = [Path(f).name for f in files]
    summary = {
        "run_id": run_id, "mode": mode,
        "mode_label": "AI converter" if mode == "ai" else "Rule-based tool (replica)",
        "model": (config.MODEL if config.BACKEND != "mock" else "mock (test mode)") if mode == "ai" else "-",
        "created": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "files": len(files), "file_names": names,
        "test_cases": len(cases), "steps": sum(len(c.steps) for c in cases),
        "duration_seconds": round(duration, 1),
        "seconds_per_case": round(duration / max(1, len(cases)), 2),
        "workers": job.workers if job else 1,
        "self_corrections": sum(1 for c in cases if c.attempts > 1),
        "duplicate_pairs": len(pairs),
        "run_by": (job.user or {}).get("full_name", "") if job else "",
        "run_by_staff_id": (job.user or {}).get("staff_id", "") if job else "",
        "run_by_role": (job.user or {}).get("role", "") if job else "",
        **qsum,
    }
    review_min = qsum["needs_review"] * config.REVIEW_MINUTES_PER_FLAGGED_CASE
    summary["review_minutes_estimate"] = round(review_min, 1)
    summary["total_minutes_estimate"] = round(duration / 60 + review_min, 1)
    # accuracy, when the files are the sample documents with a known answer key
    try:
        truth = load_truth()
        tdocs = {t["document"] for t in truth}
        if names and all(n in tdocs for n in names):
            ev = evaluate([c.to_dict() for c in cases], truth, documents=names)
            (d / "evaluation.json").write_text(json.dumps(ev, indent=2), encoding="utf-8")
            summary["accuracy"] = {k: ev[k] for k in ("test_cases_expected", "test_cases_found", "found_rate",
                                                      "perfect_rate", "field_accuracy", "step_accuracy")}
    except FileNotFoundError:
        pass
    (d / "results.json").write_text(json.dumps([c.to_dict() for c in cases], indent=1, ensure_ascii=False),
                                    encoding="utf-8")
    (d / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    zephyr.export_csv(cases, d / "zephyr_import.csv")
    zephyr.export_xlsx(cases, d / "review.xlsx", summary)
    return run_id


def list_runs():
    out = []
    if not config.RUNS_DIR.exists():
        return out
    for d in sorted(config.RUNS_DIR.iterdir(), reverse=True):
        s = d / "summary.json"
        if s.exists():
            try:
                out.append(json.loads(s.read_text(encoding="utf-8")))
            except Exception:
                pass
    return out


def load_run(run_id):
    d = config.RUNS_DIR / run_id
    summary = json.loads((d / "summary.json").read_text(encoding="utf-8"))
    cases = json.loads((d / "results.json").read_text(encoding="utf-8"))
    ev = None
    if (d / "evaluation.json").exists():
        ev = json.loads((d / "evaluation.json").read_text(encoding="utf-8"))
    return summary, cases, ev


def update_case(run_id, index, fields, user=None):
    """Save a reviewer's edit and rebuild the export files. `user` = the signed-in person."""
    d = config.RUNS_DIR / run_id
    cases = [TestCase.from_dict(c) for c in json.loads((d / "results.json").read_text(encoding="utf-8"))]
    c = cases[index]
    from .models import Step
    fix_by = "ai" if fields.get("ai_fix") else fields.get("fix_by")      # "ai" | "human" | None (Edit tab)
    fix_step = int(fields.get("fix_step") or 0)
    before = None
    who = {"user": (user or {}).get("full_name", ""), "staff_id": (user or {}).get("staff_id", ""),
           "role": (user or {}).get("role", "")}
    old = {k: getattr(c, k) for k in ("name", "objective", "precondition", "priority", "status", "component", "folder")}
    old.update(labels=", ".join(c.labels), coverage=", ".join(c.coverage),
               steps=[(s.action, s.test_data, s.expected_result) for s in c.steps])
    if fix_by and 0 < fix_step <= len(c.steps):
        s = c.steps[fix_step - 1]
        before = {"action": s.action, "expected_result": s.expected_result}
    for k in ("name", "objective", "precondition", "priority", "status", "component", "folder"):
        if k in fields:
            setattr(c, k, str(fields[k]).strip())
    if "labels" in fields:
        c.labels = [l.strip().replace(" ", "_") for l in str(fields["labels"]).split(",") if l.strip()]
    if "coverage" in fields:
        c.coverage = [k.strip() for k in str(fields["coverage"]).split(",") if k.strip()]
    if "steps" in fields:
        c.steps = [Step(action=s.get("action", "").strip(), test_data=s.get("test_data", "").strip(),
                        expected_result=s.get("expected_result", "").strip())
                   for s in fields["steps"] if s.get("action", "").strip()]
    if "priority" in fields:
        c.priority_source = "document"
    if fix_by:                   # a one-step fix: re-check the case, other issues stay
        if fix_by == "ai":
            c.ai_fixes += 1
        else:
            c.human_fixes += 1
        if before is not None and fix_step <= len(c.steps):
            s = c.steps[fix_step - 1]
            c.fix_log.append({"time": datetime.now().strftime("%Y-%m-%d %H:%M"), "step": fix_step,
                              "fixed_by": "AI suggestion (accepted by reviewer)" if fix_by == "ai" else "Reviewer (manual fix)",
                              "problem": str(fields.get("problem", "")),
                              "before_action": before["action"], "before_expected": before["expected_result"],
                              "after_action": s.action, "after_expected": s.expected_result, **who})
    else:
        c.reviewed = True
        c.reviewed_by = who["user"]
        new = {k: getattr(c, k) for k in ("name", "objective", "precondition", "priority", "status", "component", "folder")}
        new.update(labels=", ".join(c.labels), coverage=", ".join(c.coverage),
                   steps=[(s.action, s.test_data, s.expected_result) for s in c.steps])
        changed = [k for k in new if new[k] != old[k]]
        c.fix_log.append({"time": datetime.now().strftime("%Y-%m-%d %H:%M"), "step": None, "problem": "",
                          "fixed_by": "Reviewer (Edit tab)",
                          "changed": changed,
                          "before_action": "", "before_expected": "",
                          "after_action": ("Changed: " + ", ".join(changed)) if changed else "Checked and marked as reviewed (no changes)",
                          "after_expected": "", **who})
    c.issues = [i for i in c.issues if i.code == "not_converted" and not c.steps]
    quality.review(cases)
    summary = json.loads((d / "summary.json").read_text(encoding="utf-8"))
    summary.update(quality.summarize(cases))
    summary["reviewed"] = sum(1 for x in cases if x.reviewed)
    summary["ai_fixes_accepted"] = sum(x.ai_fixes for x in cases)
    summary["human_fixes"] = sum(x.human_fixes for x in cases)
    (d / "results.json").write_text(json.dumps([x.to_dict() for x in cases], indent=1, ensure_ascii=False),
                                    encoding="utf-8")
    (d / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    zephyr.export_csv(cases, d / "zephyr_import.csv")
    zephyr.export_xlsx(cases, d / "review.xlsx", summary)
    return cases[index].to_dict(), summary
