"""The app window."""
import json
import math

from fastapi.testclient import TestClient

from app import desktop
from app.desktop import smaller_page
from app.server import STATIC, app


def test_page_starts_at_90_percent_and_a_choice_of_the_user_stays(tmp_path):
    file = tmp_path / "Default" / "Preferences"
    smaller_page(tmp_path)
    zoom = json.loads(file.read_text("utf-8"))["partition"]["default_zoom_level"]["x"]
    assert math.isclose(1.2 ** zoom, 0.9)
    file.write_text(json.dumps({"other": 1, "partition": {"default_zoom_level": {"x": 1.5}}}), "utf-8")
    smaller_page(tmp_path)
    assert json.loads(file.read_text("utf-8")) == {"other": 1, "partition": {"default_zoom_level": {"x": 1.5}}}
    file.write_text("broken", "utf-8")
    smaller_page(tmp_path)
    assert file.read_text("utf-8") == "broken"


def test_the_window_is_never_an_old_one(monkeypatch):
    """Edge kept the page of the version before and showed it after an update"""
    client = TestClient(app, base_url="http://127.0.0.1")
    for path in ("/", "/index.html", "/?v=1"):
        assert client.get(path).headers["cache-control"] == "no-cache", path
    names = [f.name for f in (STATIC / "assets").iterdir()]
    assert names and all("immutable" in client.get(f"/assets/{n}").headers["cache-control"] for n in names)
    assert client.get("/assets/index-of-an-old-version.js").headers.get("cache-control", "no-cache") == "no-cache"
    said = []
    monkeypatch.setattr(desktop, "find_browser", lambda: None)
    monkeypatch.setattr(desktop.webbrowser, "open", said.append)
    desktop.open_window("http://127.0.0.1:8137")
    monkeypatch.setattr(desktop.Path, "read_bytes", lambda self: b"a new version")
    desktop.open_window("http://127.0.0.1:8137")
    assert len(set(said)) == 2 and all(x.startswith("http://127.0.0.1:8137/?v=") for x in said) and client.get(said[0].removeprefix("http://127.0.0.1:8137")).status_code == 200
