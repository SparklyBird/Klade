"""DOCX and PPTX readers."""
import re
from pathlib import Path

from docx import Document as DocxDocument
from docx.table import Table
from docx.text.paragraph import Paragraph
from lxml import etree
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from ..content import TABLE_RE, Block, Document
from ..util import clean_text, normalize_ooxml, safe_zip_check

_IMG_EXT = {"image/png": "png", "image/jpeg": "jpg", "image/gif": "gif", "image/bmp": "bmp", "image/tiff": "tiff"}


def _chart_kind(tag: str) -> str:
    name = tag.rsplit("}", 1)[-1].lower()
    return next((kind for part, kind in (("pie", "pie"), ("doughnut", "pie"), ("line", "line"), ("area", "line"), ("bar", "bar")) if part in name), "")


def _table_rows(rows):
    out = []
    for r in rows:
        seen, cells = set(), []
        for c in r.cells:
            if id(c._tc) in seen:
                continue
            seen.add(id(c._tc))
            cells.append(clean_text(c.text))
        if any(cells):
            out.append(cells)
    return out


def _chart_rows(xml: bytes):
    """A Word chart as a table: its cached categories and values."""
    root = etree.fromstring(xml, etree.XMLParser(resolve_entities=False, no_network=True))

    def pts(node, path):
        return {int(p.get("idx")): "".join(p.itertext()).strip()
                for p in node.xpath(path + "//*[local-name()='pt']")}
    cats, rows = {}, []
    for i, ser in enumerate(root.xpath("//*[local-name()='ser']"), 1):
        cats = cats or pts(ser, "./*[local-name()='cat']")
        name = "".join(ser.xpath("./*[local-name()='tx']//*[local-name()='v']/text()")) or f"Series {i}"
        vals = pts(ser, "./*[local-name()='val']")
        if vals:
            rows.append((name, vals))
    keys = sorted(set(cats) | {k for _, v in rows for k in v})
    if not rows or not keys:
        return []
    return [[""] + [cats.get(k, str(k + 1)) for k in keys]] + [[clean_text(n)] + [v.get(k, "") for k in keys] for n, v in rows]


def read_docx(path: Path, workdir: Path) -> Document:
    safe_zip_check(path)
    doc = DocxDocument(str(normalize_ooxml(path, workdir)))
    blocks, title = [], ""
    for child in doc.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "tbl":
            rows = _table_rows(Table(child, doc).rows)
            if rows:
                blocks.append(Block("table", rows=rows))
        elif tag == "p":
            p = Paragraph(child, doc)
            for rid in child.xpath(".//a:blip/@r:embed"):   # python-docx's xpath knows a:/r: prefixes
                part = doc.part.related_parts.get(rid)
                ext = _IMG_EXT.get(getattr(part, "content_type", ""), "")
                if ext:
                    blocks.append(Block("image", image=part.blob, image_ext=ext))
            for rid in child.xpath(".//*[local-name()='chart']/@r:id"):
                try:
                    rows = _chart_rows(doc.part.related_parts[rid].blob)
                    if rows:
                        xml = etree.fromstring(doc.part.related_parts[rid].blob, etree.XMLParser(resolve_entities=False, no_network=True))
                        kinds = [e.tag for e in xml.iter() if isinstance(e.tag, str) and e.tag.endswith("Chart")]
                        blocks.append(Block("table", rows=rows, chart=_chart_kind(kinds[0] if kinds else "")))
                except Exception:  # noqa: BLE001 - unusual chart types are skipped
                    pass
            text = clean_text(p.text)
            if not text:
                continue
            style = (p.style.name if p.style is not None else "").lower()
            m = re.match(r"heading\s*(\d)", style)
            if style == "title":
                title = title or text
                blocks.append(Block("heading", text, 1))
            elif m:
                blocks.append(Block("heading", text, min(int(m.group(1)), 3)))
            elif "list" in style or (child.pPr is not None and child.pPr.numPr is not None):
                lvl = 0
                if child.pPr is not None and child.pPr.numPr is not None and child.pPr.numPr.ilvl is not None:
                    lvl = min(int(child.pPr.numPr.ilvl.val), 3)
                blocks.append(Block("bullet", text, lvl))
            else:
                blocks.append(Block("paragraph", text))
    found, warnings, read = _bold_headings(path, blocks)
    title = found or title or next((b.text for b in blocks if b.kind == "heading" and b.level == 1), "") or Path(path).stem
    made = Document(title=title, blocks=blocks, kind="docx", warnings=warnings)
    made.read = read
    return made


def _bold_headings(path: Path, blocks: list) -> tuple:
    """Many reports have bold lines where headings should be, and nothing says so in the file. The converter knows how to tell
    them apart. Without them all tables seem to belong to one chapter. Returns the title from the cover page, and totals that do not add up."""
    from ..convert import pieces                                # only here, the converter needs more time to load
    from ..convert.suit import Read, problems
    text = [b for b in blocks if b.kind in ("paragraph", "bullet", "heading")]
    if not any(b.kind == "table" for b in blocks) and len(text) < 15:
        return "", [], None
    try:
        content = pieces.read(path, ".docx", path.parent)
        read = Read.of(content)
        found, wrong = read.tables, problems(read)
    except Exception:  # noqa: BLE001 - then the text goes on without them
        return "", [], None
    many = "One total in the report does" if len(wrong) == 1 else f"{len(wrong)} totals in the report do"
    warnings = [f"{many} not add up. Check before you present: " + "; ".join(wrong[:4])] if wrong else []

    def key(t):
        return " ".join(t.split()).strip(" :").lower()
    names = {key(content.pieces[t.caption].text): 3 for t in found if t.caption >= 0 and not TABLE_RE.match(content.pieces[t.caption].text)}
    heads = {**names, **{key(p.text): min(max(p.level, 1), 3) for p in content.pieces if p.kind in ("heading", "title") and len(p.text) <= 200}}
    styled = sum(b.kind == "heading" for b in text)
    if len(text) < 15 or len(heads) < 4 or 3 * styled >= len(heads):
        return "", warnings, read
    for i in range(len(blocks) - 1, 0, -1):                     # a heading over two lines
        a, b = blocks[i - 1], blocks[i]
        if a.kind == b.kind == "paragraph" and key(a.text) not in heads and key(both := f"{a.text} {b.text}") in heads:
            blocks[i - 1:i + 1] = [Block("paragraph", both)]
    out = []
    for b in blocks:
        if b.kind == "table" and all(len(r) == 1 for r in b.rows) and any(len(r[0]) > 80 for r in b.rows):       # a frame around text
            parts = [Block("paragraph", line) for r in b.rows for t in r[0].split("\n") if (line := t.strip())]
        else:
            parts = [b]
        for p in parts:
            if p.kind in ("paragraph", "bullet") and key(p.text) in heads:
                p = Block("heading", p.text.strip(" :"), heads[key(p.text)])
            elif p.kind == "table" and out and out[-1].kind == "heading" and key(out[-1].text) in names:
                p.caption = re.sub(r"^\d{1,2}(?:\.\d{1,2})*\.?\s+", "", out[-1].text)
            out.append(p)
    blocks[:] = out
    return content.title, warnings, read


def _shape_blocks(shape, blocks, title_shape):
    if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
        for s in shape.shapes:
            _shape_blocks(s, blocks, title_shape)
        return
    if shape.has_text_frame and (title_shape is None or shape._element is not title_shape._element):
        for para in shape.text_frame.paragraphs:
            t = clean_text("".join(r.text for r in para.runs))
            if t:
                blocks.append(Block("bullet", t, min(para.level, 3)))
    if getattr(shape, "has_table", False) and shape.has_table:
        rows = [[clean_text(c.text) for c in r.cells] for r in shape.table.rows]
        rows = [r for r in rows if any(r)]
        if rows:
            blocks.append(Block("table", rows=rows))
    if getattr(shape, "has_chart", False) and shape.has_chart:
        try:
            plot = shape.chart.plots[0]
            cats = [str(c) for c in plot.categories]
            rows = [[""] + cats] + [[s.name] + [("" if v is None else f"{v:.10g}") for v in s.values]
                                    for s in plot.series]
            blocks.append(Block("table", rows=rows, chart=_chart_kind(plot._element.tag)))
        except Exception:
            pass
    if shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
        try:
            ext = _IMG_EXT.get(shape.image.content_type)
            if ext:
                blocks.append(Block("image", image=shape.image.blob, image_ext=ext))
        except Exception:
            pass


def read_pptx(path: Path, workdir: Path) -> Document:
    safe_zip_check(path)
    prs = Presentation(str(normalize_ooxml(path, workdir)))
    blocks, first_title = [], ""
    for i, slide in enumerate(prs.slides, start=1):
        ts = slide.shapes.title
        title = clean_text(ts.text_frame.text) if ts is not None and ts.has_text_frame else ""
        notes = ""
        if slide.has_notes_slide:
            notes = clean_text(slide.notes_slide.notes_text_frame.text or "")
        title = title or f"Slide {i}"
        first_title = first_title or title
        blocks.append(Block("heading", title, 1, page=i, notes=notes))
        start = len(blocks)
        for shape in sorted(slide.shapes, key=lambda s: (s.top or 0, s.left or 0)):
            _shape_blocks(shape, blocks, ts)
        for b in blocks[start:]:
            b.page = i
    kinds = {str(p.placeholder_format.type).split(" ")[0] for s in list(prs.slides)[:1] for p in s.placeholders}
    return Document(title=first_title or Path(path).stem, blocks=blocks, kind="pptx", n_pages=len(prs.slides),
                    cover=bool(kinds & {"CENTER_TITLE", "SUBTITLE"}))
