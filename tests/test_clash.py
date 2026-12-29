"""Sentences that contradict each other. The model only names two places, everything it says is looked at again by Klade."""
import io
import time

import planted
import pytest
from actor import Actor
from docx import Document
from test_helpers import client, got, run, wait, with_model  # noqa: F401 - client is a fixture

from app.check import clash
from app.check.rules import Check
from app.convert import pieces
from app.convert.suit import Read
from app.llm.base import LLMError

TEXTS = ["The company rents out boats in the harbour of Northport.", "The company has no loans.", "The company employed 12 people during the year.", "Berths are rented out for a whole year.",
         "In 2024 the company had 9 employees.", "The bank loan is repaid every month until 2030.", "All 15 employees work in Northport.", "The harbour has 60 berths for guests."]
ROWS = [("", "2025", "2024"), ("Turnover", "1 240 500", "1 010 300"), ("Long-term loans", "45 000", "60 000"), ("Profit for the year", "340 300", "210 200")]


def report(texts=TEXTS, rows=ROWS) -> bytes:
    doc = Document()
    doc.add_heading("Management report 2025", 1)
    for x in texts[:4]:
        doc.add_paragraph(x)
    t = doc.add_table(rows=len(rows), cols=3)
    for r, row in enumerate(rows):
        for c, x in enumerate(row):
            t.cell(r, c).text = x
    doc.add_heading("Notes", 1)
    for x in texts[4:]:
        doc.add_paragraph(x)
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def checked(folder, texts=TEXTS):
    (path := folder / "report.docx").write_bytes(report(texts))
    return Check(Read.of(pieces.read(path, ".docx", folder)))


def names(pairs):
    return [(p["a"]["text"], p["b"]["text"]) for p in pairs]


def test_two_places_that_cannot_both_be_true(tmp_path):
    got_ = clash.find(checked(tmp_path), Actor(), "English")
    said = names(got_)
    assert ("The company has no loans.", "The bank loan is repaid every month until 2030.") in said
    assert ("The company has no loans.", "Long-term loans \u2013 2025: 45 000, 2024: 60 000") in said
    assert ("The company employed 12 people during the year.", "All 15 employees work in Northport.") in said
    assert not any("berth" in x.lower() for p in said for x in p)                               # the second look threw it out
    assert all(p["why"] == "One says yes, the other says no." for p in got_)


@pytest.mark.parametrize("a, b, fine", [
    (("In 2024 the company had 9 employees.", False), ("In 2025 all 15 employees work in Riga.", False), False),        # each has its own year
    (("Turnover was 1 240 500 euros.", False), ("Turnover | 2025: 1 240 500, 2024: 1 010 300", True), False),           # the sentence has the amount of the table
    (("Turnover was 1 340 500 euros.", False), ("Turnover | 2025: 1 240 500, 2024: 1 010 300", True), True),
    (("Loans | 2025: 5", True), ("Loans | 2025: 7", True), False), (("The company has no loans.", False), ("The company has no loans.", False), False),
    (("The company has no loans.", False), ("The loan is repaid until 2030.", False), True)])
def test_what_can_be_a_contradiction_at_all(a, b, fine):
    assert clash.possible(clash.Place(*a), clash.Place(*b)) is fine


def test_a_year_to_come_is_no_year_a_sentence_is_about():
    a, b = clash.Place("In 2025 the company had no loans."), clash.Place("The loan is repaid every month until 2030.")
    assert clash.possible(a, b, 2025) and not clash.possible(a, clash.Place("In 2024 it had a loan."), 2025)


class Says(Actor):
    """Names the pairs it is told to, and calls every one of them a contradiction"""

    def __init__(self, pairs, why="They differ."):
        super().__init__()
        self.pairs, self.why, self.looks = pairs, why, 0

    def good(self, system, user, schema):
        if system.startswith("You look for places"):
            return {"pairs": [{"a": a, "b": b, "why": ""} for a, b in self.pairs]}
        self.looks += 1
        return {"a_says": "", "b_says": "", "same_time": "yes", "both_true": "no", "why": self.why}


def test_invented_numbers_and_places_are_left_out(tmp_path, monkeypatch):
    monkeypatch.setattr(clash, "OWN", 0)
    check = checked(tmp_path)
    model = Says([(1, 1), (0, 3), (999, 2), (2, "x"), (None, 4)])
    assert clash.find(check, model, "English") == [] and model.looks == 0
    n = {p.text: i for i, p in enumerate(clash.places(check), 1)}
    one, two = n["The company employed 12 people during the year."], n["All 15 employees work in Northport."]
    assert [p["why"] for p in clash.find(check, Says([(two, one)], "12 is not 15."), "English")] == ["12 is not 15."]
    assert [p["why"] for p in clash.find(check, Says([(two, one)], "The company has 27 people."), "English")] == [""]             # a number nobody wrote
    row = n["Turnover \u2013 2025: 1 240 500, 2024: 1 010 300"]
    boats = n["The company rents out boats in the harbour of Northport."]
    assert clash.find(check, Says([(boats, row)]), "English", known=("The company rents out boats in the harbour of Northport.",)) == []      # the rules have said it already


def test_one_sentence_does_not_disagree_with_everything(tmp_path, monkeypatch):
    monkeypatch.setattr(clash, "OWN", 0)
    check = checked(tmp_path)
    many = [(2, i) for i in range(3, 12)]
    out = clash.find(check, Says(many), "English")
    assert len(out) == 2 and all("The company has no loans." in p for p in names(out))


@pytest.mark.parametrize("lang", planted.REPORTS)
def test_klade_looks_again_at_what_the_model_has_not_named(tmp_path, lang):
    path = planted.write(tmp_path / "a.docx", lang)
    all_ = clash.places(Check(Read.of(pieces.read(path, ".docx", tmp_path))))
    pairs = [(all_[a].text, all_[b].text) for a, b in clash.own(all_, 2025)]
    found, other = planted.judged(lang, pairs)
    assert set(found) == set(planted.REPORTS[lang][4]) and len(other) < 3 and len(pairs) <= clash.OWN
    model = Says([])                                            # it names nothing, and finds all of them wrong when it is asked
    out = clash.find(Check(Read.of(pieces.read(path, ".docx", tmp_path))), model, "English")
    assert len(planted.judged(lang, names(out))[0]) >= 5 and model.looks <= clash.OWN


@pytest.mark.parametrize("texts, n", [
    (("Sabiedrība nenodarbojas ar eksportu.", "Eksports uz Somiju pieauga par 12%."), 1), (("Vienīgais dalībnieks ir SIA Baltā Egle.", "Kapitāla daļas pieder trim dalībniekiem."), 1), (("Компания не участвует в судебных делах.", "В суде рассматривается иск бывшего клиента."), 1),
    (("All 8 employees live in Northport.", "On average 6 people worked for the company in 2025."), 1), (("The company is owned by two shareholders.", "Baltic Timber Ltd is the sole owner of the company."), 1), (("There were no important events after the end of the year.", "In 2026 the company plans to buy a crane."), 0),
    (("There were no important events after the end of the year.", "In March 2026 the warehouse burned down."), 1), (("The loan is repaid every month.", "The loan is pledged with a building."), 0), (("All 15 employees work in Riga.", "In 2024 there were 9 employees."), 0),
    (("There were no important events after the end of the year.", "The contract ends in 2026, the term of the lease is 31.12.2026."), 0), (("The boats are blue, which is no important matter.", "Guests from abroad like them."), 0),
    ((f"Loans are measured at cost, {'which is explained in the notes and in the policy of the group, ' * 3}and no loan is discounted.", "The bank loan is repaid every month."), 0),      # explains how it is accounted for
    (("Klienti maksā rēķinus no 1. līdz 5. datumam un gada beigās.", "Klienti ir arī uzņēmumi."), 0)])                     # "no" is "from" in Latvian
def test_pairs_worth_a_second_look(texts, n):
    assert len(clash.own([clash.Place(x) for x in texts], 2025)) == n


def test_one_sentence_does_not_take_all_the_time():
    all_ = [clash.Place("The company has no loans."), *[clash.Place(f"Loan number {n} is repaid every month.") for n in range(9)], clash.Place("The company has no branches."), clash.Place("The branch in Riga is open."), clash.Place("No loans | page: 7", True)]
    pairs = clash.own(all_, 2025)
    assert len(pairs) == 4 and (10, 11) in pairs


def test_a_dash_in_the_table_is_no_loan():
    said = clash.Place("The company has no loans.")
    assert not clash.own([said, clash.Place("Loans \u2013 31.12.2025: -, 31.12.2024: 44 000", True)], 2025) and clash.own([said, clash.Place("Loans \u2013 31.12.2025: 38 000, 31.12.2024: -", True)], 2025)


class Doubts(Says):
    """The answers of a real model about "never": the time is another one, or both are true, but"""

    def __init__(self, both, sure):
        super().__init__([])
        self.both, self.sure, self.users = both, sure, []

    def good(self, system, user, schema):
        self.users.append((system, user, schema))
        if system.startswith("Somebody compared two places"):
            return {"one_is_wrong": self.sure}
        return {"pairs": []} if system.startswith("You look for places") else {"a_says": "", "b_says": "", "same_time": "no", "both_true": self.both, "why": "It never paid any, but in 2024 it did."}


@pytest.mark.parametrize("both, sure, n", [("no", "no", 1), ("yes", "yes", 1), ("yes", "no", 0)])
def test_never_is_meant_for_every_time(tmp_path, both, sure, n):
    model = Doubts(both, sure)
    out = clash.find(checked(tmp_path, ["The company has never paid dividends.", "The boats are blue.", "The berths are long.", "The sun shines.", "Dividends of 10 000 euros were paid in 2024.", "Guests like it.", "It rains.", "The end is near."]), model, "English")
    assert [p["why"] for p in out] == ["It never paid any, but in 2024 it did."] * n
    looks = [(user, schema) for system, user, schema in model.users if system.startswith("You check whether")]
    assert len(looks) == 1 and "same_time" not in looks[0][1]["properties"] and "The document is about the year 2025.\n" in looks[0][0] and "names no year" not in looks[0][0]


@pytest.mark.parametrize("why, language, other, right", [
    ("12 people and 15 employees are not the same number.", "Russian", "Людей 12 и 15.", "Людей 12 и 15."), ("Place A says no while Place B says yes.", "English", "12 is not 15.", "12 is not 15."), ("A saka 12, bet B saka 15.", "Latvian", "", ""), ("12 nav 15.", "Latvian", "Citādi.", "12 nav 15."), ("A group of 12 is not 15.", "English", "", "A group of 12 is not 15."),
    ("2. punktā teikts 12.", "Latvian", "", ""), ("В одном месте 12, а в другом 15.", "Russian", "", "В одном месте 12, а в другом 15.")])
def test_a_reason_people_can_use(tmp_path, monkeypatch, why, language, other, right):
    monkeypatch.setattr(clash, "OWN", 0)
    check = checked(tmp_path)
    n = {p.text: i for i, p in enumerate(clash.places(check), 1)}

    class Two(Says):
        def good(self, system, user, schema):
            data = super().good(system, user, schema)
            return {"pairs": [{**p, "why": other} for p in data["pairs"]]} if "pairs" in data else data
    out = clash.find(check, Two([(n["The company employed 12 people during the year."], n["All 15 employees work in Northport."])], why), language)
    assert [p["why"] for p in out] == [right]


def test_a_long_document_is_read_in_parts_and_far_places_meet():
    filler = [clash.Place(f"Department {chr(65 + i % 26)}{chr(97 + i // 26)} keeps {'very ' * 20}careful records about matter {chr(97 + i % 26) * 5}.") for i in range(400)]
    all_ = [clash.Place("The company has no loans."), *filler, clash.Place("The credit line of the bank is used up."), *[clash.Place(f"Loans | 2025: {i}", True, "Balance") for i in range(30)]]
    texts = [i for i, x in enumerate(all_) if not x.row]
    readings = clash._readings(all_, texts, 7000)
    assert len(readings) <= clash.READINGS and all(len(x) <= 7600 for x in readings)
    assert any({0, 401} <= clash._in(x) for x in readings)


@pytest.mark.parametrize("lang", planted.REPORTS)
def test_what_belongs_together_is_read_together(tmp_path, lang):
    path = planted.write(tmp_path / "a.docx", lang)
    check = Check(Read.of(pieces.read(path, ".docx", tmp_path)))
    all_ = clash.places(check)
    about, rare = clash.together(all_, 2025)
    at = lambda words: next(i for i, x in enumerate(all_) if words in x.text)
    for a, b in planted.REPORTS[lang][4]:
        assert clash.possible(all_[at(a)], all_[at(b)]) and any({at(a), at(b)} <= set(g) for g in about), (a, b)
    assert planted.judged(lang, [(all_[at(b)].text, all_[at(a)].text) for a, b in planted.REPORTS[lang][4]]) == (planted.REPORTS[lang][4], [])


@pytest.mark.parametrize("mood", ["wild", "broken"])
def test_a_model_that_answers_nonsense(tmp_path, mood):
    check = checked(tmp_path)
    here = {p.text for p in clash.places(check)}
    for seed in range(12):
        try:
            out = clash.find(check, Actor(mood, seed), "Latvian")
        except LLMError:
            assert mood == "broken"
            continue
        assert all(p[k]["text"] in here for p in out for k in "ab") and len(out) <= clash.MOST


# ── in the window ────────────────────────────────────────────────────────────────────────────────
def closer(client, job, **more):
    r = client.post(f"/api/jobs/{job['id']}/closer", **more)
    assert r.status_code == 200, r.text
    for _ in range(600):
        s = client.get(f"/api/jobs/{job['id']}").json()
        if s["audit"]["helping"]["status"] != "working":
            return s
        time.sleep(0.05)
    raise AssertionError(s)


@pytest.fixture
def played(monkeypatch):
    from app import jobs, server
    from app.models import ProviderConfig
    model = Actor()
    monkeypatch.setattr(jobs, "build_llm", lambda cfg: model)
    monkeypatch.setattr(server, "_provider", lambda: ProviderConfig(mode="api", api_key="x"))
    return model


def test_the_model_reads_only_when_it_is_asked(client, played):
    job = run(client, "check", [("Report.docx", report())])
    assert played.asked == [] and job["audit"]["read"] is False and job["audit"]["sentences"] and not job["stats"]["ai_used"]
    before = [f["key"] for f in job["audit"]["findings"]]
    job = closer(client, job)
    more = [f for f in job["audit"]["findings"] if f["level"] == "maybe"]
    assert job["audit"]["read"] and job["stats"]["ai_used"] and len(more) == 3
    assert [f["key"] for f in job["audit"]["findings"]][:len(before)] == before                 # what is sure stands first and stays
    f = next(f for f in more if f["pair"]["quote"].startswith("The bank loan"))
    assert f["quote"] == "The company has no loans." and f["title"] == "Do these two places agree?" and f["why"] and f["pair"]["place"] == "Notes"
    doc = Document(io.BytesIO(got(client, job)))
    said = [c.text for c in doc.comments]
    assert "Do these two places agree? The other place says: \"The bank loan is repaid every month until 2030.\"" in said
    assert "Do these two places agree? The other place says: \"The company has no loans.\"" in said


def test_the_reasons_are_in_the_language_of_the_window(client, played):
    job = run(client, "check", [("Report.docx", report())])
    closer(client, job)
    assert all('"why" in English.' in user for _, user in played.asked)
    played.asked.clear()
    closer(client, job, json={"window": "lv"})
    assert played.asked and all('"why" in Latvian.' in user for _, user in played.asked)


def test_a_corrected_sentence_disagrees_no_more(client, played):
    job = closer(client, run(client, "check", [("Report.docx", report())]))
    asked = len(played.asked)
    f = next(f for f in job["audit"]["findings"] if f["quote"].startswith("The company employed 12"))
    spot = next(s for s in f["spots"] if "12" in s["text"])
    job = client.post(f"/api/jobs/{job['id']}/fix", json={"changes": [{"src": spot["src"], "text": spot["text"].replace("12", "15")}]}).json()
    left = [f for f in job["audit"]["findings"] if f["level"] == "maybe"]
    assert len(left) == 2 and all("loan" in f["quote"] + f["pair"]["quote"] for f in left) and len(played.asked) == asked                 # nobody asked the model again
    job = client.post(f"/api/jobs/{job['id']}/okay", json={"key": left[0]["key"]}).json()
    assert [f["key"] for f in job["audit"]["okay"]] == [left[0]["key"]]
    job = client.post(f"/api/jobs/{job['id']}/unfix").json()
    assert sum(f["level"] == "maybe" for f in job["audit"]["findings"]) == 2


def test_it_is_still_there_in_the_last_files(client, played):
    from app.server import manager
    job = closer(client, run(client, "check", [("Report.docx", report())]))
    keys = {f["key"] for f in job["audit"]["findings"]}
    manager.delete(job["id"])
    asked = len(played.asked)
    client.post(f"/api/recent/{job['id']}")
    again = wait(client, job["id"])
    assert {f["key"] for f in again["audit"]["findings"]} == keys and again["audit"]["read"] and len(played.asked) == asked


def test_the_chat_can_ask_for_it(client, monkeypatch):
    from app import jobs, server
    from app.models import ProviderConfig

    class Both(Actor):
        def good(self, system, user, schema):
            return {"actions": [{"do": "clash"}]} if system.startswith("You carry out") else super().good(system, user, schema)
    monkeypatch.setattr(jobs, "build_llm", lambda cfg: Both())
    monkeypatch.setattr(server, "_provider", lambda: ProviderConfig(mode="api", api_key="x"))
    job = run(client, "check", [("Report.docx", report())])
    client.post(f"/api/jobs/{job['id']}/chat", json={"text": "do any sentences contradict each other?"})
    for _ in range(600):
        s = client.get(f"/api/jobs/{job['id']}").json()
        if not s["chatting"]:
            break
        time.sleep(0.05)
    assert s["chat"][-1]["done"] == ["Places that may contradict each other: 3"], s["chat"][-1]
    assert sum(f["level"] == "maybe" for f in s["audit"]["findings"]) == 3


def test_without_a_model_and_with_one_that_fails(client, monkeypatch):
    from app import jobs, server
    from app.models import ProviderConfig
    monkeypatch.setattr(server, "_provider", lambda: ProviderConfig(mode="local", model_path=""))
    job = run(client, "check", [("Report.docx", report())])
    n = len(job["audit"]["findings"])
    s = closer(client, job)
    assert s["audit"]["helping"]["status"] == "error" and "Open Settings" in s["audit"]["helping"]["error"] and not s["audit"]["read"] and len(s["audit"]["findings"]) == n

    class Down(Actor):
        def complete(self, *a, **k):
            raise LLMError("The model stopped.")
    monkeypatch.setattr(jobs, "build_llm", lambda cfg: Down())
    monkeypatch.setattr(server, "_provider", lambda: ProviderConfig(mode="api", api_key="x"))
    s = closer(client, job)
    assert s["audit"]["helping"]["error"] == "The model stopped." and len(s["audit"]["findings"]) == n


def test_it_can_be_stopped(client, monkeypatch):
    from app import jobs, server
    from app.models import ProviderConfig
    monkeypatch.setattr(jobs, "build_llm", lambda cfg: Actor(pause=1.5))
    monkeypatch.setattr(server, "_provider", lambda: ProviderConfig(mode="api", api_key="x"))
    job = run(client, "check", [("Report.docx", report())])
    client.post(f"/api/jobs/{job['id']}/closer")
    assert client.post(f"/api/jobs/{job['id']}/closer").status_code == 409
    assert client.post(f"/api/jobs/{job['id']}/okay", json={"key": "0" * 16}).status_code == 409
    client.delete(f"/api/jobs/{job['id']}/chat")
    for _ in range(200):
        s = client.get(f"/api/jobs/{job['id']}").json()
        if s["audit"]["helping"]["status"] != "working":
            break
        time.sleep(0.05)
    assert s["audit"]["helping"]["status"] == "cancelled" and not s["audit"]["read"]
