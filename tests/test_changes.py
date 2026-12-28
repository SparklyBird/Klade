"""Everything around finished slides that needs no model: changes by hand, redo, PDF, last presentations, files."""
import base64
import io
import json
import time

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from pptx import Presentation

from app import attach, config, jobs, recent, server
from app.jobs import JobManager
from app.llm import local, remote
from app.models import ProviderConfig
from test_api import Editing, wait


@pytest.fixture
def client(monkeypatch, tmp_path):
    jobs.manager.painter.submit(lambda: None).result()                 # nothing from other tests may arrive late
    monkeypatch.setattr(jobs, "build_llm", lambda cfg: Editing())
    monkeypatch.setattr(jobs, "draw_slides", lambda deck, out, only=None, wide=0: [])
    monkeypatch.setattr(config, "HOME", tmp_path / "home")
    monkeypatch.setattr(server, "HOME", tmp_path / "home")
    monkeypatch.setattr(server, "SETTINGS_FILE", tmp_path / "home" / "settings.json")
    c = TestClient(server.app, base_url="http://127.0.0.1:8137", headers={"X-Klade": "1"})
    c.put("/api/settings", json={"mode": "api", "apiKey": "sk-ant-api03-" + "x" * 40})
    return c


@pytest.fixture
def made(client, sample_docx, template_pptx):
    files = {"source": ("r.docx", sample_docx.read_bytes()), "style": ("t.pptx", template_pptx.read_bytes())}
    return wait(client, client.post("/api/jobs", files=files, data={"style_key": "t.pptx|5|7"}).json()["id"])


def png(color="navy", size=(300, 200)):
    out = io.BytesIO()
    Image.new("RGB", size, color).save(out, "PNG")
    return out.getvalue()


def test_words_and_order_by_hand(client, made):
    jid, words = made["id"], made["words"]
    assert words[0]["key"] == "cover" and len(words) == made["stats"]["slides"] and words[1]["lines"]

    def edit(**body):
        return client.post(f"/api/jobs/{jid}/edit", json=body)
    r = edit(do="text", slide=2, line="title", text="We sold 999 things").json()               # own words may hold any number
    assert r["words"][1]["title"] == "We sold 999 things" and r["undo"] == 1
    r = edit(do="text", slide=2, line="1", text="First line").json()
    assert r["words"][1]["lines"][0] == "First line"
    r = edit(do="text", slide=1, line="title", text="My cover").json()
    assert r["words"][0]["title"] == "My cover"
    order = [w["title"] for w in r["words"]]
    assert edit(do="text", slide=1, line="1", text="By me").json()["words"][0]["lines"][0] == "By me"
    client.post(f"/api/jobs/{jid}/undo")
    r = edit(do="move", slide=3, after=1).json()
    assert [w["title"] for w in r["words"]][1:3] == [order[2], order[1]]
    r = edit(do="delete", slides=[2]).json()
    assert len(r["words"]) == len(order) - 1 and r["undo"] == 5
    for bad in (dict(do="move", slide=2, after=1), dict(do="remove", slide=99, lines=[1]), dict(do="delete", slides=[1])):
        assert edit(**bad).status_code == 400, bad
    assert edit(do="format", slides=["all"]).status_code == 422 and client.get(f"/api/jobs/{jid}").json()["undo"] == 5
    # back and forth again
    for left in range(4, -1, -1):
        r = client.post(f"/api/jobs/{jid}/undo").json()
        assert r["undo"] == left and r["redo"] == 5 - left
    assert r["words"] == words
    for _ in range(6):
        r = client.post(f"/api/jobs/{jid}/redo").json()
    assert r["undo"] == 5 and r["redo"] == 0 and r["words"][0]["title"] == "My cover"
    client.post(f"/api/jobs/{jid}/undo")
    assert edit(do="text", slide=1, line="title", text="Other").json()["redo"] == 0             # a new change ends the way forward


def test_last_presentations_survive_a_restart(client, made, monkeypatch):
    jid = made["id"]
    client.post(f"/api/jobs/{jid}/edit", json={"do": "text", "slide": 1, "line": "title", "text": "Kept"})
    jobs.manager.painter.submit(lambda: None).result()
    assert [(e["id"], e["title"], e["slides"]) for e in client.get("/api/recent").json()] == [(jid, "Kept", made["stats"]["slides"])]
    monkeypatch.setattr(server, "manager", JobManager())                                       # a new start
    monkeypatch.setattr(jobs, "manager", server.manager)
    assert client.get(f"/api/jobs/{jid}").status_code == 404
    r = client.post(f"/api/recent/{jid}").json()
    assert r["status"] == "done" and r["words"][0]["title"] == "Kept" and r["look"]["styleKey"] == "t.pptx|5|7" and r["sources"] and r["undo"] == 0
    assert Presentation(io.BytesIO(client.get(f"/api/jobs/{jid}/download").content)).slides[0].shapes.title.text_frame.text == "Kept"
    style = client.get(f"/api/jobs/{jid}/style")
    assert style.status_code == 200 and "t.pptx" in style.headers["content-disposition"] and Presentation(io.BytesIO(style.content))
    Editing.actions = [{"do": "answer", "question": "x"}]                                     # the report is there again for the chat
    client.post(f"/api/jobs/{jid}/chat", json={"text": "what is this about?"})
    wait_chat(client, jid)
    assert server.manager.get(jid).material.doc.blocks
    assert client.delete(f"/api/recent/{jid}").json()["deleted"] and client.get("/api/recent").json() == []
    assert client.post("/api/recent/" + "0" * 32).status_code == 404 and client.post("/api/recent/..%2F..%2Fx").status_code in (404, 405)


def wait_chat(client, jid):
    end = time.time() + 20
    while client.get(f"/api/jobs/{jid}").json()["chatting"] and time.time() < end:
        time.sleep(0.02)
    return client.get(f"/api/jobs/{jid}").json()


def test_only_the_newest_are_kept_and_damage_does_no_harm(client, made, monkeypatch):
    jobs.manager.painter.submit(lambda: None).result()
    job = jobs.manager.get(made["id"])
    monkeypatch.setattr(recent, "MOST", 3)
    for i in range(5):
        recent.keep(f"{i:032x}", job.plan, job.doc, {"options": {}}, None, None)
    assert [e["id"][-1] for e in recent.listed()] == ["4", "3", "2"]
    (recent.folder() / f"{4:032x}" / "state.json").write_text('{"title": "x", "time": 5, "plan"', "utf-8")
    assert len(recent.listed()) == 2 and recent.load(f"{4:032x}") is None and client.post(f"/api/recent/{4:032x}").status_code == 404


def test_pdf(client, made, monkeypatch):
    def save(deck, out, wanted):
        out.write_bytes(b"%PDF-1.7 " + deck.name.encode())
    monkeypatch.setattr(jobs, "save_pdf", save)
    r = client.get(f"/api/jobs/{made['id']}/download?format=pdf")
    assert r.content.startswith(b"%PDF") and ".pdf" in r.headers["content-disposition"]
    monkeypatch.setattr(jobs, "save_pdf", lambda *_: (_ for _ in ()).throw(jobs.UserError("A PDF needs PowerPoint")))
    client.post(f"/api/jobs/{made['id']}/edit", json={"do": "text", "slide": 1, "line": "title", "text": "New"})
    r = client.get(f"/api/jobs/{made['id']}/download?format=pdf")
    assert r.status_code == 400 and "PowerPoint" in r.json()["detail"]


def test_files_come_by_path_or_as_a_copy(client, made, monkeypatch, tmp_path):
    (tmp_path / "logo.png").write_bytes(png())
    (tmp_path / "bad.zip").write_bytes(b"x")
    monkeypatch.setattr(attach, "clipboard_paths", lambda: [tmp_path / "logo.png", tmp_path / "bad.zip"])
    r = client.post("/api/files/clipboard").json()
    f = r["files"][0]
    assert f["path"] == str((tmp_path / "logo.png").resolve()) and "bad.zip" not in f["name"] and len(r["errors"]) == 1
    assert client.post("/api/files/paths", json={"text": f'"{tmp_path / "logo.png"}"'}).json()["files"] == [f]
    assert client.get(f"/api/files/{f['id']}/picture").content[:4] == b"\x89PNG"
    shot = client.post("/api/files", files={"file": ("image.png", png("red"))}).json()["files"][0]
    assert shot["path"] == "" and client.post("/api/files", files={"file": ("a.png", b"no picture")}).status_code == 400
    monkeypatch.setattr(attach, "pick", lambda: None)
    assert client.post("/api/files/pick").status_code == 501
    # another web page must not get at the clipboard or the disk
    for path in ("/api/files/clipboard", "/api/files/pick", "/api/files/paths"):
        assert client.post(path, json={"text": "x"}, headers={"X-Klade": ""}).status_code == 403
        assert client.post(path, json={"text": "x"}, headers={"Origin": "https://example.com"}).status_code == 403
    jid = made["id"]
    Editing.actions = [{"do": "show", "slide": "2", "what": "f1"}, {"do": "show", "slide": "3", "what": "f2"}]
    assert client.post(f"/api/jobs/{jid}/chat", json={"text": "put them on 2 and 3", "files": [f["id"], shot["id"]]}).status_code == 200
    job = wait_chat(client, jid)
    assert job["chat"][-1]["failed"] == [] and [x["name"] for x in job["chat"][-1]["files"]] == ["logo.png", "image.png"] and job["words"][1]["visual"]
    assert jobs.manager.get(jid).plan.sections[0].picture.image == (tmp_path / "logo.png").read_bytes()
    Editing.actions = [{"do": "logo", "file": "f1"}]                                          # files stay known for later requests
    client.post(f"/api/jobs/{jid}/chat", json={"text": "use the first one as logo"})
    assert wait_chat(client, jid)["chat"][-1]["done"] == ["Logo on every slide"]
    assert client.post(f"/api/jobs/{jid}/chat", json={"text": "x", "files": ["gone"]}).status_code == 409


def test_an_attached_deck_becomes_the_example(client, made, template_pptx):
    a = attach.shelf.add(template_pptx)
    jid = made["id"]
    Editing.actions = [{"do": "style", "file": "f1"}]
    client.post(f"/api/jobs/{jid}/chat", json={"text": "look like this", "files": [a.id]})
    job = wait_chat(client, jid)
    assert job["look"]["styleKey"] == a.key and jobs.manager.get(jid).style_path.parent == jobs.manager.get(jid).workdir      # an own copy: the original may change
    r = client.post(f"/api/jobs/{jid}/look", data={"style_key": a.key, "formats": json.dumps({"all": {"title": {"bold": True}}})})
    assert r.status_code == 200 and r.json()["look"]["styleKey"] == a.key


def test_pictures_go_to_hosted_models(monkeypatch):
    sent = []
    replies = {"anthropic": {"content": [{"type": "text", "text": "{}"}]}, "openai": {"choices": [{"message": {"content": "{}"}}]}, "gemini": {"candidates": [{"content": {"parts": [{"text": "{}"}]}}]}}

    class Answer:
        status_code, headers = 200, {}

        def __init__(self, body):
            self.body, self.text = body, json.dumps(body)

        def json(self):
            return self.body
    for provider, key in (("anthropic", "sk-ant-x"), ("openai", "sk-x"), ("gemini", "AIzax")):
        monkeypatch.setattr(remote, "_request", lambda method, url, headers, body, *rest, provider=provider, **k: sent.append(body) or Answer(replies[provider]))
        llm = jobs_build(ProviderConfig(mode="api", provider=provider, api_key=key, model="m"))
        llm.complete("s", "u", 100)
        llm.complete("s", "u", 100, images=[b"abc"])
    data = base64.b64encode(b"abc").decode()
    assert sent[0]["messages"][0]["content"] == "u" and sent[1]["messages"][0]["content"][0]["source"]["data"] == data and sent[1]["messages"][0]["content"][1]["text"] == "u"
    assert sent[2]["messages"][1]["content"] == "u" and sent[3]["messages"][1]["content"][1]["image_url"]["url"] == "data:image/png;base64," + data
    assert len(sent[4]["contents"][0]["parts"]) == 1 and sent[5]["contents"][0]["parts"][0]["inlineData"] == {"mimeType": "image/png", "data": data}


def jobs_build(cfg):
    from app.llm import build_llm
    return build_llm(cfg)


def test_the_file_for_pictures_is_not_taken_for_a_model(tmp_path):
    model = tmp_path / "Huihui-gemma-4-12B-it-abliterated-Q4_K_M.gguf"
    model.write_bytes(b"GGUF")
    assert local.find_projector(model) is None
    for name in ("mmproj-Qwen3-8B-f16.gguf", "mmproj-gemma-4-12B-it-bf16.gguf"):
        (tmp_path / name).write_bytes(b"GGUF")
    assert local.resolve_model_path(str(tmp_path)) == model and local.find_projector(model).name == "mmproj-gemma-4-12B-it-bf16.gguf"
    with pytest.raises(local.LLMError, match="see pictures"):
        local.resolve_model_path(str(tmp_path / "mmproj-Qwen3-8B-f16.gguf"))


