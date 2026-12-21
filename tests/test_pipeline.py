"""End-to-end: Word documents -> AI extraction -> Zephyr rules -> quality review -> CSV + Excel."""
import csv

import openpyxl

from migrator import config


def test_sample_set_has_500_cases_in_20_documents():
    import json
    truth = json.loads(config.GROUND_TRUTH.read_text(encoding="utf-8"))
    cases = truth["cases"] if isinstance(truth, dict) and "cases" in truth else truth
    assert len(list(config.SAMPLE_DOCS.glob("*.docx"))) == 20
    assert len(cases) == 500


def test_ai_run_finds_every_test_case(ai_run):
    summary, cases, ev, _ = ai_run
    assert summary["test_cases"] == 500
    assert ev["found_rate"] == 100.0


def test_ai_run_is_accurate_against_answer_key(ai_run):
    _, _, ev, _ = ai_run
    assert ev["field_accuracy"] == 100.0
    assert ev["perfect_rate"] == 100.0
    assert all(v == 100.0 for v in ev["fields"].values())


def test_self_check_corrects_deliberate_mistakes(ai_run):
    """The mock AI makes mistakes on purpose; the self-check loop must catch and fix them."""
    summary, _, ev, _ = ai_run
    assert summary["self_corrections"] > 0
    assert ev["perfect_rate"] == 100.0


def test_quality_review_finds_all_seeded_problems(ai_run):
    _, _, ev, _ = ai_run
    det = ev["issue_detection"]
    assert det["missing_expected"]["found"] == det["missing_expected"]["seeded"] == 8
    assert det["vague_step"]["found"] == det["vague_step"]["seeded"] == 8
    assert det["duplicate"]["found"] == det["duplicate"]["seeded"] == 12
    assert all(v["false_alarms"] == 0 for v in det.values())


def test_no_case_would_fail_zephyr_import(ai_run):
    summary, _, _, _ = ai_run
    assert summary["blocking_errors"] == 0
    assert summary["needs_review"] == 28


def test_zephyr_csv_format(ai_run):
    summary, _, _, run_id = ai_run
    path = config.RUNS_DIR / run_id / "zephyr_import.csv"
    with open(path, encoding=config.CSV_ENCODING, newline="") as f:
        rows = list(csv.reader(f))
    header, body = rows[0], rows[1:]
    assert header[:3] == ["Name", "Objective", "Precondition"]
    assert "Test Script (Steps) - Step" in header
    assert len(body) == summary["steps"]                     # one row per step
    assert sum(1 for r in body if r[0]) == 500               # one named row per test case
    pri = header.index("Priority")
    assert {r[pri] for r in body if r[0]} <= set(config.ZEPHYR_PRIORITIES)


def test_review_workbook(ai_run):
    _, _, _, run_id = ai_run
    wb = openpyxl.load_workbook(config.RUNS_DIR / run_id / "review.xlsx")
    assert {"Zephyr Import", "Quality Issues", "Summary"} <= set(wb.sheetnames)


def test_rule_based_baseline_only_reads_standard_layout(baseline_run):
    """'Before' situation: the fixed-rule tool skips non-standard layouts and finds no quality problems."""
    summary, _, ev, _ = baseline_run
    assert summary["test_cases"] == 315          # only layout A (standard Xray export)
    assert ev["found_rate"] == 63.0
    assert all(v["found"] == 0 for v in ev["issue_detection"].values())
