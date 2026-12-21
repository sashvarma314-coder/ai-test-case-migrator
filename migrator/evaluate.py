"""
Accuracy check against the answer key (sample_data/ground_truth.json).

Every field of every test case is compared with the correct value. Text fields
count as correct when they are the same after removing extra spaces/case
(similarity >= 97%, to allow tiny punctuation differences).
"""
import json
from difflib import SequenceMatcher

from . import config
from .docx_reader import normalize

TEXT_OK = 0.97
FIELDS = ["name", "objective", "precondition", "priority", "status", "component", "labels",
          "folder", "coverage", "steps"]
FIELD_LABELS = {"name": "Name", "objective": "Objective", "precondition": "Precondition",
                "priority": "Priority", "status": "Status", "component": "Component", "labels": "Labels",
                "folder": "Folder", "coverage": "Coverage (requirements)", "steps": "Steps (all text)"}


def load_truth(path=None):
    p = path or config.GROUND_TRUTH
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def _sim(a, b):
    a, b = normalize(a), normalize(b)
    if a == b:
        return 1.0
    return SequenceMatcher(None, a, b).ratio()


def _folder(f):
    return "/" + "/".join(p.strip().lower() for p in (f or "").split("/") if p.strip())


def _steps_ok(pred_steps, truth_steps):
    if len(pred_steps) != len(truth_steps):
        return False, 0
    good = 0
    for p, t in zip(pred_steps, truth_steps):
        ok = (_sim(p["action"], t["action"]) >= TEXT_OK and _sim(p["test_data"], t["data"]) >= TEXT_OK
              and _sim(p["expected_result"], t["expected"]) >= TEXT_OK)
        good += ok
    return good == len(truth_steps), good


def evaluate(cases, truth, documents=None):
    """cases: list of TestCase dicts. truth: list of ground-truth dicts.
    documents: only score test cases from these documents (None = all in cases)."""
    docs = set(documents) if documents else {c["source_document"] for c in cases}
    truth = [t for t in truth if t["document"] in docs]
    by_key = {}
    for c in cases:
        if c.get("source_key"):
            by_key.setdefault(c["source_key"], c)
    field_ok = {f: 0 for f in FIELDS}
    field_n = {f: 0 for f in FIELDS}
    perfect, found = 0, 0
    steps_total, steps_good = 0, 0
    prio_sugg_n, prio_sugg_ok = 0, 0
    per_layout = {}
    errors = []
    for t in truth:
        lay = per_layout.setdefault(t["layout"], {"total": 0, "found": 0, "perfect": 0})
        lay["total"] += 1
        steps_total += len(t["steps"])
        p = by_key.get(t["key"])
        if p is None:   # fall back to name match within the same document
            cand = [c for c in cases if c["source_document"] == t["document"]]
            best = max(cand, key=lambda c: _sim(c["name"], t["name"]), default=None)
            if best is not None and _sim(best["name"], t["name"]) >= 0.9:
                p = best
        if p is None:
            for f in FIELDS:
                field_n[f] += 1
            errors.append({"key": t["key"], "document": t["document"], "field": "all", "detail": "Test case not found"})
            continue
        found += 1
        lay["found"] += 1
        checks = {
            "name": _sim(p["name"], t["name"]) >= TEXT_OK,
            "objective": _sim(p["objective"], t["objective"]) >= TEXT_OK,
            "precondition": _sim(p["precondition"], t["precondition"]) >= TEXT_OK,
            "status": p["status"] == t["status"],
            "component": normalize(p["component"]) == normalize(t["component"]),
            "labels": sorted(l.lower() for l in p["labels"]) == sorted(l.lower() for l in t["labels"]),
            "folder": _folder(p["folder"]) == _folder(t["folder"]),
            "coverage": sorted(p["coverage"]) == sorted(t["coverage"]),
        }
        sok, sgood = _steps_ok(p["steps"], t["steps"])
        checks["steps"] = sok
        steps_good += sgood
        if t["source_priority"]:
            checks["priority"] = p["priority"] == t["priority"]
        else:   # priority missing in the document -> AI suggestion, scored separately
            prio_sugg_n += 1
            prio_sugg_ok += p["priority"] == t["priority"]
        for f, ok in checks.items():
            field_n[f] += 1
            field_ok[f] += bool(ok)
            if not ok:
                errors.append({"key": t["key"], "document": t["document"], "field": f,
                               "detail": _diff_detail(f, p, t)})
        if all(checks.values()):
            perfect += 1
            lay["perfect"] += 1

    total_fields = sum(field_n.values())
    total_ok = sum(field_ok.values())
    issues = _issue_detection(cases, truth, by_key)
    return {
        "test_cases_expected": len(truth),
        "test_cases_found": found,
        "test_cases_perfect": perfect,
        "found_rate": round(100 * found / max(1, len(truth)), 1),
        "perfect_rate": round(100 * perfect / max(1, len(truth)), 1),
        "field_accuracy": round(100 * total_ok / max(1, total_fields), 1),
        "step_accuracy": round(100 * steps_good / max(1, steps_total), 1),
        "fields": {FIELD_LABELS[f]: round(100 * field_ok[f] / max(1, field_n[f]), 1) for f in FIELDS},
        "priority_suggestion": {"cases": prio_sugg_n, "agree": prio_sugg_ok},
        "per_layout": per_layout,
        "issue_detection": issues,
        "errors": errors[:300],
    }


def _diff_detail(f, p, t):
    if f == "steps":
        return f"{len(p['steps'])} steps found, {len(t['steps'])} expected (or step text differs)"
    tv = t.get(f)
    pv = p.get(f)
    return f"got: {str(pv)[:80]!r}  expected: {str(tv)[:80]!r}"


def _issue_detection(cases, truth, by_key):
    """How many of the seeded quality problems were found."""
    seeded = {"missing_expected": 0, "vague_step": 0, "duplicate": 0}
    caught = {"missing_expected": 0, "vague_step": 0, "duplicate": 0}
    in_set = {t["key"] for t in truth}
    dup_of_original = {t["duplicate_of"]: t["key"] for t in truth if t.get("duplicate_of")}
    for t in truth:
        p = by_key.get(t["key"])
        codes = {i["code"] for i in p["issues"]} if p else set()
        for s in t["seeded_issues"]:
            if s == "duplicate" and t["duplicate_of"] not in in_set:
                continue   # the other copy is not in this run -> cannot be detected
            if s in seeded:
                seeded[s] += 1
                caught[s] += s in codes
    truth_keys = {t["key"]: t for t in truth}
    false_flags = {"vague_step": 0, "duplicate": 0, "missing_expected": 0}
    for c in cases:
        t = truth_keys.get(c.get("source_key"))
        if not t:
            continue
        codes = {i["code"] for i in c["issues"]}
        for code in false_flags:
            if code in codes:
                real = code in t["seeded_issues"] or (code == "duplicate" and "has_duplicate" in t["seeded_issues"])
                false_flags[code] += not real
    for t in truth:  # originals of a duplicate pair are also correct when flagged
        if "has_duplicate" in t["seeded_issues"] and dup_of_original.get(t["key"]) in in_set:
            seeded["duplicate"] += 1
            p = by_key.get(t["key"])
            caught["duplicate"] += bool(p and any(i["code"] == "duplicate" for i in p["issues"]))
    return {k: {"seeded": seeded[k], "found": caught[k], "false_alarms": false_flags[k]} for k in seeded}
