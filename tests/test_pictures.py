"""Pictures and charts: only originals from the report, placed next to the facts they belong to."""
import io

import pytest
from docx import Document as Docx
from PIL import Image, ImageDraw
from pptx import Presentation

from app.content import CAPTION_RE, Block, Document
from app.models import JobOptions
from app.readers import read_document
from app.render import build_docx, build_pptx
from app.summarize import pictures, summarize
from app.summarize.pipeline import Figure, _chart_or_table
from prints import Print
from conftest import FACTS, FakeLLM


def png(color="navy", size=(640, 400)):
    im = Image.new("RGB", size, "white")
    ImageDraw.Draw(im).rectangle([size[0] // 4, size[1] // 4, size[0] // 2, size[1] - 10], fill=color)
    b = io.BytesIO(); im.save(b, "PNG")
    return b.getvalue()


def run(doc, llm=None, **opts):
    return summarize(doc, llm or FakeLLM(), JobOptions(**opts), lambda *a: None, lambda: False)


def report(*extra):
    return Document("Annual Report", [Block("heading", "Results", 1, page=1), Block("paragraph", FACTS[0], page=1),
                                      Block("heading", "Costs", 1, page=2), Block("paragraph", FACTS[2], page=2), *extra])


@pytest.mark.parametrize("text,ok", [("Figure 3: Revenue by region", True), ("Fig. 2 Sales", True), ("3. attēls. Peļņa", True),
                                     ("Attēls 4", True), ("Рис. 5. Выручка", True), ("Mapping 12 sites", False),
                                     ("Revenue grew 12%", False), ("Figures were strong", False)])
def test_caption_pattern(text, ok):
    assert bool(CAPTION_RE.match(text)) is ok


def test_icons_logos_and_blank_images_are_ignored():
    logo, blank = png("red"), io.BytesIO()
    Image.new("RGB", (600, 400), "white").save(blank, "PNG")
    blocks = [Block("image", image=logo, page=1), Block("image", image=logo, page=2),
              Block("image", image=png(size=(40, 40))), Block("image", image=blank.getvalue()),
              Block("image", image=b"broken"), Block("image", image=png("green")), Block("paragraph", "Figure 1: Sales")]
    got = pictures.collect(Document("t", blocks))
    assert len(got) == 1 and got[0].caption == "Figure 1: Sales"


class PicksPicture(FakeLLM):
    def complete_json(self, system, user, *a, **k):
        d = super().complete_json(system, user, *a, **k)
        if "slides" in d:
            assert "i1 [p.2]" in user.split("PICTURES AND TABLES")[1]
            d["slides"][-1]["picture_id"] = "I1"
            d["slides"][0]["picture_id"] = "i99"          # made-up id
        return d


def test_model_choice_and_unknown_ids():
    data = png()
    plan, stats, _ = run(report(Block("image", image=data, page=2), Block("paragraph", FACTS[3], page=3)), PicksPicture())
    assert [s.picture.image for s in plan.sections if s.picture] == [data] and stats["pictures"] == 1


def test_captioned_figure_is_used_even_if_the_model_forgets(tmp_path):
    doc = report(Block("image", image=png(), page=2), Block("paragraph", "Figure 1: Cost split", page=2))
    plan, *_ = run(doc)
    sec = next(s for s in plan.sections if s.picture)
    assert sec.picture.text == "Figure 1: Cost split" and any("5.1%" in i.text for i in sec.items)
    out = tmp_path / "o.pptx"; build_pptx(plan, None, out)
    prs = Presentation(out)
    slide = next(s for s in prs.slides if any(sh.shape_type == 13 for sh in s.shapes))
    pic = next(sh for sh in slide.shapes if sh.shape_type == 13)
    text = next(sh for sh in slide.shapes if sh.has_text_frame and "5.1%" in sh.text_frame.text)
    assert text.left + text.width <= pic.left and abs(pic.width / pic.height - 1.6) < 0.02
    assert pic.left + pic.width <= prs.slide_width and pic.top + pic.height <= prs.slide_height
    build_docx(plan, None, tmp_path / "o.docx")
    d = Docx(tmp_path / "o.docx")
    assert len(d.inline_shapes) == 1 and any(p.text == "Figure 1: Cost split" for p in d.paragraphs)
    assert not any(s.picture for s in run(doc, pictures=False)[0].sections)


class WrongTitles(FakeLLM):
    def complete_json(self, *a, **k):
        d = super().complete_json(*a, **k)
        if "slides" in d:
            d["deck_title"], d["deck_subtitle"] = "Growth of 77% in 2031", "Results 2025"
            for s in d["slides"]:
                s["title"] = "Profit up 77%"
        return d


def test_numbers_in_titles_are_checked():
    plan, *_ = run(report(), WrongTitles())
    assert plan.title == "Annual Report" and plan.subtitle == "Results 2025"
    assert "77" not in " ".join(s.title for s in plan.sections)


def test_charts_never_invent_values():
    def f(label, cat, val, unit="EUR m"):
        return Figure("", label, cat, val, unit, "", 1)
    gap = _chart_or_table("t", [f("A", "2023", "1"), f("A", "2024", "2"), f("B", "2023", "3"), f("B", "2024", "4"),
                                f("A", "2025", "5")], "bar")
    assert gap.chart["series"][1]["values"] == [3.0, 4.0, None]                       # missing stays missing
    assert _chart_or_table("t", [f("A", "", "1"), f("B", "", "2", "%")], "bar").kind == "table"      # mixed units
    assert _chart_or_table("t", [f("A", "", "1"), f("A", "", "2"), f("B", "", "3")], "bar").kind == "table"  # conflict


def test_pdf_pictures_photo_and_vector_chart(tmp_path):
    pdf = Print()
    p = pdf.page()
    p.write((72, 80), "Results", size=20); p.write((72, 110), FACTS[2], size=9)
    p.picture((72, 130, 372, 317), png())
    p.write((72, 335), "Figure 1: Photo of the site", size=9)
    for i, h in enumerate((60, 110, 90, 140)):
        p.box((110 + i * 60, 560 - h, 150 + i * 60, 560), fill=(0.1, 0.3, 0.6))
    p.line((100, 410), (100, 560)); p.line((100, 560), (360, 560))
    p.write((112, 575), "Q1", size=8)
    p.write((72, 600), "Figure 2: Revenue by quarter", size=9)
    q = pdf.page(); q.write((72, 80), FACTS[0], size=9)
    for i in range(6):
        q.box((100, 200 + 40 * i, 400, 220 + 40 * i), fill=(0.9, 0.9, 0.9))      # decoration, no caption
    f = tmp_path / "r.pdf"; pdf.save(f)
    doc = read_document(f, ".pdf", tmp_path)
    got = pictures.collect(doc)
    assert [(g.caption, g.page) for g in got] == [("Figure 1: Photo of the site", 1), ("Figure 2: Revenue by quarter", 1)]
    assert "Q1" not in [b.text for b in doc.blocks]                                    # axis label belongs to the chart
    w, h = Image.open(io.BytesIO(got[1].data)).size
    assert w > h * 1.1 and any("5.1%" in b.text for b in doc.blocks)


def test_text_next_to_a_vector_chart_is_not_swallowed(tmp_path):
    pdf = Print(); p = pdf.page()
    p.write((60, 200), "The road freight division contributed 31.7 million euros in total.", size=10)
    p.box((60, 215, 400, 400), fill=(1, 1, 1))              # chart background
    for i in range(4):
        p.box((100 + 70 * i, 380 - 40 * i, 140 + 70 * i, 380), fill=(0.2, 0.4, 0.7))
    p.write((105, 392), "Road", size=8)
    p.write((60, 415), "Figure 1: Revenue by division", size=9)
    p.write((60, 432), "Operations", size=16)
    p.write((60, 452), "The company opened two new warehouses during the year.", size=10)
    f = tmp_path / "r.pdf"; pdf.save(f)
    doc = read_document(f, ".pdf", tmp_path)
    text = doc.plain_text()
    assert all(t in text for t in ("31.7 million", "Figure 1", "Operations", "two new warehouses")) and "Road\n" not in text
    (pic,) = pictures.collect(doc)
    w, h = Image.open(io.BytesIO(pic.data)).size
    assert 1.6 < w / h < 2.1 and pic.caption == "Figure 1: Revenue by division"


def test_each_caption_is_used_once():
    doc = Document("t", [Block("image", image=png("red")), Block("image", image=png("blue")), Block("paragraph", "Figure 2: B")])
    assert [p.caption for p in pictures.collect(doc)] == ["", "Figure 2: B"]


def test_word_chart_becomes_data(tmp_path):
    from app.readers.office import _chart_rows
    c = "http://schemas.openxmlformats.org/drawingml/2006/chart"
    pts = lambda tag, vals: f"<c:{tag}><c:numRef><c:numCache>" + "".join(   # noqa: E731
        f'<c:pt idx="{i}"><c:v>{v}</c:v></c:pt>' for i, v in vals) + f"</c:numCache></c:numRef></c:{tag}>"
    xml = (f'<c:chartSpace xmlns:c="{c}"><c:ser><c:tx><c:strRef><c:strCache><c:pt idx="0"><c:v>Revenue</c:v></c:pt></c:strCache>'
           f'</c:strRef></c:tx>{pts("cat", [(0, "Q1"), (1, "Q2")])}{pts("val", [(0, "10.1"), (1, "11.5")])}</c:ser></c:chartSpace>')
    assert _chart_rows(xml.encode()) == [["", "Q1", "Q2"], ["Revenue", "10.1", "11.5"]]
