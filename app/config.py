"""Central settings. Everything can be overridden with environment variables."""
import os
import sys
from pathlib import Path



def documents() -> Path:
    """The user's Documents folder. OneDrive often moves it, so Windows is asked where it is."""
    if sys.platform == "win32":
        import ctypes
        buffer = ctypes.create_unicode_buffer(260)
        if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buffer) == 0 and buffer.value:     # CSIDL_PERSONAL
            return Path(buffer.value)
    folder = Path.home() / "Documents"
    return folder if folder.is_dir() else Path.home()


def home() -> Path:
    """The folder with settings, last files, learned words and the window. Klade was called TLDeck before, and what it knew then moves along."""
    now, before = Path.home() / ".klade", Path.home() / ".tldeck"
    if before.is_dir() and not now.exists():
        try:
            before.rename(now)
        except OSError:                                         # the old one is still running: next time
            return before
    return now


MAX_UPLOAD_MB = int(os.getenv("KLADE_MAX_UPLOAD_MB", "100"))
MAX_PAGES = int(os.getenv("KLADE_MAX_PAGES", "1500"))
MAX_UNZIPPED_MB = int(os.getenv("KLADE_MAX_UNZIPPED_MB", "600"))
JOB_TTL_SECONDS = int(os.getenv("KLADE_JOB_TTL", "3600"))
MAX_PARALLEL_JOBS = int(os.getenv("KLADE_PARALLEL_JOBS", "1"))

HOME = Path(os.getenv("KLADE_HOME") or home())      # settings live here
OUTPUT = Path(os.getenv("KLADE_OUTPUT", "") or documents() / "Klade")   # where "Open" saves presentations
PORT = int(os.getenv("KLADE_PORT", "8137"))

# Rough token estimate. Deliberately pessimistic so non-English text still fits.
CHARS_PER_TOKEN = 3.2

SOURCE_EXTS = {".pdf", ".docx", ".pptx", ".txt", ".md", ".markdown",
               ".html", ".htm", ".j2", ".jinja", ".jinja2", ".xlsx", ".xlsm", ".csv"}
PICTURES = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".webp"}     # scans and photos, they need text recognition
STYLE_EXTS = {".pptx", ".potx", ".docx", ".dotx"}
JINJA_EXTS = {".j2", ".jinja", ".jinja2"}

# Used only when the provider has no hard-coded default. Override in Settings.
DEFAULT_MODELS = {"anthropic": "claude-sonnet-5-5"}
