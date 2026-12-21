"""
AI extraction: turn the text of ONE test case into a Zephyr-ready TestCase.

How it works
 1. The AI reads the test case text and fills a fixed JSON form (schema).
 2. Python rules map values to Zephyr (priority, status, folder, labels).
 3. Self-checks: step count, text really present in the source, required fields.
    If a check fails the AI gets the problem described and tries again.
"""
import re
import time

from . import config
from .docx_reader import normalize
from .models import Issue, Step, TestCase

SYSTEM_PROMPT = """You are a careful data-migration assistant.
You receive the text of ONE manual test case taken from a Word test specification.
Fill the JSON form so the test case can be imported into Zephyr Scale.

RULES
1. Copy text EXACTLY as written. Do not rewrite, shorten, translate, correct or add words.
2. Never invent information. If something is not in the text, use "" or [].
3. name: the test case title WITHOUT the test ID/key and without words like "Test Case:" or "TC".
4. source_key: the test ID of this test case (for example ORN-1234), or "".
5. objective: the description / purpose / objective text.
   precondition: the pre-condition / setup text.
6. steps: one item per step, in the original order. Never merge or split steps.
   action = what the tester does. test_data = input data for that step ("" if none; "-" means none).
   expected_result = the expected result / output of that step ("" if it is missing).
7. priority_as_written: the priority exactly as written (for example "P2", "Major", "Highest"), or "".
   suggested_priority: your own judgement, always fill it: "High" for safety, protection, smoke and
   core-function tests; "Low" for stress, durability or cosmetic tests; otherwise "Normal".
8. status_as_written: the status/state exactly as written, or "".
9. component: the component or module name.
10. labels: the labels / tags as a list (split on commas, semicolons or spaces).
11. folder: the folder / repository path / area, levels separated by "/" (example: "Power Management/Boot").
12. coverage: requirement issue keys that this test covers (for example ORN-145). Never the test's own key.
13. vague_step_numbers: numbers (1 = first step) of steps whose action or expected result is too vague
    for a tester to execute or verify (for example "Check it works", "OK", "Fine"). [] if none.

EXAMPLE
Input:
TC-77 - Verify alarm sounds at set time
Priority: Major   Area: Clock - Alarm   Tags: alarm, audio
Covers: CLK-12
Purpose: Check the alarm rings on time.
Setup: Alarm set to 07:00.
1. Wait until 07:00. (data: alarm 07:00)
   Expected result: Alarm rings.
2. Press snooze.
   Expected result: Alarm stops for 5 minutes.
Output:
{"source_key":"TC-77","name":"Verify alarm sounds at set time","objective":"Check the alarm rings on time.",
"precondition":"Alarm set to 07:00.","priority_as_written":"Major","suggested_priority":"Normal",
"status_as_written":"","component":"","labels":["alarm","audio"],"folder":"Clock/Alarm","coverage":["CLK-12"],
"steps":[{"action":"Wait until 07:00.","test_data":"alarm 07:00","expected_result":"Alarm rings."},
{"action":"Press snooze.","test_data":"","expected_result":"Alarm stops for 5 minutes."}],"vague_step_numbers":[]}
"""

SCHEMA = {
    "type": "object",
    "properties": {
        "source_key": {"type": "string"},
        "name": {"type": "string"},
        "objective": {"type": "string"},
        "precondition": {"type": "string"},
        "priority_as_written": {"type": "string"},
        "suggested_priority": {"type": "string", "enum": ["High", "Normal", "Low"]},
        "status_as_written": {"type": "string"},
        "component": {"type": "string"},
        "labels": {"type": "array", "items": {"type": "string"}},
        "folder": {"type": "string"},
        "coverage": {"type": "array", "items": {"type": "string"}},
        "steps": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "action": {"type": "string"},
                    "test_data": {"type": "string"},
                    "expected_result": {"type": "string"},
                },
                "required": ["action", "test_data", "expected_result"],
            },
        },
        "vague_step_numbers": {"type": "array", "items": {"type": "integer"}},
    },
    "required": ["source_key", "name", "objective", "precondition", "priority_as_written",
                 "suggested_priority", "status_as_written", "component", "labels", "folder",
                 "coverage", "steps", "vague_step_numbers"],
}

KEY_RE = re.compile(r"\b[A-Z][A-Z0-9]{1,9}-\d+\b")
VAGUE_EXPECTED = {"ok", "fine", "no problem", "works", "works as expected", "pass", "good", "as expected",
                  "normal", "no issue", "correct"}
VAGUE_ACTION_PATTERNS = [r"^check (that )?(everything|it|all)\b", r"^do the usual", r"^verify it\.?$",
                         r"^test (it|the function)( again)?\.?$", r"^repeat as usual"]


# ------------------------------------------------------------------ helpers
def count_steps_in_source(text):
    """Best-effort count of steps in the raw text (used to double-check the AI)."""
    counts = []
    m = re.findall(r"(?im)^\s*step\s*\d+\s*[:.)]", text)
    if m:
        counts.append(len(m))
    m = re.findall(r"(?m)^\s*\d+[.)]\s+\S", text)
    if m:
        counts.append(len(m))
    # pipe table whose header mentions step/action/#
    lines = text.split("\n")
    for i, line in enumerate(lines):
        if line.startswith("|") and re.search(r"(?i)\|\s*(#|step|action)", line) and i + 1 < len(lines) and lines[i + 1].startswith("|---"):
            n = 0
            for l2 in lines[i + 2:]:
                if l2.startswith("|"):
                    n += 1
                else:
                    break
            counts.append(n)
    return max(counts) if counts else None


def found_in_source(fragment, source_norm):
    f = normalize(fragment)
    if not f:
        return True
    if f in source_norm:
        return True
    # tolerate small differences (punctuation, bullets): check the longest 60% piece
    words = f.split(" ")
    if len(words) >= 4:
        mid = " ".join(words[len(words) // 5: len(words) - len(words) // 5])
        return mid in source_norm
    return False


def map_priority(written, suggested):
    w = (written or "").strip().lower()
    if w in config.PRIORITY_MAP:
        return config.PRIORITY_MAP[w], "document"
    if w and w.capitalize() in config.ZEPHYR_PRIORITIES:
        return w.capitalize(), "document"
    if suggested in config.ZEPHYR_PRIORITIES:
        return suggested, "ai_suggestion"
    return "Normal", "default"


def map_status(written):
    w = (written or "").strip().lower()
    if w in config.STATUS_MAP:
        return config.STATUS_MAP[w]
    if w and w.capitalize() in config.ZEPHYR_STATUSES:
        return w.capitalize()
    return config.DEFAULT_STATUS


def clean_folder(folder):
    f = (folder or "").strip()
    if not f:
        return ""
    f = re.sub(r"\s*(>|\\|/|\s-\s|–|›|»)\s*", "/", f)
    parts = [p.strip() for p in f.split("/") if p.strip()]
    return "/" + "/".join(parts) if parts else ""


def clean_labels(labels):
    """Jira labels cannot contain spaces, so a label with spaces is really a list of labels."""
    out = []
    for l in labels or []:
        for part in re.split(r"[,;\s]+", l):
            part = part.strip().strip("#")
            if part and part not in out:
                out.append(part)
    return out


LABEL_PREFIX = re.compile(r"^\s*(purpose|objective|description|setup|pre-?conditions?|summary|title)\s*:\s*", re.I)
STEP_PREFIX = re.compile(r"^\s*(step\s*\d+\s*[:.)-]\s*|\d+[.)]\s+)", re.I)   # "Step 1:", "1. " (not "10.5 V")
EXPECTED_PREFIX = re.compile(r"^\s*(expected(\s+(result|output))?)\s*:\s*", re.I)
DATA_PREFIX = re.compile(r"^\s*((test\s*|input\s*)?data)\s*:\s*", re.I)
INLINE_DATA = re.compile(r"\s*\((?:test\s*|input\s*)?data:\s*(.+?)\)\s*$", re.I)


def clean_step(action, data, expected):
    """Remove labels the AI sometimes leaves in the text ("Step 1:", "Expected:", "(data: ...)")."""
    action = STEP_PREFIX.sub("", action or "").strip()
    data = DATA_PREFIX.sub("", data or "").strip()
    expected = EXPECTED_PREFIX.sub("", expected or "").strip()
    if data in ("-", "--", "n/a", "N/A", "none", "None"):
        data = ""
    m = INLINE_DATA.search(action)
    if m:
        if not data:
            data = m.group(1).strip()
        action = action[:m.start()].rstrip()
    return action, data, expected


def clean_name(name, key):
    n = (name or "").strip()
    if key:
        n = re.sub(rf"^\s*{re.escape(key)}\s*[:\-–]?\s*", "", n)
    n = re.sub(r"(?i)^\s*(test\s*case|tc)\s*[:\-#]?\s*", "", n)
    if key:
        n = re.sub(rf"^\s*{re.escape(key)}\s*[:\-–]?\s*", "", n)
    return n.strip()


def name_from_title(chunk_text, ai_name, key):
    """
    Safety net: the first line of a test case chunk is its title. If the AI's name is a cut-off
    version of that title (for example it dropped " - PVT" at the end), use the full title.
    """
    first = chunk_text.split("\n", 1)[0].strip()
    first = re.sub(r"^#+\s*", "", first).strip("*").strip()
    title = clean_name(first, key)
    if not ai_name:
        return title
    a, t = normalize(ai_name), normalize(title)
    if t != a and t.startswith(a) and len(t) - len(a) <= 40:
        return title
    return ai_name


def _src_variants(chunk_text):
    """Normalised source text; table cells with several lines are joined with ' / ' so also try without."""
    s = normalize(chunk_text)
    return (s, s.replace(" / ", " "))


def in_source(text, variants):
    t = normalize(text)
    return not t or any(t in v for v in variants)


def repair_to_source(text, variants):
    """
    If the AI added words that are not in the document (e.g. ' - DVT' at the end of an objective),
    cut them off when the shorter text is exactly in the document. Otherwise return the text unchanged.
    """
    if not text or in_source(text, variants):
        return text
    cut = text.rstrip()
    end_dot = cut.endswith(".")
    for _ in range(2):
        if " - " not in cut:
            break
        cut = cut.rsplit(" - ", 1)[0].rstrip()
        if in_source(cut, variants):
            return cut + ("." if end_dot and not cut.endswith(".") else "")
    return text


def field_from_source(chunk_text, names):
    """Find 'Status: Approved' style values in the text (value ends at 2+ spaces, '|' or end of line)."""
    m = re.search(rf"(?im)(?:^|\s|\|)(?:{names})\s*[:=]\s*([A-Za-z0-9][A-Za-z0-9 ]*?)\s*(?=\s{{2,}}|\||$)", chunk_text)
    return m.group(1).strip() if m else ""


def is_vague(step: Step):
    a = normalize(step.action)
    e = normalize(step.expected_result)
    if any(re.search(p, a) for p in VAGUE_ACTION_PATTERNS):
        return True
    if e and e in VAGUE_EXPECTED:
        return True
    return False


# ------------------------------------------------------------------ main
def build_case(data, chunk_text, document_name):
    key = (data.get("source_key") or "").strip()
    if not key:
        m = KEY_RE.search(chunk_text.split("\n")[0])
        key = m.group(0) if m else ""
    src = _src_variants(chunk_text)
    steps = []
    for s in data.get("steps", []) or []:
        a, td, e = clean_step(s.get("action"), s.get("test_data"), s.get("expected_result"))
        if not (a or td or e):
            continue
        steps.append(Step(action=repair_to_source(a, src), test_data=repair_to_source(td, src),
                          expected_result=repair_to_source(e, src)))
    # backup: if the AI missed the status/priority, read the "Status:"/"State:"/"Priority:" line ourselves
    if not (data.get("status_as_written") or "").strip():
        data["status_as_written"] = field_from_source(chunk_text, r"status|state")
    if not (data.get("priority_as_written") or "").strip():
        data["priority_as_written"] = field_from_source(chunk_text, r"priority")
    prio, prio_src = map_priority(data.get("priority_as_written"), data.get("suggested_priority"))
    coverage = [k for k in dict.fromkeys(KEY_RE.findall(" ".join(data.get("coverage") or []))) if k != key]
    return TestCase(
        name=name_from_title(chunk_text, clean_name(data.get("name"), key), key),
        objective=repair_to_source(LABEL_PREFIX.sub("", data.get("objective") or "").strip(), src),
        precondition=repair_to_source(LABEL_PREFIX.sub("", data.get("precondition") or "").strip(), src),
        priority=prio, priority_source=prio_src,
        priority_as_written=(data.get("priority_as_written") or "").strip(),
        status=map_status(data.get("status_as_written")),
        status_as_written=(data.get("status_as_written") or "").strip(),
        component=(data.get("component") or "").strip(),
        labels=clean_labels(data.get("labels")),
        folder=clean_folder(data.get("folder")),
        coverage=coverage,
        steps=steps,
        source_key=key,
        source_document=document_name,
        source_text=chunk_text,
    )


def source_step_texts(chunk_text):
    """Texts that must appear in the extracted steps: step-table cells and 'Expected ...:' lines."""
    texts = []
    lines = chunk_text.split("\n")
    for i, line in enumerate(lines):
        if line.startswith("|") and re.search(r"(?i)\|\s*(#|step|action)", line) and i + 1 < len(lines) \
                and lines[i + 1].startswith("|---"):
            header = [c.strip().lower() for c in line.strip().strip("|").split("|")]
            for row in lines[i + 2:]:
                if not row.startswith("|"):
                    break
                cells = [c.strip() for c in row.strip().strip("|").split("|")]
                for h, c in zip(header, cells):
                    if h in ("#", "no", "no.", "step no", "step #") or c in ("", "-", "--", "n/a", "N/A"):
                        continue
                    texts.extend(p.strip() for p in c.split(" / ") if p.strip())
    for m in re.finditer(r"(?im)^\s*expected(?:\s+(?:result|output))?\s*:\s*(\S.*)$", chunk_text):
        texts.append(m.group(1).strip())
    return texts


def self_check(case: TestCase, chunk_text):
    """Problems the AI should fix itself (sent back to the AI as feedback)."""
    problems = []
    if not case.name:
        problems.append("The name is empty. Copy the test case title.")
    if not case.steps:
        problems.append("No steps were returned. Copy every step.")
    expected = count_steps_in_source(chunk_text)
    if expected and case.steps and expected != len(case.steps):
        problems.append(f"The text seems to contain {expected} steps but you returned {len(case.steps)}. "
                        "Return exactly one item per step.")
    # every piece of text must exist word-for-word in the document (no added or changed words)
    src = _src_variants(chunk_text)
    not_found = []
    for label, value in (("objective", case.objective), ("precondition", case.precondition)):
        if not in_source(value, src):
            not_found.append(label)
    for i, s in enumerate(case.steps, 1):
        for label, value in (("action", s.action), ("test data", s.test_data), ("expected result", s.expected_result)):
            if not in_source(value, src):
                not_found.append(f"step {i} {label}")
    if not_found:
        problems.append("This text is not word-for-word in the document: " + ", ".join(not_found) +
                        ". Copy it exactly as written, without adding or changing any words.")
    # nothing from the steps may be left out (e.g. an expected result left empty)
    got = normalize(" ".join(f"{s.action} {s.test_data} {s.expected_result}" for s in case.steps))
    left_out = [t for t in source_step_texts(chunk_text) if normalize(t) and normalize(t) not in got]
    if left_out:
        problems.append("This step text from the document is missing in your answer: " +
                        "; ".join(f'"{t[:80]}"' for t in left_out[:5]) +
                        ". Put it in the correct step and field (action, test_data or expected_result).")
    return problems


def extract_case(llm, chunk_text, context_text, document_name):
    """Run the AI on one test case with self-correction. Returns a TestCase."""
    t0 = time.time()
    user = f"Document context (header of the document):\n{context_text[:1500]}\n\nTest case text:\n<<<\n{chunk_text}\n>>>\nFill the JSON form for this test case."
    extra, best, best_problems, attempts = None, None, None, 0
    vague_ai = []
    for attempt in range(config.MAX_RETRIES + 1):
        attempts += 1
        data = llm.chat_json(SYSTEM_PROMPT, user, SCHEMA, extra_messages=extra)
        case = build_case(data, chunk_text, document_name)
        problems = self_check(case, chunk_text)
        if best is None or len(problems) < len(best_problems):
            best, best_problems = case, problems
            vague_ai = data.get("vague_step_numbers") or []
        if not problems:
            break
        extra = [{"role": "assistant", "content": _short_json(data)},
                 {"role": "user", "content": "Please correct your answer:\n- " + "\n- ".join(problems)}]
    case = best
    case.method, case.attempts, case.seconds = "ai", attempts, round(time.time() - t0, 2)
    for p in best_problems:
        case.issues.append(Issue("self_check", "warning", "AI self-check: " + p))
    # AI-flagged vague steps (kept only if the step is also short, to avoid false alarms)
    for n in vague_ai:
        try:
            s = case.steps[int(n) - 1]
        except (ValueError, IndexError):
            continue
        if is_vague(s) or (len(s.expected_result.split()) <= 2 and len(s.action.split()) <= 6):
            case.issues.append(Issue("vague_step", "warning", f"Step {n} is too vague to execute or verify.", int(n)))
    return case


def _short_json(data):
    import json
    return json.dumps(data, ensure_ascii=False)[:6000]
