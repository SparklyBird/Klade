"""One sentence becomes jobs, one after the other."""
import json

import pytest
from samples import make
from test_helpers import client, send, wait, with_model, word  # noqa: F401 - client is a fixture

from app import plan


@pytest.fixture(scope="module")
def files(tmp_path_factory):
    return make(tmp_path_factory.mktemp("plan"))


@pytest.mark.parametrize("text, exts, jobs", [
    ("Hide the names, then translate it to English", [".docx"], ["hide", "translate:English"]),
    ("hide names and make a pdf", [".docx"], ["hide", "pdf"]),
    ("paslēp vārdus un pārtulko krievu valodā", [".docx"], ["hide", "translate:Russian"]),
    ("Pārtulko latviski, pēc tam uztaisi PDF", [".docx"], ["translate:Latvian", "pdf"]),
    ("спрячь имена, потом переведи на английский", [".docx"], ["hide", "translate:English"]),
    ("make slides", [".pdf"], ["summarize"]),
    ("Put the receipts into a table", [".jpg", ".jpg"], ["receipts"]),
    ("izskaidro līgumu vienkāršos vārdos", [".docx"], ["contract"]),
    ("fill in the form", [".docx", ".docx"], ["form"]),
    ("sakārto failus", [".pdf"] * 5, ["names"]),
    ("When does it end?", [".docx"], ["ask"]),
    ("Kāpēc samazinājās peļņa?", [".docx"], ["explain"]),
    ("Write a letter to the landlord about the broken heating", [], ["write"]),
    ("vadības ziņojums", [".docx"], ["explain"]),
    ("reply to this e-mail", [".eml"], ["mail"]),
    ("which invoices are unpaid", [".pdf", ".csv"], ["paid"]),
    ("hide the names, but leave Anna Miller", [".docx"], []),           # this needs the model
    ("translate it", [".docx"], []),
    ("do something nice", [".docx"], []),
    ("find sentences that contradict each other", [".docx"], ["check"]),
    ("atrodi pretrunas un uztaisi PDF", [".docx"], ["check", "pdf"]),
    ("Calculate the salaries for January 2027", [".xlsx"], ["calc"]),
    ("aprēķini PVN un uztaisi PDF", [".xlsx"], ["calc", "pdf"]),
    ("рассчитай отпускные", [".xlsx"], ["calc"]),
    ("calculate the salaries with two dependants for everybody", [".xlsx"], []),
    ("turn this PDF into Word", [".pdf"], ["word"]),
    ("Pārveido PDF par Word", [".pdf"], ["word"]),
    ("turn the scan into Word, then translate it into English", [".pdf"], ["word", "translate:English"]),
    ("hide the names, then turn it into a PDF", [".docx"], ["hide", "pdf"]),
    ("rotate the pages", [".pdf"], ["pages"]),
    ("Sum it up", [".pdf"], ["digest"]),
    ("write a summary of this report", [".docx"], ["digest"]),
    ("write a summary of my holiday", [], ["write"]),
    ("kopsavilkums latviešu valodā", [".pdf"], ["digest:Latvian"]),
    ("Uzraksti sapulces protokolu", [".txt"], ["minutes"]),
    ("write the minutes of the meeting from these notes", [".txt"], ["minutes"]),
    ("join the tables", [".xlsx", ".xlsx"], ["join"]),
    ("Apvieno tabulas", [".xlsx", ".csv"], ["join"]),
    ("объедини таблицы", [".xlsx", ".xlsx"], ["join"]),
    ("join the PDFs", [".pdf", ".pdf"], ["pages"]),
    ("Pieliec zīmogu", [".pdf"], ["stamp"]),
    ("add page numbers", [".pdf"], ["stamp"]),
    ("put the stamp paid on it", [".pdf"], ["stamp"]),
    ("поставь печать", [".pdf"], ["stamp"]),
    ("turn it into a PDF, then sign it", [".docx"], ["pdf", "stamp"]),
    ("Make a timesheet", [], ["hours"]),
    ("sagatavo darba laika uzskaiti", [".xlsx"], ["hours"]),
    ("Jūras iela 1, Rīga -> Brīvības iela 5, Rīga", [".docx", ".xlsx"], ["swap"]),
    ("Nomaini „Zilais vilnis” uz „Baltais vilnis”", [".docx"], ["swap"]),
    ('change "A" to "B" and then make a PDF', [".docx"], []),            # two jobs, this needs the model
    ("A -> B and then make a PDF", [".docx"], []),
])
def test_short_wishes_need_no_model(text, exts, jobs):
    assert [s["job"] + (f":{s['language']}" if s["language"] else "") for s in plan.by_words(text, exts)] == jobs


def test_a_change_brings_its_words_along():
    assert plan.by_words("Nomaini 2025 -> 2026; Jūras iela 1 -> Brīvības iela 5", [".docx"])[0]["wish"] == "2025 -> 2026; Jūras iela 1 -> Brīvības iela 5"
    assert plan.problem([plan.step("swap"), plan.step("pdf")], [".docx", ".docx"]) == "This works with one file at a time." and plan.problem([plan.step("swap"), plan.step("pdf")], [".docx"]) == ""


@pytest.mark.parametrize("text, job", [("Make payslips", "slips"), ("sagatavo algas lapiņas", "slips"), ("сделай расчётные листы", "slips"), ("make a payment file", "pay"), ("uztaisi maksājumu failu", "pay"), ("сделай файл платежей", "pay"), ("make reconciliation statements", "balance"),
                                       ("Sagatavo salīdzināšanas aktus", "balance"), ("сделай акт сверки", "balance"), ("check the VAT numbers", "partners"), ("pārbaudi partnerus", "partners"), ("проверь партнёров", "partners"), ("reconcile the lists", "match"), ("сверка списков", "match"), ("check for mistakes", "check")])
def test_wishes_of_an_accountant(text, job):
    assert [s["job"] for s in plan.by_words(text, [".xlsx"])] == [job]


def test_a_stamp_is_told_which_one():
    assert plan.by_words("put the stamp paid on it", [".pdf"])[0]["wish"] == "put the stamp paid on it"
    assert plan.problem([plan.step("stamp"), plan.step("pages")], [".pdf", ".pdf"]) and not plan.problem([plan.step("hours"), plan.step("pdf")], [])


def test_a_check_is_told_to_read_the_text():
    assert [s["wish"] for s in plan.by_words("find mistakes", [".docx"]) + plan.by_words("найди противоречия", [".docx"])] == ["", "найди противоречия"]


def test_what_can_follow():
    s = plan.step
    assert plan.problem([s("hide"), s("translate", language="English"), s("pdf")], [".docx"]) == ""
    assert "Word files only" in plan.problem([s("translate", language="English")], [".pdf"]) and "Word files only" in plan.problem([s("pdf"), s("proof")], [".docx"])
    assert "Two files" in plan.problem([s("compare")], [".docx"]) and "one file at a time" in plan.problem([s("hide")], [".docx", ".docx"]) and "Add a file" in plan.problem([s("hide")], [])
    assert "Nothing can follow" in plan.problem([s("ask", "x"), s("pdf")], [".docx"]) and "language" in plan.problem([s("translate")], [".docx"]) and plan.problem([s("write", "x", kind="pdf"), s("excel")], []) == ""
    assert plan.problem([s("bill")], []) == "" and "cannot read .xml" in plan.problem([s("dates")], [".xml"])


def ask(client, text, *names, **more):
    r = client.post("/api/plan", json={"text": text, "files": [{"name": n, "kind": ""} for n in names], **more})
    assert r.status_code == 200, r.text
    return r.json()


def test_the_model_plans_the_rest(client, monkeypatch):
    script = with_model(monkeypatch, lambda system, user: {"steps": [{"job": "hide", "wish": "leave Anna Miller", "language": "", "kind": ""}, {"job": "translate", "wish": "", "language": "", "kind": ""}, {"job": "nonsense"}], "cannot": ""})
    d = ask(client, "hide names but leave Anna Miller, and then the same in German", "Contract.docx")
    assert [(s["job"], s["wish"], s["language"]) for s in d["steps"]] == [("hide", "leave Anna Miller", ""), ("translate", "", "German")] and d["problem"] == "" and d["by"] == "ai" and "- Contract.docx" in script.calls[0]
    d = ask(client, "make slides", "Report.pdf")
    assert d["by"] == "words" and len(script.calls) == 1
    with_model(monkeypatch, lambda system, user: {"steps": [], "cannot": "Klade cannot bake a cake."})
    assert ask(client, "bake a cake and bring it", "Report.pdf")["cannot"] == "Klade cannot bake a cake."


def test_without_a_model(client):
    d = ask(client, "do something nice", "Report.pdf")
    assert d["steps"] == [] and d["cannot"] == "no model"
    assert client.post("/api/plan", json={"text": "  ", "files": []}).status_code == 422


def test_a_job_goes_on_with_the_result_of_another(client, files):
    first = wait(client, send(client, "hide", [("Contract.docx", files["Contract.docx"].read_bytes())]).json()["id"])
    r = client.post("/api/jobs", data={"options": json.dumps({"mode": "convert", "output": "pdf"}), "follow": first["id"]})
    assert r.status_code == 200, r.text
    s = wait(client, r.json()["id"])
    assert s["status"] == "done" and s["source"] == "Contract - hidden.docx" and s["result"]["kind"] == "pdf", s
    r = client.post("/api/jobs", data={"options": json.dumps({"mode": "proof", "helper": {"task": "proof"}}), "follow": s["id"]})
    assert r.status_code == 415
    assert client.post("/api/jobs", data={"options": json.dumps({"mode": "check"}), "follow": "0" * 12}).status_code == 404
