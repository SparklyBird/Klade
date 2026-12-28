"""Neutral content model produced by the readers."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

_NAMES = (r"fig(?:ure|\.)?|picture|photo|image|chart|graph|diagram|map|exhibit|illustration|att(?:ēls|\.)|"
          r"diagramma|grafiks|karte|рис(?:унок|\.)?|график|диаграмма|фото|схема|карта")
CAPTION_RE = re.compile(rf"^\s*(?:(?:{_NAMES})\s*[\dIVX]+|\d+(?:\.\d+)*\.?\s*(?:{_NAMES})(?!\w))", re.I)
APPENDIX_RE = re.compile(r"^\s*(?:appendix|appendices|annex|pielikum|приложени|anhang|anlage|annexe|anexo)", re.I)
TABLE_RE = re.compile(r"^\s*(?:(?:table|tab\.|tabula|tabelle|tableau|tabla|таблица|табл\.)\s*[A-Z]?\.?\d+(?:\.\d+)*|\d+(?:\.\d+)*\.?\s*tabula(?!\w))[.:]?\s*", re.I)


STEP = 10_000                       # between the page numbers of two files


@dataclass
class Block:
    kind: str                       # heading | paragraph | bullet | table | image
    text: str = ""
    level: int = 1                  # heading level 1-3, or bullet depth 0-3
    rows: list = field(default_factory=list)
    image: Optional[bytes] = None
    image_ext: str = "png"
    caption: str = ""               # picture caption, verbatim
    page: Optional[int] = None
    notes: str = ""
    chart: str = ""                 # tables that were a chart: bar, line or pie. Series are rows
    end: Optional[int] = None       # the last page of a table that goes over several
    role: str = ""                  # of a spreadsheet: view = made for a slide, calculated = a sentence with sums, rows = a long list


@dataclass
class Document:
    title: str
    blocks: list
    kind: str = "text"              # pdf | docx | pptx | text | html
    n_pages: int = 0
    warnings: list = field(default_factory=list)
    cover: bool = False             # a presentation that starts with a title slide
    files: list = field(default_factory=list)       # names, when it was put together from several documents
    plan = None                     # the parts and lines of a circuit diagram, see readers/circuit.py
    read = None                     # a Word file as the converter sees it, with merged cells and totals. No field, so it is not kept

    @classmethod
    def together(cls, parts: list) -> "Document":
        """Several reports for one deck: [(name, Document)]. Page 3 of the second one gets the number 20003."""
        same = all(d.kind == "sheet" for _, d in parts)
        out = cls(parts[0][1].title, [], "sheet" if same else "text", sum(d.n_pages for _, d in parts), files=[name for name, _ in parts])
        for i, (name, d) in enumerate(parts, 1):
            if not same and not (d.blocks and d.blocks[0].kind == "heading" and d.blocks[0].text == d.title):
                out.blocks.append(Block("heading", d.title or name, 1))
            out.blocks += d.blocks
            for b in out.blocks[-len(d.blocks) - 1:]:
                if b.page is None or b.page < STEP:
                    b.page, b.end = i * STEP + (b.page or 0), b.end and i * STEP + b.end
            out.warnings += [f"{name}: {w}" for w in d.warnings]
        out.parts = parts
        return out

    parts = ()                                      # of together(). No field either

    def place(self, page: Optional[int]) -> dict:
        """The page as people know it, and in which file."""
        if not self.files or not page:
            return {"page": page}
        i, page = divmod(page, STEP)
        return {"page": page or None, "file": self.files[i - 1]} if 1 <= i <= len(self.files) else {"page": None}

    def text_lines(self):
        """(page, text) for every textual block. Tables are flattened row by row."""
        for b in self.blocks:
            if b.kind in ("heading", "paragraph", "bullet") and b.text:
                yield b.page, b.text
            elif b.kind == "table":
                for row in b.rows:
                    yield b.page, " | ".join(c for c in row if c)

    def plain_text(self) -> str:
        return "\n".join(t for _, t in self.text_lines())
