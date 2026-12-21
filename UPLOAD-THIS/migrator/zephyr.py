"""
Zephyr Scale rules and export.

Output file follows the Zephyr Scale "Import from File > Excel CSV" format:
one row per test step; the first row of a test case holds the test case fields,
the following rows (Name left empty) hold the next steps of the same test case.
"""
import csv
import re
from pathlib import Path

from . import config
from .models import Issue, TestCase

KEY_RE = re.compile(r"^[A-Z][A-Z0-9_]+-\d+$")

CSV_COLUMNS = [
    "Name", "Objective", "Precondition", "Folder", "Status", "Priority", "Component", "Labels",
    "Coverage", "Test Script (Steps) - Step", "Test Script (Steps) - Expected Result", "Original Test Key",
]


def validate(case: TestCase):
    """Return a list of Issues that would make the Zephyr import fail or be wrong."""
    out = []
    if not case.name.strip():
        out.append(Issue("zephyr_name", "error", "Name is required by Zephyr."))
    if len(case.name) > 255:
        out.append(Issue("zephyr_name", "error", "Name is longer than 255 characters."))
    if not case.steps:
        out.append(Issue("zephyr_steps", "error", "Test case has no steps."))
    for i, s in enumerate(case.steps):
        if not s.action.strip():
            out.append(Issue("zephyr_step", "error", "Step has no action text.", i + 1))
    if case.priority not in config.ZEPHYR_PRIORITIES:
        out.append(Issue("zephyr_priority", "error", f"Priority '{case.priority}' is not a Zephyr priority."))
    if case.status not in config.ZEPHYR_STATUSES:
        out.append(Issue("zephyr_status", "error", f"Status '{case.status}' is not a Zephyr status."))
    if case.folder and (not case.folder.startswith("/") or "//" in case.folder or case.folder.endswith("/")):
        out.append(Issue("zephyr_folder", "error", f"Folder path '{case.folder}' is not valid."))
    for l in case.labels:
        if " " in l:
            out.append(Issue("zephyr_label", "error", f"Label '{l}' contains a space."))
    for k in case.coverage:
        if not KEY_RE.match(k):
            out.append(Issue("zephyr_coverage", "error", f"Coverage '{k}' is not a Jira issue key."))
    return out


def _step_text(s):
    if config.MERGE_TEST_DATA_INTO_STEP and s.test_data:
        return f"{s.action}\nTest data: {s.test_data}"
    return s.action


def rows_for(case: TestCase):
    rows = []
    steps = case.steps or []
    for i, s in enumerate(steps):
        if i == 0:
            rows.append([case.name, case.objective, case.precondition, case.folder, case.status, case.priority,
                         case.component, ",".join(case.labels), ",".join(case.coverage),
                         _step_text(s), s.expected_result, case.source_key])
        else:
            rows.append(["", "", "", "", "", "", "", "", "", _step_text(s), s.expected_result, ""])
    if not steps:
        rows.append([case.name, case.objective, case.precondition, case.folder, case.status, case.priority,
                     case.component, ",".join(case.labels), ",".join(case.coverage), "", "", case.source_key])
    return rows


def export_csv(cases, path):
    path = Path(path)
    with open(path, "w", newline="", encoding=config.CSV_ENCODING) as f:
        w = csv.writer(f, delimiter=config.CSV_DELIMITER, quoting=csv.QUOTE_ALL)
        w.writerow(CSV_COLUMNS)
        for c in cases:
            for r in rows_for(c):
                w.writerow(r)
    return path


def export_xlsx(cases, path, summary=None):
    """Review workbook: Zephyr import sheet + quality issues + summary."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = "Zephyr Import"
    ws.append(CSV_COLUMNS)
    for c in cases:
        for r in rows_for(c):
            ws.append(r)
    head_fill = PatternFill("solid", fgColor="1F4E79")
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = head_fill
    widths = [45, 40, 35, 30, 11, 10, 22, 25, 14, 50, 45, 16]
    for i, wdt in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = wdt
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "A2"

    qi = wb.create_sheet("Quality Issues")
    qi.append(["Original Test Key", "Name", "Severity", "Issue", "Step", "Message", "Source Document"])
    for c in cases:
        for i in c.issues:
            qi.append([c.source_key, c.name, i.severity, i.code, i.step or "", i.message, c.source_document])
    for cell in qi[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = head_fill
    for i, wdt in enumerate([16, 50, 10, 18, 6, 70, 45], 1):
        qi.column_dimensions[get_column_letter(i)].width = wdt
    qi.freeze_panes = "A2"

    log = [(c, f) for c in cases for f in getattr(c, "fix_log", [])]
    if log:
        fh = wb.create_sheet("Fix History")
        fh.append(["Time", "Original Test Key", "Name", "Step", "Problem", "Fixed By", "Person", "Staff ID", "Role",
                   "Step Before", "Expected Before", "Step After", "Expected After"])
        for c, f in log:
            fh.append([f.get("time"), c.source_key, c.name, f.get("step") or "", f.get("problem"), f.get("fixed_by"),
                       f.get("user", ""), f.get("staff_id", ""), f.get("role", ""),
                       f.get("before_action"), f.get("before_expected"), f.get("after_action"), f.get("after_expected")])
        for cell in fh[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = head_fill
        for i, wdt in enumerate([16, 16, 45, 6, 18, 30, 22, 12, 14, 40, 35, 40, 35], 1):
            fh.column_dimensions[get_column_letter(i)].width = wdt
        for row in fh.iter_rows(min_row=2):
            for cell in row:
                cell.alignment = Alignment(wrap_text=True, vertical="top")
        fh.freeze_panes = "A2"

    if summary:
        sm = wb.create_sheet("Summary")
        for k, v in summary.items():
            if isinstance(v, (str, int, float)):
                sm.append([k, v])
        sm.column_dimensions["A"].width = 35
        sm.column_dimensions["B"].width = 40
    wb.save(path)
    return path
