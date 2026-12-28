import io
import json
import os
import stat
import time
from pathlib import Path

import pytest
from docx import Document as Docx
from fastapi.testclient import TestClient
from pptx import Presentation

import app.jobs as jobs
import app.server as server
from app.llm import LLMError
from app.util import UserError

from conftest import FACTS, FakeLLM
from test_local import write_gguf

KEY = "sk-ant-api03-" + "SECRETSECRET" * 4


@pytest.fixture
def client(monkeypatch, tmp_path):
    """Server with its own settings folder, a saved key and a fake model."""
    monkeypatch.setattr(jobs, "build_llm", lambda cfg: FakeLLM())
    monkeypatch.setattr(server, "HOME", tmp_path / "home")
    monkeypatch.setattr(server, "SETTINGS_FILE", tmp_path / "home" / "settings.json")
    c = TestClient(server.app, base_url="http://127.0.0.1:8137", headers={"X-Klade": "1"})
    c.put("/api/settings", json={"mode": "api", "apiKey": KEY})
    return c


def test_look_changes_without_the_model(client, monkeypatch, sample_docx, template_pptx, tmp_path):
    drawn, shown = [], []

    def draw(deck, out):
        drawn.append(deck.name)
        out.mkdir()
        (out / "1.png").write_bytes(b"png")
        return [out / "1.png"]
    monkeypatch.setattr(jobs, "draw_slides", draw)
    monkeypatch.setattr(jobs.config, "OUTPUT", tmp_path / "Documents" / "Klade")
    monkeypatch.setattr(server, "show", lambda path, folder: shown.append((path.name, folder)))
    r = client.post("/api/jobs", files={"source": ("r.docx", sample_docx.read_bytes())}, data={"options": json.dumps({"mode": "summarize", "design": "tide"})})
    jid = r.json()["id"]
    assert wait(client, jid)["status"] == "done"
    monkeypatch.setattr(jobs, "build_llm", lambda cfg: pytest.fail("the model is not needed"))

    def theme():
        prs = Presentation(io.BytesIO(client.get(f"/api/jobs/{jid}/download").content))
        return next(rel.target_part.blob for rel in prs.slide_master.part.rels.values() if rel.reltype.endswith("/theme")), prs
    assert b"Klade Tide" in theme()[0]
    assert client.post(f"/api/jobs/{jid}/look", data={"design": "ember"}).json()["version"] == 2
    assert b"Klade Ember" in theme()[0]
    first = client.post(f"/api/jobs/{jid}/open", json={}).json()["path"]
    assert client.post(f"/api/jobs/{jid}/open", json={"folder": True}).json()["path"] == first          # not saved twice
    r = client.post(f"/api/jobs/{jid}/look", data={"design": ""}, files={"style": ("t.pptx", template_pptx.read_bytes())})
    assert r.status_code == 200 and str(theme()[1].slide_master.background.fill.fore_color.rgb) == "123B2E"
    second = client.post(f"/api/jobs/{jid}/open", json={}).json()["path"]
    assert second != first and os.path.isfile(first) and os.path.isfile(second)                        # earlier files stay
    assert [f for _, f in shown] == [False, True, False]
    end = time.time() + 10
    while client.get(f"/api/jobs/{jid}").json()["preview"] == "working" and time.time() < end:
        time.sleep(0.05)
    assert client.get(f"/api/jobs/{jid}").json()["slides"] == 1 and drawn[-1] == "result3.pptx"
    assert client.get(f"/api/jobs/{jid}/slides/1").content == b"png"
    assert client.get(f"/api/jobs/{jid}/slides/2").status_code == 404
    assert client.post(f"/api/jobs/{jid}/look", files={"style": ("t.pptx", b"PK\x03\x04 no")}).status_code == 400
    sizes = {"all": {"title": {"font": "Cambria", "size": 22, "bold": None}}}
    r = client.post(f"/api/jobs/{jid}/look", data={"design": "tide", "formats": json.dumps(sizes)})
    assert r.status_code == 200 and b'typeface="Cambria"' in theme()[0]
    assert theme()[1].slides[1].shapes.title.text_frame.paragraphs[0].runs[0].font.size.pt == 22
    for wrong in ({"size": 5}, {"size": 900}, {"font": "<x>"}, {"font": "x" * 80}, {"color": "red"}, {"align": "up"}):
        assert client.post(f"/api/jobs/{jid}/look", data={"formats": json.dumps({"3": {"text": wrong}})}).status_code == 422
    for wrong in ("no", '{"first": {}}', '{"1": {"footer": {}}}'):
        assert client.post(f"/api/jobs/{jid}/look", data={"formats": wrong}).status_code == 422
    fonts = client.get("/api/fonts").json()
    assert isinstance(fonts, list) and all(isinstance(f, str) for f in fonts)
    assert all(d["major"] and d["minor"] and d["headingSize"] for d in client.get("/api/designs").json())
    assert [d["id"] for d in client.get("/api/designs").json()] == ["tide", "blocks", "ledger", "signal", "meadow", "ember"]


class Editing(FakeLLM):
    """Answers chat requests with the actions a test wants, everything else like the usual fake."""
    actions, hold = [], None

    def complete_json(self, system, user, max_tokens=4096, schema=None, images=()):
        if not system.startswith("You are the editor"):
            return super().complete_json(system, user, max_tokens, schema)
        while self.hold is not None and not self.should_stop():
            time.sleep(0.02)
        if self.hold is not None:
            raise LLMError("Cancelled")
        self.on_reply(user, json.dumps(self.actions))
        return {"actions": self.actions}


def test_chat_changes_slides_and_undo_takes_it_back(client, monkeypatch, sample_docx, template_pptx, tmp_path):
    monkeypatch.setattr(jobs, "build_llm", lambda cfg: Editing())
    monkeypatch.setattr(jobs, "draw_slides", lambda deck, out, only=None, wide=0: [])
    monkeypatch.setattr(jobs.config, "HOME", tmp_path / "home")
    data = {"options": json.dumps({"follow": ""}), "style_key": "deck-1"}
    jid = client.post("/api/jobs", files={"source": ("r.docx", sample_docx.read_bytes()), "style": ("t.pptx", template_pptx.read_bytes())}, data=data).json()["id"]
    job = wait(client, jid)
    assert job["look"] == {"design": "", "follow": "", "styleKey": "deck-1", "formats": {}} and job["undo"] == 0 and job["chat"] == [] and not job["chatting"]

    def slides():
        return [s.shapes.title.text_frame.text for s in Presentation(io.BytesIO(client.get(f"/api/jobs/{jid}/download").content)).slides]

    def ask(text, *actions, **more):
        Editing.actions = list(actions)
        r = client.post(f"/api/jobs/{jid}/chat", json={"text": text, **more})
        assert r.status_code == 200, r.text
        end = time.time() + 20
        while client.get(f"/api/jobs/{jid}").json()["chatting"] and time.time() < end:
            time.sleep(0.02)
        return client.get(f"/api/jobs/{jid}").json()
    before = slides()
    job = ask("call it Money, red title", {"do": "text", "slide": "2", "line": "title", "text": "Money"}, {"do": "format", "slides": ["2"], "part": "title", "set": "color", "value": "red"}, slide=2, part="title")
    assert job["chat"][0]["status"] == "done" and job["chat"][0]["slides"] == [2] and len(job["chat"][0]["done"]) == 2
    assert slides()[1] == "Money" and job["look"]["formats"] == {"0": {"title": {"color": "FF0000"}}} and job["look"]["styleKey"] == "deck-1" and job["undo"] == 1
    assert job["sources"][0]["title"] == "Money"
    job = ask("blocks please", {"do": "design", "name": "blocks"})
    assert job["look"]["styleKey"] == "" and job["look"]["design"] == "blocks" and job["undo"] == 2
    assert ask("undo that")["look"]["styleKey"] == "deck-1"
    r = client.post(f"/api/jobs/{jid}/undo").json()
    assert r["undo"] == 0 and r["look"]["formats"] == {} and slides() == before
    assert ask("undo")["chat"][-1]["failed"] == ["There is nothing to undo."]
    # by hand: the example deck is not sent again, and the change can be undone too
    r = client.post(f"/api/jobs/{jid}/look", data={"style_key": "deck-1", "formats": json.dumps({"1": {"title": {"size": 20}}})}).json()
    assert r["undo"] == 1 and r["look"]["styleKey"] == "deck-1" and r["look"]["formats"] == {"1": {"title": {"size": 20.0}}}
    assert client.post(f"/api/jobs/{jid}/look", data={"style_key": "never sent"}).status_code == 409
    # a request that takes long can be stopped, and nothing else may change the slides meanwhile
    monkeypatch.setattr(Editing, "hold", True)
    client.post(f"/api/jobs/{jid}/chat", json={"text": "translate all"})
    assert client.post(f"/api/jobs/{jid}/chat", json={"text": "another"}).status_code == 409 and client.post(f"/api/jobs/{jid}/look", data={}).status_code == 409
    client.delete(f"/api/jobs/{jid}/chat")
    end = time.time() + 10
    while client.get(f"/api/jobs/{jid}").json()["chatting"] and time.time() < end:
        time.sleep(0.02)
    job = client.get(f"/api/jobs/{jid}").json()
    assert job["chat"][-1]["status"] == "cancelled" and job["undo"] == 1
    log = (tmp_path / "home" / "chat-log.txt").read_text("utf-8")
    assert "=== call it Money, red title" in log and '"do": "design"' in log and KEY not in log
    assert client.post(f"/api/jobs/{jid}/chat", json={"text": "  "}).status_code == 422 and client.post("/api/jobs/none/chat", json={"text": "x"}).status_code == 404


def test_only_changed_slides_are_drawn_again(client, monkeypatch, sample_docx):
    asked = []

    def draw(deck, out, only=None):
        count = len(Presentation(str(deck)).slides)
        asked.append(only)
        out.mkdir()
        files = [out / f"{n}.png" for n in only or range(1, count + 1)]
        for f in files:
            f.write_bytes(f"{deck.name} {f.stem}".encode())
        return files
    monkeypatch.setattr(jobs, "draw_slides", draw)
    jid = post(client, source=sample_docx).json()["id"]
    wait(client, jid)

    def ready():
        end = time.time() + 20
        while client.get(f"/api/jobs/{jid}").json()["preview"] == "working" and time.time() < end:
            time.sleep(0.02)
        return client.get(f"/api/jobs/{jid}").json()
    job = ready()
    assert job["slides"] == len(job["parts"]) >= 3 and job["parts"][0]["key"] == "cover" and asked == [None]
    assert {p["part"] for p in job["parts"][1]["parts"]} >= {"title"} and all(0 <= v <= 101 for s in job["parts"] for p in s["parts"] for v in p["box"])
    client.post(f"/api/jobs/{jid}/look", data={"formats": json.dumps({"0": {"title": {"color": "FF0000"}}})})
    job = ready()
    assert asked == [None, [2]] and job["drawn"] == job["version"] == 2 and job["parts"][1]["parts"][0]["color"] == "#FF0000"
    assert client.get(f"/api/jobs/{jid}/slides/1").content == b"result1.pptx 1" and client.get(f"/api/jobs/{jid}/slides/2").content == b"result2.pptx 2"
    client.post(f"/api/jobs/{jid}/undo")
    assert ready()["drawn"] == 3 and len(asked) == 2 and client.get(f"/api/jobs/{jid}/slides/2").content == b"result1.pptx 2"      # both are known already


def wait(c, jid):
    end = time.time() + 40
    while time.time() < end:
        j = c.get(f"/api/jobs/{jid}").json()
        if j["status"] in ("done", "error", "cancelled"):
            return j
        time.sleep(0.05)
    raise AssertionError("job timed out")


def post(c, source=None, style=None, text=None, opts=None, name=None):
    files = {}
    if source:
        files["source"] = (name or source.name, source.read_bytes())
    if style:
        files["style"] = (style.name, style.read_bytes())
    data = {"options": json.dumps(opts or {})}
    if text is not None:
        data["text"] = text
    return c.post("/api/jobs", files=files or None, data=data)


def test_summarize_pdf_to_default_pptx(client, sample_pdf, tmp_path):
    r = post(client, source=sample_pdf)
    assert r.status_code == 200
    j = wait(client, r.json()["id"])
    assert j["status"] == "done", j
    assert KEY not in json.dumps(j) and j["stats"]["ai_used"] and j["stats"]["statements_removed"] >= 2
    assert j["result"]["kind"] == "pptx" and j["result"]["filename"].endswith(".pptx")
    d = client.get(f"/api/jobs/{r.json()['id']}/download")
    assert d.status_code == 200
    prs = Presentation(io.BytesIO(d.content))
    text = " ".join(sh.text_frame.text for s in prs.slides for sh in s.shapes if sh.has_text_frame)
    assert "12.4%" in text and "33.3" not in text


def test_summarize_with_docx_style_gives_docx(client, sample_docx, template_docx):
    j = wait(client, post(client, source=sample_docx, style=template_docx).json()["id"])
    assert j["status"] == "done" and j["result"]["kind"] == "docx"
    d = Docx(io.BytesIO(client.get(f"/api/jobs/{j['id']}/download").content))
    assert d.sections[0].header.paragraphs[0].text == "ACME Confidential"
    assert any("12.4%" in p.text for p in d.paragraphs)


def test_a_word_file_becomes_a_pdf_without_any_office(client, sample_docx, template_docx, monkeypatch):
    """A Mac without Word and LibreOffice: "A PDF needs PowerPoint or LibreOffice on this PC"."""
    from app import pdf
    from app.render import preview
    monkeypatch.setattr(preview, "find_libreoffice", lambda: None)
    monkeypatch.setenv("KLADE_OFFICE", "0")
    j = wait(client, post(client, source=sample_docx, style=template_docx).json()["id"])
    r = client.get(f"/api/jobs/{j['id']}/download?format=pdf")
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
    with pdf.open(r.content) as pages:
        assert "12.4%" in "".join(p.text() for p in pages)
    for system, name in (("linux", "PowerPoint"), ("darwin", "Keynote")):
        monkeypatch.setattr(preview.sys, "platform", system)
        with pytest.raises(UserError, match=name):
            preview.save_pdf(sample_docx.with_suffix(".pptx"), sample_docx.with_suffix(".pdf"), True)


def test_a_mac_asks_its_own_programs_only_when_a_pdf_is_wanted(monkeypatch, tmp_path):
    from types import SimpleNamespace
    from app.render import preview
    asked = []

    def run(command, **k):
        asked.append(command)
        Path(command[-1]).write_bytes(b"%PDF")
        return SimpleNamespace(returncode=0, stdout="", stderr="")
    monkeypatch.setattr(preview.sys, "platform", "darwin")
    monkeypatch.setattr(preview, "find_libreoffice", lambda: None)
    monkeypatch.setattr(preview.Path, "exists", lambda self: True)
    monkeypatch.setattr(preview.subprocess, "run", run)
    monkeypatch.delenv("KLADE_OFFICE", raising=False)
    with pytest.raises(UserError):
        preview.save_pdf(tmp_path / "a.docx", tmp_path / "a.pdf")
    assert not asked
    preview.save_pdf(tmp_path / "a.docx", tmp_path / "a.pdf", True)
    preview.save_pdf(tmp_path / "a.pptx", tmp_path / "b.pdf", True)
    assert [("Pages" in c[2], "Keynote" in c[2], c[3].endswith(e)) for c, e in zip(asked, (".docx", ".pptx"))] == [(True, False, True), (False, True, True)]
    with pytest.raises(UserError):
        preview.save_pdf(tmp_path / "a.xlsx", tmp_path / "c.pdf", True)


def test_pasted_text(client):
    j = wait(client, post(client, text="# Notes\n\n" + FACTS[0] + "\n\n" + FACTS[1]).json()["id"])
    assert j["status"] == "done", j


def test_restyle_never_calls_the_model(monkeypatch, client, sample_docx, template_pptx):
    def boom(cfg):
        raise AssertionError("AI must not be used in restyle mode")
    monkeypatch.setattr(jobs, "build_llm", boom)
    j = wait(client, post(client, source=sample_docx, style=template_pptx, opts={"mode": "restyle"}).json()["id"])
    assert j["status"] == "done" and j["stats"]["ai_used"] is False and j["result"]["kind"] == "pptx"
    prs = Presentation(io.BytesIO(client.get(f"/api/jobs/{j['id']}/download").content))
    assert str(prs.slide_master.background.fill.fore_color.rgb) == "123B2E"


def test_validation_errors(client, sample_docx, tmp_path):
    assert post(client, source=sample_docx, opts={"mode": "restyle"}).status_code == 422       # no style
    assert post(client).status_code == 422                                                       # nothing to convert
    assert post(client, source=sample_docx, name="evil.exe").status_code == 415
    fake = tmp_path / "fake.pdf"; fake.write_text("just text")
    assert post(client, source=fake).status_code == 415                                          # magic bytes
    assert post(client, source=sample_docx, opts={"slides": 1}).status_code == 422
    assert client.get("/api/jobs/nope").status_code == 404


def test_model_errors_surface_without_secrets(monkeypatch, client, sample_docx):
    def bad(cfg):
        raise LLMError(f"Claude rejected the API key {KEY}")
    monkeypatch.setattr(jobs, "build_llm", bad)
    j = wait(client, post(client, source=sample_docx).json()["id"])
    assert j["status"] == "error" and KEY not in j["error"] and "rejected" in j["error"]


def test_helper_endpoints(monkeypatch, client, tmp_path):
    assert client.post("/api/settings/detect-key", json={"apiKey": KEY}).json()["provider"] == "anthropic"
    monkeypatch.setattr(server, "list_models", lambda p, k, b: ["claude-haiku-5-5", "claude-sonnet-5-5"])
    m = client.post("/api/settings/models", json={"apiKey": KEY}).json()
    assert m["defaultModel"] == "claude-sonnet-5-5" and m["provider"] == "anthropic"
    assert client.post("/api/settings/models", json={"apiKey": "garbage"}).status_code == 400
    f = write_gguf(tmp_path / "m.gguf")
    ok = client.post("/api/settings/check-model", json={"modelPath": f'"{f}"', "nCtx": 8192}).json()
    assert ok["exists"] and ok["gguf"]
    assert not client.post("/api/settings/check-model", json={"modelPath": str(tmp_path / "x.gguf")}).json()["exists"]


def test_delete_job(client, sample_docx):
    jid = post(client, source=sample_docx).json()["id"]
    wait(client, jid)
    assert client.delete(f"/api/jobs/{jid}").json() == {"deleted": True}
    assert client.get(f"/api/jobs/{jid}").status_code == 404


def test_settings_roundtrip_masks_key(client):
    r = client.put("/api/settings", json={"mode": "api", "apiKey": KEY, "modelPath": '"A:\\m\\x.gguf"'})
    v = r.json()
    assert KEY not in json.dumps(v) and v["hasKey"] and v["detectedProvider"] == "anthropic"
    assert v["providerLabel"] == "Claude (Anthropic)" and v["apiKeyMasked"].startswith("sk-ant")
    assert v["modelPath"] == "A:\\m\\x.gguf"
    # saving again without a key keeps the stored key
    v2 = client.put("/api/settings", json={"mode": "local", "modelPath": "z"}).json()
    assert v2["hasKey"] and v2["mode"] == "local"
    if os.name != "nt":   # Windows protects the user folder itself
        assert stat.S_IMODE(server.SETTINGS_FILE.stat().st_mode) == 0o600
    assert not client.put("/api/settings", json={"mode": "api", "clearKey": True}).json()["hasKey"]


def test_local_only_guards(client):
    assert client.get("/api/settings", headers={"Host": "evil.example"}).status_code == 403          # DNS rebinding
    del client.headers["X-Klade"]
    assert client.put("/api/settings", json={"mode": "api"}).status_code == 403                   # no custom header
    assert client.put("/api/settings", json={"mode": "api"},
                  headers={"X-Klade": "1", "Origin": "http://evil.example"}).status_code == 403    # cross-site
    assert client.put("/api/settings", json={"mode": "api"},
                  headers={"X-Klade": "1", "Origin": "http://127.0.0.1:8137"}).status_code == 200


def test_job_uses_stored_settings(monkeypatch, client, sample_docx):
    seen = {}

    def spy(cfg):
        seen["cfg"] = cfg
        return FakeLLM()
    monkeypatch.setattr(jobs, "build_llm", spy)
    client.put("/api/settings", json={"mode": "api", "apiKey": KEY, "model": "claude-sonnet-5-5"})
    j = wait(client, post(client, source=sample_docx).json()["id"])
    assert j["status"] == "done" and seen["cfg"].api_key == KEY and seen["cfg"].model == "claude-sonnet-5-5"
    client.put("/api/settings", json={"mode": "api", "clearKey": True})
    no_key = post(client, source=sample_docx)
    assert no_key.status_code == 400 and "API key" in no_key.json()["detail"]


def test_restyle_needs_no_key(client, sample_pptx, template_docx):
    client.put("/api/settings", json={"mode": "api", "clearKey": True})
    r = post(client, source=sample_pptx, style=template_docx, opts={"mode": "restyle"})
    assert wait(client, r.json()["id"])["status"] == "done"


def test_sources_are_reported_and_no_notes_written(client, sample_pdf):
    j = wait(client, post(client, source=sample_pdf).json()["id"])
    items = [i for s in j["sources"] for i in s["items"]]
    assert any("12.4%" in i["quote"] and i["page"] for i in items) and not any("33.3" in i["text"] for i in items)
    prs = Presentation(io.BytesIO(client.get(f"/api/jobs/{j['id']}/download").content))
    assert not any(s.has_notes_slide for s in prs.slides)
    assert "About this summary" not in [s.shapes.title.text for s in prs.slides]
