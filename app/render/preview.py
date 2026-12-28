"""Pictures of finished slides for the app window. PowerPoint draws them when it is installed, LibreOffice when
that is there instead. Without either there is simply no preview."""
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from .. import pdf as pdfs
from ..util import UserError

log = logging.getLogger("klade.preview")
WIDE, FULL = 1440, 2560                  # pixels: in the window, and for showing slides on the whole screen

# The paths come through the environment, so no quoting can go wrong.
_POWERPOINT = r"""
$ErrorActionPreference = 'Stop'
$app = New-Object -ComObject PowerPoint.Application
try {
  $deck = $app.Presentations.Open($env:KLADE_DECK, -1, 0, 0)
  try {
    $wide = [int]$env:KLADE_WIDE
    $high = [int]($wide * $deck.PageSetup.SlideHeight / $deck.PageSetup.SlideWidth)
    if ($env:KLADE_ONLY) {
      foreach ($n in $env:KLADE_ONLY.Split(',')) { $deck.Slides.Item([int]$n).Export((Join-Path $env:KLADE_OUT "slide$n.png"), 'PNG', $wide, $high) }
    } else { $deck.Export($env:KLADE_OUT, 'PNG', $wide, $high) }
  }
  finally { $deck.Close() }
} finally { if ($app.Presentations.Count -eq 0) { $app.Quit() } }
"""

# One slide each of several files, so PowerPoint starts only once. "|" is in no Windows path.
_POWERPOINT_EACH = r"""
$ErrorActionPreference = 'Stop'
$app = New-Object -ComObject PowerPoint.Application
try {
  $decks = $env:KLADE_DECK.Split('|'); $numbers = $env:KLADE_ONLY.Split('|')
  for ($i = 0; $i -lt $decks.Length; $i++) {
    $deck = $app.Presentations.Open($decks[$i], -1, 0, 0)
    try {
      $wide = [int]$env:KLADE_WIDE
      $high = [int]($wide * $deck.PageSetup.SlideHeight / $deck.PageSetup.SlideWidth)
      $deck.Slides.Item([int]$numbers[$i]).Export((Join-Path $env:KLADE_OUT "version$($i + 1).png"), 'PNG', $wide, $high)
    }
    finally { $deck.Close() }
  }
} finally { if ($app.Presentations.Count -eq 0) { $app.Quit() } }
"""


_PDF = r"""
$ErrorActionPreference = 'Stop'
$app = New-Object -ComObject PowerPoint.Application
try {
  $deck = $app.Presentations.Open($env:KLADE_DECK, -1, 0, 0)
  try { $deck.SaveAs($env:KLADE_OUT, 32) }
  finally { $deck.Close() }
} finally { if ($app.Presentations.Count -eq 0) { $app.Quit() } }
"""
_WORD_PDF = r"""
$ErrorActionPreference = 'Stop'
$app = New-Object -ComObject Word.Application
try {
  $doc = $app.Documents.Open($env:KLADE_DECK, $false, $true)
  try { $doc.SaveAs([ref]$env:KLADE_OUT, [ref]17) }
  finally { $doc.Close($false) }
} finally { if ($app.Documents.Count -eq 0) { $app.Quit() } }
"""
_EXCEL_PDF = r"""
$ErrorActionPreference = 'Stop'
$app = New-Object -ComObject Excel.Application
try {
  $app.DisplayAlerts = $false
  $app.AutomationSecurity = 3
  $book = $app.Workbooks.Open($env:KLADE_DECK, 0, $true)
  try { $book.ExportAsFixedFormat(0, $env:KLADE_OUT) }
  finally { $book.Close($false) }
} finally { if ($app.Workbooks.Count -eq 0) { $app.Quit() } }
"""
_OFFICE_PDF = {".pptx": _PDF, ".xlsx": _EXCEL_PDF, ".xlsm": _EXCEL_PDF}


# What comes with a Mac. These programs show themselves while they work and a Mac asks once whether Klade may use them, so
# only when somebody wants a PDF, never for the pictures.
_MAC = """
on run argv
  set theInput to POSIX file (item 1 of argv)
  set theOutput to POSIX file (item 2 of argv)
  set wasOpen to application "{app}" is running
  with timeout of 90 seconds
    tell application "{app}"
      set theFile to open theInput
      try
        export theFile to theOutput as PDF
      on error theReason
        close theFile saving no
        error theReason
      end try
      close theFile saving no
      if not wasOpen then quit
    end tell
  end timeout
end run
"""
_MAC_APPS = {".docx": "Pages", ".pptx": "Keynote"}


def _office() -> bool:
    """KLADE_OFFICE=0 leaves Office alone, for the tests and for a PC where it hangs."""
    return sys.platform == "win32" and os.getenv("KLADE_OFFICE", "1") != "0"


def find_libreoffice():
    if sys.platform == "win32":
        places = [Path(os.environ.get(k, "")) / "LibreOffice" / "program" / "soffice.exe" for k in ("ProgramFiles", "ProgramFiles(x86)")]
    else:
        places = [Path("/Applications/LibreOffice.app/Contents/MacOS/soffice")]
    return next((str(p) for p in places if p.is_file()), None) or shutil.which("soffice")


def _run(command, **env):
    hidden = {"creationflags": 0x08000000} if sys.platform == "win32" else {}      # CREATE_NO_WINDOW
    return subprocess.run(command, capture_output=True, text=True, errors="replace", timeout=180, env={**os.environ, **env}, **hidden)


def _with_powerpoint(deck: Path, out: Path, only, wide: int) -> bool:
    return _powerpoint(_POWERPOINT, str(deck), out, wide, ",".join(map(str, only or [])))


def _powerpoint(script: str, deck: str, out: Path, wide: int, only: str) -> bool:
    if not _office():
        return False
    r = _run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script], KLADE_DECK=deck, KLADE_OUT=str(out), KLADE_WIDE=str(wide), KLADE_ONLY=only)
    if r.returncode:
        log.info("PowerPoint preview: %s", (r.stderr or r.stdout).strip()[:300])
    return r.returncode == 0


def _with_libreoffice(deck: Path, out: Path, only, wide: int) -> bool:
    office = find_libreoffice()
    if not office:
        return False
    with tempfile.TemporaryDirectory(prefix="klade_lo_") as home:
        r = _run([office, f"-env:UserInstallation={Path(home).as_uri()}", "--headless", "--convert-to", "pdf", "--outdir", home, str(deck)])
        pdf = Path(home) / f"{deck.stem}.pdf"
        if not pdf.is_file():
            log.info("LibreOffice preview: %s", (r.stderr or r.stdout).strip()[:300])
            return False
        with pdfs.open(pdf) as pages:
            for i, page in enumerate(pages, 1):
                if not only or i in only:
                    page.draw(wide=wide).save(out / f"slide{i}.png")
    return True


def _with_mac(deck: Path, out: Path) -> bool:
    app = _MAC_APPS.get(deck.suffix.lower())
    if sys.platform != "darwin" or os.getenv("KLADE_OFFICE", "1") == "0" or not app or not Path(f"/Applications/{app}.app").exists():
        return False
    try:
        r = subprocess.run(["osascript", "-e", _MAC.replace("{app}", app), str(deck), str(out)], capture_output=True, text=True, errors="replace", timeout=100)
    except subprocess.TimeoutExpired:
        log.info("PDF with %s: no answer", app)
        return False
    if r.returncode or not out.is_file():
        log.info("PDF with %s: %s", app, (r.stderr or r.stdout).strip()[:300])
    return r.returncode == 0 and out.is_file()


def save_pdf(deck: Path, out: Path, wanted: bool = False):
    """Office saves it, or LibreOffice. The same programs draw the previews. wanted: somebody asked for this very file."""
    try:
        if _office():
            r = _run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", _OFFICE_PDF.get(deck.suffix.lower(), _WORD_PDF)], KLADE_DECK=str(deck), KLADE_OUT=str(out))
            if r.returncode == 0 and out.is_file():
                return
            log.info("PDF with Office: %s", (r.stderr or r.stdout).strip()[:300])
        office = find_libreoffice()
        if office:
            with tempfile.TemporaryDirectory(prefix="klade_lo_") as home:
                r = _run([office, f"-env:UserInstallation={Path(home).as_uri()}", "--headless", "--convert-to", "pdf", "--outdir", home, str(deck)])
                made = Path(home) / f"{deck.stem}.pdf"
                if made.is_file():
                    shutil.copyfile(made, out)
                    return
                log.info("PDF with LibreOffice: %s", (r.stderr or r.stdout).strip()[:300])
        if wanted and _with_mac(deck, out):
            return
    except (OSError, subprocess.SubprocessError) as e:
        log.info("PDF failed: %s", e)
    raise UserError("A PDF of slides needs Keynote or LibreOffice on this Mac. LibreOffice is free, from libreoffice.org." if sys.platform == "darwin" else
                    "A PDF of slides needs PowerPoint or LibreOffice on this PC. LibreOffice is free, from libreoffice.org.")


def draw_slides(deck: Path, out: Path, only=None, wide: int = WIDE) -> list:
    """Slide pictures in order, of all slides or only some. An empty list when nothing on this computer can draw them."""
    out.mkdir(parents=True, exist_ok=True)
    for way in (_with_powerpoint, _with_libreoffice):
        try:
            if way(deck, out, only, wide):
                break
        except (OSError, subprocess.SubprocessError) as e:
            log.info("preview failed: %s", e)
    files = [f for f in out.iterdir() if f.suffix.lower() == ".png"]
    return sorted(files, key=lambda f: int((re.findall(r"\d+", f.stem) or ["0"])[-1]))     # "Slide10.PNG", in any language


def draw_each(wanted: list, out: Path) -> list:
    """One slide of each deck, for [(deck, number), ...]. An empty list when PowerPoint cannot do it in one go: then draw_slides
    does it one by one."""
    out.mkdir(parents=True, exist_ok=True)
    try:
        if wanted and _powerpoint(_POWERPOINT_EACH, "|".join(str(d) for d, _ in wanted), out, WIDE, "|".join(str(n) for _, n in wanted)):
            files = [out / f"version{i}.png" for i in range(1, len(wanted) + 1)]
            return files if all(f.is_file() for f in files) else []
    except (OSError, subprocess.SubprocessError) as e:
        log.info("versions failed: %s", e)
    return []
