"""The small window that says how far the start is, and everything that happens before Klade is there."""
import asyncio
import json
import subprocess
import sys
import threading
import time
import types
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import config, desktop, loading
from app.loading import Loading, Pace, install

COLORS = {"back": "#0e151c", "ink": "#e7edf3", "soft": "#a3b2c1", "line": "#2f3c49", "bar": "#17785a", "lang": "lv"}


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "HOME", tmp_path / "home")
    (tmp_path / "home").mkdir()
    return tmp_path / "home"


@pytest.fixture
def window():
    """window.py, also where there is no tkinter"""
    try:
        import tkinter  # noqa: F401
    except ImportError:
        pytest.skip("this Python has no tkinter")
    from app.loading import window
    return window


@pytest.fixture
def heard(home, tmp_path, monkeypatch):
    """Instead of the window something that writes down what it is told"""
    script, out = tmp_path / "ear.py", tmp_path / "said.txt"
    script.write_text(f"import sys\nopen({str(out)!r}, 'wb').write(sys.stdin.buffer.read())\n", "utf-8")
    monkeypatch.setattr(loading, "WINDOW", script)
    monkeypatch.delenv("KLADE_NO_LOADING", raising=False)

    def said(it: Loading) -> list:
        it.thread.join(10)
        it_ended = getattr(it, "_child").wait(10)
        assert it_ended == 0
        return [json.loads(x) for x in out.read_text("utf-8").splitlines()]

    def kept(self):
        real_init(self)
        self._child = self.window
    real_init = Loading.__init__
    monkeypatch.setattr(Loading, "__init__", kept)
    return said


# ── how far it is ────────────────────────────────────────────────────────────────────────────────
def test_the_share_never_goes_back_and_never_says_ready(window, monkeypatch):
    clock = types.SimpleNamespace(now=0.0)
    monkeypatch.setattr(window.time, "monotonic", lambda: clock.now)
    way, seen = window.Way(), []
    for said in ({"at": 0.1, "next": 0.4, "secs": 2}, {"at": 0.35, "next": 0.5, "secs": 1}, {"at": 0.2, "next": 0.3, "secs": 1}, {"at": 0.7, "next": 1, "secs": 1}, {"at": 5, "next": -3, "secs": -1}):
        way.hear(said)
        for _ in range(120):
            clock.now += 0.016
            seen.append(way.now())
    assert seen == sorted(seen) and seen[0] < 0.1 and 0.97 < seen[-1] <= 0.99
    assert abs(seen[119] - 0.4 + 0.3 * 0.1) < 0.03                                  # after two seconds nearly there, as was said


def test_the_last_start_is_the_measure_of_the_next(home):
    first = Pace()
    assert (first.load, first.open) == (4.0, 1.5) and first.at(0) == 0 and first.at(99_999) == pytest.approx(4 / 5.5)
    first.keep([[100 + 10 * i, i / 20] for i in range(101)], 5.0, 2.5)
    now = Pace()
    assert len(now.way) <= 42 and now.way[-1] == [1100, 5.0] and now.at(600) == pytest.approx(2.5 / 7.5, abs=0.01)
    shares = [now.at(n) for n in range(0, 1300, 7)]
    assert shares == sorted(shares) and shares[-1] == pytest.approx(5 / 7.5)
    now.keep([[100, 0.0], [600, 0.5], [1100, 1.0]], 1.0, 0.5)                       # a fast start after a slow one: the middle
    later = Pace()
    assert (later.load, later.open, later.way) == (3.0, 1.5, [[100, 0.0], [600, 1.5], [1100, 3.0]])
    for broken in ("", "[]", '{"load": 1}', '{"load": 1, "open": 1, "way": [[5, 1], [4, 2]]}', '{"load": 0, "open": 1, "way": [[1, 0], [2, 1]]}', '{"load": "x", "open": 1, "way": [[1, 0], [2, 1]]}'):
        (home / "pace.json").write_text(broken, "utf-8")
        assert Pace().load == 4.0, broken


def test_what_the_window_is_told(heard, home, monkeypatch):
    Pace().keep([[len(sys.modules), 0.0], [len(sys.modules) + 40, 1.0]], 1.0, 0.5)
    it, seen = Loading(), threading.Event()
    it.loading()
    for i in range(8):
        for k in range(5):
            monkeypatch.setitem(sys.modules, f"_klade_part_{i}_{k}", types.ModuleType("x"))
        time.sleep(0.08)
    it.opening(seen)
    time.sleep(0.2)
    seen.set()
    said = heard(it)
    at = [x["at"] for x in said]
    assert at == sorted(at) and len(at) > 4 and at[-1] == pytest.approx(1 / 1.5, abs=0.01) and all(x["next"] >= x["at"] for x in said)
    assert said[-1]["open"] and {x["text"] for x in said} == {"Starting", "Opening the window"}
    kept = json.loads((home / "pace.json").read_text("utf-8"))
    assert 0.5 < kept["load"] < 5 and 0.1 < kept["open"] < 3 and len(kept["way"]) > 3


def test_nothing_can_stop_the_start(home, monkeypatch, tmp_path):
    def through(it):
        it.loading()
        time.sleep(0.15)
        it.opening(seen := threading.Event())
        seen.set()
        it.thread.join(10)
        assert not it.thread.is_alive()
    monkeypatch.setenv("KLADE_NO_LOADING", "1")
    through(Loading())
    monkeypatch.delenv("KLADE_NO_LOADING")
    monkeypatch.setattr(loading, "WINDOW", tmp_path / "not there.py")                # ends at once
    through(Loading())

    def refused(*a, **k):
        raise PermissionError("blocked")
    monkeypatch.setattr(loading.subprocess, "Popen", refused)
    through(Loading())
    it = Loading()
    it.close()
    it.thread.join(5)
    assert not it.thread.is_alive()


# ── the look ─────────────────────────────────────────────────────────────────────────────────────
def test_it_has_the_colors_and_the_language_of_the_window(home, window):
    from app.server import app
    client = TestClient(app, base_url="http://127.0.0.1", headers={"X-Klade": "1"})
    assert window.look_of(home / "look.json") == window.LOOK
    assert client.post("/api/look", json=COLORS).status_code == 200 and window.look_of(home / "look.json") == COLORS
    for wrong in ({**COLORS, "back": "red"}, {**COLORS, "lang": "de"}, {"back": "#000000"}):
        assert client.post("/api/look", json=wrong).status_code == 422
    (home / "look.json").write_text('{"back": "javascript", "ink": 5, "lang": "xx", "bar": "#ffffff"}', "utf-8")
    assert window.look_of(home / "look.json") == {**window.LOOK, "bar": "#ffffff"}
    for broken in ("", "[1]", "null"):
        (home / "look.json").write_text(broken, "utf-8")
        assert window.look_of(home / "look.json") == window.LOOK
    assert window.is_dark("#0e151c") and not window.is_dark("#dcdbd8")


def test_every_text_is_there_in_every_language_and_every_picture(window):
    text = Path(loading.__file__).read_text("utf-8")
    assert all(f'"{en}"' in text and len(there) < 36 for words in window.WORDS.values() for en, there in words.items()) and window.WORDS["lv"].keys() == window.WORDS["ru"].keys()
    assert all((window.HERE / f"{name}-{size}.png").read_bytes()[1:4] == b"PNG" for name in ("dark", "light") for size in window.SIZES)


def test_the_real_window(window, home):
    """Where there is a screen: it appears, and it goes when nobody talks to it any more."""
    import tkinter
    try:
        tkinter.Tk().destroy()
    except (tkinter.TclError, RuntimeError):                    # RuntimeError: a Python that was built for another Tk
        pytest.skip("no screen")
    (home / "look.json").write_text(json.dumps(COLORS), "utf-8")
    run = subprocess.Popen([sys.executable, str(loading.WINDOW), str(home / "look.json")], stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    run.stdin.write(b'{"at": 0.3, "next": 0.5, "secs": 1, "text": "Starting"}\nnonsense\n[1]\n')
    run.stdin.flush()
    time.sleep(2)
    assert run.poll() is None, run.stderr.read().decode()
    if sys.platform == "win32":
        import ctypes
        user = ctypes.windll.user32
        user.FindWindowW.restype = ctypes.c_void_p
        assert user.FindWindowW(None, "Klade") and user.IsWindowVisible(ctypes.c_void_p(user.FindWindowW(None, "Klade")))
    run.stdin.close()
    assert run.wait(10) == 0 and not run.stderr.read()


# ── before Klade is there ────────────────────────────────────────────────────────────────────────
class Told:
    def __init__(self):
        self.shares = []

    def installing(self, done, soon, secs):
        assert 0 <= done <= soon <= 1 and secs > 0
        self.shares.append((done, soon))


def pip(monkeypatch, lines, code=0):
    asked = []

    def start(cmd, **k):
        asked.append(cmd)
        return types.SimpleNamespace(stdout=iter(x + "\n" for x in lines), wait=lambda: code)
    monkeypatch.setattr(loading.subprocess, "Popen", start)
    monkeypatch.setattr(loading.subprocess, "run", lambda cmd, **k: types.SimpleNamespace(returncode=0))
    return asked


def test_the_first_start_installs_and_says_how_far(monkeypatch, capsys, tmp_path):
    asked = pip(monkeypatch, ["Collecting fastapi>=0.115 (from -r requirements.txt (line 1))", "  Downloading fastapi-0.115.0-py3-none-any.whl (94 kB)", "Collecting numpy>=1.26", "  Downloading numpy-2.1.0-cp313-cp313-win_amd64.whl (12.6 MB)",
                              "  Using cached lxml-5.3.0.whl (3.8 MB)", "Installing collected packages: numpy, lxml, fastapi", "Successfully installed fastapi-0.115.0"])
    told = Told()
    assert install(tmp_path / "requirements.txt", told) and asked[0][1:4] == ["-m", "pip", "install"]
    done = [a for a, _ in told.shares]
    assert done == sorted(done) and len(done) == 7 and done[-1] == 0.72
    pip(monkeypatch, ["Collecting nonsense", "ERROR: No matching distribution found for nonsense"], 1)
    assert not install(tmp_path / "requirements.txt", Told()) and "No matching distribution" in capsys.readouterr().out


def test_it_installs_only_in_its_own_folder_and_only_when_something_is_new(monkeypatch, tmp_path):
    root = tmp_path / "Klade"
    (root / ".venv").mkdir(parents=True)
    (root / "requirements.txt").write_text("fastapi\n", "utf-8")
    monkeypatch.setattr(desktop, "ROOT", root)
    assert not desktop.missing()                                                    # another Python is left alone
    monkeypatch.setattr(sys, "prefix", str(root / ".venv"))
    assert desktop.missing()
    (root / ".venv" / "installed.txt").write_text("fastapi\n", "utf-8")
    assert not desktop.missing()
    (root / "requirements.txt").write_text("fastapi\nnumpy\n", "utf-8")
    assert desktop.missing()


def test_a_failed_install_ends_the_start(home, monkeypatch, capsys):
    monkeypatch.setenv("KLADE_NO_LOADING", "1")
    monkeypatch.setattr(desktop, "missing", lambda: True)
    monkeypatch.setattr(desktop, "install", lambda file, it: False)
    assert desktop.main() == 1 and "Package install failed" in capsys.readouterr().out


def test_a_second_double_click_does_nothing(home, monkeypatch, capsys):
    first = desktop.only_one()
    assert first not in (None, True) and desktop.only_one() is None
    monkeypatch.setattr(desktop, "Loading", lambda: pytest.fail("no second window"))
    assert desktop.main() == 0 and "already starting" in capsys.readouterr().out
    first.close()
    again = desktop.only_one()
    assert again not in (None, True)
    again.close()


def test_a_free_port_is_known_at_once():
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        port = s.getsockname()[1]
        assert desktop.port_in_use(port)
    began = time.monotonic()
    assert not desktop.port_in_use(port) and time.monotonic() - began < 0.3


def test_an_open_klade_gets_another_window(home, monkeypatch):
    monkeypatch.setenv("KLADE_NO_LOADING", "1")
    opened = []
    for name, value in (("missing", lambda: False), ("port_in_use", lambda port: True), ("is_klade", lambda url: True), ("open_window", opened.append)):
        monkeypatch.setattr(desktop, name, value)
    began = time.monotonic()
    assert desktop.main() == 0 and len(opened) == 1 and time.monotonic() - began < 5


def test_the_page_says_that_it_is_there():
    seen, passed = threading.Event(), []

    async def app(scope, receive, send):
        passed.append(scope["path"])
    it = desktop.watched(app, seen)
    for path, there in (("/", False), ("/assets/index.js", False), ("/api/health", False), ("/api/settings", True)):
        asyncio.run(it({"type": "http", "path": path}, None, None))
        assert seen.is_set() == there, path
    assert len(passed) == 4


def test_nothing_large_is_loaded_before_the_window():
    code = "import sys, app.desktop; print(len(sys.modules), [m for m in ('uvicorn', 'fastapi', 'numpy', 'app.server', 'tkinter') if m in sys.modules])"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=desktop.ROOT).stdout
    assert out.strip().endswith("[]") and int(out.split()[0]) < 260, out
