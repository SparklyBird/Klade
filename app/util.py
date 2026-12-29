import os
import re
import time
import unicodedata
import zipfile
import zlib
from pathlib import Path
from typing import Iterable

from . import config


class UserError(Exception):
    """Message is safe to show to the end user."""


def safe_zip_check(path: Path) -> None:
    """Reject zip bombs and non-zip Office files before parsing."""
    try:
        with zipfile.ZipFile(path) as z:
            infos = z.infolist()
            if len(infos) > 20000:
                raise UserError("Document contains too many internal parts.")
            total = sum(i.file_size for i in infos)
            if total > config.MAX_UNZIPPED_MB * 1024 * 1024:
                raise UserError("Document expands to an unreasonable size.")
    except zipfile.BadZipFile as e:
        raise UserError("File is not a valid Office document (.pptx/.docx).") from e


_INSIDE = {"word/document.xml": ("a Word file", {".docx", ".dotx"}), "ppt/presentation.xml": ("a PowerPoint file", {".pptx", ".potx"}), "xl/workbook.xml": ("an Excel file", {".xlsx", ".xlsm"})}
_KINDS = {ext: name for name, exts in _INSIDE.values() for ext in exts}


def check_file(path: Path, ext: str, name: str):
    """Stops damaged, locked and renamed files with a sentence that helps, before any reader stumbles over them."""
    with open(path, "rb") as f:
        start = f.read(1024)
    if ext in _KINDS:
        if start[:4] == b"\xd0\xcf\x11\xe0":                    # an encrypted file, or one of Office 97
            raise UserError(f"{name} is locked with a password or was saved by a very old Office. Open it, save a copy without a password, and use that.")
        try:
            safe_zip_check(path)
            with zipfile.ZipFile(path) as z:
                main = z.read("_rels/.rels").decode("utf-8", "ignore")
                real = next(((kind, exts) for part, (kind, exts) in _INSIDE.items() if part in main.replace("\\", "/") or part in z.namelist()), None)
                if real and ext not in real[1]:
                    raise UserError(f"{name} is not {_KINDS[ext]}. Inside it is {real[0]}, so give it the right ending.")
                if real:
                    for item in z.infolist():
                        if item.filename.endswith((".xml", ".rels")) and item.file_size < 50_000_000:
                            z.read(item)                        # the checksum is compared
        except UserError as e:
            raise UserError(f"{name} is damaged. Open it in Office and save it again, or copy it once more.") if isinstance(e.__cause__, zipfile.BadZipFile) else e
        except (zipfile.BadZipFile, KeyError, zlib.error, OSError, EOFError, NotImplementedError, RuntimeError) as e:
            raise UserError(f"{name} is damaged. Open it in Office and save it again, or copy it once more.") from e
    elif ext == ".pdf":
        from . import pdf
        try:
            with pdf.open(path) as doc:
                locked, pages = False, len(doc)
                if pages:
                    doc[0].text()
        except pdf.Locked:
            locked, pages = True, 0
        except Exception as e:                                  # noqa: BLE001 - damaged files raise many different things
            raise UserError(f"{name} is damaged and cannot be opened as a PDF.") from e
        if locked:
            raise UserError(f"{name} is locked with a password. Open it, save a copy without one, and use that.")
        if not pages:
            raise UserError(f"{name} is damaged and cannot be opened as a PDF.")


_TEMPLATE_CT = {
    "application/vnd.openxmlformats-officedocument.presentationml.template.main+xml":
        "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.template.main+xml":
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml",
}


def normalize_ooxml(path: Path, workdir: Path) -> Path:
    """Turn .potx/.dotx templates into .pptx/.docx copies python-pptx/python-docx accept."""
    ext = path.suffix.lower()
    if ext not in (".potx", ".dotx"):
        return path
    out = workdir / ("style_normalized" + (".pptx" if ext == ".potx" else ".docx"))
    with zipfile.ZipFile(path) as zin, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "[Content_Types].xml":
                text = data.decode("utf-8")
                for old, new in _TEMPLATE_CT.items():
                    text = text.replace(old, new)
                data = text.encode("utf-8")
            zout.writestr(item, data)
    return out


def slugify(text: str, fallback: str = "document") -> str:
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", ascii_text).strip("-.")[:60]
    return slug or fallback


def swap(new: Path, target: Path):
    """Puts a finished file in the place of the old one. Under Windows a virus scanner holds a fresh file for a moment, so it is tried again for a while."""
    for wait in (0.02, 0.05, 0.1, 0.2, 0.4, 0.8, 1.5, None):
        try:
            os.replace(new, target)
            return
        except PermissionError:
            if wait is None:
                raise
            time.sleep(wait)


def file_name(text: str, fallback: str = "document") -> str:
    """The name of the user's own file, with its letters and spaces. Only what Windows forbids is left out."""
    name = " ".join(re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", text).split())[:120].strip(" .")
    return f"{name}_" if re.fullmatch(r"(?i)con|prn|aux|nul|com\d|lpt\d", name) else name or fallback


def redact(text: str, secrets: Iterable[str]) -> str:
    for s in secrets:
        if s and len(s) >= 6:
            text = text.replace(s, "***")
    return text


def clean_text(s: str) -> str:
    # Word writes its bullets with symbol fonts. In a PDF they arrive as characters that only exist in that font.
    s = re.sub("[\uf0b7\uf0a7\uf0d8\uf0fc\uf076\uf0a8\uf02d]", "\u2022", s)
    s = re.sub("[\ue000-\uf8ff]", "", s)
    s = unicodedata.normalize("NFKC", s)
    s = s.replace("­", "")  # soft hyphen
    return re.sub(r"[ \t ]+", " ", s).strip()
