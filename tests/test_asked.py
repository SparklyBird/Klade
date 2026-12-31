"""What a check looks for and how two files are compared is chosen in the window, before it starts and on the result."""
import io
import json
import time
from pathlib import Path

import openpyxl
import pytest
from docx import Document as Docx
from test_check import Paper
from test_clash import played, report as talks      # noqa: F401 - fixture
from test_helpers import client, got, send, wait     # noqa: F401 - fixture
from test_scans import SHEET, read, report

from app import examples
from app.check import own
from app.check.compare import compare
from app.check.notes import Pages
from app.check.rules import RULES, Check, check
from app.models import CompareOptions

MISTAKES = {("n2", 1, 1): "8 410", ("funds", 5, 2): "61 600", "Net sales in 2025 were 98 400 euros.": "Net sales in 2026 were 98 400 euros."}
SMALL = ["Signed on 31.11.2025 in Riga.", "The bord agrees with the management."]


def run(client, files, **options):  # noqa: F811
    r = client.post("/api/jobs", files=[("source" if not i else "others", f) for i, f in enumerate(files)], data={"options": json.dumps(options)})
    assert r.status_code == 200, r.text
    s = wait(client, r.json()["id"])
    assert s["status"] == "done", s["error"]
    return s


def again(client, job, **body):  # noqa: F811
    r = client.post(f"/api/jobs/{job['id']}/again", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def years(folder, **new):
    """Last year's report and this year's"""
    before = [[r[0], r[1], r[3], "1 000"] for r in SHEET]
    before[0] = SHEET[0]
    report(folder / "2024.docx", 2024, before)
    report(folder / "2025.docx", 2025, **new)
    return [(n, (folder / n).read_bytes()) for n in ("2025.docx", "2024.docx")]


# ── groups of rules ──────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("group, kinds", [("sums", {"sum"}), ("statements", {"balance"}), ("text", {"year"}), ("small", {"date"}), ("typing", {"spelling"})])
def test_only_what_was_chosen_is_looked_for(tmp_path, group, kinds):
    paper = Paper(MISTAKES, SMALL).build(tmp_path)
    alone, rest = {f.kind for f in check(paper, (group,)).findings}, {f.kind for f in check(paper, tuple(r for r in RULES if r != group)).findings}
    assert kinds <= alone and not alone & rest and alone | rest == {f.kind for f in check(paper).findings}
    assert not check(paper, ()).findings


def test_a_difference_of_one_can_be_rounding(tmp_path):
    paper = Paper({("n2", 1, 1): "8 141", ("funds", 5, 2): "61 501"}).build(tmp_path)
    exact, loose = check(paper), check(paper, slack=1)
    assert {f.kind for f in exact.findings} >= {"sum", "balance"} and not loose.findings and loose.counts["rounded"] == len(exact.findings)
    assert check(Paper({("n2", 1, 1): "8 143"}).build(tmp_path), slack=1).findings


# ── words of the user ────────────────────────────────────────────────────────────────────────────
def words(folder, name, gone=(), there=(), pages=None):
    path = folder / name
    return [(f.kind, f.values["x"], f.place, bool(f.spots), f.page) for f in own.findings(Check(read(path)), list(gone), list(there), path, path.suffix, folder, pages)]


def test_an_old_name_is_found_also_where_nobody_looks(tmp_path):
    d = Docx()
    d.sections[0].header.paragraphs[0].text = "Old Harbour Ltd, annual report"
    d.add_heading("Management", 1)
    d.add_paragraph("OLD  harbour ltd was founded in 2005.")
    d.add_paragraph("The Old Harbour Ltda is another company.")
    d.add_table(rows=1, cols=2).cell(0, 1).text = "Anna Miller"
    d.save(tmp_path / "a.docx")
    assert words(tmp_path, "a.docx", ["Old Harbour Ltd", "Anna  Miller", "Nobody"]) == [("unwanted", "OLD  harbour ltd", "Management", True, None), ("unwanted_top", "Old Harbour Ltd", "", False, None), ("unwanted", "Anna Miller", "Management", True, None)]
    assert words(tmp_path, "a.docx", there=["annual REPORT", "founded in 2005", "40009999982"]) == [("absent", "40009999982", "", False, None)]


def test_words_in_a_workbook_and_in_a_pdf(tmp_path):
    book = openpyxl.Workbook()
    book.active.append(["Row", "Amount"])
    book.active.append(["Rent of Pier 7", 120])
    book.active.oddHeader.center.text = "Old Harbour Ltd"
    book.save(tmp_path / "a.xlsx")
    assert [x[:2] for x in words(tmp_path, "a.xlsx", ["pier 7", "Old Harbour"], ["Berths"])] == [("unwanted", "Pier 7"), ("unwanted_top", "Old Harbour"), ("absent", "Berths")]
    from prints import Print
    p = Print()
    for n in range(3):
        sheet = p.page()
        sheet.write((60, 40), "Old Harbour Ltd, annual report")
        sheet.write((60, 200), f"Sentence number {n} of this report says nothing special at all.")
    p.save(tmp_path / "a.pdf")
    kinds = [(x[0], x[4]) for x in words(tmp_path, "a.pdf", ["Old Harbour"], ["annual report", "Berths"], Pages(tmp_path / "a.pdf"))]
    assert kinds[0][0] in ("unwanted", "unwanted_top") and kinds[0][1] == 1 and kinds[-1][0] == "absent" and [k for k, _ in kinds].count("absent") == 1


def test_words_and_rules_can_be_changed_on_the_result(client, tmp_path):  # noqa: F811
    Paper(MISTAKES, SMALL).build(tmp_path)
    job = run(client, [("a.docx", (tmp_path / "a.docx").read_bytes())], mode="check", check={"gone": ["Hotels"], "there": ["40009999982"]})
    assert job["audit"]["asked"]["gone"] == ["Hotels"] and {"unwanted", "absent", "sum"} <= {f["kind"] for f in job["audit"]["findings"]}
    levels = [f["level"] for f in job["audit"]["findings"]]
    assert levels == sorted(levels, key=lambda x: x != "wrong")                       # what is sure stands first
    said = [c.text for c in Docx(io.BytesIO(got(client, job))).comments]
    assert 'This should not be in it. "Hotels" still stands here.' in said and 'This is missing. "40009999982" is nowhere in the file.' in said
    new = again(client, job, check={"rules": ["typing"], "rounding": 2})
    assert {f["kind"] for f in new["audit"]["findings"]} == {"spelling"} and new["audit"]["asked"]["rounding"] == 2 and new["version"] > job["version"]
    from app.server import manager
    manager.delete(job["id"])
    client.post(f"/api/recent/{job['id']}")
    assert wait(client, job["id"])["audit"]["asked"] == new["audit"]["asked"]          # opened again it is the same


def test_a_word_can_be_corrected(client, tmp_path):  # noqa: F811
    Paper().build(tmp_path)
    job = run(client, [("a.docx", (tmp_path / "a.docx").read_bytes())], mode="check", check={"gone": ["Hotels"]})
    spot = job["audit"]["findings"][0]["spots"][0]
    job = client.post(f"/api/jobs/{job['id']}/fix", json={"changes": [{"src": spot["src"], "text": "Inns"}]}).json()
    assert job["audit"]["findings"] == [] and job["audit"]["fixes"][0]["after"] == "Inns"


# ── last year's report beside this one ───────────────────────────────────────────────────────────
def test_last_years_report_goes_in_with_the_new_one(client, tmp_path):  # noqa: F811
    job = run(client, years(tmp_path, last={5: "9 851"}), mode="check")
    f = next(f for f in job["audit"]["findings"] if f["kind"] == "last_year")
    assert f["quote"] == "Trade debtors" and job["audit"]["last"] == "2024.docx" and job["audit"]["counts"]["last"] >= 5
    spot = next(s for s in f["spots"] if s["suggest"])
    assert spot["text"].replace("\u00a0", " ") == "9 851" and spot["suggest"].replace("\u00a0", " ") == "9 815"
    job = client.post(f"/api/jobs/{job['id']}/fix", json={"changes": [{"src": spot["src"], "text": spot["suggest"]}]}).json()
    assert not [f for f in job["audit"]["findings"] if f["kind"] == "last_year"]
    from app.server import manager
    manager.delete(job["id"])
    client.post(f"/api/recent/{job['id']}")
    assert wait(client, job["id"])["audit"]["last"] == "2024.docx"


def test_a_file_that_is_not_last_years(client, tmp_path):  # noqa: F811
    old, new = reversed(years(tmp_path))
    job = run(client, [old, new], mode="check")
    assert "2025.docx is not about an earlier year, so last year\u2019s amounts were not compared." in job["warnings"] and "last" not in job["audit"]["counts"]
    r = client.post("/api/jobs", files=[("source", new), ("others", old), ("others", old)], data={"options": '{"mode": "check"}'})
    assert r.status_code == 422
    r = client.post("/api/jobs", files=[("source", ("broken.docx", b"PK\x03\x04nothing")), ("others", old)], data={"options": '{"mode": "check"}'})
    assert r.status_code != 200 or wait(client, r.json()["id"])["status"] == "error"               # last year's report alone is no use


# ── two files ────────────────────────────────────────────────────────────────────────────────────
def two(folder):
    changed = [list(r) for r in SHEET]
    changed[6][2], changed[3][2] = "31 221", "99 999"
    report(folder / "draft.docx", 2025, changed, cash_note="Cash is money at the bank and in the till.")
    report(folder / "final.docx", 2025)
    return read(folder / "draft.docx"), read(folder / "final.docx")


def test_numbers_or_text_alone(tmp_path):
    a, b = two(tmp_path)
    both, numbers, texts = compare(a, b), compare(a, b, CompareOptions(texts=False)), compare(a, b, CompareOptions(numbers=False))
    assert numbers.numbers == both.numbers and not numbers.texts and "sentences" not in numbers.counts
    assert texts.texts == both.texts and not texts.numbers and not texts.counts["tables"]


def test_small_differences_are_left_out(tmp_path):
    a, b = two(tmp_path)
    assert len(compare(a, b).numbers) == 2
    for skip in ("1", "10", "1%"):
        made = compare(a, b, CompareOptions(skip=skip))
        assert [n["a"] for n in made.numbers] == ["99\u00a0999"] and made.counts["slight"] == 1


def test_last_years_amounts_have_to_be_the_same_not_nearly(tmp_path):
    years(tmp_path, last={5: "9 816"})
    a, b = read(tmp_path / "2024.docx"), read(tmp_path / "2025.docx")
    found = lambda o: [f.kind for f in compare(a, b, o).findings]
    assert found(CompareOptions()) == found(CompareOptions(skip="10%")) == ["last_year"] and found(CompareOptions(skip="1")) == []
    made = compare(a, b, CompareOptions(how="versions"))
    assert made.years == () and not made.findings


def test_sentences_where_only_a_number_changed(tmp_path):
    for name, n, day in (("a", 12, "1 March 2025"), ("b", 14, "9 March 2025")):
        d = Docx()
        d.add_paragraph(f"The company has {n} employees.")
        d.add_paragraph(f"The board met on {day}{' in Riga' if name == 'b' else ''}.")
        d.save(tmp_path / f"{name}.docx")
    a, b = read(tmp_path / "a.docx"), read(tmp_path / "b.docx")
    made = compare(a, b, CompareOptions(digits=False))
    assert len(compare(a, b).texts) == 2 and [t["b"] for t in made.texts] == ["The board met on 9 March 2025 in Riga."] and made.counts["digits"] == 1


def test_a_comparison_can_be_changed_on_the_result(client, tmp_path):  # noqa: F811
    two(tmp_path)
    job = run(client, [(n, (tmp_path / n).read_bytes()) for n in ("draft.docx", "final.docx")], mode="compare")
    turned = again(client, job, swap=True)
    assert turned["audit"]["names"] == job["audit"]["names"][::-1] and again(client, job, swap=True)["audit"]["names"] == job["audit"]["names"]
    new = again(client, job, compare={"numbers": False})
    assert new["audit"]["all"][0] == 0 and openpyxl.load_workbook(io.BytesIO(got(client, new))).sheetnames == ["Text"]
    assert openpyxl.load_workbook(io.BytesIO(got(client, again(client, job, compare={"texts": False})))).sheetnames == ["Numbers"]
    assert again(client, job, compare={"how": "years"})["warnings"] == ["Klade does not see two different years in these files, so they were compared as two versions of one file."]
    assert client.post(f"/api/jobs/{job['id']}/again", json={"compare": {"numbers": False, "texts": False}}).status_code == 422
    assert client.post(f"/api/jobs/{job['id']}/again", json={"check": {}}).status_code == 404


def test_two_years_as_two_versions_keep_the_order_of_the_user(client, tmp_path):  # noqa: F811
    job = run(client, years(tmp_path), mode="compare", compare={"how": "versions"})
    assert job["audit"]["names"] == ["2025.docx", "2024.docx"] and job["audit"]["years"] == []


@pytest.mark.parametrize("options", [{"mode": "compare", "compare": {"numbers": False, "texts": False}}, {"mode": "check", "check": {"rules": ["all"]}}, {"mode": "check", "check": {"rounding": 1000}}, {"mode": "check", "check": {"gone": ["x" * 200]}}])
def test_nonsense_is_refused(client, tmp_path, options):  # noqa: F811
    two(tmp_path)
    r = client.post("/api/jobs", files=[("source" if not i else "others", (n, (tmp_path / n).read_bytes())) for i, n in enumerate(("draft.docx", "final.docx"))], data={"options": json.dumps(options)})
    assert r.status_code == 422


# ── the model reads right after the check ────────────────────────────────────────────────────────
def test_the_model_reads_when_that_was_ticked(client, played):  # noqa: F811
    job = run(client, [("Report.docx", talks())], mode="check", check={"closer": True})
    for _ in range(600):
        job = client.get(f"/api/jobs/{job['id']}").json()
        assert job["audit"]["helping"] is not None                                  # the window goes on asking, because it sees that something works
        if job["audit"]["helping"]["status"] != "working":
            break
        time.sleep(0.05)
    assert job["audit"]["read"] and sum(f["level"] == "maybe" for f in job["audit"]["findings"]) == 3
    from app.server import manager
    manager.delete(job["id"])
    asked = len(played.asked)
    client.post(f"/api/recent/{job['id']}")
    assert wait(client, job["id"])["audit"]["read"] and len(played.asked) == asked


def test_without_a_model_the_tick_does_nothing(client, monkeypatch):  # noqa: F811
    job = run(client, [("Report.docx", talks())], mode="check", check={"closer": True})
    assert job["audit"]["helping"] is None and not job["audit"]["read"]


# ── files to try ─────────────────────────────────────────────────────────────────────────────────
def test_every_example_is_there_and_goes_into_its_job(client):  # noqa: F811
    from app.convert.suit import EXTS
    from app.config import PICTURES, SOURCE_EXTS
    from app.server import HELPER_EXTS
    offered = client.get("/api/examples").json()
    assert offered.pop("find") == [str(examples.FOLDER)]        # this job takes the folder itself
    assert set(offered) == set(examples.FOR)
    for job, names in offered.items():
        for name in names:
            r = client.get(f"/api/examples/{name}")
            assert r.status_code == 200 and r.content == (examples.FOLDER / name).read_bytes()
            assert Path(name).suffix in HELPER_EXTS.get(job, EXTS | SOURCE_EXTS) | PICTURES, (job, name)
    for wrong in ("../README.md", "README.md", "..%2FREADME.md"):
        assert client.get(f"/api/examples/{wrong}").status_code == 404


def test_a_copy_without_examples_offers_none(client, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setattr(examples, "FOLDER", tmp_path)
    assert client.get("/api/examples").json() == {}
