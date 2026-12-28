"""Corrections from the check, and files that open again after Klade was closed."""
import io
import json
import threading
import time

import pytest
from docx import Document as Docx
from docx.shared import RGBColor
from fastapi.testclient import TestClient

import annual_report
from app import recent
from app.check import edit
from app.check.edit import tidy_number
from app.jobs import manager
from app.server import app
from app.util import UserError
from test_check import Paper

client = TestClient(app, base_url="http://127.0.0.1", headers={"X-Klade": "1"})


def wait(job_id):
    for _ in range(600):
        job = client.get(f"/api/jobs/{job_id}").json()
        if job["status"] in ("done", "error") and job["preview"] != "working":
            assert job["status"] == "done", job["error"]
            return job
        time.sleep(0.1)


def run(files, **options):
    r = client.post("/api/jobs", files=[("source" if not i else "others", f) for i, f in enumerate(files)], data={"options": json.dumps(options)})
    assert r.status_code == 200, r.text
    return wait(r.json()["id"])


def cells(data) -> list:
    return [c.text for t in Docx(io.BytesIO(data)).tables for r in t.rows for c in r.cells]


def download(job, form=""):
    r = client.get(f"/api/jobs/{job['id']}/download{form and '?format=' + form}")
    assert r.status_code == 200
    return r.content


# ── one paragraph ────────────────────────────────────────────────────────────────────────────────
@pytest.fixture
def paper(tmp_path):
    d = Docx()
    p = d.add_paragraph("Net sales in 2025 were ")
    bold = p.add_run("98 400")
    bold.bold, bold.font.color.rgb = True, RGBColor(0xC0, 0, 0)
    p.add_run(" euros.")
    d.add_paragraph("Total\t3 450")
    d.save(tmp_path / "a.docx")
    return edit.Paper(tmp_path / "a.docx", tmp_path)


def test_only_the_changed_letters_are_touched(paper, tmp_path):
    assert paper.change(0, "Net sales in 2025 were 98 500 euros.") == "Net sales in 2025 were 98 400 euros."
    paper.save(tmp_path / "b.docx")
    runs = Docx(str(tmp_path / "b.docx")).paragraphs[0].runs
    assert [r.text for r in runs] == ["Net sales in 2025 were ", "98 500", " euros."] and runs[1].bold and str(runs[1].font.color.rgb) == "C00000"
    assert Docx(str(tmp_path / "a.docx")).paragraphs[0].runs[1].text == "98 400"


def test_tabs_stay_and_other_places_are_refused(paper):
    paper.change(1, "Total\t986")
    assert paper.text(1) == "Total\t986"
    for src, text in ((1, "Total 915"), (99, "x")):
        with pytest.raises(UserError):
            paper.change(src, text)


@pytest.mark.parametrize("old, typed, marks, new", [
    ("3 450", "12500", " .", "12 500"), ("(3 450)", "915", " .", "(915)"), ("(3 450)", "+915", " .", "915"), ("3,450", "12500", ",.", "12,500"), ("1 250,50", "1300", " ,", "1 300,00"),
    ("2024", "2025", " .", "2025"), ("  3 450 ", "915", " .", "  915 "), ("3 450", "n/a", " .", "n/a")])
def test_typed_numbers_look_like_the_old_ones(old, typed, marks, new):
    assert tidy_number(old, typed, marks).replace("\u00a0", " ") == new


# ── in the window ────────────────────────────────────────────────────────────────────────────────
def test_a_correction_goes_into_a_copy(tmp_path):
    Paper({("n2", 1, 1): "8 410"}).build(tmp_path)
    before = (tmp_path / "a.docx").read_bytes()
    job = run([("Report.docx", before)], mode="check")
    spot = next(s for f in job["audit"]["findings"] for s in f["spots"] if s["suggest"].replace("\u00a0", " ") == "8 140")
    assert spot["text"] == "8 410" and spot["label"].startswith("Hotels")
    fixed = client.post(f"/api/jobs/{job['id']}/fix", json={"changes": [{"src": spot["src"], "text": "8140"}]}).json()
    assert fixed["audit"]["findings"] == [] and len(fixed["audit"]["fixes"]) == 1 and fixed["result"]["filename"] == "Report - corrected.docx"
    old, new = cells(before), cells(download(fixed))
    assert [(a, b) for a, b in zip(old, new) if a != b] == [("8 410", "8 140")] and len(old) == len(new)
    assert not list(Docx(io.BytesIO(download(fixed))).comments) and len(list(Docx(io.BytesIO(download(fixed, "comments"))).comments)) == 1
    back = client.post(f"/api/jobs/{job['id']}/unfix").json()
    assert back["audit"]["findings"] == job["audit"]["findings"] and back["audit"]["fixes"] == [] and back["result"]["filename"] == "Report - checked.docx"
    assert client.post(f"/api/jobs/{job['id']}/unfix").status_code == 400


def test_what_cannot_be_corrected(tmp_path):
    Paper({("n2", 1, 1): "8 410"}).build(tmp_path)
    job = run([("Report.docx", (tmp_path / "a.docx").read_bytes())], mode="check")
    spot = next(s for f in job["audit"]["findings"] for s in f["spots"])
    for changes in ([{"src": spot["src"], "text": spot["text"]}], [{"src": 99999, "text": "1"}], []):
        assert client.post(f"/api/jobs/{job['id']}/fix", json={"changes": changes}).status_code in (400, 422)
    assert client.get(f"/api/jobs/{job['id']}").json()["audit"] == job["audit"]
    csv = run([("costs.csv", "Item;2025\nRent;1200\nWages;3400\nTotal;4700\n".encode())], mode="check")
    assert not any(f["spots"] for f in csv["audit"]["findings"])


# ── last files ───────────────────────────────────────────────────────────────────────────────────
def test_all_kinds_of_files_open_again(tmp_path):
    client.delete("/api/recent")
    annual_report.build().save(tmp_path / "a.docx")
    file = ("Report.docx", (tmp_path / "a.docx").read_bytes())
    jobs = [run([file], mode="convert", output="xlsx", sheet={"look": "ocean"}), run([file], mode="check"), run([("Old.docx", file[1]), file], mode="compare")]
    spot = next(s for f in jobs[1]["audit"]["findings"] for s in f["spots"])
    jobs[1] = client.post(f"/api/jobs/{jobs[1]['id']}/fix", json={"changes": [{"src": spot["src"], "text": "1"}]}).json()
    for _ in range(100):
        listed = {e["id"]: e for e in client.get("/api/recent").json()}
        if len(listed) == 3:
            break
        time.sleep(0.1)
    assert [listed[j["id"]]["mode"] for j in jobs] == ["xlsx", "check", "compare"]
    for job in jobs:
        manager.delete(job["id"])
        assert client.get(f"/api/jobs/{job['id']}").status_code == 404 and client.post(f"/api/recent/{job['id']}").status_code == 200
        again = wait(job["id"])
        assert [again[k] for k in ("mode", "suit", "audit")] == [job[k] for k in ("mode", "suit", "audit")] and again["result"]["filename"] == job["result"]["filename"]
        assert len(download(again)) > 1000
    assert client.delete("/api/recent").status_code == 200 and client.get("/api/recent").json() == [] and not list(recent.folder().glob("*/*"))


def test_the_last_change_is_kept_when_the_file_is_closed_at_once(tmp_path):
    """The list of last files is written after the pages are drawn. Who closes the file before that must not lose the last change."""
    client.delete("/api/recent")
    annual_report.build().save(tmp_path / "a.docx")
    job = run([("Report.docx", (tmp_path / "a.docx").read_bytes())], mode="check")
    spot = next(s for f in job["audit"]["findings"] for s in f["spots"])
    busy = threading.Event()
    manager.painter.submit(busy.wait, 60)                       # another file is being drawn
    try:
        fixed = client.post(f"/api/jobs/{job['id']}/fix", json={"changes": [{"src": spot["src"], "text": "1"}]}).json()
        assert fixed["audit"] != job["audit"] and manager.delete(job["id"])
        client.post(f"/api/recent/{job['id']}")
    finally:
        busy.set()
    assert wait(job["id"])["audit"] == fixed["audit"]
    manager.painter.submit(int).result()                        # what was still waiting for the closed one does not touch the new one
    assert recent.load_files(job["id"])["fixes"]


def test_only_the_last_files_are_kept(tmp_path, monkeypatch):
    client.delete("/api/recent")
    monkeypatch.setattr(recent, "MOST_FILES", 2)
    (tmp_path / "x.csv").write_text("a;1", "utf-8")
    for i in range(4):
        recent.keep_files(f"{i:032x}", f"File {i}", "xlsx", {}, {"source.csv": tmp_path / "x.csv"}, None)
        time.sleep(0.02)
    assert [e["title"] for e in recent.listed()] == ["File 3", "File 2"]
    monkeypatch.setattr(recent, "LARGEST", 2)
    recent.keep_files(f"{9:032x}", "Too big", "xlsx", {}, {"source.csv": tmp_path / "x.csv"}, None)
    assert len(recent.listed()) == 2 and recent.load_files("../x") is None and recent.load_files(f"{0:032x}") is None
    client.delete("/api/recent")
