"""Commands in plain words for finished slides. The model is scripted here: what counts is that only allowed things
happen, and that its words are checked."""
import json

import pytest

from app.chat import SYSTEM, Editor, Material, Refused, Version, _color, _numbers, actions_schema, ideas, passages, quoted, unreadable
from app.content import Block, Document
from app.llm.base import LLM
from app.models import Format
from app.render import Item, Plan, Section, build_pptx

REPORT = Document("Ferry line", [
    Block("heading", "Passengers"), Block("paragraph", "The ferry line carried 12.4 million passengers in 2025. In 2024 it was 11.9 million."),
    Block("heading", "Energy"), Block("paragraph", "Two electric ferries started in May. They use 40% less energy than the old ships."),
    Block("paragraph", "Table 1. Energy use"), Block("table", rows=[["Ship", "2024", "2025"], ["Old", "920", "610"], ["Electric", "110", "340"]]),
    Block("heading", "Staff"), Block("paragraph", "The company employs 312 people. Sick leave fell to 4.1 days."), Block("paragraph", "A new school for captains opens in 2027."),
])
CHART = {"type": "bar", "title": "", "unit": "", "categories": ["2024", "2025"], "series": [{"name": "Passengers", "values": [11.9, 12.4]}], "label": "Passengers"}


def source(text, quote):
    return {"text": text, "quote": quote, "page": None}


def plan():
    a, b = "The ferry line carried 12.4 million passengers in 2025", "Two electric ferries started in May"
    c, d = "They use 40% less energy than the old ships", "The company employs 312 people"
    return Plan("Ferry line 2025", "Year in review", [
        Section("More passengers", 1, [Item("bullet", a)], picture=Item("chart", chart=dict(CHART)), sources=[source(a + ".", a)]),
        Section("Electric ferries", 1, [Item("bullet", b), Item("bullet", c)], sources=[source(b, b), source(c, c)]),
        Section("Staff", 1, [Item("bullet", d)], sources=[source(d, d)])])


class Script(LLM):
    context_tokens, max_output_tokens, is_local = 8192, 2500, True

    def __init__(self, *replies):
        self.replies, self.asked = list(replies), []

    def complete(self, system, user, max_tokens, schema=None):
        self.asked.append((user, schema))
        return json.dumps(self.replies.pop(0))


@pytest.fixture
def talk(tmp_path):
    material = Material.of(REPORT)

    def run(request, *actions, more=(), version=None, opened=None, looks=None):
        version = version or Version(plan(), "tide")
        layout = build_pptx(version.plan, version.style, tmp_path / "a.pptx", version.design, version.follow, version.formats)["parts"]
        llm = Script({"actions": list(actions)}, *more)
        out = Editor(material, version, layout, llm, looks).run(request, opened)
        if out.version:
            build_pptx(out.version.plan, out.version.style, tmp_path / "b.pptx", out.version.design, out.version.follow, out.version.formats)
        out.llm, out.layout = llm, layout
        return out
    return run


def titles(out):
    return [s.title for s in out.version.plan.sections]


def do(kind, **fields):
    return {"do": kind, **fields}


def test_model_sees_the_slides_and_can_only_write_known_actions(talk):
    out = talk("this one bigger", do("format", slides=["3"], part="title", set="size", value="bigger"), opened=3)
    asked, schema = out.llm.asked[0]
    assert "3 title: Electric ferries [" in asked and "  2. They use 40% less energy" in asked and "OPEN SLIDE: 3" in asked and "bar chart: Passengers" in asked
    kinds = {k["properties"]["do"]["const"]: k["properties"] for k in schema["properties"]["actions"]["items"]["oneOf"]}
    assert kinds["delete"]["slides"]["items"]["enum"] == ["1", "2", "3", "4"] and "follow" not in kinds and "t1" in kinds["show"]["what"]["enum"]
    assert "follow" in json.dumps(actions_schema(4, [], ["2", "3"]))


def test_formats(talk):
    v = talk("x", do("format", slides=["all"], part="title", set="color", value="dark red"), do("format", slides=["2"], part="title", set="bold", value="yes")).version
    assert v.formats["all"]["title"].color == "8B0000" and v.formats["0"]["title"].bold is True
    out = talk("x", do("format", slides=["2", "3"], part="title", set="size", value="+4"), do("format", slides=["2"], part="chart", set="bar color", value="#00aa55"), version=v)
    size = next(p["size"] for p in out.layout[1]["parts"] if p["part"] == "title")
    assert out.version.formats["0"]["title"].size == size + 4 and out.version.formats["0"]["title"].bold is True and out.version.formats["0"]["chart"].fill == "00AA55"
    assert v.formats["0"]["title"].size is None                                            # the version before stays as it was
    out = talk("x", do("format", slides=["all"], part="title", set="bold", value="no"), version=out.version)
    assert out.version.formats["all"]["title"].bold is False and out.version.formats["0"]["title"].bold is None
    out = talk("x", do("format", slides=["2"], part="table", set="size", value="12"), do("format", slides=["2"], part="text", set="color", value="blurple"),
               do("format", slides=["2"], part="text", set="font", value="No Such Font At All"))
    assert out.version is None and len(out.failed) == 3 and "no table" in out.failed[0] and "blurple" in out.failed[1]


def test_color_names():
    assert (_color("Dark Blue"), _color("#c00"), _color("1f4e79"), _color("light grey")) == ("00008B", "CC0000", "1F4E79", "D3D3D3")
    with pytest.raises(Refused):
        _color("the color of the sea")


def test_unreadable_color_for_all_slides_is_reported(talk, tmp_path):
    v = talk("x", do("format", slides=["all"], part="title", set="color", value="white")).version
    layout = build_pptx(v.plan, None, tmp_path / "c.pptx", "tide", "", v.formats)["parts"]
    assert unreadable(v, layout, {}) == ["Title color stays on slides 2-4, because #FFFFFF could not be read there."] and unreadable(v, layout, v.formats) == []


def test_a_style_document_keeps_its_look(tmp_path):
    v = Version(plan(), "tide")
    layout = build_pptx(v.plan, None, tmp_path / "a.pptx", "tide")["parts"]
    out = Editor(Material.of(REPORT), v, layout, Script({"actions": [do("design", name="ember")]}), fixed=True).run("use ember")
    assert out.version is None and "style document" in out.failed[0]


def test_words_of_the_user_are_taken_as_they_are_but_no_invented_numbers(talk):
    out = talk('call slide 3 "We reach 99 ports"', do("text", slide="3", line="title", text="We reach 99 ports"))
    assert titles(out)[1] == "We reach 99 ports"
    out = talk("make line 1 on slide 2 more exciting", do("text", slide="2", line="1", text="An amazing 15.8 million passengers"))
    assert out.version is None and "15.8" in out.failed[0]
    out = talk("add the line 'Thanks to the crew' to slide 4", do("text", slide="4", line="2", text="Thanks to the crew"), do("text", slide="1", line="title", text="Ferries"))
    assert [i.text for i in out.version.plan.sections[2].items] == ["The company employs 312 people", "Thanks to the crew"] and out.version.plan.title == "Ferries"
    assert quoted(out.version.plan) == (4, 1)


def test_rewriting_keeps_numbers(talk):
    out = talk("shorter", do("rework", slides=["3"], what="lines", how="shorter"), more=[{"lines": ["Two electric ferries since May", "70% less energy"]}])
    assert [i.text for i in out.version.plan.sections[1].items] == ["Two electric ferries since May", "They use 40% less energy than the old ships"]
    assert "changed a number" in out.failed[0] and quoted(out.version.plan)[1] == 0          # the quote stays with the shorter line
    out = talk("auf Deutsch", do("rework", slides=["all"], what="both", how="Translate into German"),
               more=[{"title": "Fähre 2025", "lines": ["Das Jahr"]}, {"title": "Mehr Fahrgäste", "lines": ["12,4 Millionen Fahrgäste im Jahr 2025"]},
                     {"title": "Elektrische Fähren", "lines": ["Zwei elektrische Fähren seit Mai", "40% weniger Energie"]}, {"title": "Personal", "lines": ["312 Menschen"]}])
    assert titles(out) == ["Mehr Fahrgäste", "Elektrische Fähren", "Personal"] and out.version.plan.subtitle == "Das Jahr" and not out.failed
    assert [s["properties"]["lines"]["maxItems"] for _, s in out.llm.asked[1:]] == [1, 1, 2, 1]


def test_order_of_slides(talk):
    v = talk("x", do("format", slides=["4"], part="title", set="italic", value="yes")).version
    out = talk("x", do("move", slide="4", after="1"), version=v)
    assert titles(out) == ["Staff", "More passengers", "Electric ferries"] and out.version.formats == {"0": {"title": Format(italic=True)}}       # the format moved along
    assert titles(talk("x", do("move", slide="2", after="4"))) == ["Electric ferries", "Staff", "More passengers"]
    assert talk("x", do("move", slide="2", after="1")).version is None and talk("x", do("move", slide="2", after="2")).version is None
    out = talk("x", do("delete", slides=["2"]), do("format", slides=["3"], part="title", set="bold", value="yes"), version=v)       # numbers mean what the user saw
    assert titles(out) == ["Electric ferries", "Staff"] and out.version.formats["0"]["title"].bold and out.version.formats["1"]["title"].italic
    out = talk("x", do("merge", slides=["4", "3"]))
    assert titles(out) == ["More passengers", "Electric ferries"] and len(out.version.plan.sections[1].items) == 3
    out = talk("x", do("delete", slides=["1", "2", "3", "4"]))
    assert out.version is None and any("every slide" in f for f in out.failed)
    out = talk("x", do("remove", slide="3", lines=["1", "7"]), do("remove", slide="4", lines=["1"]))
    assert len(out.version.plan.sections[1].items) == 1 and "would be empty" in out.failed[0]


def test_new_facts_need_the_report(talk):
    points = [{"text": "Sick leave fell to 4.1 days", "quote": "Sick leave fell to 4.1 days."}, {"text": "A school for captains opens in 2027", "quote": "wrong words here"},
              {"text": "Staff costs rose by 9%", "quote": "Sick leave fell to 4.1 days."}]
    out = talk("add a slide about the people", do("add", about="staff people", slide="new", after="2", lines="4"), more=[{"points": points, "title": "Staff in 2031"}])
    new = out.version.plan.sections[1]
    assert [i.text for i in new.items] == ["Sick leave fell to 4.1 days", "A school for captains opens in 2027"] and new.title == "Staff people"      # 2031 is not in the facts
    assert new.sources[1]["quote"] == "A new school for captains opens in 2027." and "1 statement was left out" in out.failed[0]
    assert "Sick leave fell" in out.llm.asked[1][0] and "12.4 million passengers" not in out.llm.asked[1][0].split("PASSAGES")[1]
    known = [{"text": "The company employs 312 people", "quote": "The company employs 312 people."}]
    assert "already" in talk("x", do("add", about="staff", slide="4", after="4", lines="2"), more=[{"points": known, "title": "x"}]).failed[0]
    assert "nothing about" in talk("x", do("add", about="submarines", slide="new", after="4", lines="2")).failed[0]
    assert talk("make a slide Thanks", do("new", title="Thanks", lines=[], after="4")).version.plan.sections[3].title == "Thanks"
    assert talk("make a closing slide", do("new", title="Profit up 33%", lines=[], after="4")).version is None


def test_questions_are_answered_from_the_report(talk):
    out = talk("how many people work there?", do("answer", question="employees"), more=[{"found": "yes", "quote": "The company employs 312 people.", "answer": "312 people work there."}])
    assert out.answer == "312 people work there." and "312" in out.quote and out.version is None
    out = talk("how many people work there?", do("answer", question="people"), more=[{"found": "yes", "quote": "The company employs 312 people.", "answer": "About 500 people."}])
    assert not out.answer and "no sure answer" in out.failed[0]


def test_charts_tables_and_pictures(talk):
    v = talk("x", do("show", slide="2", what="line")).version
    assert v.plan.sections[0].picture.chart["type"] == "line"
    v = talk("x", do("show", slide="2", what="table"), version=v).version
    assert v.plan.sections[0].picture.rows == [["", "Passengers"], ["2024", "11.9"], ["2025", "12.4"]]
    v = talk("x", do("show", slide="2", what="bar"), version=v).version
    assert v is None or v.plan.sections[0].picture.kind == "chart"
    v = talk("x", do("show", slide="3", what="t1")).version
    assert v.plan.sections[1].picture.kind == "chart" and v.plan.sections[1].sources[0]["text"] == "Energy use"
    assert talk("x", do("show", slide="2", what="none")).version.plan.sections[0].picture is None
    assert "no picture" in talk("x", do("show", slide="4", what="none")).failed[0]


def test_look_undo_and_unclear(talk):
    v = talk("x", do("design", name="ember")).version
    assert (v.design, v.style) == ("ember", None)
    assert talk("x", do("undo")).undo and talk("x", do("cannot", why="Which slide?")).failed == ["Which slide?"]
    assert "did not understand" in talk("x").failed[0]


def test_long_decks_are_shortened_for_the_model(tmp_path):
    many = Plan("Long", "", [Section(f"Topic {i}", 1, [Item("bullet", f"Fact number {i} about a long thing that takes some room " * 4)]) for i in range(75)])
    layout = build_pptx(many, None, tmp_path / "a.pptx", "tide")["parts"]
    llm = Script({"actions": [do("undo")]})
    Editor(Material.of(REPORT), Version(many, "tide"), layout, llm).run("shorten slide 30")
    asked = llm.asked[0][0]
    assert len(asked) < 17_000 and "Topic 3\n" in asked and "Fact number 28" in asked and "Fact number 50" not in asked


def test_dense_languages_get_a_shorter_list(tmp_path):
    class Dense(Script):
        def count_tokens(self, text):
            return len(text) // 2
    many = Plan("Long", "", [Section(f"Topic {i}", 1, [Item("bullet", f"Fact number {i} about a long thing that takes some room")]) for i in range(60)])
    layout = build_pptx(many, None, tmp_path / "a.pptx", "tide")["parts"]
    llm = Dense({"actions": [do("undo")]})
    Editor(Material.of(REPORT), Version(many, "tide"), layout, llm).run("shorten slide 30")
    assert llm.count_tokens(SYSTEM + llm.asked[0][0]) <= 8192 - 1000 and "Fact number 28" in llm.asked[0][0]


def test_passages_prefer_rare_words():
    text = passages(Material.of(REPORT), "energy of the ferries", 2000)
    assert text.startswith("## Energy") and "Sick leave" not in text and "Old | 920 | 610" in text


def test_slide_numbers_in_words():
    assert [_numbers(n) for n in ([4], [2, 3], [2, 3, 4, 7], [1, 3, 5])] == ["slide 4", "slides 2 and 3", "slides 2-4 and 7", "slides 1, 3 and 5"]


def test_ideas_are_sections_without_a_slide():
    doc = Document("x", [Block("heading", "1. Passengers"), Block("paragraph", "The ferry line carried 12.4 million passengers in 2025. In 2024 it was about 11.9 million people."),
                         Block("heading", "2. Harbour works"), Block("paragraph", "The quay in Riga was closed for four months in spring. Divers found damage below the water line."),
                         Block("heading", "3. Thanks"), Block("paragraph", "Thank you."),
                         Block("heading", "Appendix A"), Block("paragraph", "All numbers were checked by two people in January. The method did not change since last year.")])
    assert ideas(doc, plan()) == ["Harbour works"]
