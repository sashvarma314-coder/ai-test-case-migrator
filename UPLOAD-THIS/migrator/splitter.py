"""
Split a document into one text chunk per test case.

Works for any layout: a new test case starts at a heading or a bold line that
looks like a test case title (has a test key such as ORN-1234, or starts with
"Test Case" / "TC"). If nothing is found, the AI is asked to find the starts.
"""
import re
from dataclasses import dataclass
from typing import List

from .docx_reader import Block, block_to_text

KEY_RE = re.compile(r"\b[A-Z][A-Z0-9]{1,9}-\d+\b")
# "Test Case: ...", "TC 12 ...", "Test 4: ..." - but not section labels such as "Test Steps"
TITLE_RE = re.compile(r"^\s*(test\s*case|tc)\b|^\s*test\s*(id|no\.?|#)?\s*[:#\-]?\s*\d", re.I)
SECTION_LABELS = {"description", "pre-conditions", "preconditions", "pre-condition", "precondition",
                  "test steps", "steps", "expected results", "expected result", "objective", "setup",
                  "test data", "notes", "test script"}


@dataclass
class Chunk:
    index: int
    text: str
    title: str


def _is_title_block(b: Block) -> bool:
    if b.kind != "para":
        return False
    if b.style == "Title":
        return False
    looks_like_title = b.style.startswith("Heading") or b.bold
    if not looks_like_title:
        return False
    if b.text.strip().rstrip(":").lower() in SECTION_LABELS:
        return False
    return bool(KEY_RE.search(b.text) or TITLE_RE.match(b.text))


def split_blocks(blocks: List[Block]):
    """Return (document_context_text, [Chunk]) using heading/bold title rules."""
    starts = [i for i, b in enumerate(blocks) if _is_title_block(b)]
    if not starts:
        return "\n".join(block_to_text(b) for b in blocks[:8]), []
    preamble = "\n".join(block_to_text(b) for b in blocks[:starts[0]])
    chunks = []
    for n, s in enumerate(starts):
        e = starts[n + 1] if n + 1 < len(starts) else len(blocks)
        text = "\n".join(t for t in (block_to_text(b) for b in blocks[s:e]) if t)
        chunks.append(Chunk(index=n, text=text, title=blocks[s].text))
    return preamble, chunks


def split_with_ai(blocks: List[Block], llm):
    """Fallback: ask the AI which lines start a new test case."""
    lines = []
    for b in blocks:
        lines.extend(block_to_text(b).split("\n"))
    numbered = "\n".join(f"{i + 1}: {l}" for i, l in enumerate(lines))
    schema = {"type": "object", "properties": {"start_lines": {"type": "array", "items": {"type": "integer"}}},
              "required": ["start_lines"]}
    data = llm.chat_json(
        "You find where each test case starts in a numbered document. Return the line number "
        "of the title line of every test case, in order. Return JSON only.",
        numbered, schema)
    starts = sorted({int(x) - 1 for x in data.get("start_lines", []) if 0 < int(x) <= len(lines)})
    if not starts:
        return "", [Chunk(0, "\n".join(lines), lines[0] if lines else "")]
    chunks = []
    for n, s in enumerate(starts):
        e = starts[n + 1] if n + 1 < len(starts) else len(lines)
        chunks.append(Chunk(n, "\n".join(lines[s:e]), lines[s]))
    return "\n".join(lines[:starts[0]]), chunks
