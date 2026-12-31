"""Files for the chat. Klade reads them where they are: it remembers the path and does not copy anything.

A web page never learns the path of a file. So when files are pasted, the server asks the Windows clipboard itself, and
"Attach" opens a file window of the system. Only what has no file, like a screenshot, is stored in a temporary folder."""
import io
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from PIL import Image, ImageOps

from . import config, ocr
from .chat import Material
from .readers import read_document
from .util import UserError, safe_zip_check

log = logging.getLogger("klade.attach")
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff"}
SHEET_EXTS = {".xlsx", ".xlsm", ".csv"}
DOCUMENT_EXTS = config.SOURCE_EXTS | SHEET_EXTS
MOST = 8                            # files in one message
Image.MAX_IMAGE_PIXELS = 120_000_000


@dataclass
class Attachment:
    id: str
    path: Path
    name: str
    kind: str                       # image | document
    size: int
    changed: float                  # time stamp of the file when it was read
    copied: bool = False            # a temporary copy, because there was no path
    material: Optional[Material] = None
    _facts: Optional[tuple] = None
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def public(self) -> dict:
        return {"id": self.id, "name": self.name, "kind": self.kind, "size": self.size, "path": "" if self.copied else str(self.path)}

    @property
    def is_style(self) -> bool:
        return self.path.suffix.lower() in (".pptx", ".potx")

    @property
    def key(self) -> str:
        """The window's name for a file it has itself, see keyOf in App.jsx."""
        return f"{self.name}|{self.size}|{int(self.changed * 1000)}"

    def facts(self) -> tuple:
        """(width, height, main colors) of a picture"""
        if self._facts is None or self._still_there().st_mtime != self.changed:
            data = self.picture(200, flat=False)[0]
            with Image.open(io.BytesIO(data)) as small, Image.open(self.path) as im:
                size = ImageOps.exif_transpose(im).size if im.getexif().get(0x0112, 1) != 1 else im.size
                self._facts = (*size, main_colors(small))
        return self._facts

    def picture(self, longest: int = 0, flat: bool = True) -> tuple:
        """(bytes, "png" or "jpg"), upright. longest: for the model, which does not need every pixel and no transparency."""
        self._still_there()
        try:
            with Image.open(self.path) as im:
                kind = im.format
                if not longest and kind in ("PNG", "JPEG") and im.getexif().get(0x0112, 1) == 1:
                    return self.path.read_bytes(), "png" if kind == "PNG" else "jpg"
                im = ImageOps.exif_transpose(im)
                im = im.convert("RGBA" if "A" in im.getbands() or "transparency" in im.info else "RGB")
                if longest:
                    im.thumbnail((longest, longest))
                    if im.mode == "RGBA" and flat:
                        flat = Image.new("RGB", im.size, "white")
                        flat.paste(im, mask=im.getchannel("A"))
                        im = flat
                out = io.BytesIO()
                im.save(out, "PNG")
                return out.getvalue(), "png"
        except (OSError, ValueError, Image.DecompressionBombError):
            raise UserError(f"The picture \"{self.name}\" cannot be read.") from None

    def read(self) -> Material:
        """The document, read once and again after it was changed."""
        with self.lock:
            now = self._still_there()
            if self.material is None or now.st_mtime != self.changed:
                with tempfile.TemporaryDirectory(prefix="klade_read_") as folder:
                    ext = self.path.suffix.lower()
                    if ext in (".pptx", ".docx", ".potx"):
                        safe_zip_check(self.path)
                    if ocr.is_scan(self.path, ext):
                        ocr.recognise(self.path, ext, read := Path(folder) / "read.pdf")
                        doc = read_document(read, ".pdf", Path(folder))
                    else:
                        doc = read_document(self.path, ext, Path(folder), plans=True)
                if not doc.blocks:
                    raise UserError(f"\"{self.name}\" has no readable content.")
                self.material, self.changed = Material.of(doc), now.st_mtime
            return self.material

    def _still_there(self):
        try:
            return self.path.stat()
        except OSError:
            raise UserError(f"\"{self.name}\" is not at its place any more: {self.path}") from None


def smaller(data: bytes, longest: int = 320) -> Optional[bytes]:
    try:
        with Image.open(io.BytesIO(data)) as im:
            im = im.convert("RGBA" if "A" in im.getbands() or "transparency" in im.info else "RGB")
            im.thumbnail((longest, longest))
            out = io.BytesIO()
            im.save(out, "PNG")
            return out.getvalue()
    except (OSError, ValueError, Image.DecompressionBombError):
        return None


def main_colors(im: Image.Image, most: int = 5) -> list:
    """The colors a person would name: strong ones first, white and black only when there is nothing else."""
    rgba = im.convert("RGBA")
    raw = rgba.tobytes()
    pixels = [tuple(raw[i:i + 3]) for i in range(0, len(raw), 4) if raw[i + 3] > 128]
    if not pixels:
        return []
    strip = Image.new("RGB", (len(pixels), 1))
    strip.putdata(pixels)
    few = strip.quantize(24)
    palette, out = few.getpalette(), []
    counted = sorted(((n, tuple(palette[i * 3:i * 3 + 3])) for n, i in few.getcolors()), reverse=True)

    def weight(entry):
        n, (r, g, b) = entry
        return n * (0.08 + (max(r, g, b) - min(r, g, b)) / 255) ** 1.2
    for n, c in sorted(counted, key=weight, reverse=True):
        if n >= 0.004 * len(pixels) and all(sum(abs(x - y) for x, y in zip(c, o)) > 70 for o in out):
            out.append(c)
    return [f"#{r:02X}{g:02X}{b:02X}" for r, g, b in out[:most]]


class Shelf:
    """All files given to the chat since Klade started."""

    def __init__(self):
        self.files: dict = {}
        self.folder: Optional[Path] = None

    def get(self, file_id: str) -> Optional[Attachment]:
        return self.files.get(file_id)

    def add(self, path: Path, name: str = "", copied: bool = False) -> Attachment:
        try:
            path = path.resolve(strict=True)
            size, changed = path.stat().st_size, path.stat().st_mtime
        except OSError:
            raise UserError(f"File not found: {path}") from None
        name, ext = name or path.name, path.suffix.lower()
        if not path.is_file():
            raise UserError(f"\"{name}\" is a folder. Attach the files in it.")
        kind = "image" if ext in IMAGE_EXTS else "document" if ext in DOCUMENT_EXTS | {".potx"} else ""
        if not kind:
            old = {".doc": ".docx", ".ppt": ".pptx", ".xls": ".xlsx"}.get(ext)
            raise UserError(f"\"{name}\" is an old Office file. Save it as {old} first." if old else f"The chat cannot read \"{ext or name}\" files.")
        if size > config.MAX_UPLOAD_MB * 1024 * 1024:
            raise UserError(f"\"{name}\" is larger than {config.MAX_UPLOAD_MB} MB.")
        found = next((a for a in self.files.values() if a.path == path), None)       # pasted a second time
        if found is None:
            found = Attachment(uuid.uuid4().hex[:12], path, name, kind, size, changed, copied)
            if kind == "image":
                found.picture(64)                                  # says now, not later, when it is no picture
            self.files[found.id] = found
        return found

    def keep(self, name: str, data: bytes) -> Attachment:
        """Something without a path: a screenshot from the clipboard, or a file dropped onto the window."""
        if self.folder is None or not self.folder.is_dir():
            self.folder = Path(tempfile.mkdtemp(prefix="klade_chat_"))
        safe = re.sub(r"[^\w.() -]+", "_", Path(name.replace("\\", "/")).name).strip(". ")[-80:] or "picture.png"
        folder = self.folder / uuid.uuid4().hex[:8]
        folder.mkdir()
        target = folder / safe
        target.write_bytes(data)
        try:
            return self.add(target, safe, copied=True)
        except UserError:
            target.unlink(missing_ok=True)
            raise

    def close(self):
        if self.folder is not None:
            shutil.rmtree(self.folder, ignore_errors=True)
        self.files.clear()


# ---- where the paths come from -------------------------------------------------------------------
_PATH = re.compile(r'^\s*"?((?:[A-Za-z]:[\\/]|\\\\[^\\/]+[\\/]|file:///|~?/)[^"\r\n]+?)"?\s*$')


def paths_in(text: str) -> list:
    """Lines that are nothing but the path of a file that exists. "Copy as path" in Explorer gives such lines."""
    out = []
    for line in text.splitlines()[:50]:
        m = _PATH.match(line)
        if not m:
            continue
        raw = m[1]
        if raw.startswith("file:///"):
            from urllib.request import url2pathname
            raw = url2pathname(raw[7:])
        p = Path(raw).expanduser()
        try:
            if p.is_file():
                out.append(p)
        except OSError:
            pass
    return out


_INLINE = re.compile(r'"((?:[A-Za-z]:[\\/]|\\\\)[^"\r\n]+)"|((?:[A-Za-z]:[\\/]|\\\\)[^"\r\n]*?\.(?:' + "|".join(sorted(e[1:] for e in IMAGE_EXTS | DOCUMENT_EXTS)) + r'))(?!\w)', re.I)


def named_in(text: str) -> tuple:
    """(the text with file names in place of paths, the files) for "put C:\\pictures\\logo.png on slide 3"."""
    found = []

    def name(m):
        path = Path(m[1] or m[2])
        try:
            there = path.is_file()
        except OSError:
            there = False
        if not there or len(found) >= MOST:
            return m[0]
        found.append(shelf.add(path))
        return found[-1].name
    return _INLINE.sub(name, text), found


def clipboard_paths() -> list:
    """Files that were copied in Explorer. Empty when the clipboard holds something else."""
    if sys.platform != "win32":
        return []
    try:
        return _from_windows()
    except Exception as e:  # noqa: BLE001 - PowerShell can do the same, only slower
        log.info("clipboard: %r", e)
    try:
        r = subprocess.run(["powershell.exe", "-NoProfile", "-STA", "-Command", "[Console]::OutputEncoding=[Text.Encoding]::UTF8; (Get-Clipboard -Format FileDropList).FullName"],
                           capture_output=True, timeout=15, creationflags=subprocess.CREATE_NO_WINDOW)
        return [Path(line) for line in r.stdout.decode("utf-8", "replace").splitlines() if line.strip()]
    except (OSError, subprocess.SubprocessError):
        return []


def _from_windows() -> list:
    import ctypes
    import time
    from ctypes import wintypes
    user, shell = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("shell32", use_last_error=True)
    user.OpenClipboard.argtypes, user.OpenClipboard.restype = [wintypes.HWND], wintypes.BOOL
    user.GetClipboardData.argtypes, user.GetClipboardData.restype = [wintypes.UINT], wintypes.HANDLE
    user.IsClipboardFormatAvailable.argtypes = [wintypes.UINT]
    shell.DragQueryFileW.argtypes, shell.DragQueryFileW.restype = [wintypes.HANDLE, wintypes.UINT, wintypes.LPWSTR, wintypes.UINT], wintypes.UINT
    files = 15                                                     # CF_HDROP
    if not user.IsClipboardFormatAvailable(files):
        return []
    for _ in range(10):                                            # another program may hold it for a moment
        if user.OpenClipboard(None):
            break
        time.sleep(0.03)
    else:
        raise OSError("the clipboard is busy")
    try:
        handle = user.GetClipboardData(files)
        if not handle:
            return []
        out = []
        for i in range(shell.DragQueryFileW(handle, 0xFFFFFFFF, None, 0)):
            size = shell.DragQueryFileW(handle, i, None, 0) + 1
            buffer = ctypes.create_unicode_buffer(size)
            shell.DragQueryFileW(handle, i, buffer, size)
            out.append(Path(buffer.value))
        return out
    finally:
        user.CloseClipboard()


_WINDOW = """
import sys, tkinter
from tkinter import filedialog
sys.stdout.reconfigure(encoding="utf-8")
root = tkinter.Tk(); root.withdraw(); root.attributes("-topmost", True); root.update()
kinds = sys.argv[1]
for name in filedialog.askopenfilenames(parent=root, title="Attach files", filetypes=[("Pictures and documents", kinds), ("All files", "*.*")]):
    print(name)
"""


def pick() -> Optional[list]:
    """Opens the file window of the system. None when there is no way to do that here."""
    kinds = " ".join(f"*{e}" for e in sorted(IMAGE_EXTS | DOCUMENT_EXTS))
    try:
        r = subprocess.run([sys.executable, "-c", _WINDOW, kinds], capture_output=True, timeout=600,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), env={**os.environ, "PYTHONUTF8": "1"})
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode:
        return None
    return [Path(line) for line in r.stdout.decode("utf-8", "replace").splitlines() if line.strip()]


_FOLDER = """
import sys, tkinter
from tkinter import filedialog
sys.stdout.reconfigure(encoding="utf-8")
root = tkinter.Tk(); root.withdraw(); root.attributes("-topmost", True); root.update()
print(filedialog.askdirectory(parent=root, mustexist=True) or "")
"""


def pick_folder() -> Optional[str]:
    """The window of the system for a folder. "" when nothing was chosen, None when there is no way to do that here."""
    try:
        r = subprocess.run([sys.executable, "-c", _FOLDER], capture_output=True, timeout=600, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), env={**os.environ, "PYTHONUTF8": "1"})
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode:
        return None
    path = r.stdout.decode("utf-8", "replace").strip()
    return str(Path(path)) if path else ""


shelf = Shelf()
