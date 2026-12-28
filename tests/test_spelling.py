"""The dictionaries: words without their marks, invented words, the usual words of reports. And what else a run with a real small model showed:
replies that go in circles, amounts from a table with the year above them. All names and numbers are invented."""
import io
import re
import time

import pytest
from docx import Document as Docx
from fastapi.testclient import TestClient
from test_convert import Says, read, report  # noqa: F401
from test_helpers import Script, act, changing, client, got, run, send, texts_of, wait, with_model, word  # noqa: F401 - client is a fixture
from test_local import fake_llama, write_gguf  # noqa: F401

from app import jobs, server, spelling
from app.chat import _font_size
from app.content import Block, Document
from app.convert.suit import Suit
from app.convert.wishes import Tailor, look_of
from app.helpers import language, write
from app.llm import LLMError, local
from app.summarize import prompts, wording
from app.summarize.verify import SourceIndex, check_point


# ── words ────────────────────────────────────────────────────────────────────────────────────────
def test_the_language_of_a_text():
    for text, lang in (("Uzņēmums maksā par telpām katru gadu.", "lv"), ("Uznemums maksa par telpam", "lv"), ("The company pays the rent.", "en"), ("Компания платит за аренду", "ru"), ("Bilance", "lv"),
                       ("Die Firma zahlt die Miete für ein Jahr und mehr.", ""), ("Bendrovė moka už patalpas kiekvienais metais ir daugiau", ""), ("2025", ""), ("", "")):
        assert spelling.language(text) == lang, text


def test_known_and_invented_words():
    for w in ("pamatlīdzekļi", "apgrozījums", "neto", "euro", "pārklasifikācija", "Bilance"):
        assert spelling.known(w, "lv"), w
    for w in ("atsteige", "mļukšs", "Uznemums", "parskatu"):
        assert not spelling.known(w, "lv"), w
    assert spelling.known("объём", "ru") and spelling.known("payables", "en") and not spelling.known("recieve", "en") and spelling.known("anything", "xx")
    assert spelling.unknown("Jauns software un mļukšs par 10 kg, SIA Zvērkalns, reģ. nr. 5", "lv") == ["mļukšs"]        # a foreign word, a name and a short form are fine
    assert spelling.unknown("Gada atsteige", "lv", ["ATSTEIGE"]) == []


def test_marks_are_put_back():
    assert spelling.accents("Uznemums") == ("uzņēmums",) and spelling.accents("pelna") == ("peļņa",) and spelling.accents("mļukšs") == ()
    assert spelling.mended("Uznemums maksā par telpam un parskatu.", "lv") == "Uzņēmums maksā par telpām un pārskatu."
    for same in ("The company pays for its telephone lines.", "Zvērkalna partām nav.", "Kopā 5 gab. preču"):
        assert spelling.mended(same, "lv") == same
    assert spelling.mended("The compny pays", "en") == "The compny pays"
    assert "receive" in spelling.near("recieve", "en") and spelling.like("Recieve", "receive") == "Receive" and spelling.like("KOPA", "kopā") == "KOPĀ"


def test_usual_words_of_reports():
    assert dict(spelling.terms("Revenue and net profit fell, fixed assets rose", "en", "lv")) == {"revenue": "ieņēmumi", "net profit": "neto peļņa", "fixed assets": "pamatlīdzekļi"}
    assert ("pamatlīdzekļi", "fixed assets") in spelling.terms("Pamatlīdzekļu vērtība", "lv", "en") and spelling.terms("Revenue", "en", "en") == [] and spelling.terms("Revenue", "", "lv") == []
    for r in spelling._terms():
        assert not spelling.unknown(r["lv"], "lv") and not spelling.unknown(r["en"], "en"), r


def test_without_the_dictionaries_nothing_is_a_mistake(monkeypatch):
    monkeypatch.setattr(spelling, "books", lambda lang: ())
    spelling.known.cache_clear()
    try:
        assert spelling.known("mļukšs", "lv") and spelling.mended("Uznemums", "lv") == "Uznemums" and spelling.unknown("mļukšs", "lv") == []
    finally:
        spelling.known.cache_clear()


# ── correcting ───────────────────────────────────────────────────────────────────────────────────
BAD = ("Šeit viss ir labi.", "Uznemums maksā par telpām, un tas ir gada parskats.", "Iekārtas ir iznomatas līdz rudenim.", "Mēs pārdodam mļukšus katru dienu.", "Peļņa pieauga par 10 procentiem.")


def test_typing_mistakes_without_ai(client):
    s = run(client, "proof", [("a.docx", word(*BAD))], task="proof")
    h = s["helper"]
    assert h["alone"] and [p.text for p in Docx(io.BytesIO(got(client, s, "clean"))).paragraphs] == [BAD[0], "Uzņēmums maksā par telpām, un tas ir gada pārskats.", "Iekārtas ir iznomātas līdz rudenim.", *BAD[3:]]
    assert h["odd"] == ["mļukšus"] and h["used"] == 3
    r = client.post("/api/jobs", data={"options": '{"mode": "proof", "helper": {"task": "translate", "language": "English"}}', "text": "Labdien"})
    assert r.status_code == 400 and "This needs the AI" in r.json()["detail"]


def test_a_language_without_dictionary_needs_the_ai(client):
    s = wait(client, send(client, "proof", text="Die Firma zahlt die Miete für ein Jahr und mehr.", task="proof").json()["id"])
    assert s["status"] == "error" and "This needs the AI" in s["error"]


def test_the_dictionary_decides_about_words(client, monkeypatch):
    lines = ["We recieve the goods in spring.", "The harbour is open all year.", "Our custmer pays in time."]
    script = with_model(monkeypatch, changing({lines[0]: "We receives the goods in spring.", lines[1]: "The harbur is open all year.", lines[2]: "Our customer pays in time."}))
    s = run(client, "proof", [("a.docx", word(*lines))], task="proof")
    items = {x["old"]: x["changes"] for x in s["helper"]["items"]}
    assert items[lines[1]][0]["why"] == language.NO_WORD and items[lines[1]][0]["off"] and not items[lines[2]][0]["off"] and not s["helper"]["alone"]
    assert items[lines[0]] and Docx(io.BytesIO(got(client, s, "clean"))).paragraphs[2].text == "Our customer pays in time." and script.calls


def test_a_file_in_two_languages(client):
    s = run(client, "proof", [("a.docx", word("Uznemums maksā par telpām katru gadu.", "The company pays the rent every single year.", "Pārskats ir par visu gadu."))], task="proof")
    assert [x["old"] for x in s["helper"]["items"]] == ["Uznemums maksā par telpām katru gadu."] and not s["helper"]["odd"]


# ── translating and writing ──────────────────────────────────────────────────────────────────────
def test_invented_words_are_asked_for_again(client, monkeypatch):
    first = {"The annual report is ready.": "Gada atsteige ir gatava.", "Revenue grew by 10.": "Ieņēmumi pieauga par 10.", "Pour the sauce.": "Uzlejiet mļukšu."}
    second = {"The annual report is ready.": "Gada pārskats ir gatavs.", "Pour the sauce.": "Uzlejiet mļukšu virsū."}
    notes = []

    def reply(system, user):
        notes.append(user)
        some = texts_of(user)
        return {"items": [{"n": n, "text": (first if len(some) > 1 else second)[t]} for n, t in some]}
    with_model(monkeypatch, reply)
    s = run(client, "proof", [("a.docx", word(*first))], task="translate", language="Latvian")
    assert [p.text for p in Docx(io.BytesIO(got(client, s))).paragraphs] == ["Gada pārskats ir gatavs.", "Ieņēmumi pieauga par 10.", "Uzlejiet mļukšu."]
    assert "annual report = gada pārskats" in notes[0] and "revenue = ieņēmumi" in notes[0] and "atsteige" in notes[1] and "do not exist in Latvian" in notes[1]
    assert [x["odd"] for x in s["helper"]["items"]] == [[], [], ["mļukšu"]] and not s["helper"]["left"]


def test_a_new_file_is_worded_again(client, monkeypatch):
    rows = [["Kas", "Cik"], ["mļukšs", "100 g"], ["Atsteige", "5 g"]]

    def reply(system, user):
        if "do not exist" in user:
            return {"items": [{"n": n, "text": {"mļukšs": "cukurs", "Atsteige": "mļukšs"}[t.split("   (")[0]]} for n, t in texts_of(user)]}
        return {"title": "Pīrāgs", "subtitle": "", "blocks": [{"kind": "heading", "text": "Sastāvdaļas"}, {"kind": "table", "rows": rows}, {"kind": "list", "items": ["Cep 5 minūtes.", "Cep 5 minūtes."]}]}
    with_model(monkeypatch, reply)
    s = run(client, "write", request="Ābolu pīrāgs", output="docx")
    assert s["helper"]["blocks"][1]["rows"] == [["Kas", "Cik"], ["cukurs", "100 g"], ["Atsteige", "5 g"]] and s["helper"]["odd"] == [[], ["Atsteige"], []]
    assert s["helper"]["blocks"][2]["items"] == ["Cep 5 minūtes."]
    s = act(client, s, do="text", n=1, text="Kas | Cik\ncukurs | 100 g")
    assert s["helper"]["odd"] == [[], [], []]


def test_a_table_that_goes_in_circles():
    rows = [["Kas", "Cik"], ["Piens", "1"], *[["Milti", "2"]] * 50, ["Sāls", "3"]]
    assert write.tidy([{"kind": "table", "rows": rows}])[0]["rows"] == [["Kas", "Cik"], ["Piens", "1"], ["Milti", "2"], ["Milti", "2"], ["Sāls", "3"]]


# ── replies that go in circles ───────────────────────────────────────────────────────────────────
def test_circles():
    assert local.circles('["Milti", "100 g"], '.encode() * 5) == 80 and local.circles("mļukšs ir ".encode() * 5) == 48
    for fine in (b'["", ""], ' * 40, b"." * 500, b"0, " * 90, b'["Kopa", "0"], ["Citi", "0"], ["Vel", "0"]', b'["Citi", "0"], ' * 3):
        assert not local.circles(fine), fine


def test_a_reply_in_circles_is_stopped_and_asked_for_again(fake_llama, tmp_path):  # noqa: F811
    round_ = '["Milti", "100 g"], '
    fake_llama.reply = ('{"rows": [' + round_ * 60 + '["end", ""]]}').encode()
    llm, asked, replies = local.LocalLLM(str(write_gguf(tmp_path / "m.gguf"))), [], []
    llm.on_reply = lambda user, raw: (asked.append(user), replies.append(raw))
    started = time.monotonic()
    data = llm.complete_json("s", "u", 3000, {"type": "object"})
    assert data == {"rows": [["Milti", "100 g"]]} or data["rows"][0] == ["Milti", "100 g"] and len(data["rows"]) < 4
    assert len(asked) == 2 and "only once" in asked[1] and all(len(r) < 80 for r in replies) and llm.heat == 0.1 and time.monotonic() - started < 20


# ── tables ───────────────────────────────────────────────────────────────────────────────────────
@pytest.fixture
def table():
    rows = [["", "31.12.2025", "31.12.2024"], ["Naudas līdzekļi", "103 955", "97 190"], ["Darbinieki", "4", "5"], ["Rādītājs", "1.76", "1.12"]]
    more = [["", "Piezīme", "Pārskata periods", "Iepriekšējais periods"], ["Neto apgrozījums\nno pamatdarbības", "8", "186 400", "171 250"]]
    return SourceIndex(Document("t", [Block("heading", "Bilance", 1), Block("table", rows=rows), Block("table", rows=more)]))


@pytest.mark.parametrize("text, quote, fits", [
    ("Naudas līdzekļi 31.12.2025. ir 103 955 EUR.", "Naudas līdzekļi | 103 955 | 97 190", True), ("Naudas līdzekļi 2025. gadā ir 103 955 EUR.", "Naudas līdzekļi | 103 955 | 97 190", True),
    ("Naudas līdzekļi 2024. gadā bija 97 190 EUR.", "Naudas līdzekļi | 103 955", True), ("Rādītājs 2025. gadā ir 1,76.", "Rādītājs | 1.76 | 1.12", True),
    ("Naudas līdzekļi 31.12.2024. ir 103 955 EUR.", "Naudas līdzekļi | 103 955 | 97 190", False), ("Naudas līdzekļi 2023. gadā ir 103 955 EUR.", "Naudas līdzekļi | 103 955 | 97 190", False),
    ("Naudas līdzekļi 2025. gadā ir 103 956 EUR.", "Naudas līdzekļi | 103 955 | 97 190", False), ("Naudas līdzekļi 2025. gadā auga.", "Naudas līdzekļi | 103 955 | 97 190", False),
    ("Neto apgrozījums 2025. gadā ir 186 400 EUR.", "Neto apgrozījums | 186 400 | 171 250", True), ("Neto apgrozījums 2024. gadā ir 171 250 EUR.", "Neto apgrozījums | 186 400 | 171 250", True),
    ("Neto apgrozījums 2024. gadā ir 186 400 EUR.", "Neto apgrozījums | 186 400 | 171 250", False), ("Neto apgrozījums 2025. gadā ir 186 400 EUR.", "Neto apgrozījums | 171 250 | 186 400", False),
    ("Darbinieki 2025. gadā ir 4.", "Citi | 4 | 5", False), ("Darbinieki 2025. gadā ir 4.", "", False)])
def test_an_amount_belongs_to_the_year_above_it(table, text, quote, fits):
    assert bool(table.row(text, quote)) is fits


# ── fonts ────────────────────────────────────────────────────────────────────────────────────────
def test_a_font_with_its_size(monkeypatch):
    monkeypatch.setattr("app.chat.measure.families", lambda: ["Arial", "Bodoni 72", "Calibri"])
    for said, both in (("Arial 10", ("Arial", 10)), ("arial, size 10,5 pt", ("Arial", 10.5)), ("Bodoni 72", ("Bodoni 72", None)), ("Bodoni 72 14", ("Bodoni 72", 14)), ("Calibri", ("Calibri", None))):
        assert _font_size(said) == both, said


def test_a_wish_for_font_and_size_at_once(read, monkeypatch):  # noqa: F811
    monkeypatch.setattr("app.chat.measure.families", lambda: ["Arial", "Calibri"])
    out = Tailor(read, Suit(), Says({"do": "font", "value": "Arial 10"})).run("Arial 10")
    look = look_of(out.version, read)
    assert (look.font, look.size) == ("Arial", 10) and out.done == ["Font Arial, text size 10"] and not out.failed


# ── the check of a report ────────────────────────────────────────────────────────────────────────
def test_the_check_names_typing_mistakes(client):
    s = wait(client, send(client, "check", [("a.docx", word("# Gada parskats", "Uznemums maksā par telpām Zvērkalnā.", "Iekārtas ir iznomātas SIA Mļukšs līdz rudenim.", "Mēs pārdodam mļukšus katru dienu.", "The company pays its telephone bills."))]).json()["id"])
    found = [f for f in s["audit"]["findings"] if f["title"] == "A typing mistake?"]
    assert [f["detail"] for f in found] == ['"parskats" is not in the dictionary. Maybe this is meant: "pārskats".', '"Uznemums" is not in the dictionary. Maybe this is meant: "Uzņēmums".']
    assert s["audit"]["counts"]["words"] > 10 and all(f["level"] == "look" and f["spots"] for f in found)


# ── a second model for Latvian ───────────────────────────────────────────────────────────────────
def two_models(monkeypatch, missing=False):
    """The names of the files that were loaded, one after the other."""
    loaded = []

    def reply(system, user):
        if system.startswith("You write a file"):
            return {"title": "Pīrāgs", "subtitle": "", "blocks": [{"kind": "text", "text": "Cep vienu stundu."}]}
        return {"items": [{"n": n, "text": t} for n, t in texts_of(user)]}

    def build(cfg):
        if missing and cfg.model_path == "lv.gguf":
            raise LLMError("The file is not there.")
        loaded.append(cfg.model_path)
        return Script(reply)
    monkeypatch.setattr(server, "_provider", lambda: server.ProviderConfig(mode="local", model_path="main.gguf", writer_path="lv.gguf"))
    monkeypatch.setattr(jobs, "build_llm", build)
    return loaded


def test_latvian_texts_go_to_their_own_model(client, monkeypatch):
    loaded = two_models(monkeypatch)
    for lang, text, task, which in (("Latvian", "The company pays the rent.", "translate", "lv.gguf"), ("German", "The company pays the rent.", "translate", "main.gguf"), ("", "Uzņēmums maksā par telpām katru gadu.", "proof", "lv.gguf"), ("", "The company pays the rent.", "proof", "main.gguf")):
        run(client, "proof", text=text, task=task, **({"language": lang} if lang else {}))
        assert loaded == [which], (lang, text)
        loaded.clear()
    s = run(client, "write", request="Ābolu pīrāgs ar kanēli astoņiem cilvēkiem", output="docx")
    assert loaded == ["lv.gguf"] and not [w for w in s["warnings"] if "pages are not shown" not in w]
    loaded.clear()
    run(client, "write", request="An apple pie for the whole family", output="docx")
    run(client, "write", [("a.docx", word("Uzņēmums maksā par telpām katru gadu."))], request="Vēstule īpašniekiem par telpām", output="docx")
    assert loaded == ["main.gguf", "main.gguf"]                 # facts from a file are for the one that understands more


def test_when_the_second_model_is_gone_the_first_one_writes(client, monkeypatch):
    loaded = two_models(monkeypatch, missing=True)
    s = run(client, "proof", text="The company pays the rent.", task="translate", language="Latvian")
    assert loaded == ["main.gguf"] and "The model for Latvian texts did not load, so the other one wrote them: The file is not there." in s["warnings"]


def test_the_second_model_is_kept_in_the_settings(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "HOME", tmp_path)
    monkeypatch.setattr(server, "SETTINGS_FILE", tmp_path / "settings.json")
    with TestClient(server.app, base_url="http://127.0.0.1", headers={"X-Klade": "1"}) as c:
        assert c.put("/api/settings", json={"mode": "local", "modelPath": "a.gguf", "writerPath": '"C:\\m\\lv.gguf"'}).json()["writerPath"] == "C:\\m\\lv.gguf"
        assert c.put("/api/settings", json={"mode": "local", "modelPath": "b.gguf"}).json()["writerPath"] == "C:\\m\\lv.gguf" and server._provider().writer_path == "C:\\m\\lv.gguf"
        assert c.put("/api/settings", json={"mode": "local", "modelPath": "b.gguf", "writerPath": ""}).json()["writerPath"] == ""


# ── right numbers, written another way ───────────────────────────────────────────────────────────
def test_thousands_may_be_written_another_way():
    line = "The harbour served 1 240 boats in 2025. The pier cost 310 000 euros."
    index = SourceIndex(Document("t", [Block("paragraph", line)]))
    for text, fits in (("1,240 boats came in 2025.", True), ("The pier cost 310000 euros.", True), ("The pier cost 310.000 euros.", True), ("1,204 boats came in 2025.", False), ("The pier cost 31 000 euros.", False)):
        assert check_point(index, text, line, True) is fits and index.numbers_known(text) is fits, text
    said = [{"kind": "text", "text": "Fee 1450.00 euro until 7th March 2027, 1 455.00 later."}]
    assert write._strange(said, Document("t", [Block("paragraph", "The fee is 1 450.00 euro. It ends on 07.03.2027.")])) == [["1 455.00"]]


def test_a_title_from_our_own_examples_is_not_used():
    assert wording.copied("Elektriskie furgoni samazina degvielas izmaksas", "Gada pārskats") and wording.copied("Electric Vans Cut Fuel Costs", "Annual report")
    assert not wording.copied("Electric vans arrive in May", "We ordered two electric vans.") and not wording.copied("Revenue grew", "Annual report")
    text = prompts.REDUCE_SYSTEM + prompts.TITLE_SYSTEM
    for title in re.findall(r'at most 9 words \("([^"]+)"\)', text):
        assert wording.copied(title, ""), title


def test_a_date_may_be_written_out():
    old = "A new pier was opened on 14.05.2025 and cost 310 000 euros."
    for new, fits in (("Jauns mols tika atklāts 2025. gada 14. maijā un izmaksāja 310 000 eiro.", True), ("The pier was opened on 14 May 2025 and cost 310 000 euros.", True), ("On May 14, 2025, the pier opened for 310 000 euros.", True),
                      ("Причал открыт 14 мая 2025 года за 310 000 евро.", True), ("Jauns mols tika atklāts 2025. gada 15. maijā un izmaksāja 310 000 eiro.", False), ("Jauns mols tika atklāts 2025. gada 14. martā un izmaksāja 310 000 eiro.", False)):
        assert language._fine(old, new, "translate", False) is fits, new


def test_a_latvian_title_has_real_words():
    """What a real model wrote for a chart: "Aktīvu kopsumma pieaugst sevš"."""
    from app.models import JobOptions
    from app.summarize.pipeline import summarize
    lines = ["Aktīvu kopsumma ir 103 955 eiro.", "Nauda ir 31 220 eiro.", "Laivu noma ir 180 150 eiro.", "Darbinieku skaits ir 4."]

    def reply(system, user):
        if "point_ids" in user:
            return {"deck_title": "Pārskats pieaugst", "deck_subtitle": "", "mood": "calm", "slides": [{"type": "bullets", "point_ids": ["p1", "p2"], "title": "Aktīvu kopsumma pieaugst sevš", "visual_id": "none"}, {"type": "bullets", "point_ids": ["p3", "p4"], "title": "Laivu noma un darbinieki", "visual_id": "none"}]}
        return {"points": [{"text": t, "quote": t, "topic": ""} for t in lines], "figures": []}
    doc = Document("Gada pārskats", [Block("heading", "Rezultāti", 1), *(Block("paragraph", t) for t in lines)])
    plan, *_ = summarize(doc, Script(reply), JobOptions(mode="summarize"), lambda *a: None, lambda: False)
    titles = [s.title for s in plan.sections]
    assert "Laivu noma un darbinieki" in titles and not any("sevš" in t for t in titles) and plan.title == "Gada pārskats"
