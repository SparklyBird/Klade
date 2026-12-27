"""Writes a Plan into a .docx. With a style file its styles, page setup, headers/footers and theme are
kept (only its body text is discarded); without one the python-docx defaults are used."""
import io
import re
from pathlib import Path
from typing import Optional

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Emu, Inches, Pt

from ..util import UserError
from .plan import Plan


def _clean(s) -> str:
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", s or "")


class DocWriter:
    def __init__(self, template: Optional[Path]):
        self.warnings = []
        try:
            self.doc = Document(str(template)) if template else Document()
        except Exception as e:
            raise UserError("Could not open the style file as a Word document.") from e
        if template:
            body = self.doc.element.body
            for child in list(body):
                if child.tag != qn("w:sectPr"):
                    body.remove(child)
        self.styles = {s.name.lower(): s.name for s in self.doc.styles if s.name}
        sec = self.doc.sections[-1]
        try:
            self.avail = int(sec.page_width - sec.left_margin - sec.right_margin)
        except Exception:
            self.avail = int(Inches(6.5))

    def _style(self, *names):
        return next((self.styles[n.lower()] for n in names if n.lower() in self.styles), None)

    def _para(self, text, style_names, **fmt):
        style = self._style(*style_names)
        p = self.doc.add_paragraph(style=style)
        if text:
            p.add_run(_clean(text))
        return p, style

    def heading(self, text, level):
        self._para(text, (f"Heading {min(level, 3)}", "Heading 1"))

    def bullet(self, text, level):
        names = {0: ("List Bullet",), 1: ("List Bullet 2", "List Bullet"), 2: ("List Bullet 3", "List Bullet")}
        p, style = self._para("", names.get(min(level, 2)))
        if style is None:  # template has no list style: draw the bullet by hand
            p.paragraph_format.left_indent = Inches(0.3 + 0.25 * level)
            p.paragraph_format.first_line_indent = Inches(-0.2)
            text = "• " + text
        elif level > 2:
            p.paragraph_format.left_indent = Inches(0.25 * (level + 1))
        p.add_run(_clean(text))

    def para(self, text):
        self._para(text, ("Normal",))

    def note(self, text):
        for line in text.split("\n"):
            if line.strip():
                p, _ = self._para("", ("Normal",))
                r = p.add_run(_clean(line)); r.italic = True; r.font.size = Pt(9)

    def table(self, rows, header=True):
        ncols = max(len(r) for r in rows)
        rows = [(r + [""] * ncols)[:ncols] for r in rows]
        tbl = self.doc.add_table(rows=len(rows), cols=ncols)
        style = self._style("Table Grid")
        if style:
            tbl.style = style
        else:
            borders = OxmlElement("w:tblBorders")
            for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
                e = OxmlElement(f"w:{edge}")
                e.set(qn("w:val"), "single"); e.set(qn("w:sz"), "4"); e.set(qn("w:color"), "999999")
                borders.append(e)
            tbl._tbl.tblPr.append(borders)
        weights = [min(40, max(6, max(len(r[c]) for r in rows))) for c in range(ncols)]
        pt = 10 if ncols <= 6 else 8
        for ri, row in enumerate(rows):
            if ri == 0 and header:
                trPr = tbl.rows[0]._tr.get_or_add_trPr()
                trPr.append(OxmlElement("w:tblHeader"))
            for ci, text in enumerate(row):
                cell = tbl.cell(ri, ci)
                cell.width = Emu(int(self.avail * weights[ci] / sum(weights)))
                cell.text = ""
                r = cell.paragraphs[0].add_run(_clean(text))
                r.font.size = Pt(pt); r.bold = ri == 0 and header
                if ri == 0 and header:
                    shd = OxmlElement("w:shd")
                    shd.set(qn("w:val"), "clear"); shd.set(qn("w:color"), "auto"); shd.set(qn("w:fill"), "E7ECF3")
                    cell._tc.get_or_add_tcPr().append(shd)
        self.doc.add_paragraph()

    def chart(self, spec):
        rows = [[""] + [str(c) for c in spec["categories"]]]
        for s in spec["series"]:
            rows.append([s["name"]] + ["" if v is None else f"{v:g}" for v in s["values"]])
        if "chart" not in " ".join(self.warnings):
            self.warnings.append("Charts are written as data tables in Word output.")
        self.table(rows)

    def image(self, item):
        try:
            self.doc.add_picture(io.BytesIO(item.image), width=Emu(int(self.avail * 0.8)))
            if item.text:
                self._para(item.text, ("Caption", "Normal"))
        except Exception:
            self.warnings.append("An embedded image could not be inserted and was skipped.")


def build_docx(plan: Plan, template: Optional[Path], out: Path) -> dict:
    w = DocWriter(template)
    w._para(plan.title, ("Title", "Heading 1"))
    if plan.subtitle:
        w._para(plan.subtitle, ("Subtitle", "Normal"))
    for sec in plan.sections:
        w.heading(sec.title, sec.level)
        for it in sec.items:
            if it.kind == "bullet":
                w.bullet(it.text, it.level)
            elif it.kind == "para":
                w.para(it.text)
            elif it.kind == "table" and it.rows:
                w.table(it.rows, it.header)
            elif it.kind == "chart" and it.chart:
                w.chart(it.chart)
            elif it.kind == "image" and it.image:
                w.image(it)
        if sec.picture:
            w.image(sec.picture)
        if sec.notes:
            w.note(sec.notes)
    w.doc.save(str(out))
    return {"warnings": w.warnings}
