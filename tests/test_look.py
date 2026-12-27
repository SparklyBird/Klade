"""The look of presentations: copied from an example deck, or one of the built-in designs."""
import io

import pytest
from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

from app.models import Format
from app.render import Item, Plan, Section, build_pptx
from app.render import colors, measure
from app.render.designs import DESIGNS, choose, make_design
from app.render.numbers import headline_number
from app.render.pptx_builder import read_kinds

LONG = "The programme office will review every open contract before the end of March, publish the results, and agree on a new purchasing process."


def png(w=800, h=500, color=(90, 120, 150)):
    out = io.BytesIO()
    Image.new("RGB", (w, h), color).save(out, "PNG")
    return out.getvalue()


def bullets(*texts):
    return [Item("bullet", t) for t in texts]


PLAN = Plan("A long presentation title about regional infrastructure renewal between 2025 and 2030", "Board summary", [
    Section("Numbers", 1, bullets("Costs fell by 8%", "Income grew to €12.4 million", "Teams completed 312 inspections")),
    Section("Plain points", 1, bullets("Merge the depots", "Replace the old vans", "Publish the results")),
    Section("One long title that says the main message of this slide in rather many words", 1, bullets(*[LONG] * 6)),
    Section("Chart", 1, bullets("Every quarter was better") + [Item("chart", chart={"type": "bar", "title": "", "unit": "%", "categories": ["Q1", "Q2"],
                                                                                "series": [{"name": "a", "values": [1.5, 2]}, {"name": "b", "values": [2, None]}]})]),
    Section("Share", 1, [Item("chart", chart={"type": "pie", "title": "", "unit": "%", "categories": ["A", "B"], "series": [{"name": "a", "values": [60, 40]}]})]),
    Section("Table", 1, [Item("table", rows=[["Name", "Comment", "Value"]] + [[f"Row {i}", LONG if i % 5 == 0 else "ok", str(i * 1000)] for i in range(30)])]),
    Section("Picture", 1, bullets("The tower is 84 metres high"), picture=Item("image", "Figure 1. The tower", image=png(500, 1100))),
])


def hand_drawn(path, number=True):
    """No layouts, no placeholders: everything stands on blank slides, like most decks made in a hurry."""
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)

    def text(slide, x, y, w, h, words, size, color, font="Georgia"):
        tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
        tb.text_frame.word_wrap = True
        for i, t in enumerate(words):
            p = tb.text_frame.paragraphs[0] if i == 0 else tb.text_frame.add_paragraph()
            r = p.add_run(); r.text = t; r.font.size = Pt(size); r.font.color.rgb = RGBColor.from_string(color); r.font.name = font
    s = prs.slides.add_slide(prs.slide_layouts[6])
    s.background.fill.solid(); s.background.fill.fore_color.rgb = RGBColor(0x14, 0x21, 0x3D)
    text(s, 0.7, 2.6, 8, 1.6, ["Old title"], 48, "FFFFFF"); text(s, 0.7, 4.4, 8, 0.6, ["Old subtitle"], 20, "E0E0E0")
    logo = png(300, 100, (200, 30, 60))
    for n, (title, words) in enumerate([("First", ["Old text one", "Old text two"]), ("Second", ["More old text", "And more"]), ("Third", ["Still old text", "The end"])], 2):
        s = prs.slides.add_slide(prs.slide_layouts[6])
        bar = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, prs.slide_width, Inches(1.2)); bar.fill.solid(); bar.fill.fore_color.rgb = RGBColor(0x14, 0x21, 0x3D)
        s.shapes.add_picture(io.BytesIO(logo), Inches(11.5), Inches(0.3), Inches(1.5))
        text(s, 0.6, 0.25, 12, 0.7, [title], 30, "FFFFFF"); text(s, 0.8, 1.8, 11, 4, words, 20, "14213D", "Verdana")
        text(s, 0.6, 6.95, 4, 0.3, ["ACME Confidential"], 10, "888888")
        if number:
            text(s, 12.4, 6.95, 0.5, 0.3, [str(n)], 10, "888888")
    prs.save(path)
    return path


def all_text(slide):
    return " ".join(sh.text_frame.text for sh in slide.shapes if sh.has_text_frame)


def problems(path):
    """Things that a viewer would see at once: shapes off the slide, text that does not fit its box."""
    prs, found = Presentation(path), []
    for n, slide in enumerate(prs.slides, 1):
        for sh in slide.shapes:
            if sh.is_placeholder and sh.placeholder_format.type is not None and "SLIDE_NUMBER" in str(sh.placeholder_format.type):
                continue
            if sh.left + sh.width > prs.slide_width + 9525 or sh.top + sh.height > prs.slide_height + 9525:
                found.append(f"slide {n}: {sh.name} leaves the slide")
            if sh.has_text_frame and sh.text_frame.text.strip():
                need, room = 0.0, (sh.width - (sh.text_frame.margin_left + sh.text_frame.margin_right if not sh.is_placeholder else 0)) / 12700
                for p in sh.text_frame.paragraphs:
                    sizes = [r.font.size.pt for r in p.runs if r.font.size]
                    if len(set(sizes)) > 1:                       # a big number with a small unit, always one line
                        width = sum(measure.width(r.text, "Calibri", r.font.size.pt) for r in p.runs)
                        need += max(sizes) * (1.2 if width <= room * 1.15 else 9)
                    elif sizes:
                        need += measure.height(p.text, "Calibri", sizes[0], room * 1.15)
                if need > sh.height / 12700 * 1.12:
                    found.append(f"slide {n}: '{sh.text_frame.text[:40]}' needs {need:.0f} of {sh.height / 12700:.0f} points")
    return found


@pytest.mark.parametrize("design", list(DESIGNS))
def test_every_design_holds_every_kind_of_slide(design, tmp_path):
    for variant in range(len(DESIGNS[design][2])):
        prs, look = make_design(design, variant)
        assert len(prs.slide_layouts) == 4 and look.own
        assert colors.contrast(look.ink, look.content.paper) > 7 and colors.contrast(look.title.title.text.color, look.title.paper) > 4.5
    out = tmp_path / "o.pptx"
    info = build_pptx(PLAN, None, out, design)
    prs = Presentation(out)
    assert info["slides"] == len(prs.slides) >= 9 and not info["warnings"]
    assert problems(out) == []
    assert all(s.shapes.title is not None and s.shapes.title.text_frame.text for s in prs.slides)       # real titles, for screen readers and the outline
    for s in prs.slides:
        ids = [e.get("id") for e in s._element.iter(qn("p:cNvPr"))]
        assert len(ids) == len(set(ids))


def test_design_is_chosen_by_mood_and_stays_the_same():
    assert choose("", "technical", "x")[0] == "signal" and choose("ember", "calm", "x")[0] == "ember"
    assert choose("", "", "Report A") == choose("", "", "Report A")
    assert len({choose("", "", f"Report {i}")[0] for i in range(40)}) == 6
    assert choose("no such design", "nonsense", "x")[0] in DESIGNS


def test_hand_drawn_example_is_copied(tmp_path):
    example = hand_drawn(tmp_path / "e.pptx")
    look = read_kinds(example)[0]
    assert (look.heading.font, look.heading.size, look.content.body.text.font) == ("Georgia", 30, "Verdana")
    assert look.title.paper == "14213D" and look.accents[0] == "14213D"
    out = tmp_path / "o.pptx"
    build_pptx(PLAN, example, out)
    slides = list(Presentation(out).slides)
    words = " ".join(all_text(s) for s in slides)
    assert "Old" not in words and "old text" not in words and "Third" not in words               # nothing of the example's content
    assert PLAN.title in all_text(slides[0]) and "Numbers" in all_text(slides[1])                 # every slide has its title
    assert str(slides[0].background.fill.fore_color.rgb) == "14213D"
    for n, s in enumerate(slides[1:], 2):
        assert "ACME Confidential" in all_text(s) and any(sh.has_text_frame and sh.text_frame.text == str(n) for sh in s.shapes)
        assert sum(sh.shape_type == 13 for sh in s.shapes) >= 1                                   # the logo
        title = next(sh for sh in s.shapes if sh.has_text_frame and sh.text_frame.text and sh.text_frame.paragraphs[0].runs[0].font.name == "Georgia")
        assert title.left + title.width <= Inches(11.5)                                          # keeps clear of the logo
    assert problems(out) == []


def test_example_with_one_slide_or_none(tmp_path):
    path = hand_drawn(tmp_path / "e.pptx")
    prs = Presentation(path)
    ids = prs.slides._sldIdLst
    for i, sld in enumerate(list(ids)):
        if i != 1:
            prs.part.drop_rel(sld.rId); ids.remove(sld)
    prs.save(path)
    look = read_kinds(path)[0]
    assert look.title.paper == look.accents[0] and look.title.title.text.font == "Georgia"        # a title slide in its colors
    build_pptx(PLAN, path, tmp_path / "o.pptx")
    assert problems(tmp_path / "o.pptx") == []
    empty, _ = make_design("tide")
    empty.save(tmp_path / "empty.pptx")
    build_pptx(PLAN, tmp_path / "empty.pptx", tmp_path / "o2.pptx")
    slides = list(Presentation(tmp_path / "o2.pptx").slides)
    assert slides[0].slide_layout.name == "Title" and slides[1].slide_layout.name == "Title and text"


def test_layouts_are_found_without_english_names(tmp_path):
    prs = Presentation()
    for i, lo in enumerate(prs.slide_layouts):
        lo.name = f"Izkārtojums {i}"
    prs.save(tmp_path / "e.pptx")
    build_pptx(PLAN, tmp_path / "e.pptx", tmp_path / "o.pptx")
    names = [s.slide_layout.name for s in Presentation(tmp_path / "o.pptx").slides]
    assert names[0] == "Izkārtojums 0" and set(names[1:]) == {"Izkārtojums 1"}


@pytest.mark.parametrize("text, number", [
    ("Passenger journeys rose 9.3% to 4.86 million in 2025", ("9.3%", "")),
    ("On-time delivery improved from 91% to 95% after May", ("95%", "")),
    ("Revenue reached €17.6 million, €1.4 million more than planned", ("€17.6", "million")),
    ("Izmaksas samazinājās par 12,5% salīdzinājumā ar 2024. gadu", ("12,5%", "")),
    ("Выручка выросла до 3,4 млн евро", ("3,4", "млн евро")),
    ("The fleet counted 14 vessels at the end of 2025", ("14", "")),
    ("Income grew to 12 400 000 euros", ("12 400 000", "euros")),
    ("The plan was approved on 14 April 2025", None), ("See Table 3 and section 2.1.4", None), ("Update server 10.0.4.17 to version 3.2", None),
    ("CVE-2025-1234 is fixed", None), ("Opening hours are 10:00 to 16:00", None), ("The council approved the plan", None)])
def test_headline_number(text, number):
    found = headline_number(text)
    assert (found and found[2:]) == number
    if found:
        assert text[found[0]:found[1]].replace("\u00a0", " ").strip().startswith(found[2])          # copied, never changed


def test_measuring():
    assert measure.lines("one two three", "Calibri", 20, 1000) == 1
    assert measure.lines("word " * 40, "Calibri", 20, 200) > 5
    assert measure.fit("A short title", "Calibri", 40, 12, 600, 60) == 40
    assert measure.fit("A long title " * 12, "Calibri", 40, 12, 600, 60) < 25
    assert colors.contrast(colors.readable("F0F0A0", "FFFFFF"), "FFFFFF") >= 4.5


def test_restyled_deck_keeps_charts_captions_and_title_slide(tmp_path):
    from app.readers import read_document
    from app.render import blocks_to_plan
    first, second = tmp_path / "first.pptx", tmp_path / "second.pptx"
    build_pptx(PLAN, None, first, "tide")
    plan = blocks_to_plan(read_document(first, ".pptx", tmp_path))
    assert (plan.title, plan.subtitle) == (PLAN.title, PLAN.subtitle) and plan.sections[0].title == "Numbers"
    assert all(i.text != s.title for s in plan.sections for i in s.items)                          # titles do not come twice
    charts = [i.chart for s in plan.sections for i in s.items if i.kind == "chart"]
    assert [c["type"] for c in charts] == ["bar", "pie"] and charts[0]["series"][1] == {"name": "b", "values": [2.0, None]}
    picture = next(i for s in plan.sections for i in s.items if i.kind == "image")
    assert picture.text == "Figure 1. The tower" and not any(i.text == picture.text for s in plan.sections for i in s.items if i.kind != "image")
    build_pptx(plan, hand_drawn(tmp_path / "e.pptx"), second)
    assert sum(sh.has_chart for s in Presentation(second).slides for sh in s.shapes) == 2 and problems(second) == []


def test_symbol_font_bullets_from_pdf():
    from app.readers.pdf import BULLET_RE
    from app.util import clean_text
    assert BULLET_RE.match(clean_text("\uf0b7 Fuel spending fell")).group(2) == "Fuel spending fell"
    assert clean_text("a\ue123b") == "ab"


# ── examples whose slides do not look alike ─────────────────────────────────────────────────────
def mixed_deck(path):
    """A cover, a white slide with a blue band, a yellow poster with its title at the bottom, and a slide with a pink half."""
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)

    def slide(back):
        s = prs.slides.add_slide(prs.slide_layouts[6])
        s.background.fill.solid()
        s.background.fill.fore_color.rgb = RGBColor.from_string(back)
        return s

    def box(s, x, y, w, h, color):
        sp = s.shapes.add_shape(1, Inches(x), Inches(y), Inches(w), Inches(h))
        sp.fill.solid()
        sp.fill.fore_color.rgb = RGBColor.from_string(color)
        sp.line.fill.background()

    def text(s, words, x, y, w, h, size, color, font):
        tf = s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h)).text_frame
        tf.word_wrap = True
        for i, line in enumerate(words):
            r = (tf.paragraphs[0] if i == 0 else tf.add_paragraph()).add_run()
            r.text, r.font.size, r.font.name, r.font.color.rgb = line, Pt(size), font, RGBColor.from_string(color)
    s = slide("2B1B4D")
    text(s, ["Many looks"], 1, 3, 8, 1.2, 44, "FFFFFF", "Georgia")
    s = slide("FFFFFF")
    box(s, 0, 0, 13.333, 1.1, "0B5CAD")
    text(s, ["Orders grew"], 0.6, 0.2, 10, 0.7, 30, "FFFFFF", "Arial")
    text(s, ["Spring brought large orders", "Autumn was busy"], 0.6, 1.7, 11, 4, 20, "22303C", "Arial")
    s = slide("FFD400")
    text(s, ["Fewer models in the shop", "Better glass"], 0.9, 0.9, 8, 3.5, 24, "111111", "Arial")
    text(s, ["Make it last"], 0.9, 5.4, 11, 1.1, 40, "111111", "Arial Black")
    s = slide("FFFFFF")
    box(s, 7.6, 0, 5.733, 7.5, "F26B8A")
    text(s, ["What happens next"], 0.7, 1.9, 6.3, 0.9, 34, "C2375A", "Calibri")
    text(s, ["Open the second workshop", "Test the solar lamp"], 0.7, 3.2, 6.3, 3.5, 20, "333333", "Calibri")
    prs.save(str(path))
    return path


def test_mixed_example_offers_its_slides(tmp_path):
    look, follows, kinds = read_kinds(mixed_deck(tmp_path / "m.pptx"))
    assert [k["slide"] for k in kinds] == [2, 3, 4] and follows in (2, 3, 4)
    assert [k["paper"] for k in kinds] == ["#FFFFFF", "#FFD400", "#FFFFFF"]
    assert kinds[2]["accents"][0] == "#F26B8A" and kinds[1]["major"] == "Arial Black"
    assert kinds[0]["shapes"][0]["color"] == "#0B5CAD" and kinds[0]["shapes"][0]["box"] == [0, 0, 100, 14.7]
    hand_drawn(tmp_path / "same.pptx")
    assert read_kinds(tmp_path / "same.pptx")[1:] == (0, [])


@pytest.mark.parametrize("follow, fonts, accent", [("2", {"Arial"}, "0B5CAD"), ("3", {"Arial Black"}, "111111"), ("4", {"Calibri"}, "F26B8A")])
def test_follow_one_slide_of_a_mixed_example(tmp_path, follow, fonts, accent):
    out = tmp_path / "out.pptx"
    plan = Plan("Report", sections=[Section(f"Topic {i}", 1, [Item("bullet", "A fact about lamps that fills more than one line of the slide, so it wraps somewhere")]) for i in "ABC"])
    build_pptx(plan, mixed_deck(tmp_path / "m.pptx"), out, "", follow)
    slides = list(Presentation(str(out)).slides)[1:]
    assert len(slides) == 3
    titles = [next(s for s in sl.shapes if s.has_text_frame and s.text_frame.text.startswith("Topic")) for sl in slides]
    assert {t.text_frame.paragraphs[0].runs[0].font.name for t in titles} == fonts
    facts = [next(s for s in sl.shapes if s.has_text_frame and s.text_frame.text.startswith("A fact")) for sl in slides]
    if follow == "3":
        assert all(f.top + f.height <= t.top + 10_000 for f, t in zip(facts, titles))              # text above the title, as in the example
    if follow == "4":
        assert all(f.left + f.width <= Inches(7.6) for f in facts)                                  # never on the pink half
    from app.render.look import looks_from_example
    assert looks_from_example(Presentation(str(tmp_path / "m.pptx")), follow)[0].accents[0] == accent


def test_all_looks_in_turn(tmp_path):
    out = tmp_path / "out.pptx"
    plan = Plan("Report", sections=[Section(f"Topic {i}", 1, [Item("bullet", "A fact about lamps")]) for i in "ABCD"])
    build_pptx(plan, mixed_deck(tmp_path / "m.pptx"), out, "", "mix")
    colors = [str(s.background.fill.fore_color.rgb) for s in Presentation(str(out)).slides]
    assert colors == ["2B1B4D", "FFFFFF", "FFD400", "FFFFFF", "FFFFFF"]


def test_paragraph_spacing_of_the_example_is_counted(tmp_path):
    from app.render.look import looks_from_example
    path = tmp_path / "m.pptx"
    prs = Presentation(str(mixed_deck(path)))
    for p in prs.slides[1].shapes[2].text_frame.paragraphs:
        p.space_after = Pt(14)
    prs.save(str(path))
    assert looks_from_example(Presentation(str(path)), "2")[0].content.body.text.space == 14
    build_pptx(Plan("R", sections=[Section("Topic", 1, bullets(*[LONG] * 7))]), path, tmp_path / "o.pptx", "", "2")
    for s in list(Presentation(str(tmp_path / "o.pptx")).slides)[1:]:
        body = next(x for x in s.shapes if x.has_text_frame and LONG[:20] in x.text_frame.text)
        need = sum(measure.height(p.text, "Arial", p.runs[0].font.size.pt if p.runs[0].font.size else 20, body.width / 12700 - 34) + 14 for p in body.text_frame.paragraphs)
        assert body.top + need * 12700 <= Inches(7.4)


def test_picture_goes_below_the_text_in_a_narrow_look(tmp_path):
    out = tmp_path / "out.pptx"
    plan = Plan("Report", sections=[Section("Topic", 1, bullets("The lagoon holds 480,000 litres", "It is home to 34 rays"), picture=Item("image", "Figure 1. The lagoon", image=png(1600, 700)))])
    build_pptx(plan, mixed_deck(tmp_path / "m.pptx"), out, "", "4")
    s = list(Presentation(str(out)).slides)[1]
    picture = next(x for x in s.shapes if x.shape_type == 13)
    text = next(x for x in s.shapes if x.has_text_frame and x.text_frame.text.startswith("The lagoon"))
    assert picture.top >= text.top + text.height - 10_000 and picture.width > Inches(4.5) and picture.left + picture.width <= Inches(7.6)


# ── fonts and sizes chosen by hand ───────────────────────────────────────────────────────────────
def letters(heading_font="", heading_size=None, body_font="", body_size=None):
    return {"all": {"title": Format(font=heading_font, size=heading_size), "text": Format(font=body_font, size=body_size)}}


def runs_of(slide, name):
    return [r for sh in slide.shapes if sh.has_text_frame and sh.name == name for p in sh.text_frame.paragraphs for r in p.runs]


@pytest.mark.parametrize("follow", ["2", "3", "4", "mix"])
def test_chosen_fonts_and_sizes_replace_those_of_the_example(tmp_path, follow):
    out, plan = tmp_path / "o.pptx", Plan("Deck", "Sub", [Section(f"Point {i}", 1, bullets("Merge the depots", "Replace the old vans")) for i in range(4)])
    info = build_pptx(plan, mixed_deck(tmp_path / "m.pptx"), out, "", follow, letters(heading_font="Cambria", heading_size=17, body_font="Courier New", body_size=11.5))
    assert not info["warnings"]
    for s in list(Presentation(str(out)).slides)[1:]:
        words = {p.text: p.runs[0] for sh in s.shapes if sh.has_text_frame for p in sh.text_frame.paragraphs if p.runs}
        title, body = next(r for t, r in words.items() if t.startswith("Point")), words["Merge the depots"]
        assert (title.font.name, title.font.size.pt, body.font.name, body.font.size.pt) == ("Cambria", 17, "Courier New", 11.5)


def test_nothing_chosen_changes_nothing(tmp_path):
    a, b = tmp_path / "a.pptx", tmp_path / "b.pptx"
    build_pptx(PLAN, mixed_deck(tmp_path / "m.pptx"), a, "", "mix")
    build_pptx(PLAN, tmp_path / "m.pptx", b, "", "mix", letters())
    assert [s._element.xml for s in Presentation(str(a)).slides] == [s._element.xml for s in Presentation(str(b)).slides]


@pytest.mark.parametrize("heading, body", [(12, 9), (44, 24), (80, 44)])
@pytest.mark.parametrize("design", ["tide", "blocks", "example", "drawn"])
def test_any_size_fits_on_the_slides(tmp_path, design, heading, body):
    example = {"example": mixed_deck, "drawn": hand_drawn}.get(design)
    out = tmp_path / "o.pptx"
    info = build_pptx(PLAN, example(tmp_path / "e.pptx") if example else None, out, "" if example else design, "mix" if design == "example" else "", letters(heading_size=heading, body_size=body))
    assert problems(out) == []
    text = " ".join(all_text(s) for s in Presentation(str(out)).slides)
    assert text.count("agree on a new purchasing process") >= 6 and "Publish the results" in text        # more slides, not less text
    assert not info["warnings"] if heading == 12 else heading < 80 or "not fit in the chosen size" in " ".join(info["warnings"])


def test_own_design_takes_fonts_into_its_theme(tmp_path):
    out = tmp_path / "o.pptx"
    build_pptx(PLAN, None, out, "ledger", "", letters(heading_font="Tom's Font", body_font="Verdana", heading_size=20))
    prs = Presentation(str(out))
    theme = next(r.target_part.blob for r in prs.slide_master.part.rels.values() if r.reltype.endswith("/theme"))
    assert b'typeface="Tom\'s Font"' in theme and b'typeface="Verdana"' in theme
    assert {s.shapes.title.text_frame.paragraphs[0].runs[0].font.size.pt for s in list(prs.slides)[1:]} == {20}


def test_big_title_stays_off_the_card(tmp_path):
    """The example has its text on a white card right below the title."""
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    for n in range(3):
        s = prs.slides.add_slide(prs.slide_layouts[6])
        s.background.fill.solid(); s.background.fill.fore_color.rgb = RGBColor(0xDD, 0xF3, 0xE8)
        card = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(1), Inches(1.7), Inches(11.3), Inches(5)); card.fill.solid(); card.fill.fore_color.rgb = RGBColor(255, 255, 255)
        for y, h, size, words in ((0.8, 0.6, 24, f"Title {n}"), (2, 4, 18, f"Some text of slide {n}, long enough for a body")):
            tb = s.shapes.add_textbox(Inches(1.3), Inches(y), Inches(10.5), Inches(h)); tb.text_frame.word_wrap = True
            r = tb.text_frame.paragraphs[0].add_run(); r.text, r.font.size = words, Pt(size)
    prs.save(tmp_path / "e.pptx")
    out = tmp_path / "o.pptx"
    build_pptx(Plan("Deck", "", [Section("A rather long title about the main seawater pump and all that came after it", 1, bullets("One fact here", "Another one"))]),
               tmp_path / "e.pptx", out, "", "", letters(heading_size=40))
    title = next(sh for sh in list(Presentation(str(out)).slides)[1].shapes if sh.has_text_frame and "seawater" in sh.text_frame.text)
    assert title.top >= 0 and title.top + title.height <= Inches(1.7)


def test_window_learns_fonts_sizes_and_colors(tmp_path):
    look, _, kinds = read_kinds(mixed_deck(tmp_path / "m.pptx"))
    assert look.facts()["headingSize"] and look.facts()["bodySize"]
    assert len({k["paper"] for k in kinds}) > 1 and all(k["headingSize"] and k["accents"] for k in kinds)


def test_fonts_of_this_computer():
    names = measure.families()
    assert names == sorted(set(names), key=str.lower)
    assert not any(n.lower() in ("wingdings", "webdings", "marlett", "segoe mdl2 assets") for n in names)
    if names:
        assert measure.width("Hello", names[0], 20) > 0


# ── formats of single slides ─────────────────────────────────────────────────────────────────────
def cells(slide):
    table = next(sh.table for sh in slide.shapes if sh.has_table)
    return [c.text_frame.paragraphs[0].runs[0] for row in table.rows for c in row.cells if c.text_frame.text]


def test_one_slide_gets_its_own_formats(tmp_path):
    chart = Item("chart", chart={"type": "bar", "title": "", "unit": "EUR", "categories": ["A", "B"], "series": [{"name": "x", "values": [1, 2]}]})
    plan = Plan("Deck", "Sub", [Section("One", 1, bullets("Merge the depots", "Replace the old vans"), picture=chart), Section("Two", 1, bullets("Merge the depots", "Replace the old vans")),
                                Section("Three", 1, bullets("A fact"), picture=Item("table", rows=[["Name", "Value"], ["a", "1"]]))])
    formats = {"cover": {"title": Format(underline=True, color="FFD400")}, "0": {"title": Format(font="Georgia", size=40, italic=True, align="ctr"), "chart": Format(fill="00AA55", size=20, color="112233")},
               "1": {"text": Format(color="B00020", bold=True, size=15)}, "2": {"table": Format(fill="B00020", size=10)}}
    for example in (None, mixed_deck(tmp_path / "m.pptx")):
        out = tmp_path / "o.pptx"
        info = build_pptx(plan, example, out, "tide", "2" if example else "", formats)
        cover, one, two, three = Presentation(str(out)).slides
        run = lambda slide, words: next(r for sh in slide.shapes if sh.has_text_frame for p in sh.text_frame.paragraphs for r in p.runs if words in r.text)       # noqa: E731
        assert run(cover, "Deck").font.underline and str(run(cover, "Deck").font.color.rgb) == "FFD400"
        title = run(one, "One").font
        assert (title.name, title.size.pt, title.italic) == ("Georgia", 40, True) and run(two, "Two").font.name != "Georgia"
        words = run(two, "Merge the depots").font
        assert (str(words.color.rgb), words.bold, words.size.pt) == ("B00020", True, 15)
        drawn = next(sh.chart for sh in one.shapes if sh.has_chart)
        assert str(drawn.plots[0].series[0].format.fill.fore_color.rgb) == "00AA55" and drawn.font.size.pt == 20
        assert {r.font.size.pt for r in cells(three)} == {10}
        assert [p["key"] for p in info["parts"]] == ["cover", "0", "1", "2"] and len(set(info["prints"])) == 4
        seen = {p["part"]: p for p in info["parts"][1]["parts"]}
        assert seen["title"]["font"] == "Georgia" and seen["title"]["align"] == "ctr" and seen["chart"]["fill"] == "#00AA55" and problems(out) == []


def test_color_for_all_slides_skips_where_it_could_not_be_read(tmp_path):
    out, plan = tmp_path / "o.pptx", Plan("Deck", "", [Section(f"Point {i}", 1, bullets("One thing", "Another")) for i in range(3)])
    info = build_pptx(plan, None, out, "tide", "", {"all": {"title": Format(color="102030")}, "1": {"title": Format(color="FFFFFF")}})
    colors_of = [next(p["color"] for p in s["parts"] if p["part"] == "title") for s in info["parts"]]
    assert colors_of[1:] == ["#102030", "#FFFFFF", "#102030"] and colors_of[0] != "#102030"          # dark on the dark cover stays out, a choice for one slide counts


def test_fingerprints_change_only_with_the_slide(tmp_path):
    out = tmp_path / "o.pptx"
    a = build_pptx(PLAN, None, out, "tide")["prints"]
    assert a == build_pptx(PLAN, None, out, "tide")["prints"]
    b = build_pptx(PLAN, None, out, "tide", "", {"1": {"title": Format(bold=True)}})["prints"]
    assert [x == y for x, y in zip(a, b)].count(False) == 1
    assert not set(a) & set(build_pptx(PLAN, None, out, "ember")["prints"])
