"""
Quality review of converted test cases.

Finds problems a human reviewer should look at before importing into Zephyr:
missing expected results, vague steps, duplicate test cases, priority that
had to be suggested, missing objective, and Zephyr import errors.
"""
import re
from difflib import SequenceMatcher

from .docx_reader import normalize
from .extractor import is_vague
from .models import Issue
from . import zephyr

ISSUE_LABELS = {
    "missing_expected": "Missing expected result",
    "vague_step": "Vague step",
    "duplicate": "Possible duplicate",
    "priority_suggested": "Priority suggested by AI",
    "missing_objective": "Missing objective",
    "no_coverage": "No linked requirement",
    "self_check": "AI self-check warning",
    "zephyr_name": "Zephyr: name", "zephyr_steps": "Zephyr: no steps", "zephyr_step": "Zephyr: step",
    "zephyr_priority": "Zephyr: priority", "zephyr_status": "Zephyr: status", "zephyr_folder": "Zephyr: folder",
    "zephyr_label": "Zephyr: label", "zephyr_coverage": "Zephyr: coverage",
    "not_converted": "Could not be converted",
}


STOPWORDS = {"the", "a", "an", "and", "or", "to", "of", "is", "are", "be", "on", "in", "at", "for", "with",
              "it", "that", "this", "test", "data"}


def _content_words(case):
    """All meaningful words of the test content (precondition + every step)."""
    text = " ".join([case.objective, case.precondition] +
                    [f"{s.action} {s.test_data} {s.expected_result}" for s in case.steps])
    return [w for w in re.findall(r"[a-z0-9.]+", text.lower()) if w not in STOPWORDS]


def find_duplicates(cases):
    """
    Return (i, j, similarity) pairs whose test content is the same.
    Two tests are duplicates when they contain exactly the same meaningful words
    (names may differ). Tests that differ only in a value (e.g. 15 s vs 30 s, or
    EVT vs DVT build) are NOT duplicates.
    """
    groups = {}
    for i, c in enumerate(cases):
        if not c.steps:
            continue
        sig = tuple(sorted(_content_words(c)))
        groups.setdefault(sig, []).append(i)
    pairs = []
    for idx in groups.values():
        for a in range(len(idx)):
            for b in range(a + 1, len(idx)):
                pairs.append((idx[a], idx[b], 1.0))
    return pairs


def review(cases):
    """Add quality issues to every case (in place). Returns the duplicate pairs."""
    for c in cases:
        c.issues = [i for i in c.issues if i.code in ("self_check", "vague_step", "not_converted")]
        flagged_vague = {i.step for i in c.issues if i.code == "vague_step"}
        for n, s in enumerate(c.steps, 1):
            if not s.expected_result.strip():
                c.issues.append(Issue("missing_expected", "warning", f"Step {n} has no expected result.", n))
            if n not in flagged_vague and is_vague(s):
                c.issues.append(Issue("vague_step", "warning", f"Step {n} is too vague to execute or verify.", n))
        if c.priority_source == "ai_suggestion":
            c.issues.append(Issue("priority_suggested", "info",
                                  f"No valid priority in the document. AI suggested '{c.priority}'."))
        elif c.priority_source == "default":
            c.issues.append(Issue("priority_suggested", "info", "No priority found. Default 'Normal' used."))
        if not c.objective:
            c.issues.append(Issue("missing_objective", "info", "Objective is empty."))
        c.issues.extend(zephyr.validate(c))
    pairs = find_duplicates(cases)
    for i, j, _ in pairs:
        a, b = cases[i], cases[j]
        a.issues.append(Issue("duplicate", "warning",
                              f"Same test content as {b.source_key or b.name} ({b.source_document}). Keep only one."))
        b.issues.append(Issue("duplicate", "warning",
                              f"Same test content as {a.source_key or a.name} ({a.source_document}). Keep only one."))
    # a reviewer has checked and saved this test case: warnings become accepted notes
    for c in cases:
        if c.reviewed:
            for i in c.issues:
                if i.severity == "warning":
                    i.severity = "info"
                    i.message = "Accepted by reviewer - " + i.message
    return pairs


def summarize(cases):
    counts = {}
    for c in cases:
        for code in {i.code for i in c.issues}:
            counts[code] = counts.get(code, 0) + 1
    needs_review = sum(1 for c in cases if any(i.severity in ("warning", "error") for i in c.issues))
    blocking = sum(1 for c in cases if any(i.severity == "error" for i in c.issues))
    return {"issue_counts": counts, "needs_review": needs_review, "blocking_errors": blocking,
            "clean": len(cases) - needs_review}
