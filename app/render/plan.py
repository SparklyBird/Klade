"""Output-neutral description of the result. Both the PPTX and DOCX writers consume this."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from ..content import TABLE_RE, Document

# Arrangements the user can choose. The first ones are for statements alone, the others for a picture, chart or table with statements.
FORMS = {"cards": "Cards", "rows": "Rows", "columns": "Two columns", "figures": "Big numbers", "keys": "Numbers with change", "lines": "Numbers in rows", "list": "Plain list",
         "right": "Text left", "left": "Text right", "big": "Larger picture", "below": "Text below"}
MOST_ROWS = 81                      # of a long list, when a spreadsheet is only put into another look


@dataclass
class Item:
    kind: str                       # bullet | para | table | chart | image
    text: str = ""
    level: int = 0
    rows: list = field(default_factory=list)
    header: bool = True             # the first row names the columns
    strong: list = field(default_factory=list)      # first cells of rows in bold, like the totals
    chart: Optional[dict] = None    # {"type", "title", "categories", "series": [{"name", "values"}]}
    image: Optional[bytes] = None
    image_ext: str = "png"          # for an image, text is its caption


@dataclass
class Section:
    title: str
    level: int = 1                  # 1-3 (heading depth)
    items: list = field(default_factory=list)
    notes: str = ""                 # only set when a restyled deck already had notes
    picture: Optional[Item] = None  # shown beside the text
    sources: list = field(default_factory=list)   # [{text, quote, page}] for the app, never written to the file
    form: str = ""                  # how it is arranged, see FORMS. "" lets the app choose


@dataclass
class Plan:
    title: str
    subtitle: str = ""
    sections: list = field(default_factory=list)
    notes: str = ""                 # of the title slide, only when a restyled deck had them
    mood: str = ""                  # picks a built-in design when no example deck is given
    logo: Optional[bytes] = None    # a small picture for a corner of every slide


def _chart(b):
    """A chart of the source stays a chart. None when its numbers cannot be read."""
    try:
        series = [{"name": r[0], "values": [float(v) if v else None for v in r[1:]]} for r in b.rows[1:]]
    except ValueError:
        return None
    if b.chart == "pie" and (len(series) != 1 or any((v or 0) < 0 for v in series[0]["values"])):
        return None
    return {"type": b.chart, "title": "", "unit": "", "categories": b.rows[0][1:], "series": series}


def _with_captions(blocks) -> list:
    """Captions move to their pictures, otherwise "Figure 3" would get a slide of its own."""
    from ..summarize.pictures import caption_blocks
    found = caption_blocks(blocks)
    for i, j in found.items():
        blocks[i].caption = blocks[j].text
    return [b for j, b in enumerate(blocks) if j not in found.values()]


def blocks_to_plan(doc: Document) -> Plan:
    """Verbatim conversion used by the 'restyle' mode (no AI involved)."""
    sections, cur, blocks = [], None, list(doc.blocks)
    if doc.kind == "sheet":                              # only what stands in the file, without the sums Klade made
        blocks = [b for i, b in enumerate(blocks) if b.role not in ("calculated", "view") and not (i + 1 < len(blocks) and blocks[i + 1].kind == "table" and TABLE_RE.match(b.text))]
        blocks = [b for i, b in enumerate(blocks) if not (b.kind == "heading" and b.level > 1 and (i + 1 == len(blocks) or blocks[i + 1].kind == "heading" or blocks[i + 1].role == "rows"))]
        for b in blocks:
            if len(b.rows) > MOST_ROWS:
                doc.warnings.append(f"A long list was cut to its first {MOST_ROWS - 1} rows.")
                b.rows = b.rows[:MOST_ROWS]
    for b in _with_captions(blocks):
        if b.kind == "heading":
            cur = Section(b.text, min(max(b.level, 1), 3), notes=b.notes)
            sections.append(cur)
            continue
        if cur is None:
            cur = Section(doc.title, 1)
            sections.append(cur)
        if b.kind == "bullet":
            cur.items.append(Item("bullet", b.text, b.level))
        elif b.kind == "paragraph":
            cur.items.append(Item("para", b.text))
        elif b.kind == "table":
            chart = _chart(b) if b.chart else None
            cur.items.append(Item("chart", chart=chart) if chart else Item("table", rows=b.rows))
        elif b.kind == "image" and b.image:
            cur.items.append(Item("image", b.caption, image=b.image, image_ext=b.image_ext))
    # A leading heading identical to the document title would duplicate the title slide/page.
    subtitle = notes = ""
    if sections and sections[0].title.strip() == doc.title.strip():
        first = sections[0]
        words = {"bullet", "para"} if doc.cover else {"para"}
        if len(first.items) <= 2 and all(i.kind in words and len(i.text) <= 120 for i in first.items):   # a title page
            subtitle, notes = "\n".join(i.text for i in first.items), first.notes
            sections.pop(0)
    return Plan(title=doc.title, subtitle=subtitle, sections=sections, notes=notes)
