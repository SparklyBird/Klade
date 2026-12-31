"""Starts Klade the way a double click does and takes a picture every moment: python tests/startup.py FOLDER. For looking at the small
loading window on a system one does not have. It opens real windows on the screen."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
from PIL import ImageGrab

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.loading.window import look_of  # noqa: E402


def stop(run):
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/t", "/f", "/pid", str(run.pid)], capture_output=True)
    else:
        os.killpg(run.pid, 15)
    run.wait(20)


def measured(picture, look: dict):
    """(left, top, width, share) of the bar in a picture of the screen, and how many pixels of the text and the logo stand above it. So what
    the small window looks like can be read in the log, without the pictures."""
    pixels = np.asarray(picture.convert("RGB")).astype(int)
    near = {k: (np.abs(pixels - [int(look[k][i:i + 2], 16) for i in (1, 3, 5)]).max(axis=2) < 14) for k in ("bar", "line", "back", "ink")}
    both = near["bar"] | near["line"]
    for y in np.flatnonzero(both.sum(axis=1) > 300):
        edges = np.flatnonzero(np.diff(np.concatenate(([0], both[y].astype(int), [0]))))
        for x0, x1 in zip(edges[::2], edges[1::2]):
            full = int(near["bar"][y, x0:x1].sum())
            if x1 - x0 > 300 and 2 < full < x1 - x0 and near["bar"][y, x0:x0 + full].all() and near["line"][y, x0 + full:x1].all() and near["back"][y - 4, x0:x1].mean() > 0.9:
                above = slice(max(0, y - (x1 - x0) // 4), y - 4)
                return int(x0), int(y), int(x1 - x0), round(float(full / (x1 - x0)), 2), int(near["ink"][above, x0:x1].sum())
    return None


def windows() -> list:
    """[(title, class, place)] of what is on the screen, the one in front first. Only on Windows"""
    if sys.platform != "win32":
        return []
    import ctypes
    from ctypes import wintypes
    user, out = ctypes.windll.user32, []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def one(hwnd, _):
        if user.IsWindowVisible(hwnd):
            title, kind, r = ctypes.create_unicode_buffer(200), ctypes.create_unicode_buffer(200), wintypes.RECT()
            user.GetWindowTextW(hwnd, title, 200)
            user.GetClassNameW(hwnd, kind, 200)
            user.GetWindowRect(hwnd, ctypes.byref(r))
            if r.right > r.left and kind.value not in ("Progman", "WorkerW"):
                out.append((("* " if hwnd == user.GetForegroundWindow() else "") + title.value[:40], kind.value, (r.left, r.top, r.right, r.bottom)))
        return True
    user.EnumWindows(one, 0)
    return out


def main():
    out, home = Path(sys.argv[1]).resolve(), Path(tempfile.mkdtemp(prefix="klade_start_"))
    out.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "KLADE_HOME": str(home), "KLADE_PORT": "8293", "KLADE_RATES": "off", "PYTHONUTF8": "1"}
    for turn in ("first", "second"):                            # the second one knows how long the first one took
        run = subprocess.Popen([sys.executable, "-m", "app.desktop"], cwd=ROOT, env=env, start_new_session=sys.platform != "win32")
        before = []
        since, seen, bars, look = time.monotonic(), 0.0, [], look_of(home / "look.json")
        while (now := time.monotonic() - since) < 40 and run.poll() is None:
            if (there := windows()) != before:
                before = there
                print(f"  {now:.2f} s", *there[:5], sep="\n      ", flush=True)
            picture = ImageGrab.grab()
            if found := measured(picture, look):
                bars.append((round(now, 2), found))
            picture.thumbnail((1400, 1400))
            picture.convert("RGB").save(out / f"{turn}-{round(now * 1000):05d}.jpg", quality=85)
            if (home / "look.json").is_file() and (home / "pace.json").is_file() and (turn == "first" or now > 1):
                seen = seen or now
                if now - seen > 3 and (turn == "first" or now > 12):
                    break
            time.sleep(0.1)
        print(turn, f"{now:.1f} s", "ended by itself" if run.poll() is not None else "", (home / "pace.json").read_text("utf-8")[:120] if (home / "pace.json").is_file() else "no pace")
        if bars:
            print(f"  small window from {bars[0][0]} s to {bars[-1][0]} s, screen {picture.size}, bar at {bars[0][1][:2]}, {bars[0][1][2]} wide, {bars[0][1][4]} pixels of logo and text, share {[b[1][3] for b in bars]}")
        else:
            print("  no small window seen")
        stop(run)
        time.sleep(1.5)
    print(json.loads((home / "look.json").read_text("utf-8")) if (home / "look.json").is_file() else "no look")
    shutil.rmtree(home, ignore_errors=True)


if __name__ == "__main__":
    main()
