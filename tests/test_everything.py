"""Every job with every kind of file, also with damaged ones, with a model that is careful, talks nonsense or breaks, and random clicks on
all of them. Whatever goes in, Klade answers with a file or with a sentence, never with "Unexpected error" and never not at all.

    KLADE_ALL=1        every job with every file (about 10 minutes), otherwise a part that changes with the seed
    KLADE_FIRST=7      another part and other clicks"""
import inspect
import io
import json
import os
import random
import re
import sys
import tempfile
import time
import zipfile
from collections import Counter

import openpyxl
import pytest
from docx import Document as Docx
from fastapi.testclient import TestClient
from pptx import Presentation

import samples
from actor import JUNK, Actor
from app import config, helpers, jobs, pdf as pdfs, server
from app.helpers import KINDS as HELPERS
from app.server import app

FIRST, ALL = int(os.getenv("KLADE_FIRST", "0")), bool(os.getenv("KLADE_ALL"))
JOBS = [("summarize", {}), ("convert", {"output": "xlsx"}), ("convert", {"output": "pdf", "sheet": {"paper": "own", "look": "slate"}}), ("check", {}), ("restyle", {}), ("compare", {}), ("ask", {}), ("invoices", {}), ("bank", {}), ("paid", {}), ("letters", {}),
        ("proof", {"task": "proof"}), ("proof", {"task": "translate", "language": "Latvian"}), ("write", {}), ("next", {}), ("hide", {}), ("back", {}), ("pages", {}), ("dates", {}), ("match", {}), ("calc", {}), ("pay", {}), ("slips", {}), ("balance", {}), ("partners", {}),
        ("receipts", {}), ("accounts", {}), ("explain", {}), ("contract", {}), ("form", {}), ("names", {}), ("mail", {}), ("word", {}), ("swap", {}), ("digest", {}), ("minutes", {}), ("join", {}), ("stamp", {}), ("hours", {})]
MATES = {"compare": ["Report.docx"], "paid": ["Statement.csv"], "letters": ["Customers.csv"], "match": ["Ledger.xlsx"], "form": ["About us.docx"], "swap": ["Address.xlsx"], "join": ["Supplier.csv"]}
AI = {"summarize", "ask", "invoices", "bank", "paid", "proof", "write", "hide", "dates", "receipts", "accounts", "explain", "contract", "form", "names", "mail", "digest", "minutes"}
BEST = {"summarize": "Report.docx", "convert": "Gada pārskats 2025.docx", "check": "Gada pārskats 2025.docx", "compare": "Report draft.docx", "ask": "Contract.docx", "invoices": "Invoice 1.docx", "bank": "Statement.csv", "paid": "Ledger.xlsx", "letters": "Letter.docx", "proof": "Mistakes.docx",
        "next": "Gada pārskats 2025.docx", "hide": "Contract.docx", "pages": "Report.pdf", "dates": "Contract.docx", "match": "Supplier.csv", "calc": "Salaries 2027-01.xlsx", "pay": "Payments.xlsx", "slips": "Salaries 2027-01.xlsx", "balance": "Account card.xlsx", "partners": "Partners.xlsx",
        "receipts": "Receipts.pdf", "accounts": "Statement.csv", "explain": "Gada pārskats 2025.docx", "contract": "Rent contract.docx", "form": "Form.docx", "names": "Invoice 1.docx", "mail": "Mail.eml", "word": "Report.pdf", "swap": "Address 2025.docx", "digest": "Report.pdf", "minutes": "Meeting.txt", "join": "Ledger.xlsx", "stamp": "Report.pdf", "hours": "Salaries 2027-01.xlsx"}


@pytest.fixture(scope="session")
def files(tmp_path_factory):
    folder = tmp_path_factory.mktemp("samples")
    good = samples.make(folder / "good")
    return {"good": good, "bad": samples.broken(folder / "bad", good)}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "HOME", tmp_path / "home")
    monkeypatch.setattr(server, "_provider", lambda: server.ProviderConfig(mode="local", model_path="played.gguf"))
    with TestClient(app, base_url="http://127.0.0.1", headers={"X-Klade": "1"}) as c:
        yield c


def played(monkeypatch, mood: str, seed: int = 0):
    count = iter(range(seed * 1000, 10 ** 9))
    monkeypatch.setattr(jobs, "build_llm", lambda cfg: Actor(mood, next(count)))


def wait(client, job_id: str, limit: float = 60) -> dict:
    end = time.time() + limit
    while time.time() < end:
        s = client.get(f"/api/jobs/{job_id}").json()
        if s["status"] not in ("queued", "running") and not s.get("chatting") and not ((s.get("helper") or {}).get("helping") or {}).get("status") == "working":
            return s
        time.sleep(0.02)
    raise AssertionError(f"not finished after {limit} seconds")


def send(client, mode: str, more: dict, path, files, n: int = 0):
    parts = ([("source", (path.name, path.read_bytes()))] if path is not None else []) + [("others", (x, files["good"][x].read_bytes())) for x in MATES.get(mode, [])]
    if mode == "restyle":
        parts.append(("style", ("Deck.pptx", files["good"]["Deck.pptx"].read_bytes())))
    helper = {"request": "What was signed?" if mode == "ask" else "Jūras iela 1 -> Brīvības iela 25; 2025 -> 2026; harbour -> marina" if mode == "swap" else "How to make an apple pie", "output": ["docx", "pdf", "xlsx", "pptx"][n % 4], "window": ["en", "lv", "ru"][n % 3], **{k: v for k, v in more.items() if k in ("task", "language")}}
    return client.post("/api/jobs", data={"options": json.dumps({"mode": mode, "helper": helper, **{k: v for k, v in more.items() if k in ("output", "sheet")}})}, files=parts or None)


def opens(data: bytes, name: str):
    """The file is a real one of its kind."""
    ext, b = name.rsplit(".", 1)[-1].lower(), io.BytesIO(data)
    if ext == "docx":
        Docx(b)
    elif ext == "pptx":
        Presentation(b)
    elif ext == "xlsx":
        openpyxl.load_workbook(b)
    elif ext == "pdf":
        with pdfs.open(data) as doc:
            assert len(doc)
    elif ext == "zip":
        assert zipfile.ZipFile(b).testzip() is None
    else:
        data.decode("utf-8-sig")


def look_at(client, s: dict):
    """All files of a finished job, and the same once more from the list of last files."""
    if s["result"] is None:
        return
    extra = (s.get("helper") or {}).get("extra") or {}
    for kind, name in (("", s["result"]["filename"]), *extra.items()):
        r = client.get(f"/api/jobs/{s['id']}/download", params={"format": kind})
        assert r.status_code == 200, (kind, r.text[:200])
        opens(r.content, name)
    text = json.dumps(s)
    assert ": NaN" not in text and "Infinity" not in text


# ── every file ───────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("mode, more", JOBS, ids=[f"{m}-{'-'.join(str(v) for v in o.values() if isinstance(v, str))}".strip("-") for m, o in JOBS])
def test_every_file_ends_in_a_file_or_a_sentence(client, files, monkeypatch, mode, more):
    played(monkeypatch, "good")
    cases = [(k, name) for k in ("good", "bad") for name in files[k]]
    if not ALL:                                                 # the usual file, and some that change from one round to the next
        some = random.Random(f"{FIRST}{mode}{more}").sample(cases, 14)
        cases = [x for x in cases if x[1] == BEST.get(mode)] + some
    for n, (kind, name) in enumerate(cases):
        r = send(client, mode, more, files[kind][name], files, n)
        if r.status_code != 200:
            assert r.status_code in (400, 415, 422) and r.json()["detail"], (name, r.status_code, r.text[:200])
            continue
        s = wait(client, r.json()["id"], 100)
        if s["status"] == "error":
            assert "Unexpected" not in s["error"] and s["error"].strip().endswith((".", "}", ")", "!", "?")), (name, s["error"])
            assert name != BEST.get(mode), s["error"]
        else:
            look_at(client, s)
        client.delete(f"/api/jobs/{s['id']}")


@pytest.mark.parametrize("mood", ["wild", "broken"])
@pytest.mark.parametrize("mode", sorted(AI))
def test_a_bad_model_breaks_nothing(client, files, monkeypatch, mode, mood):
    for n in range(12 if ALL else 3):
        played(monkeypatch, mood, FIRST + n)
        for more in [o for m, o in JOBS if m == mode]:
            s = wait(client, send(client, mode, more, files["good"][BEST[mode]] if mode in BEST else None, files, n).json()["id"])
            assert s["status"] == "done" or "Unexpected" not in s["error"], s["error"]
            if s["status"] == "done":
                look_at(client, s)


@pytest.mark.parametrize("path", ["", "x" * 300, "7", "№ 7/2025", "Pīrāgs & <b>co</b>", "\x00", "~", "~nobody/x.gguf", ".", "http://x/y.gguf", "\\\\server\\share\\m.gguf"])
def test_any_path_of_a_model_gets_a_sentence(client, path):
    r = client.post("/api/settings/check-model", json={"modelPath": path})
    assert r.status_code == 200 and r.json()["ready"] is False and r.json()["message"]


def test_a_closed_result_is_no_error(client, files, monkeypatch):
    """Start over, while a change is still being made."""
    played(monkeypatch, "good")
    s = wait(client, send(client, "letters", {}, files["good"]["Letter.docx"], files).json()["id"])

    def close(job, action):
        manager.delete(job.id)
        raise FileNotFoundError(job.workdir)
    manager = server.manager
    monkeypatch.setattr(manager, "act", close)
    assert client.post(f"/api/jobs/{s['id']}/helper", json={"do": "skip", "row": 0}).status_code == 404


def test_old_temporary_files_are_cleared(tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    old, new, other = tmp_path / "klade_abc123", tmp_path / "klade_chat_new", tmp_path / "somebody_else"
    for folder in (old, new, other):
        folder.mkdir()
        (folder / "a.docx").write_text("x")
        if folder is not new:
            for f in (folder / "a.docx", folder):
                os.utime(f, (time.time() - 5 * 86400,) * 2)
    assert jobs.JobManager.leftovers() == 1
    assert not old.exists() and new.exists() and other.exists()


# ── every click ──────────────────────────────────────────────────────────────────────────────────
VERBS = "account add all back fine flow folder forget fixed ok part reply side subject tick ask before buyer change copy cut date do drop each forget group keep key link move never numbers off output pick row seller set skip style sum table text title turn unlink use whole year category name repeat remind file unknown source once by order switch column place into month firm moved notes away clear cell set day on pages size color frame first".split()
FIELDS = "bank suppliers date shop what who amount name price count unit rate number date due served kind lang why reason note ref reg vat iban country supplier total net category x stamp sign water numbers day night job city".split()
KINDS = "month year who polite short labels bars person company number account contact address own docx pdf xlsx pptx lv en ru x vacation sick trip plan".split()


def click(r: random.Random, verbs=VERBS, keys=()) -> dict:
    out = {"do": r.choice(verbs if r.random() < 0.85 else VERBS)}
    for key, values in (("n", [0, 0, 1, 2, 3, 7, 500]), ("row", [0, 1, 2, 90]), ("column", [-1, 0, 1, 2, 3, 40]), ("off", [True, False]), ("field", FIELDS), ("kind", KINDS), ("key", [*keys, "", "x"]), ("category", ["", "food", "rent", "nothing"]),
                        ("text", [*JUNK, "12,50", "2026-05-01", "01.05.2026", "Anna Miller", "LV", "Make it shorter", "7710", "all", "1-2", "paid", "red", "1.5", "0.3;0.4", "2027-02", "vacation", "right"]), ("some", [[], [0], [0, 1], [1, 0, 1], [99], list(range(50))])):
        if r.random() < 0.6:
            out[key] = r.choice(values)
    return out


@pytest.mark.parametrize("mode", ["ask", "invoices", "bank", "paid", "letters", "proof", "write", "next", "hide", "pages", "dates", "match", "bill", "receipts", "accounts", "explain", "contract", "form", "names", "mail", "join", "stamp", "hours"])
def test_random_clicks_in_every_job(client, files, monkeypatch, mode):
    played(monkeypatch, "good")
    r, done = random.Random(FIRST), 0
    known = re.findall(r'"([a-z]{2,12})"', inspect.getsource(sys.modules[HELPERS[mode].__name__]))       # what this job understands
    known = [v for v in VERBS if v in known]
    s = wait(client, send(client, mode, {}, files["good"].get(BEST.get(mode, "")), files).json()["id"])
    assert s["status"] == "done", s["error"]
    before = s["helper"]
    for i in range(1500):                                       # in some jobs only few clicks mean something, so it goes on until one did
        if i >= 120 and done and not ALL:
            break
        body = click(r, known, re.findall(r'"key": "([^"]+)"', json.dumps(s["helper"])))
        got = client.post(f"/api/jobs/{s['id']}/helper", json=body)
        assert got.status_code in (200, 400, 409, 422), (body, got.status_code, got.text[:300])
        if got.status_code == 200:
            done += 1
            wait(client, s["id"])
        if r.random() < 0.08:
            assert client.post(f"/api/jobs/{s['id']}/undo").status_code in (200, 400)
    s = wait(client, s["id"])
    assert done or mode == "ask"
    look_at(client, s)
    for _ in range(60):                                         # back to the beginning, as far as it is remembered
        if client.post(f"/api/jobs/{s['id']}/undo").status_code != 200:
            break
    if done < 35 and mode not in ("bill", "bank", "proof", "accounts", "stamp", "hours"):     # these remember things outside of the job
        now = wait(client, s["id"])["helper"]
        assert {k: v for k, v in now.items() if k not in ("helping", "options", "extra")} == {k: v for k, v in before.items() if k not in ("helping", "options", "extra")}


CHATS = sorted(m for m in [*BEST, "bill"] if helpers.talks(m))


@pytest.mark.parametrize("mode", CHATS)
def test_random_wishes_in_every_chat(client, files, monkeypatch, mode):
    """Whatever a model answers, the job stays whole and says what it did."""
    played(monkeypatch, "good")
    r = random.Random(f"{FIRST}{mode}")
    s = wait(client, send(client, mode, next((o for m, o in JOBS if m == mode), {}), files["good"].get(BEST.get(mode, "")), files).json()["id"])
    assert s["status"] == "done", s["error"]
    asked = ["how much is it?", "leave out the first", "sort them", "all rimi payments are groceries", "make it shorter", "remind me two weeks before", "confirm all", "what is the fee?", "xyz", "undo"]
    for i in range(60 if ALL else 8):
        played(monkeypatch, r.choice(["wild", "wild", "wild", "good", "broken"]), i + FIRST)
        got = client.post(f"/api/jobs/{s['id']}/chat", json={"text": r.choice(asked)})
        assert got.status_code == 200, got.text[:300]
        s = wait(client, s["id"])
        e = s["chat"][-1]
        assert e["status"] in ("done", "error") and "Unexpected" not in json.dumps(e), e
        assert e["done"] or e["failed"] or e["answer"], e
    look_at(client, s)


def test_random_wishes_and_edits_on_slides(client, files, monkeypatch):
    played(monkeypatch, "good")
    r = random.Random(FIRST)
    s = wait(client, send(client, "summarize", {}, files["good"]["Report.docx"], files).json()["id"])
    first = client.get(f"/api/jobs/{s['id']}/download").content
    for i in range(300 if ALL else 40):
        played(monkeypatch, r.choice(["wild", "wild", "good", "broken"]), i + FIRST)
        if r.random() < 0.5:
            got = client.post(f"/api/jobs/{s['id']}/chat", json={"text": r.choice(["make all titles red", "shorten slide 2", "add a slide about boats", "what is it?", "ember", "delete slide 3", "xyz"]), "slide": r.choice([None, 1, 2, 9]), "part": r.choice(["", "title", "text"]), "files": []})
        else:
            got = client.post(f"/api/jobs/{s['id']}/edit", json={"do": r.choice(["text", "delete", "move", "remove", "format", "arrange", "new", "x"]), "slide": r.choice([1, 2, 3, 40]), "line": r.choice(["title", "1", "9"]), "text": r.choice(JUNK), "after": r.choice([0, 1, 3])})
        assert got.status_code < 500, got.text[:300]
        s = wait(client, s["id"])
        for e in s["chat"]:
            assert "Unexpected" not in json.dumps(e), e
        if i % 10 == 0:
            opens(client.get(f"/api/jobs/{s['id']}/download").content, "x.pptx")
        if r.random() < 0.15:
            client.post(f"/api/jobs/{s['id']}/{r.choice(['undo', 'redo'])}")
    opens(client.get(f"/api/jobs/{s['id']}/download").content, "x.pptx")
    assert first


def test_random_wishes_for_a_workbook(client, files, monkeypatch):
    played(monkeypatch, "good")
    r = random.Random(FIRST)
    s = wait(client, send(client, "convert", {"output": "xlsx"}, files["good"]["Gada pārskats 2025.docx"], files).json()["id"])
    numbers = lambda: Counter(round(float(c.value), 4) for ws in openpyxl.load_workbook(io.BytesIO(client.get(f"/api/jobs/{s['id']}/download").content), data_only=True).worksheets for row in ws.iter_rows() for c in row if isinstance(c.value, (int, float)))
    before = numbers()
    for i in range(120 if ALL else 20):
        played(monkeypatch, r.choice(["wild", "wild", "good", "broken"]), i + FIRST)
        got = client.post(f"/api/jobs/{s['id']}/chat", json={"text": r.choice(["make it green", "mark amounts above 1000", "lines", "arial", "zzz"]), "slide": None, "part": "", "files": []})
        assert got.status_code == 200, got.text[:300]
        s = wait(client, s["id"])
        assert "Unexpected" not in json.dumps(s["chat"])
    assert not before - numbers()                               # the chat changes the look and the sheets, never a number


# ── every address ────────────────────────────────────────────────────────────────────────────────
def test_no_address_stumbles_over_nonsense(client, files, monkeypatch):
    played(monkeypatch, "good")
    r = random.Random(FIRST)
    ids = [wait(client, send(client, mode, more, files["good"][BEST[mode]], files).json()["id"])["id"] for mode, more in (("summarize", {}), ("convert", {"output": "xlsx"}), ("check", {}), ("hide", {}))]
    left_out = {"/api/files/pick", "/api/folder/pick", "/api/jobs/{job_id}/found", "/api/files/clipboard", "/api/ocr", "/api/jobs/{job_id}/open", "/api/save-all", "/api/settings", "/api/settings/detect-key", "/api/settings/models"}
    value = lambda: r.choice([None, True, 0, -1, 10 ** 12, 1.5, "", "x", "../../etc/passwd", "a" * 32, *ids, [], [1], {}, {"a": 1}, "tide", "#ff0000", "all"])
    routes = [(m.upper(), path, op) for path, ops in client.get("/openapi.json").json()["paths"].items() for m, op in ops.items() if path not in left_out] if client.get("/openapi.json").status_code == 200 else \
             [(m, x.path, {}) for x in app.routes if getattr(x, "methods", None) and x.path.startswith("/api") and x.path not in left_out for m in x.methods - {"HEAD", "OPTIONS"}]
    assert len(routes) > 25
    for method, path, _op in routes:                            # first every address with every kind of job, and nothing said
        for job_id in ids if method != "DELETE" else []:
            real = path.replace("{job_id}", job_id).replace("{number}", "0")
            got = client.request(method, re.sub(r"\{\w+\}", "x", real))
            assert got.status_code < 500, (method, real, got.text[:300])
    for _ in range(3000 if ALL else 400):
        method, path, _op = r.choice(routes)
        if method == "DELETE" and r.random() < 0.9:
            continue
        real = path
        for name in ("job_id", "style_id", "file_id", "number", "name"):
            real = real.replace("{" + name + "}", str(r.choice([*ids, "x", "..%2f..%2f", "1", "0", "-1", "99999", "a" * 32]) if name != "job_id" or r.random() < 0.2 else r.choice(ids)))
        keys = ["text", "do", "slide", "slides", "part", "files", "changes", "key", "off", "ids", "kind", "options", "design", "follow", "formats", "style_key", "before", "after", "paths", "n", "some", "value", "place", "folder", "look", "paper"]
        body = {k: value() for k in r.sample(keys, r.randint(0, 8))}
        kind = r.choice(["json", "data", "params"])
        try:
            got = client.request(method, real, **{kind: body if kind == "json" else {k: str(v) for k, v in body.items()}})
        except Exception as e:                                  # noqa: BLE001
            raise AssertionError(f"{method} {real} {kind} {body}: {e!r}") from e
        assert got.status_code < 500, (method, real, kind, body, got.text[:300])


def test_many_things_at_once(client, files, monkeypatch):
    played(monkeypatch, "good")
    some = [m for m in BEST if m not in ("summarize",)] * (4 if ALL else 1)
    ids = {send(client, mode, next(o for m, o in JOBS if m == mode), files["good"][BEST[mode]], files).json()["id"]: mode for mode in some}
    for n, job_id in enumerate(ids):
        if n % 5 == 3:
            client.post(f"/api/jobs/{job_id}/cancel")
    for job_id, mode in ids.items():
        s = wait(client, job_id, 120)
        assert s["status"] in ("done", "cancelled"), (mode, s["error"])
        if s["status"] == "done":
            look_at(client, s)


def test_a_damaged_home_does_not_stop_klade(client, files, monkeypatch, tmp_path):
    played(monkeypatch, "good")
    s = wait(client, send(client, "hide", {}, files["good"]["Contract.docx"], files).json()["id"])
    home = tmp_path / "home"
    for _ in range(100):
        if list((home / "recent").glob("*/state.json")):
            break
        time.sleep(0.05)
    for name in ("settings.json", "categories.json", "words.json", "invoices.json", "accounts.json", "staff.json", "stamp.json", "firm.json"):
        for junk in (b"", b"{", b"[1, 2]", b'{"buyers": 5, "last": [], "seller": "x", "days": "many"}', bytes(range(256))):
            (home / name).write_bytes(junk)
            for mode in ("bill", "bank", "proof", "accounts", "stamp", "hours"):
                got = wait(client, send(client, mode, {"task": "proof"} if mode == "proof" else {}, files["good"].get(BEST.get(mode, "")), files).json()["id"])
                assert got["status"] == "done", (name, junk, got["error"])
    for state in (home / "recent").glob("*/state.json"):
        try:
            state.write_bytes(b"{broken")
        except FileNotFoundError:                               # Klade is still putting old results away
            pass
    assert client.get("/api/recent").status_code == 200
    r = send(client, "back", {}, files["good"]["Notes.txt"], files)
    assert "Unexpected" not in (wait(client, r.json()["id"])["error"] or "")
    assert client.post(f"/api/recent/{s['id']}").status_code in (200, 404)
