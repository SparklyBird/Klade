import io
import json
from pathlib import Path

import pytest
from docx import Document as Docx
from docx.enum.text import WD_ALIGN_PARAGRAPH
from PIL import Image
from pptx import Presentation

from app.content import Block, Document
from app.llm.base import parse_json
from app.llm.detect import detect_provider
from app.llm.local import LLMError, resolve_model_path
from app.llm.remote import pick_default_model
from app.models import JobOptions
from app.readers import parse_text, read_document
from app.render import blocks_to_plan, build_docx, build_pptx
from app.render.plan import Item, Plan, Section
from app.summarize import summarize
from app.summarize.chunking import build_chunks
from app.summarize.verify import SourceIndex, check_figure, check_point
from app.util import UserError, normalize_ooxml, safe_zip_check

from conftest import FACTS, TABLE, TITLE


# ---- provider detection / json / model path -------------------------------------------------------
@pytest.mark.parametrize("key,expected", [
    ("sk-ant-api03-" + "a" * 40, "anthropic"), ("sk-proj-" + "b" * 40, "openai"),
    ("sk-" + "c" * 48, "openai"), ("AIza" + "d" * 35, "gemini"), ("sk-or-v1-" + "e" * 40, "openrouter"),
    ("xai-" + "f" * 30, "xai"), ("gsk_" + "g" * 30, "groq"), ("hello", None), ("", None), ("  ", None)])
def test_detect(key, expected):
    assert detect_provider(key) == expected


def test_parse_json_variants():
    assert parse_json('{"a": 1}') == {"a": 1}
    assert parse_json('```json\n{"a": {"b": "}"}}\n```') == {"a": {"b": "}"}}
    assert parse_json('Sure! Here you go: {"a": [1, 2]} hope that helps') == {"a": [1, 2]}
    with pytest.raises(ValueError):
        parse_json('{"a": [1, 2')


def test_pick_default_model():
    assert pick_default_model("anthropic", ["claude-haiku-5-5", "claude-sonnet-5-5"]) == "claude-sonnet-5-5"
    assert pick_default_model("openai", ["gpt-5-mini", "gpt-4o", "gpt-5", "text-embedding-3"]) == "gpt-5"
    assert pick_default_model("gemini", ["gemini-2.5-flash", "gemini-3.7-flash", "gemini-3.7-flash-lite"]) == "gemini-3.7-flash"
    assert pick_default_model("groq", ["x"]) == "x" and pick_default_model("groq", []) is None


def test_model_path_accepts_copy_as_path(tmp_path):
    f = tmp_path / "my model" / "m.gguf"
    f.parent.mkdir(); f.write_bytes(b"GGUF" + b"0" * 10)
    assert resolve_model_path(f'"{f}"') == f          # Windows "Copy as path" adds quotes
    assert resolve_model_path(str(f.parent)) == f      # folder with exactly one .gguf
    with pytest.raises(LLMError):
        resolve_model_path(str(tmp_path / "nope.gguf"))
    (tmp_path / "x.bin").write_bytes(b"x")
    with pytest.raises(LLMError):
        resolve_model_path(str(tmp_path / "x.bin"))


# ---- readers ----------------------------------------------------------------------------------------
def test_read_docx(sample_docx, tmp_path):
    doc = read_document(sample_docx, ".docx", tmp_path)
    assert doc.title == TITLE
    kinds = [(b.kind, b.text) for b in doc.blocks if b.kind != "table"]
    assert ("heading", "Executive Summary") in kinds
    assert ("bullet", FACTS[1]) in kinds
    table = next(b for b in doc.blocks if b.kind == "table")
    assert table.rows == TABLE


def test_read_pdf(sample_pdf, tmp_path):
    doc = read_document(sample_pdf, ".pdf", tmp_path)
    assert doc.n_pages == 3 and doc.title == TITLE
    texts = doc.plain_text()
    assert "Confidential" not in texts                     # repeated footer removed
    for f in FACTS:
        assert f in texts.replace("\n", " ") or f[:40] in texts
    assert any(b.kind == "heading" and b.text == "Outlook" and b.page == 3 for b in doc.blocks)
    assert any(b.kind == "bullet" and "Customer satisfaction" in b.text for b in doc.blocks)
    tables = [b for b in doc.blocks if b.kind == "table"]
    assert tables and tables[0].rows[1][0] == "Q1"


def test_read_pptx(sample_pptx, tmp_path):
    doc = read_document(sample_pptx, ".pptx", tmp_path)
    heads = [b for b in doc.blocks if b.kind == "heading"]
    assert [h.text for h in heads] == ["Quarterly Update", "Numbers"]
    assert heads[0].notes == "Mention the Baltic launch."
    assert any(b.kind == "bullet" and b.level == 1 and b.text == "Baltic demand is strong" for b in doc.blocks)
    assert any(b.kind == "table" and b.rows[1] == ["Revenue", "48.2"] for b in doc.blocks)


def test_read_text_markdown_and_jinja(tmp_path):
    doc = parse_text("# Title\n\nIntro line.\n\n## Part\n- one\n- two\n\n| a | b |\n|---|---|\n| 1 | 2 |\n")
    assert [b.kind for b in doc.blocks] == ["heading", "paragraph", "heading", "bullet", "bullet", "table"]
    j = tmp_path / "r.j2"
    j.write_text("<h1>{{ name }} report</h1><ul>{% for x in items %}<li>{{ x }}</li>{% endfor %}</ul>")
    d = read_document(j, ".j2", tmp_path, json.dumps({"name": "Q4", "items": ["alpha", "beta"]}).encode())
    assert d.title == "Q4 report" and [b.text for b in d.blocks if b.kind == "bullet"] == ["alpha", "beta"]
    d2 = read_document(j, ".j2", tmp_path)                 # no data: renders empty, warns
    assert d2.warnings
    evil = tmp_path / "evil.j2"
    evil.write_text("{{ ''.__class__.__mro__[1].__subclasses__() }}")
    with pytest.raises(UserError):
        read_document(evil, ".j2", tmp_path)               # sandbox blocks it


def test_zip_guard(tmp_path):
    bad = tmp_path / "x.docx"; bad.write_bytes(b"not a zip")
    with pytest.raises(UserError):
        safe_zip_check(bad)


# ---- chunking / verification / pipeline ----------------------------------------------------------
def test_chunking_keeps_pages_and_splits(sample_pdf, tmp_path):
    doc = read_document(sample_pdf, ".pdf", tmp_path)
    one = build_chunks(doc, 10_000)
    assert len(one) == 1 and "[p.2]" in one[0].text and one[0].pages == {1, 2, 3}
    many = build_chunks(doc, 60)                           # ~190 chars per chunk
    assert len(many) >= 3 and all(len(c.text) < 400 for c in many)
    assert "".join(c.text for c in many).count("Q3 | 12.9") == 1


def test_verification_rules():
    doc = Document("t", [Block("paragraph", FACTS[0], page=1), Block("table", rows=TABLE, page=2)])
    idx = SourceIndex(doc)
    assert check_point(idx, "Revenue grew 12.4% to 48.2 million euros", "Revenue grew 12.4% to 48.2 million euros in 2025", True)
    assert not check_point(idx, "Revenue grew 15%", "Revenue grew 12.4% to 48.2 million euros in 2025", True)   # wrong number
    assert not check_point(idx, "Profit hit 33.3%", "Profit hit 33.3% last quarter", True)                       # invented quote
    assert check_point(idx, "Revenue grew a lot", "revenue grew 12.4% to 48.2 MILLION euros", True)             # case-insensitive
    assert idx.locate_page("Q3 | 12.9") == 2
    assert check_figure(idx, "12.9", "Q3 | 12.9") and not check_figure(idx, "99", "Q3 | 12.9")
    # non-strict mode accepts numbers found elsewhere in the source
    assert check_point(idx, "Revenue grew 12.4%", "Revenue grew strongly in the Baltic region", False) is False  # quote itself must exist


def test_pipeline_drops_unverifiable_content(sample_docx, tmp_path, fake_llm):
    doc = read_document(sample_docx, ".docx", tmp_path)
    prog = []
    plan, stats, warns = summarize(doc, fake_llm, JobOptions(), lambda s, f, m: prog.append((s, f)), lambda: False)
    text = json.dumps([[i.text for i in s.items] for s in plan.sections])
    assert "33.3" not in text and "15%" not in text        # fabricated statements never reach a slide
    assert "12.4%" in text and "91%" in text
    assert stats["statements_removed"] >= 2 and stats["figures_kept"] == 4
    chart = next(i for s in plan.sections for i in s.items if i.kind == "chart")
    assert chart.chart["categories"] == ["Q1", "Q2", "Q3", "Q4"] and chart.chart["series"][0]["values"][3] == 13.7
    assert not any(s.notes for s in plan.sections)
    assert any("12.4%" in x["quote"] for s in plan.sections for x in s.sources)
    assert [p for p in prog if p[0] == "analysing"] and prog[-1][1] <= 0.9
    assert fake_llm.calls == ["map", "reduce"]


def test_pipeline_cancel_and_empty(fake_llm):
    from app.summarize import Cancelled
    doc = Document("t", [Block("paragraph", FACTS[0])])
    with pytest.raises(Cancelled):
        summarize(doc, fake_llm, JobOptions(), lambda *a: None, lambda: True)
    with pytest.raises(UserError):
        summarize(Document("t", []), fake_llm, JobOptions(), lambda *a: None, lambda: False)


# ---- renderers ------------------------------------------------------------------------------------
def _texts(path: Path, tmp_path):
    d = read_document(path, path.suffix, tmp_path)
    return d, [b.text for b in d.blocks if b.text]


def test_pptx_default_style_and_pagination(tmp_path):
    from app.render import Item, Plan, Section
    long_items = [Item("bullet", f"Statement number {i} " + "word " * 25) for i in range(30)]
    plan = Plan("Deck", "Sub", [Section("Big section", 1, long_items, notes="n1"),
                                Section("Empty header", 1, []),
                                Section("Table", 2, [Item("table", rows=TABLE)]),
                                Section("Chart", 2, [Item("chart", chart={"type": "bar", "title": "c", "unit": "EUR",
                                        "categories": ["a", "b"], "series": [{"name": "s", "values": [1, 2]}]})])])
    out = tmp_path / "o.pptx"
    info = build_pptx(plan, None, out)
    prs = Presentation(out)
    assert info["slides"] == len(prs.slides) > 6
    titles = [s.shapes.title.text for s in prs.slides]
    assert titles[0] == "Deck" and "Big section (1/" in titles[1] and "Table" in titles
    assert prs.slides[1].notes_slide.notes_text_frame.text == "n1"
    assert any(sh.has_chart for s in prs.slides for sh in s.shapes)
    assert any(sh.has_table for s in prs.slides for sh in s.shapes)
    for s in prs.slides:                                   # nothing runs off the slide
        for sh in s.shapes:
            assert sh.top >= 0 and sh.left >= 0 and sh.left + sh.width <= prs.slide_width + 10


@pytest.mark.parametrize("which", ["template_pptx", "template_potx"])
def test_pptx_uses_template_style(which, request, sample_docx, tmp_path, fake_llm):
    template = request.getfixturevalue(which)
    style = normalize_ooxml(template, tmp_path)
    doc = read_document(sample_docx, ".docx", tmp_path)
    plan, _, _ = summarize(doc, fake_llm, JobOptions(), lambda *a: None, lambda: False)
    out = tmp_path / "o.pptx"
    build_pptx(plan, style, out)
    prs = Presentation(out)
    assert str(prs.slide_master.background.fill.fore_color.rgb) == "123B2E"     # master carried over
    names = {s.slide_layout.name for s in prs.slides}
    assert "Corporate Content" in names                                        # its layout was used
    assert "TEMPLATE SLIDE" not in " ".join(s.shapes.title.text for s in prs.slides)


def test_docx_uses_template_style(sample_pptx, template_docx, tmp_path):
    doc = read_document(sample_pptx, ".pptx", tmp_path)
    out = tmp_path / "o.docx"
    build_docx(blocks_to_plan(doc), template_docx, out)
    d = Docx(out)
    assert d.styles["Heading 1"].font.name == "Georgia"
    assert d.sections[0].header.paragraphs[0].text == "ACME Confidential"
    text = "\n".join(p.text for p in d.paragraphs)
    assert "TEMPLATE BODY TEXT" not in text and "Quarterly Update" in text
    styles = [p.style.name for p in d.paragraphs if p.text == "Quarterly Update"]
    assert "Title" in styles and "Heading 1" in styles
    assert "Baltic demand is strong" in text and "Mention the Baltic launch." in text
    assert d.tables and d.tables[0].cell(1, 0).text == "Revenue"


def _picture(kind, mode="RGB"):
    out = io.BytesIO()
    Image.new(mode, (300, 200), 120).save(out, kind)
    return out.getvalue()


def test_what_stands_beside_the_text_of_a_slide_is_in_a_word_file_too(tmp_path):
    """A table or a chart beside the text was taken for a picture: "An embedded image could not be inserted", and the table was gone."""
    table = Item("table", rows=[["Pin", "Name", "Goes to"], ["1", "TXD", "U2"], ["Total", "", "8"]], text="Pins of U1", strong=["Total"])
    chart = Item("chart", chart={"type": "bar", "title": "Current", "unit": "mA", "categories": ["U1", "U2"], "series": [{"name": "2025", "values": [12.5, None]}]})
    kinds = {"webp": _picture("WEBP"), "jpg": _picture("JPEG", "CMYK"), "png": _picture("PNG"), "svg": b"<svg/>"}
    plan = Plan("T", sections=[Section("A", picture=table), Section("B", picture=chart), *(Section(k, picture=Item("image", f"Picture {k}", image=v, image_ext=k)) for k, v in kinds.items())])
    info = build_docx(plan, None, tmp_path / "o.docx")
    d = Docx(tmp_path / "o.docx")
    assert [[c.text for c in r.cells] for r in d.tables[0].rows] == table.rows and d.tables[0].cell(2, 0).paragraphs[0].runs[-1].bold
    assert [c.text for c in d.tables[1].rows[1].cells] == ["2025", "12.5", ""]
    assert d.tables[1].cell(1, 1).paragraphs[0].alignment == WD_ALIGN_PARAGRAPH.RIGHT and d.tables[0].cell(1, 1).paragraphs[0].alignment is None
    text = [p.text for p in d.paragraphs]
    assert "Pins of U1" in text and "Current, mA" in text and "Picture webp" in text and "Picture svg" not in text
    assert len(d.inline_shapes) == 3 and info["warnings"] == ["Charts are written as data tables in Word output.", "An embedded image (svg) could not be read and was skipped."]


@pytest.mark.parametrize("src,style,kind", [
    ("sample_docx", "template_pptx", "pptx"), ("sample_pdf", "template_pptx", "pptx"),
    ("sample_pptx", "template_pptx", "pptx"), ("sample_docx", "template_docx", "docx"),
    ("sample_pdf", "template_docx", "docx"), ("sample_pptx", "template_docx", "docx")])
def test_restyle_preserves_every_sentence(src, style, kind, request, tmp_path):
    src_path, style_path = request.getfixturevalue(src), request.getfixturevalue(style)
    doc = read_document(src_path, src_path.suffix, tmp_path)
    out = tmp_path / f"o.{kind}"
    (build_pptx if kind == "pptx" else build_docx)(blocks_to_plan(doc), style_path, out)
    again = read_document(out, out.suffix, tmp_path)
    got = " ".join(again.plain_text().split())
    for b in doc.blocks:
        if b.kind in ("paragraph", "bullet", "heading") and b.text:
            assert " ".join(b.text.split()) in got, (src, style, b.text)
    assert sum(b.kind == "table" for b in again.blocks) >= sum(b.kind == "table" for b in doc.blocks)


def test_a_file_that_is_held_for_a_moment_is_replaced_anyway(tmp_path, monkeypatch):
    """A virus scanner under Windows opens every new file. That stopped a test there: "Access is denied"."""
    import os
    from app import util
    (tmp_path / "new").write_text("new")
    (tmp_path / "old").write_text("old")
    real, left = os.replace, [3]

    def held(a, b):
        if left[0]:
            left[0] -= 1
            raise PermissionError(13, "Access is denied")
        real(a, b)
    monkeypatch.setattr(util.os, "replace", held)
    monkeypatch.setattr(util.time, "sleep", lambda s: None)
    util.swap(tmp_path / "new", tmp_path / "old")
    assert (tmp_path / "old").read_text() == "new" and not (tmp_path / "new").exists()
    (tmp_path / "new").write_text("newer")
    left[0] = 99
    with pytest.raises(PermissionError):
        util.swap(tmp_path / "new", tmp_path / "old")
