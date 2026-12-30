"""The notes of a circuit diagram against its lines."""
import io

import pytest
from circuits import RIGHT_NOTES, WRONG_NOTES, door_sensor, remote
from docx import Document
from test_clash import Actor, closer, played  # noqa: F401 - played is a fixture
from test_helpers import client, got, run  # noqa: F401 - client is a fixture

from app.check import clash, drawing, rules
from app.check.notes import Pages, locate
from app.check.rules import Check
from app.convert import pieces
from app.convert.suit import Read
from app.readers import circuit


@pytest.fixture(scope="module")
def drawn(tmp_path_factory):
    folder = tmp_path_factory.mktemp("drawing")
    return {"wrong": remote(folder / "wrong.pdf"), "right": remote(folder / "right.pdf", RIGHT_NOTES), "door": door_sensor(folder / "door.pdf")}


def read(path) -> Read:
    return Read.of(pieces.read(path, ".pdf", path.parent))


def test_wrong_notes_are_found_without_a_model(drawn):
    r = read(drawn["wrong"])
    out = [f for f in rules.check(r).findings if f.pair or f.kind == "no_part"]
    assert [(f.kind, f.quote) for f in out] == [("other_part", WRONG_NOTES[0]), ("other_part", WRONG_NOTES[0]), ("other_part", WRONG_NOTES[1]), ("other_pin", WRONG_NOTES[2]), ("no_part", WRONG_NOTES[3]), ("other_value", WRONG_NOTES[4])]
    assert out[0].detail == "The note says R3. In the drawing R1 is connected to U1 ILIM. R3 is connected to SDA (U2 IO6), +3V3."
    assert out[1].detail == "The note says R4. In the drawing R2 is connected to U1 ICHG. R4 is connected to RESET (U2 RST), +3V3."
    assert out[2].detail == "The note says SW1. In the drawing SW2 is connected to U2 RST. SW1 is connected to BOOT (U2 IO0), GND."
    assert out[3].detail == "IO4 is connected to BUZZ: J1 1. IO3 is connected to nothing else, like IO1, IO2, IO5, and the note does not name it."
    assert out[4].detail == "The note names R9, but Klade found no R9 in the drawing." and out[5].detail == "R1 is 22k in the note and 10k in the drawing."
    assert all(f.level == rules.LOOK for f in out) and out[0].pair["quote"] == "R1 (10k) \u2013 U1 ILIM, GND"


@pytest.mark.parametrize("which", ["right", "door"])
def test_nothing_is_said_about_right_notes(drawn, which):
    checked = rules.check(read(drawn[which]))
    assert not [f for f in checked.findings if f.pair or f.kind == "no_part"] and checked.counts["drawn"] >= 2


def test_the_part_is_marked_where_it_is_drawn(drawn):
    out = [f for f in rules.check(read(drawn["wrong"])).findings if f.pair]
    pages = Pages(drawn["wrong"])
    locate(out, pages)
    words = {w[0]: w for w in reversed(pages.words)}
    for f, name in zip(out, ("r1", "r2", "sw2", "io4", "r1")):
        x, y, w, h = f.pair["box"]
        _, page, x0, y0, x1, y1 = words[name]
        wide, high = pages.sizes[page - 1]
        assert x <= 100 * x0 / wide and 100 * x1 / wide <= x + w and y <= 100 * y0 / high + 0.5 and 100 * y1 / high <= y + h + 0.5, name
        assert f.page == 1 and f.box[1] > 50                    # the note stands below the drawing


@pytest.mark.parametrize("a, b", [("4k7", "4.7 k"), ("10K", "10kΩ"), ("0.1uF", "100nF"), ("1M", "1000k"), ("120R", "120 ohm"), ("2,2k", "2k2")])
def test_values_that_are_written_differently(a, b):
    assert drawing.amount(a) == pytest.approx(drawing.amount(b))


@pytest.mark.parametrize("text", ["TS-1101", "XH-3A", "BLUE", ""])
def test_what_is_no_value(text):
    assert drawing.amount(text) is None


@pytest.mark.parametrize("note, family", [
    ("Atiestatīšanas poga ir SW1.", "SW"), ("SW1 ir atiestatīšanas poga.", "SW"), ("Кнопка сброса: SW1", "SW"), ("SW1 - кнопка сброса", "SW"), ("Reset button: SW1", "SW"),
    ("R3 nosaka uzlādes strāvu.", "R"), ("R3 задаёт ток заряда.", "R")])
def test_other_languages(drawn, note, family):
    d = drawing.Drawing(circuit.read(drawn["wrong"]))
    (a, b, *_), = drawing._other_parts(d, note)
    assert a == family + ("1" if family == "SW" else "3") and b == ("SW2" if family == "SW" else "R2")


@pytest.mark.parametrize("note", [
    "SW2 and SW1 are the reset and the boot button.", "R1 and R2 set the input current limit and the charge current.", "Hold SW1 and press SW2 to reset the board.", "See U2 for the pins IO1, IO2 and IO5.", "The input current limit is 1A. R3 is a pull-up.",
    "Made by A1 Electronics in Q1 2025 with a USB2 cable.", "R3 and C7 are not fitted.", "R1 (10k) and R2 (1.5k) are 1% types."])
def test_what_is_left_alone(drawn, note):
    r = read(drawn["wrong"])
    check = Check(r)
    d = drawing.Drawing(r.content.plan)
    assert not drawing._other_parts(d, note) and not drawing._busy_pins(d, note) and not drawing._lost(d, note, {}) and not drawing._values(d, note)
    assert check.out == []


def test_the_model_reads_the_other_notes(drawn):
    model = Actor()
    out = clash.find(Check(read(drawn["wrong"])), model, "English")
    notes = [u for s, u in model.asked if s.startswith("You compare a note")]
    assert len(notes) == 1 and "J1 is made for a display." in notes[0] and "J1 (Out-2P) \u2013 BUZZ (U2 IO4), GND (page 1)" in notes[0]           # the rules have found the others already
    assert [(p["a"]["text"], p["b"]["part"], p["why"]) for p in out if p["b"].get("part")] == [("J1 is made for a display.", "J1", "The line is called BUZZ.")]


class Against(Actor):
    """Says of every note that it is wrong"""

    def good(self, system, user, schema):
        if system.startswith("You compare a note"):
            note = user.split("\nNOTE", 1)[1].split("\n")[1]
            return {"note_says": "", "drawing_says": "", "fits": "no", "part": ", ".join(clash.drawing._PIN.findall(note)), "why": "IO1, IO2 and IO5 are connected to U2."}
        return {"note_can_be_right": "no"} if system.startswith("Somebody says") else super().good(system, user, schema)


def test_pins_that_go_nowhere_are_free_whatever_the_model_says(drawn):
    model = Against()
    out = clash.find(Check(read(drawn["right"])), model, "English")
    assert not any("free" in p["a"]["text"] for p in out) and any(p["a"]["text"].startswith("SW2") for p in out)
    (asked,) = [u for s, u in model.asked if s.startswith("You compare a note") and "are free" in u]
    assert "U2 IO1 \u2013 nothing is connected, its line only has the name IO1" in asked and "IO1: nothing; " in asked and "STAT: nothing, only the name CHARGING; " in asked and "IO4: BUZZ J1 1" in asked


@pytest.mark.parametrize("note, free", [("Pins IO1 and IO2 are brought out for general IO.", True), ("IO1 un IO2 ir brīvi.", True), ("Контакты IO1 и IO2 свободны.", True), ("IO1 switches the lamp.", False)])
def test_notes_that_call_pins_free(note, free):
    assert bool(drawing._FREE.search(note)) is free


@pytest.mark.parametrize("text, language, fine", [
    ("12 people and 15 employees are not the same number.", "Russian", False), ("12 people and 15 employees are not the same number.", "Latvian", False), ("12 people are not 15.", "English", True), ("12 человек, а не 15.", "Russian", True),
    ("Линия называется BUZZ.", "Russian", True), ("12 человек, а не 15.", "Latvian", False), ("12 darbinieki nav 15.", "Latvian", True), ("", "Russian", True)])
def test_a_reason_in_the_wrong_language(text, language, fine):
    assert drawing.speaks(text, language) is fine


@pytest.mark.parametrize("mood", ["wild", "broken"])
def test_a_model_that_answers_nonsense(drawn, mood):
    check = Check(read(drawn["right"]))
    for seed in range(12):
        try:
            out = clash.find(check, Actor(mood, seed), "English")
        except clash.LLMError:
            assert mood == "broken"
            continue
        for f in clash.findings(check, out):
            assert f.quote and f.pair["quote"]


def test_in_the_window(client, drawn, played):  # noqa: F811
    job = run(client, "check", [("Lamp.pdf", drawn["wrong"].read_bytes())])
    assert job["audit"]["plan"] and sum(bool(f["pair"]) for f in job["audit"]["findings"]) == 5
    job = closer(client, job)
    (f,) = [f for f in job["audit"]["findings"] if f["level"] == "maybe"]
    assert f["quote"] == "J1 is made for a display." and f["pair"]["quote"] == "J1 (Out-2P) \u2013 BUZZ (U2 IO4), GND" and f["box"] and f["pair"]["box"] and f["why"] == "The line is called BUZZ."
    said = "\n".join(p.text for p in Document(io.BytesIO(got(client, job))).paragraphs)
    assert "Hints of the AI: read both places (1)" in said and "J1 is made for a display." in said and "R1 is connected to U1 ILIM" in said


def test_a_find_survives_a_reason_in_the_wrong_language(drawn):
    """The played model always gives this reason in English. Nobody sees it in a Latvian window, but the second look needs it."""
    check = Check(read(drawn["wrong"]))
    for language, why in (("English", "The line is called BUZZ."), ("Latvian", ""), ("Russian", "")):
        assert [(x["a"]["text"], x["why"]) for x in drawing.ask(check, Actor(), language, lambda *a: None, lambda: False)] == [("J1 is made for a display.", why)]


def test_excel_says_that_notes_do_not_fit(client, drawn):
    job = run(client, "convert", [("Lamp.pdf", drawn["wrong"].read_bytes())])
    assert "5 notes do not seem to fit the drawing. “Check for mistakes” shows them." in job["warnings"]
    assert not any("fit the drawing" in w for w in run(client, "convert", [("Lamp.pdf", drawn["right"].read_bytes())])["warnings"])
