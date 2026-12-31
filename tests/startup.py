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

from PIL import ImageGrab

ROOT = Path(__file__).resolve().parent.parent


def stop(run):
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/t", "/f", "/pid", str(run.pid)], capture_output=True)
    else:
        os.killpg(run.pid, 15)
    run.wait(20)


def main():
    out, home = Path(sys.argv[1]).resolve(), Path(tempfile.mkdtemp(prefix="klade_start_"))
    out.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "KLADE_HOME": str(home), "KLADE_PORT": "8293", "KLADE_RATES": "off", "PYTHONUTF8": "1"}
    for turn in ("first", "second"):                            # the second one knows how long the first one took
        run = subprocess.Popen([sys.executable, "-m", "app.desktop"], cwd=ROOT, env=env, start_new_session=sys.platform != "win32")
        since, seen = time.monotonic(), 0.0
        while (now := time.monotonic() - since) < 40 and run.poll() is None:
            picture = ImageGrab.grab()
            picture.thumbnail((1400, 1400))
            picture.convert("RGB").save(out / f"{turn}-{round(now * 1000):05d}.jpg", quality=85)
            if (home / "look.json").is_file() and (home / "pace.json").is_file() and (turn == "first" or now > 1):
                seen = seen or now
                if now - seen > 3 and (turn == "first" or now > 12):
                    break
            time.sleep(0.1)
        print(turn, f"{now:.1f} s", "ended by itself" if run.poll() is not None else "", (home / "pace.json").read_text("utf-8")[:120] if (home / "pace.json").is_file() else "no pace")
        stop(run)
        time.sleep(1.5)
    print(json.loads((home / "look.json").read_text("utf-8")) if (home / "look.json").is_file() else "no look")
    shutil.rmtree(home, ignore_errors=True)


if __name__ == "__main__":
    main()
