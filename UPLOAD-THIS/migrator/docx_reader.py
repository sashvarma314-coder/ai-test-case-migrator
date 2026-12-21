"""
Read a Word (.docx) file into an ordered list of blocks (paragraphs and tables),
and turn blocks into plain text that the AI can read.
"""
import re
from dataclasses import dataclass, field
from typing import List

from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph


@dataclass
class Block:
    kind: str                     # "para" | "table"
    text: str = ""                # paragraph text
    style: str = ""               # paragraph style name, e.g. "Heading 2"
    bold: bool = False            # whole paragraph is bold
    rows: List[List[str]] = field(default_factory=list)   # table cells


def _cell_text(cell):
    lines = [p.text for p in cell.paragraphs]
    for t in cell.tables:  # nested tables
        for row in t.rows:
            lines.append(" | ".join(c.text for c in row.cells))
    return "\n".join(lines).strip()


def _table_rows(table):
    rows = []
    for row in table.rows:
        seen, cells = set(), []
        for c in row.cells:            # merged cells repeat - keep each once
            if id(c._tc) in seen:
                continue
            seen.add(id(c._tc))
            cells.append(_cell_text(c))
        rows.append(cells)
    return rows


def read_docx(path) -> List[Block]:
    doc = Document(str(path))
    blocks = []
    for child in doc.element.body.iterchildren():
        tag = child.tag.split("}")[-1]
        if tag == "p":
            p = Paragraph(child, doc)
            text = p.text.strip()
            if not text:
                continue
            runs = [r for r in p.runs if r.text.strip()]
            bold = bool(runs) and all(r.bold for r in runs)
            blocks.append(Block("para", text=text, style=p.style.name if p.style is not None else "", bold=bold))
        elif tag == "tbl":
            blocks.append(Block("table", rows=_table_rows(Table(child, doc))))
    return blocks


def block_to_text(b: Block) -> str:
    if b.kind == "para":
        if b.style.startswith("Heading") or b.style == "Title":
            return f"## {b.text}"
        return f"**{b.text}**" if b.bold else b.text
    rows = [r for r in b.rows if any(c.strip() for c in r)]
    if not rows:
        return ""
    if all(len(r) == 2 for r in rows):          # key / value table
        out = []
        for k, v in rows:
            if "\n" in v:
                out.append(f"{k}:\n" + "\n".join("    " + line for line in v.split("\n")))
            else:
                out.append(f"{k}: {v}")
        return "\n".join(out)
    out = []
    for i, r in enumerate(rows):
        out.append("| " + " | ".join(c.replace("\n", " / ") for c in r) + " |")
        if i == 0:
            out.append("|" + "---|" * len(r))
    return "\n".join(out)


def blocks_to_text(blocks: List[Block]) -> str:
    return "\n".join(t for t in (block_to_text(b) for b in blocks) if t)


def normalize(s: str) -> str:
    s = (s or "").lower().replace("–", "-").replace("—", "-").replace("’", "'")
    s = re.sub(r"\s+", " ", s).strip()
    return s.rstrip(".")
