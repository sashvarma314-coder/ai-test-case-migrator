"""
Rule-based converter - a replica of an earlier fixed-rule tool.

It follows fixed rules written for the standard Xray Word export:
  * a test case starts at a "Heading" line written as  KEY: Title
  * details are in a 2-column table with fixed row names
  * steps are in a table whose header is exactly  # | Action | Data | Expected Result
Anything that does not follow these rules is skipped. This is the "Before" in the demo.
"""
import re
import time

from . import config
from .docx_reader import read_docx
from .models import Step, TestCase

HEAD_RE = re.compile(r"^([A-Z][A-Z0-9]+-\d+):\s*(.+)$")
STEP_HEADER = ["#", "Action", "Data", "Expected Result"]


def _map(value, table, default):
    v = (value or "").strip().lower()
    return table.get(v, default if not value else value)


def convert_file(path):
    t0 = time.time()
    blocks = read_docx(path)
    cases, current, pending = [], None, None
    for b in blocks:
        if b.kind == "para" and b.style.startswith("Heading"):
            m = HEAD_RE.match(b.text)
            if m:
                current = TestCase(source_key=m.group(1), name=m.group(2).strip(), method="rule-based",
                                   source_document=path.name)
                cases.append(current)
                pending = None
            else:
                current = None
            continue
        if current is None:
            continue
        if b.kind == "para":
            if b.bold and b.text in ("Description", "Pre-Conditions", "Test Steps"):
                pending = b.text
            elif pending == "Description":
                current.objective = b.text
            elif pending == "Pre-Conditions":
                current.precondition = b.text
            continue
        rows = b.rows
        if rows and [c.strip() for c in rows[0]] == STEP_HEADER:
            for r in rows[1:]:
                current.steps.append(Step(action=r[1], test_data=r[2], expected_result=r[3]))
        elif rows and all(len(r) == 2 for r in rows):
            d = {r[0].strip(): r[1].strip() for r in rows}
            current.priority_as_written = d.get("Priority", "")
            current.priority = _map(d.get("Priority"), config.PRIORITY_MAP, "Normal")
            current.priority_source = "document" if d.get("Priority") else "default"
            current.status_as_written = d.get("Status", "")
            current.status = _map(d.get("Status"), config.STATUS_MAP, config.DEFAULT_STATUS)
            current.component = d.get("Component/s", "")
            current.labels = [l.strip() for l in d.get("Labels", "").split(",") if l.strip()]
            current.folder = d.get("Test Repository Path", "")
            current.coverage = [k.strip() for k in d.get("Requirement (Tests)", "").split(",") if k.strip()]
    secs = (time.time() - t0) / max(1, len(cases))
    for c in cases:
        c.seconds = round(secs, 3)
    return cases
