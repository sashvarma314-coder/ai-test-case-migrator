"""
Generate realistic sample data for the demo.

Creates 20 Word documents (500 test cases) that look like test specifications
exported from Jira/Xray, in four different layouts that real teams use:

  A  Xray Document Generator export (standard)      - 12 documents
  B  Legacy Word template (older team template)     -  4 documents
  C  Numbered-list document (written by hand)       -  2 documents
  D  Single-cell steps table (copied from email)    -  2 documents

It also writes ground_truth.json - the correct answer for every test case -
so the accuracy of any converter can be measured.

Seeded quality problems (a good reviewer must find them):
  - missing expected result, vague steps, duplicate test cases, missing priority

Usage:  python tools/generate_sample_data.py [output_folder]
All data is fictional (product "ORION SHD-200", Jira project key "ORN").
"""
import itertools
import json
import random
import sys
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt, RGBColor

sys.path.insert(0, str(Path(__file__).resolve().parent))
from scenarios import COMPONENTS, VAGUE_STEPS  # noqa: E402

SEED = 2026
STAGES = ["EVT", "DVT", "PVT"]

# How many test cases per component (2 documents each) -> 494 + 6 duplicates = 500
ALLOCATION = {
    "Power Management": 60, "Battery and Charging": 64, "Bluetooth Connectivity": 52,
    "Firmware Upgrade": 70, "LED and Display": 52, "Button and Input": 64,
    "Usage Logging": 30, "Safety and Protection": 42, "Audio and Haptics": 30,
    "Factory and Calibration": 30,
}
# Layout for each of the 20 documents (component index * 2 + part)
LAYOUTS = ["A", "B", "A", "A", "C", "A", "A", "D", "A", "B",
           "A", "A", "B", "A", "D", "A", "C", "A", "B", "A"]

# Source wording of priority in each layout -> Zephyr priority
PRIORITY_WORDS = {
    "A": {"High": ["Highest", "High"], "Normal": ["Medium"], "Low": ["Low", "Lowest"]},
    "B": {"High": ["P1"], "Normal": ["P2"], "Low": ["P3", "P4"]},
    "C": {"High": ["Critical"], "Normal": ["Major"], "Low": ["Minor", "Trivial"]},
    "D": {"High": ["High"], "Normal": ["Medium"], "Low": ["Low"]},
}
STATUS_WORDS = {
    "A": {"Approved": ["Done"], "Draft": ["In Progress", "To Do"]},
    "B": {"Approved": ["Approved"], "Draft": ["Draft", "Under Review"]},
    "C": {"Approved": [None], "Draft": [None]},          # layout C has no status -> Draft
    "D": {"Approved": ["Ready for Test"], "Draft": ["Draft"]},
}


def fill(text, params):
    return text.format(**params) if text else text


def intended_priority(labels, rnd):
    if "safety" in labels or "smoke" in labels or "protection" in labels:
        return "High"
    if "stress" in labels or "durability" in labels:
        return "Low"
    return rnd.choice(["Normal", "Normal", "High", "Low"])


def build_cases(rnd):
    """Create the ground-truth test cases for every component."""
    all_cases = []
    req_counter = 100
    for comp in COMPONENTS:
        combos = []
        for si, sc in enumerate(comp["scenarios"]):
            req_counter += 1
            keys = list(sc["params"].keys())
            for values in itertools.product(*[sc["params"][k] for k in keys]):
                for stage in STAGES:
                    combos.append((si, sc, dict(zip(keys, values)), stage, f"ORN-{req_counter}"))
        rnd.shuffle(combos)
        n = ALLOCATION[comp["name"]]
        assert len(combos) >= n, (comp["name"], len(combos), n)
        for si, sc, params, stage, req in combos[:n]:
            labels = list(dict.fromkeys(sc["labels"] + [stage.lower()]))
            steps = [{"action": fill(a, params), "data": fill(d, params), "expected": fill(e, params)}
                     for a, d, e in sc["steps"]]
            prio = intended_priority(labels, rnd)
            status = "Approved" if rnd.random() < 0.7 else "Draft"
            all_cases.append({
                "name": f"{fill(sc['name'], params)} - {stage}",
                "objective": fill(sc["objective"], params),
                "precondition": fill(sc["precondition"], params) + f" Test sample: {stage} build.",
                "priority": prio,
                "status": status,
                "component": comp["name"],
                "labels": labels,
                "folder": f"/{comp['name']}/{sc['sub']}",
                "coverage": [req] if rnd.random() < 0.85 else [],
                "steps": steps,
                "seeded_issues": [],
                "duplicate_of": None,
            })
    return all_cases


def seed_issues(cases, rnd):
    idx = list(range(len(cases)))
    rnd.shuffle(idx)
    pool = iter(idx)
    for _ in range(8):  # missing expected result
        c = cases[next(pool)]
        s = rnd.randrange(len(c["steps"]))
        c["steps"][s]["expected"] = ""
        c["seeded_issues"].append("missing_expected")
    for _ in range(8):  # vague step
        c = cases[next(pool)]
        a, d, e = rnd.choice(VAGUE_STEPS)
        c["steps"].insert(rnd.randrange(1, len(c["steps"]) + 1), {"action": a, "data": d, "expected": e})
        c["seeded_issues"].append("vague_step")
    for _ in range(10):  # priority missing in the source document
        c = cases[next(pool)]
        c["seeded_issues"].append("missing_priority")
    return cases


def add_duplicates(docs, rnd):
    """Copy 6 test cases into a different document with a slightly changed name."""
    flat = [(di, c) for di, d in enumerate(docs) for c in d["cases"]
            if not c["seeded_issues"]]
    picks = rnd.sample(flat, 6)
    for di, original in picks:
        target = rnd.choice([i for i in range(len(docs)) if i != di])
        dup = json.loads(json.dumps(original))
        dup["name"] = dup["name"].replace("Verify", "Check", 1)
        dup["seeded_issues"] = ["duplicate"]
        dup["duplicate_of"] = original["key"]
        dup["_dup_of_obj"] = True
        docs[target]["cases"].insert(rnd.randrange(len(docs[target]["cases"]) + 1), dup)
        original.setdefault("seeded_issues", []).append("has_duplicate")


# ---------------------------------------------------------------- rendering
def bold_para(doc, text, size=None):
    p = doc.add_paragraph()
    r = p.add_run(text)
    r.bold = True
    if size:
        r.font.size = Pt(size)
    return p


def kv_table(doc, rows):
    t = doc.add_table(rows=0, cols=2)
    t.style = "Table Grid"
    for k, v in rows:
        cells = t.add_row().cells
        cells[0].text = k
        cells[1].text = v
        for r in cells[0].paragraphs[0].runs:
            r.bold = True
    return t


def steps_table(doc, header, rows):
    t = doc.add_table(rows=1, cols=len(header))
    t.style = "Table Grid"
    for i, h in enumerate(header):
        t.rows[0].cells[i].text = h
        for r in t.rows[0].cells[i].paragraphs[0].runs:
            r.bold = True
    for row in rows:
        cells = t.add_row().cells
        for i, v in enumerate(row):
            cells[i].text = v
    return t


def src_priority(case, layout, rnd):
    if "missing_priority" in case["seeded_issues"]:
        return None
    return rnd.choice(PRIORITY_WORDS[layout][case["priority"]])


def src_status(case, layout, rnd):
    return rnd.choice(STATUS_WORDS[layout][case["status"]])


def render_A(doc, case, rnd):
    doc.add_heading(f"{case['key']}: {case['name']}", level=2)
    rows = [("Test Key", case["key"]), ("Summary", case["name"]), ("Test Type", "Manual"),
            ("Status", case["_src_status"])]
    if case["_src_priority"]:
        rows.append(("Priority", case["_src_priority"]))
    rows += [("Component/s", case["component"]), ("Labels", ", ".join(case["labels"])),
             ("Test Repository Path", case["folder"])]
    if case["coverage"]:
        rows.append(("Requirement (Tests)", ", ".join(case["coverage"])))
    kv_table(doc, rows)
    bold_para(doc, "Description")
    doc.add_paragraph(case["objective"])
    bold_para(doc, "Pre-Conditions")
    doc.add_paragraph(case["precondition"])
    bold_para(doc, "Test Steps")
    steps_table(doc, ["#", "Action", "Data", "Expected Result"],
                [[str(i + 1), s["action"], s["data"], s["expected"]] for i, s in enumerate(case["steps"])])
    doc.add_paragraph()


def render_B(doc, case, rnd):
    doc.add_heading(f"Test Case: {case['name']}", level=1)
    parts = [f"Test ID: {case['key']}"]
    if case["_src_priority"]:
        parts.append(f"Priority: {case['_src_priority']}")
    parts += [f"Module: {case['component']}", f"State: {case['_src_status']}"]
    doc.add_paragraph("    ".join(parts))
    doc.add_paragraph("Tags: " + "; ".join(case["labels"]))
    doc.add_paragraph("Folder: " + " > ".join(case["folder"].strip("/").split("/")))
    if case["coverage"]:
        doc.add_paragraph("Linked Requirement: " + ", ".join(case["coverage"]))
    doc.add_paragraph("Purpose: " + case["objective"])
    doc.add_paragraph("Setup: " + case["precondition"])
    steps_table(doc, ["Step No", "Step Description", "Expected Output", "Input Data"],
                [[str(i + 1), s["action"], s["expected"], s["data"] or "-"] for i, s in enumerate(case["steps"])])
    doc.add_paragraph()


def render_C(doc, case, rnd):
    bold_para(doc, f"TC {case['key']} - {case['name']}", size=12)
    if case["_src_priority"]:
        doc.add_paragraph(f"Priority: {case['_src_priority']}")
    doc.add_paragraph(f"Component: {case['component']}")
    doc.add_paragraph("Labels: " + ", ".join(case["labels"]))
    doc.add_paragraph("Area: " + " - ".join(case["folder"].strip("/").split("/")))
    if case["coverage"]:
        doc.add_paragraph("Covers: " + ", ".join(case["coverage"]))
    doc.add_paragraph("Objective: " + case["objective"])
    doc.add_paragraph("Preconditions: " + case["precondition"])
    doc.add_paragraph("Steps:")
    for i, s in enumerate(case["steps"]):
        line = f"{i + 1}. {s['action']}"
        if s["data"]:
            line += f" (data: {s['data']})"
        doc.add_paragraph(line)
        p = doc.add_paragraph(f"Expected result: {s['expected']}" if s["expected"] else "Expected result:")
        p.paragraph_format.left_indent = Pt(24)
    doc.add_paragraph()


def render_D(doc, case, rnd):
    doc.add_heading(f"{case['key']} {case['name']}", level=2)
    blocks = []
    for i, s in enumerate(case["steps"]):
        b = f"Step {i + 1}: {s['action']}"
        if s["data"]:
            b += f"\nData: {s['data']}"
        b += f"\nExpected: {s['expected']}"
        blocks.append(b)
    rows = [("Title", case["name"])]
    if case["_src_priority"]:
        rows.append(("Priority", case["_src_priority"]))
    rows += [("Component", case["component"]), ("Labels", " ".join(case["labels"])),
             ("Folder", case["folder"]), ("Status", case["_src_status"])]
    if case["coverage"]:
        rows.append(("Requirement", ", ".join(case["coverage"])))
    rows += [("Objective", case["objective"]), ("Preconditions", case["precondition"]),
             ("Steps", "\n\n".join(blocks))]
    kv_table(doc, rows)
    doc.add_paragraph()


RENDER = {"A": render_A, "B": render_B, "C": render_C, "D": render_D}
LAYOUT_TITLE = {
    "A": "Exported from Xray Test Repository (Document Generator)",
    "B": "Legacy test specification template v1.3",
    "C": "Test procedure (manual document)",
    "D": "Test cases - consolidated from email review",
}


def write_doc(path, docinfo, rnd):
    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(10)
    layout = docinfo["layout"]
    t = doc.add_heading(f"ORION SHD-200 - {docinfo['component']} Test Specification (Part {docinfo['part']})", level=0)
    t.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p = doc.add_paragraph(LAYOUT_TITLE[layout])
    p.runs[0].font.color.rgb = RGBColor(0x55, 0x55, 0x55)
    if layout == "A":
        kv_table(doc, [("Project", "ORION (ORN)"), ("Repository folder", f"/{docinfo['component']}"),
                       ("Export date", docinfo["date"]), ("Number of tests", str(len(docinfo["cases"])))])
    else:
        doc.add_paragraph(f"Document no.: TS-ORN-{docinfo['index'] + 1:03d}    Revision: {rnd.choice(['A', 'B', 'C'])}    Date: {docinfo['date']}")
    doc.add_paragraph()
    for case in docinfo["cases"]:
        RENDER[layout](doc, case, rnd)
    doc.save(path)


def main(out_dir):
    rnd = random.Random(SEED)
    out = Path(out_dir)
    (out / "documents").mkdir(parents=True, exist_ok=True)
    for old in (out / "documents").glob("*.docx"):
        old.unlink()

    cases = seed_issues(build_cases(rnd), rnd)

    # split into 20 documents (2 per component)
    docs = []
    for ci, comp in enumerate(COMPONENTS):
        cc = [c for c in cases if c["component"] == comp["name"]]
        half = len(cc) // 2
        for part, chunk in ((1, cc[:half]), (2, cc[half:])):
            docs.append({"component": comp["name"], "part": part, "cases": chunk,
                         "layout": LAYOUTS[len(docs)], "index": len(docs)})

    # assign Jira keys in document order
    key = 1001
    for d in docs:
        for c in d["cases"]:
            c["key"] = f"ORN-{key}"
            key += 1
    add_duplicates(docs, rnd)
    for d in docs:  # duplicates get their own key
        for c in d["cases"]:
            if c.get("_dup_of_obj"):
                c["key"] = f"ORN-{key}"
                key += 1
                del c["_dup_of_obj"]

    truth = []
    for d in docs:
        d["date"] = f"2026-05-{rnd.randint(4, 28):02d}"
        safe = d["component"].replace(" ", "_")
        fname = f"TS-ORN-{d['index'] + 1:03d}_{safe}_Part{d['part']}.docx"
        d["file"] = fname
        for c in d["cases"]:
            c["_src_priority"] = src_priority(c, d["layout"], rnd)
            c["_src_status"] = src_status(c, d["layout"], rnd)
            if c["_src_status"] is None:      # status not written -> Zephyr default
                c["status"] = "Draft"
        write_doc(out / "documents" / fname, d, rnd)
        for c in d["cases"]:
            truth.append({
                "key": c["key"], "document": fname, "layout": d["layout"],
                "name": c["name"], "objective": c["objective"], "precondition": c["precondition"],
                "priority": c["priority"], "source_priority": c["_src_priority"],
                "status": c["status"], "source_status": c["_src_status"],
                "component": c["component"], "labels": c["labels"], "folder": c["folder"],
                "coverage": c["coverage"], "steps": c["steps"],
                "seeded_issues": c["seeded_issues"], "duplicate_of": c["duplicate_of"],
            })

    (out / "ground_truth.json").write_text(json.dumps(truth, indent=2, ensure_ascii=False), encoding="utf-8")
    by_layout = {}
    for t in truth:
        by_layout[t["layout"]] = by_layout.get(t["layout"], 0) + 1
    print(f"Created {len(docs)} documents with {len(truth)} test cases in {out / 'documents'}")
    print("Test cases per layout:", dict(sorted(by_layout.items())))
    issues = {}
    for t in truth:
        for i in t["seeded_issues"]:
            issues[i] = issues.get(i, 0) + 1
    print("Seeded quality issues:", issues)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else str(Path(__file__).resolve().parent.parent / "sample_data"))
