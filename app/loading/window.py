"""The small window that says how far the start is. It is a program of its own, so it moves on while Klade loads its parts, and it needs
nothing but Python itself, because at the first start there is nothing else yet.

It reads lines of JSON: {"at": 0.4, "next": 0.6, "secs": 2, "text": "Starting"} says how far it is, and where it will be in about two
seconds. {"open": true} says that the window of Klade may come at any moment. When there is nothing more to read, it is over.

    python window.py look.json
"""
import json
import math
import queue
import re
import sys
import threading
import time
import tkinter
from pathlib import Path
from tkinter import font as fonts

HERE = Path(__file__).resolve().parent
LOOK = {"back": "#0e151c", "ink": "#e7edf3", "soft": "#a3b2c1", "line": "#2f3c49", "bar": "#1f8a68", "lang": "en"}
WORDS = {
    "lv": {"Starting": "Notiek palaišana", "Opening the window": "Atveras logs", "Installing packages, only this once": "Instalē pakotnes, tikai šoreiz"},
    "ru": {"Starting": "Запуск", "Opening the window": "Открывается окно", "Installing packages, only this once": "Установка пакетов, только один раз"},
}
WIDE, HIGH, EDGE = 440, 144, 28                 # at 100 percent
SIZES = (100, 125, 150, 175, 200, 250, 300)     # of the pictures with the logo


def look_of(file) -> dict:
    """The colors and the language the window of Klade had the last time"""
    look = dict(LOOK)
    try:
        kept = json.loads(Path(file).read_text("utf-8"))
        look.update({k: v for k, v in kept.items() if k in LOOK and re.fullmatch(r"#[0-9a-fA-F]{6}" if k != "lang" else "en|lv|ru", str(v))})
    except (OSError, ValueError, AttributeError):
        pass
    return look


def is_dark(color: str) -> bool:
    r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    return 0.299 * r + 0.587 * g + 0.114 * b < 128


class Way:
    """How far it is, between one message and the next"""

    def __init__(self):
        self.at, self.next, self.secs, self.since, self.shown = 0.0, 0.02, 1.0, time.monotonic(), 0.0

    def hear(self, said: dict):
        self.at = min(1.0, max(0.0, float(said["at"])))
        self.next, self.secs, self.since = min(1.0, max(self.at, float(said.get("next", self.at)))), max(0.05, float(said.get("secs", 1))), time.monotonic()

    def now(self) -> float:
        """Never back, and never more than 99 percent: only the open window is all of it. Even steps, and slower when it takes longer than said"""
        x = (time.monotonic() - self.since) / self.secs
        there = self.at + (self.next - self.at) * (0.92 * x if x < 1 else 1 - 0.08 * math.exp(1 - x))
        self.shown = max(self.shown, self.shown + (min(0.99, there) - self.shown) * 0.25)
        return self.shown


class Screen:
    """The screen the mouse is on: its middle, and how large 100 percent is"""

    def __init__(self, root):
        self.area, self.scale = (0, 0, root.winfo_screenwidth(), root.winfo_screenheight()), 1.0
        if sys.platform == "win32":
            self._windows()
        elif sys.platform != "darwin":
            self.scale = min(3.0, max(1.0, root.winfo_fpixels("1i") / 96))

    def _windows(self):
        import ctypes
        from ctypes import wintypes

        class Info(ctypes.Structure):
            _fields_ = [("size", wintypes.DWORD), ("all", wintypes.RECT), ("work", wintypes.RECT), ("flags", wintypes.DWORD)]
        try:
            user, point, info, x, y = ctypes.windll.user32, wintypes.POINT(), Info(), wintypes.UINT(), wintypes.UINT()
            user.GetCursorPos(ctypes.byref(point))
            user.MonitorFromPoint.restype, user.MonitorFromPoint.argtypes = wintypes.HANDLE, [wintypes.POINT, wintypes.DWORD]
            user.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
            screen, info.size = user.MonitorFromPoint(point, 2), ctypes.sizeof(Info)
            if user.GetMonitorInfoW(screen, ctypes.byref(info)):
                self.area = (info.work.left, info.work.top, info.work.right, info.work.bottom)
            ctypes.windll.shcore.GetDpiForMonitor.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p]
            if ctypes.windll.shcore.GetDpiForMonitor(screen, 0, ctypes.byref(x), ctypes.byref(y)) == 0:
                self.scale = max(1.0, x.value / 96)
        except (OSError, AttributeError):
            pass


def sharp():
    """Without this Windows draws the window small and stretches it."""
    if sys.platform == "win32":
        import ctypes
        try:
            ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        except (OSError, AttributeError):
            pass


def in_front():
    """The window that is in front, only on Windows"""
    if sys.platform != "win32":
        return None
    import ctypes
    ctypes.windll.user32.GetForegroundWindow.restype = ctypes.c_void_p
    return ctypes.windll.user32.GetForegroundWindow()


class Window:
    def __init__(self, root, look: dict):
        self.root, self.look, self.way = root, look, Way()
        self.heard, self.front, self.closed, self.text = queue.Queue(), None, False, ""
        root.title("Klade")
        root.overrideredirect(True)
        if sys.platform == "darwin":
            try:
                root.tk.call("::tk::unsupported::MacWindowStyle", "style", root._w, "plain", "none")
            except tkinter.TclError:
                pass
        screen = Screen(root)
        self.scale = screen.scale
        w, h = self.px(WIDE), self.px(HIGH)
        left, top, right, bottom = screen.area
        root.geometry(f"{w}x{h}+{left + (right - left - w) // 2}+{top + (bottom - top - h) // 2}")
        self.paper = tkinter.Canvas(root, width=w, height=h, bg=look["back"], highlightthickness=0, bd=0)
        self.paper.pack()
        self._draw(w, h)

    def px(self, size: float) -> int:
        return round(size * self.scale)

    def _draw(self, w, h):
        paper, look = self.paper, self.look
        size = min(SIZES, key=lambda s: abs(s / 100 - self.scale))
        try:                                                    # a window without the logo is better than none
            self.logo = tkinter.PhotoImage(master=self.root, file=str(HERE / f"{'dark' if is_dark(look['back']) else 'light'}-{size}.png"))
            paper.create_image(self.px(EDGE), self.px(24), image=self.logo, anchor="nw")
        except tkinter.TclError:
            pass
        family = fonts.nametofont("TkDefaultFont", self.root).actual("family")
        letters = fonts.Font(self.root, family=family, size=-self.px(14))
        self.says = paper.create_text(self.px(EDGE), self.px(90), text="", anchor="w", fill=look["soft"], font=letters)
        self.share = paper.create_text(w - self.px(EDGE), self.px(90), text="0 %", anchor="e", fill=look["ink"], font=letters)
        y, thick = self.px(110), max(4, self.px(5))
        self.track = (self.px(EDGE), y, w - self.px(EDGE), y + thick)
        paper.create_rectangle(*self.track, fill=look["line"], width=0)
        self.bar = paper.create_rectangle(self.track[0], y, self.track[0], y + thick, fill=look["bar"], width=0)
        if not self._round():
            paper.create_rectangle(0, 0, w - 1, h - 1, outline=look["line"])

    def _round(self) -> bool:
        """Windows 11 makes the corners round, with a shadow. Elsewhere there is a thin line."""
        if sys.platform != "win32" or sys.getwindowsversion().build < 22000:
            return False
        import ctypes
        try:
            self.root.update_idletasks()
            window, line = ctypes.c_void_p(int(self.root.wm_frame(), 16)), self.look["line"]
            shape, color = ctypes.c_int(2), ctypes.c_int(int(line[5:7] + line[3:5] + line[1:3], 16))
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(window, 33, ctypes.byref(shape), 4):
                return False
            ctypes.windll.dwmapi.DwmSetWindowAttribute(window, 34, ctypes.byref(color), 4)
            return True
        except (OSError, AttributeError, ValueError):
            return False

    def show(self):
        self.root.deiconify()
        self.root.attributes("-topmost", True)
        self.root.update()
        self.root.attributes("-topmost", False)                 # in front when it appears, but not in the way of other work
        self.root.lift()

    def paint(self, share: float):
        x0, y0, x1, y1 = self.track
        self.paper.coords(self.bar, x0, y0, x0 + round((x1 - x0) * share), y1)
        self.paper.itemconfigure(self.share, text=f"{int(share * 100 + 1e-6)} %")

    def step(self):
        """One picture of the movement"""
        try:
            while True:
                said = self.heard.get_nowait()
                if said is None:
                    return self.close()
                if said.get("text"):
                    self.text = said["text"]
                    self.paper.itemconfigure(self.says, text=WORDS.get(self.look["lang"], {}).get(self.text, self.text))
                if "at" in said:
                    self.way.hear(said)
                if said.get("open"):
                    self.front = in_front() or 0
        except queue.Empty:
            pass
        if self.front is not None and (front := in_front()) and front != self.front:
            return self.close()                                 # as soon as Klade is there, this is gone
        self.paint(self.way.now())
        self.root.after(16, self.step)

    def close(self):
        self.closed = True
        self.paint(1.0)
        self.root.update_idletasks()
        self.root.destroy()


def listen(stream, heard: queue.Queue):
    for text in stream:
        try:
            said = json.loads(text)
            if isinstance(said, dict):
                heard.put(said)
        except ValueError:
            pass
    heard.put(None)


def main() -> int:
    sharp()
    root = tkinter.Tk(className="Klade")
    root.withdraw()
    if tkinter.TkVersion < 8.6:                                 # the one of an old macOS shows a black window
        return 1
    window = Window(root, look_of(sys.argv[1] if len(sys.argv) > 1 else ""))
    threading.Thread(target=listen, args=(sys.stdin.buffer, window.heard), daemon=True).start()
    window.show()
    window.step()
    if not window.closed:
        root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
