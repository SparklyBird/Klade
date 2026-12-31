"""Words in all files of a folder: every kind of file has to be read, words with other endings have to be found, and nothing may be changed."""
import datetime
import os
import shutil
import sqlite3
from email.message import EmailMessage
from pathlib import Path

import openpyxl
import pytest
from docx import Document as Docx
from pptx import Presentation
from test_helpers import act, book, client, run, send, wait, with_model, word  # noqa: F401 - client is a fixture
from test_stamp import paper
from test_swap import data

from app import config, finder, pdf, server


def fill(folder: Path):
    (folder / "Līgumi").mkdir(parents=True)
    (folder / "Rēķini" / "2027").mkdir(parents=True)
    (folder / "Līgumi" / "Nomas līgums.docx").write_bytes(word("# Telpu nomas līgums", "Iznomātājs SIA Vējrādis nodod telpas Jūras ielā 5.", "Līgums stājas spēkā 2027. gada 12. janvārī.", table=[["Maksa", "Termiņš"], ["1 234,50 EUR", "katru mēnesi"]]))
    d = Docx()
    d.add_paragraph("Piedāvājums")
    d.sections[0].header.paragraphs[0].text = "SIA Alfa galvene"
    (folder / "Līgumi" / "Piedāvājums.docx").write_bytes(data(d))
    wb = openpyxl.Workbook()
    wb.active.title = "Janvāris"
    for r in (["Datums", "Klients", "Summa"], [datetime.date(2027, 1, 12), "SIA Vējrādis", 1234.5], [datetime.date(2027, 1, 13), "Bērziņa Anna", 80]):
        wb.active.append(r)
    (folder / "Rēķini" / "2027" / "Rēķinu saraksts.xlsx").write_bytes(data(wb))
    (folder / "Rēķini" / "2027" / "Invoice HT-77.pdf").write_bytes(paper(3, foot="Total 1,234.50 EUR for HT-77"))
    p = Presentation()
    s = p.slides.add_slide(p.slide_layouts[1])
    s.shapes.title.text, s.placeholders[1].text = "Plāns", "Vējrādis maksā nomu"
    (folder / "Plāns.pptx").write_bytes(data(p))
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = "Anna <anna@example.com>", "me@example.com", "Par rēķinu HT-77"
    m.set_content("Labdien! Rēķins vēl nav apmaksāts.")
    m.add_attachment(b"x", maintype="application", subtype="octet-stream", filename="pielikums.bin")
    (folder / "Vēstule.eml").write_bytes(bytes(m))
    (folder / "piezīmes.txt").write_bytes("Zvanīt Annai Bērziņai par īri\nотправить счёт клиенту".encode("utf-8"))
    (folder / "vecs.csv").write_bytes("Kods;Nosaukums\n00123;Skrūves āķis\n".encode("cp1257"))
    (folder / "old.doc").write_bytes(b"old")
    (folder / "~$Plāns.pptx").write_bytes(b"lock")
    (folder / "damaged.docx").write_bytes(b"PK\x03\x04 broken")
    (folder / ".hidden").mkdir()
    (folder / ".hidden" / "x.txt").write_text("Vējrādis", "utf-8")
    (folder / "program.exe").write_bytes("MZ Vējrādis".encode("utf-8"))


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "HOME", tmp_path / "home")
    fill(tmp_path / "files")
    return tmp_path / "files"


def names(folder, query, **also):
    files = finder.words_of(folder)
    return [Path(f["path"]).name for f in finder.search(files, query, also, str(folder))]


def test_every_kind_of_file_is_read(folder):
    report = finder.gather(folder, True)
    assert report["files"] == 9 and report["new"] == 9 and report["old"] == 1 and report["wrong"] == 1
    assert set(names(folder, "Vējrādis")) == {"Nomas līgums.docx", "Rēķinu saraksts.xlsx", "Plāns.pptx"}
    assert names(folder, "galvene") == ["Piedāvājums.docx"]
    assert names(folder, "pielikums.bin") == ["Vēstule.eml"]
    assert names(folder, "skrūve") == ["vecs.csv"] and names(folder, "00123") == ["vecs.csv"]
    assert names(folder, "damaged") == ["damaged.docx"]         # its name can be found all the same


@pytest.mark.parametrize("query, wanted", [
    ("1234,50", {"Nomas līgums.docx", "Rēķinu saraksts.xlsx", "Invoice HT-77.pdf"}), ("1 234.50", {"Nomas līgums.docx", "Rēķinu saraksts.xlsx", "Invoice HT-77.pdf"}), ("1234", {"Nomas līgums.docx", "Rēķinu saraksts.xlsx", "Invoice HT-77.pdf"}), ("234,50", set()), ("234", set()),
    ("12.01.2027", {"Nomas līgums.docx", "Rēķinu saraksts.xlsx"}), ("2027-01-12", {"Nomas līgums.docx", "Rēķinu saraksts.xlsx"}), ("ht77", {"Invoice HT-77.pdf", "Vēstule.eml"}), ("HT-7", set()),
    ("rekins", {"Rēķinu saraksts.xlsx", "Invoice HT-77.pdf", "Vēstule.eml"}), ("rēķina ht-77", {"Invoice HT-77.pdf", "Vēstule.eml"}), ("Bērziņa", {"piezīmes.txt", "Rēķinu saraksts.xlsx"}), ("BERZINAI", {"piezīmes.txt", "Rēķinu saraksts.xlsx"}), ("счета", {"piezīmes.txt"}),
    ('"SIA Vējrādis"', {"Nomas līgums.docx", "Rēķinu saraksts.xlsx"}), ('"Vējrādis SIA"', set()), ("Vējrādis Jūras", {"Nomas līgums.docx"}), ("Vējrādis Anna", {"Rēķinu saraksts.xlsx"}), ("nekas", set()), ("", set()), ("...", set()), ("(((", set())])
def test_what_is_found(folder, query, wanted):
    finder.gather(folder, True)
    assert set(names(folder, query)) == wanted


def test_the_best_one_comes_first(folder):
    (folder / "a.txt").write_text("rent\n\nstreet\n" * 40, "utf-8")
    (folder / "b.txt").write_text("the rent for the street", "utf-8")
    finder.gather(folder, True)
    assert names(folder, "rent street") == ["b.txt", "a.txt"]


def test_marks_stand_on_the_words(folder):
    (folder / "long.txt").write_text("vārds " * 200 + "Vējrādis samaksāja 1 234,50 EUR " + "vārds " * 200, "utf-8")
    finder.gather(folder, True)
    [f] = [f for f in finder.search(finder.words_of(folder), "vējrādim 1234.5 samaksāt", {}, str(folder)) if f["path"].endswith("long.txt")] or [None]
    assert f is None                                            # 1234.5 is not how anybody writes 1 234,50
    [f] = finder.search(finder.words_of(folder), "vējrādim 1234.50 samaksāja", {}, str(folder))
    at, text, marks = f["places"][0]
    assert [text[a:b] for a, b in marks] == ["Vējrādis", "samaksāja", "1 234,50"] and len(text) < 230


def test_places(folder):
    finder.gather(folder, True)
    found = {Path(f["path"]).name: f["places"][0][0] for f in finder.search(finder.words_of(folder), "1234,50", {}, str(folder))}
    assert found == {"Nomas līgums.docx": "", "Rēķinu saraksts.xlsx": "Janvāris\t2", "Invoice HT-77.pdf": "1"}


def test_only_new_files_are_read_again(folder):
    before = {p: (p.stat().st_mtime, p.read_bytes()) for p in folder.rglob("*") if p.is_file()}
    finder.gather(folder, True)
    assert finder.gather(folder, True)["new"] == 0
    (folder / "piezīmes.txt").write_text("Kaut kas cits", "utf-8")
    os.utime(folder / "piezīmes.txt", (1, 1))
    (folder / "vecs.csv").unlink()
    assert finder.gather(folder, True)["new"] == 1
    assert names(folder, "Bērziņai") == ["Rēķinu saraksts.xlsx"] and names(folder, "skrūves") == [] and names(folder, "cits") == ["piezīmes.txt"]
    for p, (changed, words) in before.items():
        if p.name not in ("piezīmes.txt", "vecs.csv"):
            assert (p.stat().st_mtime, p.read_bytes()) == (changed, words)


def test_one_folder_does_not_know_the_other(folder):
    finder.gather(folder, True)
    finder.gather(folder / "Rēķini", True)
    assert set(names(folder / "Rēķini", "Vējrādis")) == {"Rēķinu saraksts.xlsx"}
    assert len(names(folder, "Vējrādis")) == 3


def test_a_damaged_database_starts_again(folder):
    finder.gather(folder, True)
    finder._store().write_bytes(b"this is no database, not at all, really not" * 50)
    assert finder.gather(folder, True)["new"] == 9
    db = sqlite3.connect(finder._store())
    db.execute("PRAGMA user_version = 99")
    db.commit()
    db.close()
    assert finder.gather(folder, True)["new"] == 9
    finder.forget()
    assert not finder._store().exists() and names(folder, "Vējrādis") == []


def test_stopped_in_the_middle(folder):
    seen = []
    finder.gather(folder, True, lambda share, text: seen.append(text), lambda: len(seen) > 4)
    assert 0 < len(finder.words_of(folder)) < 9
    assert finder.gather(folder, True)["new"] < 9


@pytest.mark.skipif(not os.getenv("KLADE_TESSDATA"), reason="KLADE_TESSDATA is not set")
def test_a_photo_is_read_when_it_is_wanted(folder):
    shutil.copytree(os.environ["KLADE_TESSDATA"], config.HOME / "tessdata")
    with pdf.open(paper(1, foot="Total 1,234.50 EUR")) as doc:
        picture = doc[0].draw(dpi=170)
    picture.save(folder / "photo.png")
    with pdf.Pdf() as new:
        for _ in range(2):
            with pdf.open(pdf.sheet(picture, pdf.A4)) as one:
                new.add(one)
        new.save(folder / "scan.pdf")
    assert finder.gather(folder, False)["scans"] == 2
    assert "photo.png" not in names(folder, "goes from the left total 1234.50")
    report = finder.gather(folder, True)
    assert report["new"] == 2 and report["scans"] == 0
    assert {"photo.png", "scan.pdf"} <= set(names(folder, "goes from the left total 1234.50"))


def test_in_the_window(client, tmp_path, monkeypatch):
    fill(folder := tmp_path / "files")
    job = run(client, "find", folder=str(folder), request="Vējrādis", window="lv")
    v = job["helper"]
    assert v["count"] == 3 and v["report"]["files"] == 9 and job["result"]["filename"].startswith("Atrasts - Vējrādis")
    ws = book(client, job).active
    assert [c.value for c in ws[1]] == ["Fails", "Mape", "Mainīts", "Vieta", "Teksts"] and ws.max_row > 3
    v = act(client, job, do="find", text="HT-77")["helper"]
    assert {h["name"] for h in v["hits"]} == {"Invoice HT-77.pdf", "Vēstule.eml"}
    n = [h["name"] for h in v["hits"]].index("Invoice HT-77.pdf")
    assert v["hits"][n]["places"][0]["at"] == "1. lappuse" and v["hits"][n]["folder"].replace("\\", "/") == "Rēķini/2027"
    opened = []
    monkeypatch.setattr(server, "show", lambda path, folder: opened.append((path.name, folder)))
    assert client.post(f"/api/jobs/{job['id']}/found", json={"n": n}).status_code == 200
    assert client.post(f"/api/jobs/{job['id']}/found", json={"n": n, "folder": True}).status_code == 200
    assert opened == [("Invoice HT-77.pdf", False), ("Invoice HT-77.pdf", True)]
    assert client.post(f"/api/jobs/{job['id']}/found", json={"n": 99}).status_code == 404
    (folder / "jauns.txt").write_text("HT-77 vēlreiz", "utf-8")
    assert act(client, job, do="again")["helper"]["count"] == 3
    assert act(client, job, do="scans")["helper"]["scans"]
    v = act(client, job, do="find", text="")["helper"]
    assert v["count"] == 0 and v["hits"] == []
    assert client.delete("/api/found").json() == {"gone": True}


def test_other_words_from_the_model(client, tmp_path, monkeypatch):
    fill(folder := tmp_path / "files")
    script = with_model(monkeypatch, lambda system, user: {"words": [{"word": "rent", "also": ["noma", "īre", "rent", "аренда", "x1", ""]}]})
    job = run(client, "find", folder=str(folder), request="rent")
    assert job["helper"]["count"] == 0
    v = act(client, job, do="wider")["helper"]
    assert set(v["also"]) == {"noma", "īre", "аренда"} and {h["name"] for h in v["hits"]} >= {"Nomas līgums.docx", "Plāns.pptx", "piezīmes.txt"}
    assert "Vējrādis" not in "".join(script.calls)              # nothing out of the files goes to the model
    v = act(client, job, do="exact")["helper"]
    assert v["count"] == 0
    act(client, job, do="find", text="HT-77")
    assert "no other words" in act(client, job, do="wider")["helper"]["helping"]["error"]


@pytest.mark.parametrize("path", ["", "  ", "/no/such/folder", "relative", "\x00", "a" * 900])
def test_a_folder_that_is_not_there(client, path):
    assert send(client, "find", folder=path).status_code == 422


def test_an_empty_folder(client, tmp_path):
    (tmp_path / "empty").mkdir()
    r = send(client, "find", folder=f'"{tmp_path / "empty"}"')
    assert "no files in this folder" in wait(client, r.json()["id"])["error"]


def test_no_letter_is_lost():
    for text in ("Rēķins ĶĪŠEZERS žāvēts", "Счёт й Ё", "İstanbul ß ﬁ ½ x²", "a\u0301b"):
        assert len(finder.bare(text)) == len(text)
    assert finder.bare("Rēķins Счёт ĶĪŠ") == "rekins счет kis"


@pytest.mark.parametrize("query, wanted", [("rent \"Jūras iela 5\" 1 234,50", [("rent", False), ("Jūras iela 5", True), ("1 234,50", False)]), ("„Zaļā iela”, 5", [("Zaļā iela", True), ("5", False)]), ("a b", []), ("10 000 000", [("10 000 000", False)])])
def test_words_of_a_question(query, wanted):
    assert finder.terms(query) == wanted


def test_huge_and_odd_files(folder):
    wb = openpyxl.Workbook()
    for i in range(3000):
        wb.active.append([i, f"rinda {i}", None, True, datetime.datetime(2027, 1, 1, 10, 30), 0.1 + 0.2, 1e20])
    (folder / "big.xlsx").write_bytes(data(wb))
    (folder / "zero.txt").write_bytes(b"")
    (folder / "utf16.txt").write_bytes("Vējrādis utf16".encode("utf-16"))
    (folder / "bytes.txt").write_bytes(bytes(range(256)))
    report = finder.gather(folder, True)
    assert report["wrong"] == 1
    assert "utf16.txt" in names(folder, "Vējrādis") and names(folder, "rinda 2999") == ["big.xlsx"]
    [f] = finder.search(finder.words_of(folder), "0.30", {}, str(folder)) or [None]
    assert f["path"].endswith("big.xlsx")


def test_no_other_web_page_gets_at_the_disk(client):
    for method, path in (("POST", "/api/folder/pick"), ("DELETE", "/api/found"), ("DELETE", "/api/signature"), ("POST", "/api/signature"), ("POST", f"/api/jobs/{'0' * 32}/found")):
        assert client.request(method, path, json={"n": 0}, headers={"X-Klade": ""}).status_code == 403, path
        assert client.request(method, path, json={"n": 0}, headers={"Origin": "https://example.com"}).status_code == 403, path


def test_the_window_for_a_folder(client, monkeypatch):
    from app import attach
    for given, code, path in ((None, 501, None), ("", 200, ""), ("C:\\Files", 200, "C:\\Files")):
        monkeypatch.setattr(attach, "pick_folder", lambda given=given: given)
        r = client.post("/api/folder/pick")
        assert r.status_code == code and r.json().get("path") == path
