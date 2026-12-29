import atexit
import os
import re
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

import pytest
from docx import Document as Docx
from docx.shared import Pt, RGBColor
from pptx import Presentation
from pptx.dml.color import RGBColor as PRGB

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
HERE = tempfile.mkdtemp(prefix="klade_test_")                              # everything the tests leave behind, gone at the end
atexit.register(shutil.rmtree, HERE, ignore_errors=True)
tempfile.tempdir = HERE
os.environ.update({k: HERE for k in ("TMP", "TEMP", "TMPDIR")})
os.environ["KLADE_HOME"] = tempfile.mkdtemp(prefix="klade_home_")         # never the real settings and presentations
os.environ["KLADE_RATES"] = "off"                                          # the built-in rates, whatever the internet says today

from app.llm.base import LLM  # noqa: E402
from prints import Print  # noqa: E402

TITLE = "Annual Report 2025"
FACTS = [
    "Revenue grew 12.4% to 48.2 million euros in 2025, driven by strong demand in the Baltic region.",
    "Customer satisfaction reached 91% in the annual survey.",
    "Operating costs increased by 5.1% because of higher logistics prices.",
    "The board expects revenue growth of 8% to 10% in 2026.",
]
TABLE = [["Quarter", "Revenue (EUR m)"], ["Q1", "10.1"], ["Q2", "11.5"], ["Q3", "12.9"], ["Q4", "13.7"]]


class FakeLLM(LLM):
    """Deterministic stand-in: extracts real sentences, plus two deliberately bad points."""
    name = "fake"
    context_tokens = 200_000

    def __init__(self):
        self.calls = []

    def complete_json(self, system, user, max_tokens=4096, schema=None):
        self.calls.append("map" if "EXCERPT:" in user else "reduce")
        if "EXCERPT:" in user:
            excerpt = user.split("EXCERPT:", 1)[1]
            points, figures = [], []
            for line in excerpt.splitlines():
                line = line.lstrip("- ").strip()
                if re.match(r"^(\[p\.\d+\]|#)", line) or len(line.split()) < 7:
                    if re.fullmatch(r"Q\d \| [\d.]+", line):
                        q, v = [x.strip() for x in line.split("|")]
                        figures.append({"label": "Revenue", "category": q, "value": v, "unit": "EUR m", "quote": line})
                    continue
                points.append({"text": line, "quote": line, "topic": "Results"})
            if points:
                points.append({"text": "Profit margin reached 33.3% in the fourth quarter.",
                               "quote": "Profit margin reached 33.3% in the fourth quarter.", "topic": "Fake"})
                points.append({"text": "Revenue grew 15% to 48.2 million euros.",
                               "quote": "Revenue grew 12.4% to 48.2 million euros in 2025", "topic": "Wrong number"})
            return {"points": points, "figures": figures}
        pids = re.findall(r"^(p\d+) ", user.split("POINTS:")[1].split("FIGURES:")[0], re.M)
        fids = re.findall(r"^(f\d+) ", user.split("FIGURES:")[1], re.M)
        slides = [{"title": f"Findings {i // 2 + 1}", "type": "bullets", "point_ids": pids[i:i + 2]}
                  for i in range(0, len(pids), 2)]
        if fids:
            slides.append({"title": "Revenue by quarter", "type": "chart", "chart_type": "bar", "figure_ids": fids})
        return {"deck_title": TITLE, "deck_subtitle": "Board summary", "slides": slides}


@pytest.fixture
def fake_llm():
    return FakeLLM()


@pytest.fixture
def sample_docx(tmp_path) -> Path:
    d = Docx()
    d.add_paragraph(TITLE, style="Title")
    d.add_heading("Executive Summary", 1)
    d.add_paragraph(FACTS[0])
    d.add_paragraph(FACTS[1], style="List Bullet")
    d.add_heading("Financial Results", 1)
    t = d.add_table(rows=len(TABLE), cols=2)
    for r, row in enumerate(TABLE):
        for c, v in enumerate(row):
            t.cell(r, c).text = v
    d.add_paragraph(FACTS[2])
    d.add_heading("Outlook", 1)
    d.add_paragraph(FACTS[3])
    p = tmp_path / "report.docx"
    d.save(p)
    return p


@pytest.fixture
def sample_pdf(tmp_path) -> Path:
    doc = Print()
    def page(n, blocks, table=None):
        pg = doc.page()
        for (y, text, size, font) in blocks:
            pg.flow((72, y, 523, y + 90), text, size=size, font=font)
        if table:
            x0, y0, cw, rh = 72, 300, 150, 24
            for r, row in enumerate(table):
                for c, v in enumerate(row):
                    rect = (x0 + c * cw, y0 + r * rh, x0 + (c + 1) * cw, y0 + (r + 1) * rh)
                    pg.box(rect, line=0.8)
                    pg.flow((rect[0] + 4, rect[1] + 4, *rect[2:]), v, size=10, font="Helvetica")
        pg.write((72, 810), f"Confidential - Page {n}", size=8)
    page(1, [(80, TITLE, 24, "Helvetica-Bold"), (130, "Executive Summary", 16, "Helvetica-Bold"), (170, FACTS[0], 11, "Helvetica"),
             (230, "- " + FACTS[1], 11, "Helvetica")])
    page(2, [(80, "Financial Results", 16, "Helvetica-Bold"), (150, FACTS[2], 11, "Helvetica")], table=TABLE)
    page(3, [(80, "Outlook", 16, "Helvetica-Bold"), (120, FACTS[3], 11, "Helvetica")])
    p = tmp_path / "report.pdf"
    doc.save(p)
    return p


@pytest.fixture
def sample_pptx(tmp_path) -> Path:
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[1])
    s.shapes.title.text = "Quarterly Update"
    tf = s.placeholders[1].text_frame
    tf.text = "Revenue is up"
    p = tf.add_paragraph(); p.text = "Baltic demand is strong"; p.level = 1
    s.notes_slide.notes_text_frame.text = "Mention the Baltic launch."
    s2 = prs.slides.add_slide(prs.slide_layouts[5])
    s2.shapes.title.text = "Numbers"
    tbl = s2.shapes.add_table(3, 2, 914400, 1800000, 6000000, 1200000).table
    for r, row in enumerate([["Metric", "Value"], ["Revenue", "48.2"], ["Costs", "31.0"]]):
        for c, v in enumerate(row):
            tbl.cell(r, c).text = v
    p = tmp_path / "source.pptx"
    prs.save(p)
    return p


@pytest.fixture
def template_pptx(tmp_path) -> Path:
    prs = Presentation()
    prs.slide_layouts[1].name = "Corporate Content"
    prs.slide_master.background.fill.solid()
    prs.slide_master.background.fill.fore_color.rgb = PRGB(0x12, 0x3B, 0x2E)
    s = prs.slides.add_slide(prs.slide_layouts[1])      # a throwaway slide that must disappear
    s.shapes.title.text = "TEMPLATE SLIDE"
    p = tmp_path / "template.pptx"
    prs.save(p)
    return p


@pytest.fixture
def template_potx(template_pptx, tmp_path) -> Path:
    out = tmp_path / "template.potx"
    with zipfile.ZipFile(template_pptx) as zin, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "[Content_Types].xml":
                data = data.replace(b"presentationml.presentation.main+xml", b"presentationml.template.main+xml")
            zout.writestr(item, data)
    return out


@pytest.fixture
def template_docx(tmp_path) -> Path:
    d = Docx()
    d.styles["Heading 1"].font.name = "Georgia"
    d.styles["Heading 1"].font.color.rgb = RGBColor(0xC0, 0x00, 0x00)
    d.styles["Normal"].font.size = Pt(10)
    d.sections[0].header.paragraphs[0].text = "ACME Confidential"
    d.add_paragraph("TEMPLATE BODY TEXT")
    p = tmp_path / "template.docx"
    d.save(p)
    return p
