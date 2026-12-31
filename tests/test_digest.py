"""Two jobs that need a model: a long file on one page, and the minutes of a meeting. The model may only say what stands in the file."""
import io

import pytest
from docx import Document as Docx
from samples import MEETING
from test_helpers import act, client, got, run, send, wait, with_model, word  # noqa: F401 - client is a fixture

from app import pdf as pdfs
from app.helpers import digest, minutes

REPORT = ["# Results", "Revenue grew 12.4% to 48.2 million euros in 2025.", "Repairs of the pier cost 310 000 euros more than planned.", "The number of guests stayed the same as in the year before.", "# Outlook", "The board expects growth of 8% in 2026.", "Two boats have to be replaced before 01.05.2026."]


def of_report(system, user):
    if system.startswith("You get the numbered points"):
        return {"short": "Revenue grew to 48.2 million euros. The pier cost 999 euros.", "best": [3, 1, 9, 3]}
    return {"points": [{"text": "Sales went up to 48.2 million euros.", "quote": REPORT[1], "weight": 3}, {"text": "The pier was 500 000 euros too expensive.", "quote": REPORT[2], "weight": 3}, {"text": "Boats are to be sold next year.", "quote": "We will sell all our boats.", "weight": 3},
                       {"text": "Guests came as often as before.", "quote": REPORT[3], "weight": 1}, {"text": "Two boats must be replaced by 01.05.2026.", "quote": REPORT[6], "weight": 2}, {"text": "Sales went up to 48.2 million euros.", "quote": REPORT[1], "weight": 2}, "nonsense", {"text": 5}]}


def test_only_what_the_file_says(client, monkeypatch):
    with_model(monkeypatch, of_report)
    s = run(client, "digest", [("Report.docx", word(*REPORT))])
    h = s["helper"]
    assert [r["text"] for r in h["rows"]] == ["Sales went up to 48.2 million euros.", "Guests came as often as before.", "Two boats must be replaced by 01.05.2026."]
    assert h["short"] == "Revenue grew to 48.2 million euros." and [r["rank"] for r in h["rows"]] == [1, 0, 2]          # 999 is not in the file
    assert [r["place"]["heading"] for r in h["rows"]] == ["Results", "Results", "Outlook"] and s["result"]["filename"] == "Report - summary.docx"
    text = [p.text for p in Docx(io.BytesIO(got(client, s))).paragraphs]
    assert text[0] == "Summary: Report" and any(t.startswith("Two boats must be replaced by 01.05.2026.") for t in text)


def test_shorter_longer_and_by_hand(client, monkeypatch):
    lines = [f"Boat number {n} was repaired in the week {n} of the year." for n in range(1, 31)]

    def reply(system, user):
        if system.startswith("You get the numbered points"):
            return {"short": "", "best": []}
        return {"points": [{"text": x, "quote": x, "weight": 3 if "number 7 " in x else 1} for x in lines if x in user]}
    with_model(monkeypatch, reply)
    s = run(client, "digest", [("Boats.docx", word(*lines))])
    on = lambda s: [r["n"] for r in s["helper"]["rows"] if r["on"]]
    assert len(s["helper"]["rows"]) == 30 and len(on(s)) == 10 and 6 in on(s)
    s = act(client, s, do="size", kind="short")
    assert len(on(s)) == 5 and 6 in on(s)
    s = act(client, s, do="off", n=6)
    assert 6 not in on(s) and len(on(s)) == 5                              # the next one takes its place
    s = act(client, s, do="text", n=29, text="My own words")
    assert 29 in on(s) and s["helper"]["rows"][29]["text"] == "My own words"
    s = act(client, s, do="size", kind="long")
    assert len(on(s)) == 21 and 6 not in on(s) and 29 in on(s)
    s = act(client, s, do="short", text="All boats are fine.")
    assert "All boats are fine." in [p.text for p in Docx(io.BytesIO(got(client, s))).paragraphs]


def test_a_long_file_is_read_to_its_end(client, monkeypatch):
    lines = [f"In the month {n} the harbour had {n * 37} guests from {n} countries, as the book at the gate says." for n in range(1, 400)]
    seen = []

    def reply(system, user):
        if system.startswith("You get the numbered points"):
            return {"short": "", "best": []}
        seen.append(user)
        last = [x for x in user.split("\n") if x.startswith("In the month")][-1]
        return {"points": [{"text": last, "quote": last, "weight": 2}]}
    with_model(monkeypatch, reply)
    s = run(client, "digest", [("Guests.docx", word(*lines))])
    assert len(seen) > 2 and lines[-1] in seen[-1] and all(any(x in u for u in seen) for x in lines) and s["helper"]["rows"][-1]["text"] == lines[-1] and not s["helper"]["cut"]


def test_several_files_say_which_one(client, monkeypatch):
    with_model(monkeypatch, lambda system, user: {"short": "", "best": []} if system.startswith("You get") else {"points": [{"text": x, "quote": x, "weight": 2} for x in (REPORT[1], "The rent is 450 euros a month and paid in advance.") if x in user]})
    s = run(client, "digest", [("Report.docx", word(*REPORT)), ("Rent.docx", word("The rent is 450 euros a month and paid in advance."))])
    assert [r["place"]["file"] for r in s["helper"]["rows"]] == ["Report.docx", "Rent.docx"]
    text = "\n".join(p.text for p in Docx(io.BytesIO(got(client, s))).paragraphs)
    assert "Report.docx" in text and "Rent.docx" in text


def test_nothing_to_sum_up(client, monkeypatch):
    with_model(monkeypatch, lambda system, user: {"points": []})
    s = wait(client, send(client, "digest", text="One short line of words, nothing else.").json()["id"])
    assert s["status"] == "error" and "nothing to sum up" in s["error"]


def test_parts_are_cut_between_paragraphs():
    from app.content import Block, Document
    doc = Document("a", [Block("heading", "A", level=1), *[Block("paragraph", "x" * 900)] * 4, Block("heading", "B", level=1), Block("paragraph", "y" * 7000), Block("table", rows=[["a", "b"], ["c", ""]])])
    parts = digest._parts(type("F", (), {"doc": doc}), 3000)
    whole = "\n".join(t for _, t in parts)
    assert all(len(t) <= 3100 for _, t in parts) and whole.count("x") == 3600 and whole.count("y") == 7000 and "a | b\nc" in whole and [h for h, _ in parts][:1] == ["A"] and "B" in [h for h, _ in parts]


# ── minutes ──────────────────────────────────────────────────────────────────────────────────────
def of_meeting(system, user):
    return {"title": "Boat club weekly meeting", "date": "12.01.2026", "time": "10:00", "place": "harbour office", "chair": "Anna Miller", "secretary": "Nobody Known", "people": ["Anna Miller", "Peter Smith", "Tom Green", "Eva Invented"], "absent": ["Tom Green"],
            "topics": [{"name": "Pier repairs", "text": "The pier needs 14 new planks."}, {"name": "Money", "text": "The club has 9000 euros."}], "decisions": ["order the planks for 2,400 EUR.", "We buy 555 boats."],
            "tasks": [{"what": "call the carpenter", "who": "Peter", "due": "20.01."}, {"what": "send the invoice to all members", "who": "Laura", "due": "31.01.2026"}, {"what": "check the prices of three tents", "who": "Boris", "due": ""}, {"what": "x", "who": "", "due": ""}], "next": "26.01.2026 at 10:00"}


def test_minutes_from_notes(client, monkeypatch):
    with_model(monkeypatch, of_meeting)
    s = run(client, "minutes", [("Notes.txt", MEETING.encode())])
    h = s["helper"]
    assert (h["date"], h["time"], h["place"], h["chair"], h["secretary"]) == ("2026-01-12", "10:00", "Harbour office", "Anna Miller", "") and h["people"] == "Anna Miller, Peter Smith" and h["absent"] == "Tom Green"
    assert [t["name"] for t in h["topics"]] == ["Pier repairs"] and [d["text"] for d in h["decisions"]] == ["Order the planks for 2,400 EUR."]       # neither 9000 nor 555 is in the notes
    assert [(t["what"], t["who"], t["day"]) for t in h["tasks"]] == [("Call the carpenter", "Peter", "2026-01-20"), ("Send the invoice to all members", "Laura", "2026-01-31"), ("Check the prices of three tents", "", "")]
    assert h["missing"] == ["secretary"] and h["gaps"] == 2 and s["result"]["filename"] == "Boat club weekly meeting 2026-01-12.docx"
    d = Docx(io.BytesIO(got(client, s)))
    text = "\n".join(p.text for p in d.paragraphs)
    assert "[secretary]" in text and "12.01.2026, 10:00" in text and [[c.text for c in r.cells] for r in d.tables[0].rows][1] == ["Call the carpenter", "Peter", "20.01.2026"] and d.tables[0].cell(3, 1).text == "[who]"
    calendar = got(client, s, "ics").decode()
    assert calendar.count("BEGIN:VEVENT") == 2 and "DTSTART;VALUE=DATE:20260120" in calendar


def test_minutes_by_hand(client, monkeypatch):
    with_model(monkeypatch, of_meeting)
    s = run(client, "minutes", text=MEETING)
    s = act(client, s, do="field", field="secretary", text="Peter Smith")
    s = act(client, s, do="field", field="people", text="Anna Miller, Peter Smith,, Eva Brown")
    s = act(client, act(client, s, do="add", kind="tasks"), do="text", kind="tasks", n=3, field="what", text="Paint the office")
    s = act(client, act(client, s, do="text", kind="tasks", n=3, field="due", text="1.3."), do="text", kind="tasks", n=3, field="who", text="Eva Brown")
    s = act(client, s, do="off", kind="tasks", n=2)
    h = s["helper"]
    assert h["tasks"][3]["day"] == "2026-03-01" and h["people"] == "Anna Miller, Peter Smith, Eva Brown" and h["gaps"] == 0 and h["count"] == 3
    text = [[c.text for c in r.cells] for r in Docx(io.BytesIO(got(client, s))).tables[0].rows]
    assert text[-1] == ["Paint the office", "Eva Brown", "01.03.2026"] and len(text) == 4
    s = act(client, s, do="field", field="date", text="13.01.2026")
    assert s["helper"]["date"] == "2026-01-13"
    r = client.post(f"/api/jobs/{s['id']}/helper", json={"do": "field", "field": "date", "text": "soon"})
    assert r.status_code == 400 and "31.12.2025" in r.json()["detail"]


def test_the_chat_of_minutes(client, monkeypatch):
    said = iter([[{"do": "person", "name": "Tom Green", "as": "present"}, {"do": "task", "what": "Buy paint", "who": "Tom Green", "due": "1 February 2026"}], [{"do": "drop", "rows": "carpenter"}, {"do": "fill", "field": "place", "text": "Riga"}]])
    with_model(monkeypatch, lambda system, user: {"actions": next(said)} if "REQUEST" in user else of_meeting(system, user))
    s = run(client, "minutes", text=MEETING)
    for text in ("Tom was there too, and he buys paint", "the carpenter is done, the place was Riga"):
        assert client.post(f"/api/jobs/{s['id']}/chat", json={"text": text}).status_code == 200
        while (s := wait(client, s["id"]))["chatting"]:
            pass
    h = s["helper"]
    assert h["absent"] == "" and h["people"].endswith("Tom Green") and h["place"] == "Riga" and [t["off"] for t in h["tasks"]] == [True, False, False, False] and h["tasks"][3]["day"] == "2026-02-01", s["chat"]


def test_names_in_another_case_and_dates():
    true = minutes._True("Annai Kalniņai jāzvana līdz 5. martam, Pēteris raksta")
    assert true.name("Anna Kalniņa") and true.name("Pēteris") and not true.name("Jānis") and not true.name("Anna Bērziņa")
    assert minutes._day("līdz 20.01.", "2026-01-12") == "2026-01-20" and minutes._day("05.01.", "2026-12-20") == "2027-01-05" and minutes._day("piektdien", "2026-01-12") == "" and minutes._day("31.02.", "2026-01-12") == "" and minutes._day("12.50 EUR", "") == ""


def test_language_of_the_notes(client, monkeypatch):
    notes = "Sapulce 12.01.2026. Piedalās Anna un Pēteris. Nolēmām, ka jumts jāremontē līdz vasarai. Pēteris zvana meistaram līdz 20.01."
    with_model(monkeypatch, lambda system, user: {"title": "Sapulce par jumtu", "date": "12.01.2026", "people": ["Anna", "Pēteris"], "decisions": ["Jumts jāremontē līdz vasarai."], "tasks": [{"what": "Piezvanīt meistaram", "who": "Pēteris", "due": "20.01."}]} if "Write in Latvian." in user else {})
    s = run(client, "minutes", text=notes)
    text = "\n".join(p.text for p in Docx(io.BytesIO(got(client, s))).paragraphs)
    assert "Piedalās:\tAnna, Pēteris" in text and "Nolēma" in text and "Uzdevumi" in text


def test_the_page_of_the_minutes(client, monkeypatch, tmp_path):
    with_model(monkeypatch, of_meeting)
    s = run(client, "minutes", text=MEETING)
    if "pdf" in s["helper"]["extra"]:                                       # only where Word or LibreOffice is
        with pdfs.open(got(client, s, "pdf")) as doc:
            assert len(doc) == 1 and "Call the carpenter" in doc[0].text()


# ── what a real Gemma 12B said ───────────────────────────────────────────────────────────────────
def test_the_date_of_an_amount_stands_above_its_column(client, monkeypatch, tmp_path):  # noqa: F811
    """Four of seven points were thrown away, because "31.12.2025" is not in the row of the total, and "Net turnover" stands a line above."""
    import annual_report
    annual_report.build().save(tmp_path / "a.docx")
    said = [("SIA “Ziemeļu Krasts” 2025. gada peļņa bija 11 905 EUR.", "Pārskata gada peļņa vai zaudējumi | 11 905 | 13 930"), ("Uzņēmuma kopējie aktīvi 31.12.2025. bija 103 955 EUR.", "Aktīvu kopsumma | 103 955 | 97 190"),
            ("Neto apgrozījums 2025. gadā bija 186 400 EUR.", "Neto apgrozījums | 186 400 | 171 250"), ("Pamatlīdzekļu kopējā vērtība 31.12.2025. bija 54 550 EUR.", "Pamatlīdzekļi kopā | 1 | 54 550 | 60 025")]
    wrong = [("Pasīvu kopsumma 31.12.2024. bija 103 955 EUR.", "Pasīvu kopsumma | 103 955 | 97 190"), ("Kreditori kopā 31.12.2025. bija 28 995 EUR.", "Kreditori kopā | 27 995 | 33 135")]
    with_model(monkeypatch, lambda system, user: {"short": "", "best": []} if system.startswith("You get the numbered points") else {"points": [{"text": t, "quote": q, "weight": 2} for t, q in [*said, *wrong]]})
    s = run(client, "digest", [("Gada pārskats 2025.docx", (tmp_path / "a.docx").read_bytes())], language="Latvian")
    assert sorted(r["text"] for r in s["helper"]["rows"]) == sorted(t for t, _ in said)
    assert next(r for r in s["helper"]["rows"] if r["text"].startswith("Uzņēmuma"))["quote"] == "Aktīvu kopsumma | 103 955 | 97 190"


SHORT_NOTES = "sapulce 14.01., klāt Anna un Pēteris, Ilze slima\njumts tek, meistars grib 850 EUR. nolēmām ka labojam\npēteris zvana meistaram līdz piektdienai\nvasaras svētki??? nākamreiz"


def test_a_topic_for_the_next_time_is_not_the_date_of_it(client, monkeypatch):  # noqa: F811
    reply = {"title": "Sapulce", "date": "14.01.", "people": ["Anna", "Pēteris"], "absent": ["Ilze"], "topics": [{"name": "Jumts", "text": "Tek meistars grib 850 EUR. Nolēmām ka labojam."}], "decisions": ["Nolēmām, ka jumtu labojam."], "tasks": [{"what": "Zvana meistaram", "who": "Pēteris", "due": "līdz piektdienai"}], "next": "Vasaras svētki"}
    with_model(monkeypatch, lambda system, user: reply)
    h = run(client, "minutes", text=SHORT_NOTES)["helper"]
    assert h["next"] == "" and [(t["name"], t["text"]) for t in h["topics"]] == [("Jumts", "Tek, meistars grib 850 EUR. Nolēmām, ka labojam."), ("Vasaras svētki", "Nākamreiz.")]
    for when in ("26.01.2026", "Nākamajā pirmdienā", "in two weeks", "в пятницу", "Februārī"):
        assert minutes._WHEN.search(when), when
    for what in ("Vasaras svētki", "The budget", "Ремонт крыши", "Jumta remonts"):
        assert not minutes._WHEN.search(what), what


@pytest.mark.parametrize("name, notes, rest", [("Vasaras svētki", "vasaras svētki??? nākamreiz", "Nākamreiz."), ("Summer party", "- Summer party: ask the harbour first\nother", "Ask the harbour first."), ("Jumts", "jumts\njumts tek", ""), ("Budget", "nothing about it", ""), ("", "x", ""), ("Party", "The party 20.", "")])
def test_the_rest_of_a_line_is_not_lost(name, notes, rest):
    assert minutes._rest(name, notes) == rest


@pytest.mark.parametrize("text, right", [("Nolēmām ka labojam.", "Nolēmām, ka labojam."), ("Nolēma, ka maksās.", "Nolēma, ka maksās."), ("Tāpēc ka līst.", "Tāpēc ka līst."), ("Anna teica ka brauks.", "Anna teica, ka brauks."), ("Zina kas brauks.", "Zina kas brauks.")])
def test_a_comma_before_ka(text, right):
    assert minutes._commas(text, "") == right


def test_why_the_model_is_slow_stands_on_the_page(client, monkeypatch):  # noqa: F811
    from app import jobs
    with_model(monkeypatch, lambda system, user: {"title": "Sapulce", "topics": [{"name": "Jumts", "text": "Jumts tek."}]})
    build = jobs.build_llm
    for why in ("Other programs hold 7.4 of 10 GB of graphics memory, so the AI is slow. Close what you do not need.", ""):
        def slow(cfg, why=why):
            llm = build(cfg)
            llm.slow = why
            return llm
        monkeypatch.setattr(jobs, "build_llm", slow)
        s = run(client, "minutes", text=SHORT_NOTES)
        assert s["slow"] == why and (why in s["warnings"]) == bool(why)


def test_a_year_with_a_full_stop_does_not_end_the_sentence(client, monkeypatch, tmp_path):  # noqa: F811
    """The short text ended with "un vidējais darbinieku skaits 2025.", because every year counted as the end of a sentence."""
    import annual_report
    annual_report.build().save(tmp_path / "a.docx")
    points = [("SIA “Ziemeļu Krasts” 2025. gada peļņa bija 11 905 EUR.", "Pārskata gada peļņa vai zaudējumi | 11 905 | 13 930"), ("Uzņēmuma kopējais aktīvs 31.12.2025. bija 103 955 EUR.", "Aktīvu kopsumma | 103 955 | 97 190"),
              ("Neto apgrozījums 2025. gadā bija 186 400 EUR.", "Neto apgrozījums | 186 400 | 171 250"), ("Vidējais darbinieku skaits 2025. gadā bija 4.", "Vidējais darbinieku skaits | 4 | 4")]
    short = "SIA “Ziemeļu Krasts” 2025. gada peļņa bija 11 905 EUR, un uzņēmuma kopējais aktīvs 31.12.2025. bija 103 955 EUR. Neto apgrozījums 2025. gadā bija 186 400 EUR, un vidējais darbinieku skaits 2025. gadā bija 4."
    with_model(monkeypatch, lambda system, user: {"short": short + " Zaudējumi bija 77 777 EUR.", "best": [1, 2, 3, 4]} if system.startswith("You get the numbered points") else {"points": [{"text": t, "quote": q, "weight": 2} for t, q in points]})
    assert run(client, "digest", [("Gada pārskats 2025.docx", (tmp_path / "a.docx").read_bytes())], language="Latvian")["helper"]["short"] == short
