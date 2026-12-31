"""Klade in its own window. The window is Edge (or Chrome) in app mode: part of Windows, nothing to install,
no tabs or address bar. Closing it stops Klade. Without either browser the page opens as a normal tab.

Until there is anything to see, a small window says how far the start is. So nothing large is imported up here.

    python -m app.desktop
"""
import hashlib
import json
import math
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

from . import config
from .loading import Loading, install
from .util import swap

ROOT = Path(__file__).resolve().parent.parent


def find_browser():
    if sys.platform == "win32":
        roots = [os.environ.get(k) for k in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")]
        for rel in (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe"):
            for root in filter(None, roots):
                if (Path(root) / rel).is_file():
                    return str(Path(root) / rel)
    elif sys.platform == "darwin":
        for p in ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                  "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"):
            if Path(p).is_file():
                return p
    return next(filter(None, map(shutil.which, ("microsoft-edge", "google-chrome", "chromium", "chromium-browser"))), None)


def port_in_use(port: int) -> bool:
    with socket.socket() as s:                  # Windows needs half a second to say that nobody answers, so first whether it can be had
        if sys.platform == "win32":
            s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            s.bind(("127.0.0.1", port))
            return False
        except OSError:
            pass
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def is_klade(url: str) -> bool:
    try:
        with urllib.request.urlopen(url + "/api/health", timeout=2) as r:
            return b'"Klade"' in r.read(200)
    except OSError:
        return False


def smaller_page(profile: Path, factor: float = 0.9):
    """The page starts at 90 percent, so that all slides fit into the window. It is the browser's own zoom, so
    Ctrl + and Ctrl - work as everywhere, and what the user sets later stays."""
    file = profile / "Default" / "Preferences"
    try:
        prefs = json.loads(file.read_text("utf-8")) if file.is_file() else {}
        zoom = prefs.setdefault("partition", {})
        if "default_zoom_level" in zoom:
            return
        zoom["default_zoom_level"] = {"x": math.log(factor) / math.log(1.2)}
        file.parent.mkdir(parents=True, exist_ok=True)
        new = file.with_suffix(".new")
        new.write_text(json.dumps(prefs, ensure_ascii=False), "utf-8")
        swap(new, file)
    except (OSError, ValueError, AttributeError):       # not worth stopping for
        pass


def newest(url: str) -> str:
    """Another address after every update, so that a page the browser has kept from before is never shown."""
    try:
        return f"{url}/?v={hashlib.sha1((Path(__file__).parent / 'static' / 'index.html').read_bytes()).hexdigest()[:10]}"
    except OSError:
        return url


def open_window(url: str):
    """Returns the window's process, or None when a normal browser tab was opened instead."""
    url = newest(url)
    exe = find_browser()
    if exe and not os.getenv("KLADE_BROWSER_TAB"):
        smaller_page(config.HOME / "window")
        # Its own profile keeps the process alive until the window closes and leaves your browser untouched.
        cmd = [exe, f"--app={url}", f"--user-data-dir={config.HOME / 'window'}", "--window-size=1320,900",
               "--no-first-run", "--no-default-browser-check", "--disable-sync",
               "--disable-background-mode"]
        try:
            return subprocess.Popen(cmd + os.getenv("KLADE_BROWSER_ARGS", "").split(),
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            pass
    webbrowser.open(url)
    return None


def missing() -> bool:
    """Whether packages have to be installed first. Only in the folder that Klade.bat and klade.sh have made, never in another Python."""
    try:
        return Path(sys.prefix).resolve() == (ROOT / ".venv").resolve() and (ROOT / "requirements.txt").read_bytes() != (ROOT / ".venv" / "installed.txt").read_bytes()
    except OSError:
        return True


def only_one():
    """A second double click while the first one is still working does nothing: the small window is on the screen already. The open file
    is the lock, and it is gone with the program. None: another one is starting."""
    try:
        config.HOME.mkdir(parents=True, exist_ok=True)
        file = open(config.HOME / "start.lock", "a+")
    except OSError:
        return True
    try:
        if sys.platform == "win32":
            import msvcrt
            file.seek(0)
            msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        file.close()
        return None
    return file


def watched(app, seen: threading.Event):
    """The app, and a sign when its page is there: then it asks for the settings and the last files."""
    async def asked(scope, receive, send):
        if scope["type"] == "http" and scope["path"].startswith("/api/") and scope["path"] != "/api/health":
            seen.set()
        await app(scope, receive, send)
    return asked


def main() -> int:
    lock = only_one()
    if lock is None:
        print("Klade is already starting.")
        return 0
    loading = Loading()
    try:
        return start(loading, lock)
    finally:
        loading.close()


def start(loading: Loading, lock) -> int:
    if missing():
        if not install(ROOT / "requirements.txt", loading):
            print("Package install failed. See the message above.")
            return 1
        shutil.copyfile(ROOT / "requirements.txt", ROOT / ".venv" / "installed.txt")
    port = config.PORT
    url = f"http://127.0.0.1:{port}"
    if port_in_use(port):
        if is_klade(url):
            print("Klade is already running. Opening another window.")
            loading.opening(threading.Event())
            open_window(url)
            loading.thread.join(3)
            return 0
        port += 1
        while port_in_use(port):
            port += 1
        url = f"http://127.0.0.1:{port}"
    loading.loading()
    import uvicorn
    from .server import app
    seen = threading.Event()
    server = uvicorn.Server(uvicorn.Config(watched(app, seen), host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started and thread.is_alive():
        time.sleep(0.05)
    if not server.started:
        print("Klade could not start. See the message above.")
        return 1
    print(f"Klade runs at {url}")
    if lock is not True:
        lock.close()                            # who starts it now finds it running, and gets another window
    opened = time.monotonic()
    loading.opening(seen)
    window = open_window(url)
    try:
        if window is not None:
            print("Close the Klade window to stop it.")
            window.wait()
            if time.monotonic() - opened < 4:   # the browser handed the window over to another process
                window = None
        if window is None:
            print("Close this console to stop it.")
            while thread.is_alive():
                time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    server.should_exit = True
    thread.join(timeout=10)
    return 0


if __name__ == "__main__":
    sys.exit(main())
