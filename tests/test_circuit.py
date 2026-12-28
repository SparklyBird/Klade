"""Circuit diagrams: every pin with what its line leads to."""
import json
from pathlib import Path

import pytest
from circuits import DOOR_SENSOR, Board, door_sensor
from openpyxl import load_workbook

from app.convert import extra, pieces
from app.convert.suit import Read, Suit, make
from app.convert.wishes import Tailor
from app.readers import circuit, read_document

STYLES = [{}, {"words_first": True}, {"one_color": True}, {"rounded": True}, {"rounded": True, "words_first": True}, {"ports": True}, {"ports": True, "one_color": True}, {"ports": True, "words_first": True, "rounded": True}]


@pytest.fixture(scope="module")
def drawing(tmp_path_factory):
    return door_sensor(tmp_path_factory.mktemp("circuit") / "Door sensor.pdf")


@pytest.mark.parametrize("style", STYLES)
def test_every_pin_leads_where_the_drawing_says(tmp_path, style):
    c = circuit.read(door_sensor(tmp_path / "d.pdf", **style))
    assert [(p.ref, p.kind, p.page, len(p.pins)) for p in c.parts] == [("J1", "Door-2P", 1, 2), ("J2", "Screw-2P", 2, 2), ("U1", "MC808-QN", 1, 9), ("U2", "TR485E", 2, 8)]
    assert [p.ref for p in c.chips] == ["U1", "U2"]
    got = {(p.ref, q.number): (c.goes_to(p, q)[0], sorted(c.goes_to(p, q)[1])) for p in c.parts for q in p.pins}
    assert got == {k: (names, sorted(others)) for k, (names, others) in DOOR_SENSOR.items()}
    assert [q.number for p in c.parts for q in p.pins if q.open] == ["5"]
    assert {q.number: q.name for q in c.chips[1].pins} == {"1": "RO", "2": "RE#", "3": "DE", "4": "DI", "5": "GND", "6": "A", "7": "B", "8": "VCC"}


@pytest.mark.parametrize("style", STYLES)
def test_values_of_all_parts_and_the_notes(tmp_path, style):
    c = circuit.read(door_sensor(tmp_path / "d.pdf", **style))
    assert c.everything() == [("C1", "100nF", 1), ("J1", "Door-2P", 1), ("J2", "Screw-2P", 2), ("PWR", "TL-1206G", 1), ("R1", "10k", 1), ("R2", "330R", 1), ("R3", "120R", 2), ("R4", "1k", 1), ("SW1", "TS-1101", 1), ("U1", "MC808-QN", 1), ("U2", "TR485E", 2)]
    one, two = c.leaves
    assert (one.title, one.facts) == ("Door sensor | controller", ["Rev: 1.2", "Date: 2025-03-14", "Sheet: 1/2", "Drawn By: A. Miller"])
    assert one.notes == [("Door and controller", ["The switch at J1 closes when the door is shut. R1 keeps the input high.\nSW1 does the same by hand, for testing without a door."]), ("Power", ["The light is on as long as there is power."])]
    assert two.title == "Door sensor | bus" and two.notes[-1][1] == ["R3 is only needed on the last sensor of the line."]
    assert c.loose == ([] if not style.get("one_color") else ["C1"])                  # there its plates look like wires, and Klade says that it is not sure


def test_a_part_with_one_end_is_named(tmp_path):
    b = Board(tmp_path / "x.pdf")
    a, c = b.chip("U1", "ONE", 100, 100, 60, right=[("1", "A"), ("2", "B")], step=20), b.chip("U2", "TWO", 400, 100, 60, [("1", "C"), ("2", "D")], step=20)
    b.wire(a["1"], c["1"])
    b.wire(a["2"], c["2"])
    b.wire((200, a["2"][1]), (200, 160))
    b.dot(200, a["2"][1])
    b.resistor("R1", "1k", 200, 160, upright=True)              # goes nowhere
    b.save()
    got = circuit.read(tmp_path / "x.pdf")
    assert got.goes_to(got.parts[0], got.parts[0].pins[1])[1] == ["U2 2 (D)", "R1"] and got.loose == ["R1"]


@pytest.mark.parametrize("up, down", [(0.72, 0.21), (0.905, 0.212), (1.1, 0.35)])
def test_the_same_on_every_computer(tmp_path, monkeypatch, up, down):
    """Fonts that are not in the file come from the computer. On Windows and on a Mac their letters reach less far than here."""
    from app import pdf
    real, path = pdf.Page.letters, door_sensor(tmp_path / "d.pdf")

    def letters(self):
        return [x._replace(box=(x.box[0], x.at[1] - up * x.font[0], x.box[2], x.at[1] + down * x.font[0])) if x.font[3] == 0 else x for x in real(self)]
    here = circuit.read(path)
    monkeypatch.setattr(pdf.Page, "letters", letters)
    there = circuit.read(path)
    assert there.everything() == here.everything() and there.leaves == here.leaves
    assert [[there.goes_to(p, q) for q in p.pins] for p in there.parts] == [[here.goes_to(p, q) for q in p.pins] for p in here.parts]


def test_lines_that_only_cross_are_not_connected(tmp_path):
    for dotted in (False, True):
        b = Board(tmp_path / "x.pdf")
        a, c = b.chip("U1", "ONE", 100, 100, 60, right=[("1", "A"), ("2", "B")], step=20), b.chip("U2", "TWO", 400, 100, 60, [("1", "C"), ("2", "D")], step=20)
        b.wire(a["1"], (250, a["1"][1]), (250, 200), (320, 200), (320, c["2"][1]), c["2"])
        b.wire(a["2"], (300, a["2"][1]), (300, c["1"][1]), c["1"])
        if dotted:
            b.dot(250, a["2"][1])
        b.save()
        got = circuit.read(tmp_path / "x.pdf")
        others = sorted(got.goes_to(got.parts[0], got.parts[0].pins[0])[1])
        assert others == (["U1 2 (B)", "U2 1 (C)", "U2 2 (D)"] if dotted else ["U2 2 (D)"])


def test_two_names_on_one_line_are_not_told(tmp_path):
    b = Board(tmp_path / "x.pdf")
    a = b.chip("U1", "ONE", 100, 100, 60, right=[("1", "A"), ("2", "B")], step=20)
    b.wire(a["1"], (300, a["1"][1]))
    b.label(190, a["1"][1], "FIRST")
    b.label(250, a["1"][1], "SECOND")
    c = b.chip("U2", "TWO", 400, 180, 60, [("1", "C"), ("2", "D")], step=20)
    b.wire(a["2"], (200, a["2"][1]), (200, c["1"][1]), c["1"])
    b.wire(c["2"], (300, c["2"][1]))
    b.label(310, c["2"][1], "THIRD")
    b.save()
    c = circuit.read(tmp_path / "x.pdf")
    assert c.goes_to(c.parts[0], c.parts[0].pins[0]) == ([], []) and any(n.unclear for n in c.nets)


def test_other_files_are_no_circuits(sample_pdf, tmp_path):
    assert circuit.read(sample_pdf) is None
    for f in (Path(__file__).parents[1] / "examples").glob("*.pdf"):
        assert (circuit.read(f) is None) == (f.name != "Door sensor.pdf"), f.name


@pytest.mark.parametrize("wish, refs", [("ICs", "U1 U2"), ("U2", "U2"), ("u1 and j2", "U1 J2"), ("all", "J1 J2 U1 U2"), ("all ICs", "U1 U2"), ("every connector", "J1 J2 U1 U2"), ("connectors", "J1 J2"), ("", "U1 U2"), ("katrai mikroshēmai", "U1 U2"), ("все микросхемы", "U1 U2")])
def test_which_parts_a_wish_means(drawing, wish, refs):
    assert " ".join(p.ref for p in extra.chosen(circuit.read(drawing), wish)) == refs


class Says:
    context_tokens, max_output_tokens = 8192, 2500

    def __init__(self, *replies):
        self.replies, self.asked, self.schemas = list(replies), [], []

    def complete_json(self, system, user, max_tokens=0, schema=None, **_):
        self.asked.append(system + user)
        self.schemas.append(schema)
        return self.replies.pop(0)


def tailor(path, tmp_path, *replies, suit=None):
    read = Read.of(pieces.read(path, path.suffix, tmp_path, None))
    llm = Says(*replies)
    return Tailor(read, suit or Suit(), llm, workdir=tmp_path, source=path), llm


@pytest.mark.parametrize("action", [{"do": "pins", "parts": "ICs"}, {"do": "cannot", "why": "I cannot draw new charts."}, {"do": "new"}, {"do": "table", "about": "pins"}, {"do": "pins", "parts": ""}])
def test_a_chart_for_each_ic_with_its_pin_connections(drawing, tmp_path, action):
    """What a friend asked for, in his words. Also when the model does not see that it can be done."""
    t, llm = tailor(drawing, tmp_path, {"actions": [action]})
    out = t.run("make a chart for each ic with its pin connections")
    assert out.version is not None and not out.failed and out.done == ["Pins of U1, U2, read from the lines of the drawing"] and not out.elsewhere
    assert "U1 MC808-QN" in llm.asked[0] and '"pins"' in json.dumps(llm.schemas[0])
    made = make(t.read, out.version, drawing, tmp_path / "o.xlsx")
    assert [s["name"] for s in made["sheets"]][1:] == ["IC pins", "Pin list"] and [s["kind"] for s in made["sheets"]][1:] == ["added", "added"]
    book = load_workbook(tmp_path / "o.xlsx")
    ws, rows = book["IC pins"], [[c for c in r] for r in book["Pin list"].iter_rows(values_only=True)]
    shown = [[c for c in r if c not in (None, "")] for r in ws.iter_rows(values_only=True)]
    assert ["U1   MC808-QN"] in shown and ["GND", "4", "GND", "NC", "5", "not connected"] in shown
    assert ["U2 1 (RO)"] not in shown and any(r[-2:] == ["BUS_RX", "U2 1 (RO)"] for r in shown)
    assert rows[0][:6] == ["Part", "Type", "Pin", "Name", "Line", "Connected to"] and ["U2", "TR485E", 6, "A", None, "J2 2, R3"] in rows and len(rows) == 18


def test_a_drawing_as_workbook_has_all_of_it_at_once(drawing, tmp_path):
    read = Read.of(pieces.read(drawing, ".pdf", tmp_path, None))
    suit = Suit(extras=extra.at_once(read.content.plan))
    names = [s["name"] for s in make(read, suit, drawing, tmp_path / "o.xlsx")["sheets"]]
    assert names == ["Notes", "Parts", "IC pins", "Pin list"]
    assert make(read, Suit(names={"": "Door"}), drawing, tmp_path / "o2.xlsx")["sheets"][0]["name"] == "Door"         # another name from the chat
    book = load_workbook(tmp_path / "o.xlsx")
    first = [c for r in book[names[0]].iter_rows(values_only=True) for c in r if c]
    assert first[:3] == ["Door sensor | controller", "Rev: 1.2, Date: 2025-03-14, Sheet: 1/2, Drawn By: A. Miller", "Door and controller"] and not any("GND" in str(x) or "10k" in str(x) for x in first)
    assert ("R1", "10k", 1) in [r[:3] for r in book["Parts"].iter_rows(values_only=True)]
    t, _ = tailor(drawing, tmp_path, {"actions": [{"do": "pins", "parts": "ICs"}]}, suit=suit)
    out = t.run("make a chart for each ic with its pin connections")          # that is what it shows already
    assert out.version is None and out.done == ["The sheet “IC pins” shows this already"] and not out.failed
    t, _ = tailor(drawing, tmp_path, {"actions": [{"do": "pins", "parts": "connectors"}]}, suit=suit)
    more = t.run("the pins of the connectors too").version
    assert [e["kind"] for e in more.extras] == ["parts", "pins"] and [p["ref"] for p in more.extras[1]["parts"]] == ["J1", "J2", "U1", "U2"]


def test_the_same_as_pdf(drawing, tmp_path):
    from app import pdf
    read = Read.of(pieces.read(drawing, ".pdf", tmp_path, None))
    made = make(read, Suit("pdf", "own", extras=extra.at_once(read.content.plan)), drawing, tmp_path / "o.pdf")
    with pdf.open(tmp_path / "o.pdf") as doc:
        text = "\n".join(p.lined_up() for p in doc)
    assert not made["remarks"] and all(x in text for x in ("Door and controller", "TL-1206G", "Pin list", "BUS_RX"))


def test_a_report_with_a_small_circuit_keeps_its_words(tmp_path):
    b = Board(tmp_path / "x.pdf")
    a, c = b.chip("U1", "ONE", 100, 100, 60, right=[("1", "A"), ("2", "B")], step=20), b.chip("U2", "TWO", 400, 100, 60, [("1", "C"), ("2", "D")], step=20)
    b.wire(a["1"], (300, a["1"][1]), (300, c["1"][1]), c["1"])
    b.wire(a["2"], (280, a["2"][1]), (280, c["2"][1]), c["2"])
    for i in range(20):
        b.text(60, 200 + 14 * i, f"Sentence {i} says why R1, R2, C1, C2 and D{i} were chosen for this board and what they cost.", size=9)
    b.save()
    doc = read_document(tmp_path / "x.pdf", ".pdf", tmp_path)
    assert doc.plan and not doc.plan.leaves and "Sentence 19 says why" in doc.plain_text() and extra.at_once(doc.plan) == ()


def test_more_parts_join_the_ones_that_are_there(drawing, tmp_path):
    t, _ = tailor(drawing, tmp_path, {"actions": [{"do": "pins", "parts": "U2"}]})
    first = t.run("the pins of U2").version
    assert [p["ref"] for p in first.extras[0]["parts"]] == ["U2"]
    t, _ = tailor(drawing, tmp_path, {"actions": [{"do": "pins", "parts": "connectors"}]}, suit=first)
    second = t.run("the connectors too").version
    assert len(second.extras) == 1 and [p["ref"] for p in second.extras[0]["parts"]] == ["J1", "J2", "U2"]
    t, _ = tailor(drawing, tmp_path, {"actions": [{"do": "drop"}]}, suit=second)
    assert t.run("take them away").version.extras == ()


def test_pins_that_stand_in_words(tmp_path):
    (tmp_path / "wiring.txt").write_text("Wiring of the sensor board\n\nU7 is a TR485E. Pin 1 RO goes to GPIO5. Pin 4 DI goes to GPIO6.\n\nU8 is an MC808. Pin 2 is not used.\n", "utf-8")
    t, llm = tailor(tmp_path / "wiring.txt", tmp_path, {"actions": [{"do": "pins", "parts": "all"}]}, {"rows": [["U7", "TR485E", "1", "RO", "GPIO5"], ["U7", "TR485E", "4", "DI", "GPIO6"], ["U7", "TR485E", "8", "VCC", "5V"], ["U8", "MC808", "2", "", ""]]})
    out = t.run("a chart of the pins of each ic")
    one = out.version.extras[0]
    assert [p["ref"] for p in one["parts"]] == ["U7", "U8"] and out.done == ["Pins of U7, U8, from the words of the document"]
    pins = {x["n"]: x for x in one["parts"][0]["left"] + one["parts"][0]["right"]}
    assert pins["1"]["to"] == ["GPIO5"] and pins["4"]["name"] == "DI" and "8" not in pins             # that one was made up
    assert out.failed and "stayed empty" in out.failed[0]
    make(t.read, out.version, None, tmp_path / "o.xlsx")


def test_questions_about_a_drawing_find_the_connections(drawing, tmp_path):
    doc = read_document(drawing, ".pdf", tmp_path, plans=True)
    text = doc.plain_text()
    assert "Connections of U2 TR485E" in text and "7 | B | J2 1, R3" in text and "8 | TXD | BUS_TX: U2 4 (DI)" in text
    assert "Connections of" not in read_document(drawing, ".pdf", tmp_path).plain_text()


def test_in_a_pdf_there_are_no_new_sheets(drawing, tmp_path):
    t, llm = tailor(drawing, tmp_path, {"actions": [{"do": "cannot", "why": "No."}]}, suit=Suit("pdf", "own"))
    out = t.run("make a chart for each ic")
    assert out.version is None and out.elsewhere == "write" and '"pins"' not in json.dumps(llm.schemas[0]) and "NEW SHEETS" not in llm.asked[0]


def test_boxes_below_each_other_that_begin_beside_each_other(tmp_path):
    """They count as one column. With words right above them the reader stopped, and with it every job."""
    b = Board(tmp_path / "x.pdf")
    b.text(300, 98, "Drawn by", size=9)
    for i, x in enumerate(("Anna Miller", "Blue Boat Ltd", "Sheet 1 of 1", "Version 3")):
        b.box(300 + 10 * (i % 2), 100 + 20 * i, 160 - 10 * (i % 2), 20)
        b.text(315, 114 + 20 * i, x, size=9)
    b.save()
    text = read_document(tmp_path / "x.pdf", ".pdf", tmp_path).plain_text()
    assert all(x in text for x in ("Drawn by", "Anna Miller", "Version 3"))
