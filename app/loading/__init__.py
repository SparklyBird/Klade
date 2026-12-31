"""How far the start is: the part of Klade that talks to the small window. See window.py."""
import importlib
import json
import os
import queue
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

from .. import config
from ..util import swap

WINDOW = Path(__file__).with_name("window.py")
PACE = {"load": 4.0, "open": 1.5, "way": [[60, 0.0], [1340, 4.0]]}      # of a start that nobody has measured yet
PACKAGES, WEIGHT = 34, 63.0                                              # how many there are, and their megabytes, about


def _file(name: str) -> Path:
    return config.HOME / name


def look(colors: dict):
    """The colors and the language of the window, for the next start"""
    try:
        text, file = json.dumps(colors), _file("look.json")
        if not file.is_file() or file.read_text("utf-8") != text:
            file.parent.mkdir(parents=True, exist_ok=True)
            new = file.with_suffix(".new")
            new.write_text(text, "utf-8")
            swap(new, file)
    except OSError:                                              # not worth a message
        pass


class Pace:
    """How long the last start took, and how many parts were loaded at which moment. So the bar moves evenly, and still shows what is
    really done: when loading takes longer today, it waits."""

    def __init__(self):
        self.load, self.open, self.way, self.known = PACE["load"], PACE["open"], PACE["way"], False
        try:
            kept = json.loads(_file("pace.json").read_text("utf-8"))
            way = [[int(n), float(t)] for n, t in kept["way"]]
            if len(way) > 1 and all(a[0] < b[0] and a[1] <= b[1] for a, b in zip(way, way[1:])) and 0.05 < kept["load"] < 600 and 0.05 < kept["open"] < 600:
                self.load, self.open, self.way, self.known = float(kept["load"]), float(kept["open"]), way, True
        except (OSError, ValueError, KeyError, TypeError):
            pass

    @property
    def whole(self) -> float:
        return self.load + self.open

    def at(self, count: int) -> float:
        """The share of the whole start that is done when so many parts are loaded"""
        for (n, t), (n2, t2) in zip(self.way, self.way[1:]):
            if count < n2:
                return max(0.0, t + (t2 - t) * (count - n) / (n2 - n)) / self.whole
        return self.load / self.whole

    def keep(self, way: list, load: float, opened: float):
        """The first start after the computer was switched on takes three times as long as the next one, so it is the middle of old and new."""
        now, then = (load + self.load) / 2 if self.known else load, (opened + self.open) / 2 if self.known else opened
        some = [[n, t * now / load] for n, t in way[::1 + len(way) // 40]]
        if some[-1][0] != way[-1][0]:
            some.append([way[-1][0], way[-1][1] * now / load])
        load, opened = now, then
        try:
            _file("pace.json").write_text(json.dumps({"load": round(load, 2), "open": round(max(opened, 0.06), 2), "way": [[n, round(t, 2)] for n, t in some]}), "utf-8")
        except OSError:
            pass


class Loading:
    """Nothing in here can stop the start: without the small window Klade starts just the same."""

    def __init__(self):
        self.pace, self.said, self.began, self.base = Pace(), queue.Queue(), 0.0, 0.0
        self.fresh = not _file("window").exists()               # the browser has never made its window: that takes long, but only once
        self.window = None
        if not os.getenv("KLADE_NO_LOADING"):
            try:
                self.window = subprocess.Popen([sys.executable, str(WINDOW), str(_file("look.json"))], bufsize=0, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except OSError:
                pass
        self.thread = threading.Thread(target=self._work, daemon=True)
        self.thread.start()

    def installing(self, done: float, soon: float, secs: float):
        """The first start: nearly all of it is this. soon: how far it will be in so many seconds"""
        self.base = 0.9
        self.said.put({"at": round(done * 0.9, 4), "next": round(soon * 0.9, 4), "secs": round(secs, 2), "text": "Installing packages, only this once"})

    def loading(self):
        """From here on the parts that are loaded are counted."""
        self.began = time.monotonic()
        self.said.put("count")

    def opening(self, seen: threading.Event):
        """seen: the page has asked for something, so it is on the screen"""
        self.said.put(("open", time.monotonic(), seen))

    def close(self):
        self.said.put(None)

    def _tell(self, at: float, soon: float, secs: float, text: str, **more):
        at, soon = (self.base + x * (1 - self.base) for x in (at, max(at, soon)))
        self._send({"at": round(at, 4), "next": round(soon, 4), "secs": round(secs, 2), "text": text, **more})

    def _send(self, said: dict):
        if self.window is not None and not self.window.stdin.closed:
            try:
                self.window.stdin.write(json.dumps(said).encode() + b"\n")
            except OSError:                                     # it is gone already
                self.window.stdin.close()

    def _work(self):
        """All writing is done here, so a window that hangs holds nobody up."""
        counting, way, last = False, [], 0
        while True:
            try:
                said = self.said.get(timeout=0.06 if counting else None)
            except queue.Empty:
                n = len(sys.modules)
                if n > last:
                    last = n
                    way.append([n, time.monotonic() - self.began])
                    at, full = self.pace.at(n), self.pace.load / self.pace.whole
                    self._tell(at, min(full, at + 0.05), 0.05 * self.pace.whole, "Starting")
                continue
            if said is None:
                break
            if said == "count":
                counting = True
            elif isinstance(said, tuple):
                counting, (_, since, seen) = False, said
                self._tell(self.pace.load / self.pace.whole if self.began else 0.3, 0.98, max(0.3, self.pace.open), "Opening the window", open=True)
                until = time.monotonic() + (20 if self.began else 2.5)
                while not seen.wait(0.05) and time.monotonic() < until and (self.window is None or self.window.poll() is None):
                    pass                                        # on Windows it goes by itself as soon as Klade is in front
                if len(way) > 1 and not self.base and time.monotonic() < until:
                    opened = time.monotonic() - since
                    self.pace.keep(way, since - self.began, min(opened, 1.2) if self.fresh else opened)
                break
            else:
                self._send(said)
        if self.window is not None:
            try:
                self.window.stdin.close()
            except OSError:
                pass


# ---- the first start ----
def install(file: Path, loading: Loading) -> bool:
    """Installs what is in requirements.txt. False: it did not work, and the reason is on the screen."""
    print("Installing packages ...")
    said, found, size, began = [], 0, 0.0, time.monotonic()

    def share(size: float) -> float:
        return 0.02 + 0.2 * min(1.0, found / PACKAGES) + 0.48 * min(1.0, size / WEIGHT)
    loading.installing(0.01, 0.02, 5)
    run = subprocess.Popen([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--no-input", "--progress-bar", "off", "-r", str(file)],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    for text in run.stdout:
        said.append(text.rstrip())
        if text.startswith("Collecting"):
            found += 1
            loading.installing(share(size), share(size) + 0.005, 1)
        elif m := re.search(r"(?:Downloading|Using cached) .*\((\d+(?:\.\d+)?) ([kM])B\)", text):
            before, size = size, size + float(m[1]) / (1 if m[2] == "M" else 1000)
            pace = max(0.5, before / max(1.0, time.monotonic() - began))                # megabytes in a second
            loading.installing(share(before), share(size), max(0.3, (size - before) / pace))
        elif text.startswith("Installing collected packages"):
            loading.installing(0.72, 0.98, 25)
    if run.wait() == 0:
        if sys.platform == "darwin" and subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--disable-pip-version-check", "--only-binary=:all:", "tesserocr"]).returncode:
            print("Scans cannot be read on this macOS, everything else works.")
        importlib.invalidate_caches()
        return True
    print("\n".join(x for x in said if x.startswith(("ERROR", "error")) or "rror:" in x) or "\n".join(said[-15:]))
    return False
