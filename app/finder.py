"""Reads whole folders, so that words can be found in all files of them: Word, Excel, PowerPoint, PDF, e-mails, texts, scans and photos.
What was read once is kept on this computer in one small database, so the second time only new and changed files are read. No file is changed."""
import datetime
import json
import logging
import os
import re
import sqlite3
import sys
import unicodedata
import zipfile
import zlib
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Callable

import openpyxl
from lxml import etree

from . import config, ocr, pdf
from .helpers import letter_box
from .util import safe_zip_check

log = logging.getLogger("klade.finder")
KINDS = {"word": {".docx"}, "excel": {".xlsx", ".xlsm", ".csv"}, "pdf": {".pdf"}, "slides": {".pptx"}, "mail": {".eml", ".msg"}, "picture": set(ocr.PICTURES), "text": {".txt", ".md", ".html", ".htm"}}
EXTS = {e for some in KINDS.values() for e in some}
OLD = {".doc", ".xls", ".ppt", ".rtf", ".odt", ".ods"}          # Klade cannot read these, and says so
MOST, LARGEST, ROWS, LETTERS, SCANNED = 10_000, 80_000_000, 20_000, 3_000_000, 40        # files, bytes, rows of a sheet, letters of a file, pages of a scan
VERSION = 1
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_SKIP = {"windows", "program files", "program files (x86)", "programdata", "appdata", "node_modules", "$recycle.bin", "system volume information", "__pycache__", "site-packages"} | ({"library", "applications"} if sys.platform == "darwin" else set())
_CLOUD = 0x400000 | 0x40000 | 0x1000                            # Windows: the file is only in OneDrive, to read it is to download it


def kind_of(ext: str) -> str:
    return next((k for k, some in KINDS.items() if ext in some), "text")


# ── what stands in a file ────────────────────────────────────────────────────────────────────────
def _tree(z: zipfile.ZipFile, name: str):
    return etree.fromstring(z.read(name), etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True))


def _line(text: str) -> str:
    return " ".join(text.split())


def _said(p) -> str:
    """The words of a paragraph, without deleted ones"""
    return "".join(e.text or "" if e.tag == f"{_W}t" else " " for e in p.iter(f"{_W}t", f"{_W}tab", f"{_W}br"))


def _word(path: Path) -> list:
    out = []
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        for part in ["word/document.xml", *sorted(n for n in names if re.fullmatch(r"word/(?:header|footer|footnotes|endnotes|comments)\d*\.xml", n))]:
            if part not in names:
                continue
            seen = set()
            for e in _tree(z, part).iter(f"{_W}tr", f"{_W}p"):
                if e.tag == f"{_W}tr":
                    if any(a.tag == f"{_W}tc" for a in e.iterancestors()):
                        continue
                    seen.update(id_ for id_ in e.iter(f"{_W}p"))
                    out.append(("", " | ".join(x for c in e.iter(f"{_W}tc") if (x := _line(" ".join(_said(p) for p in c.iter(f"{_W}p")))))))
                elif e not in seen:
                    out.append(("", _line(_said(e))))
    return out


def _cell(v) -> str:
    if v is None or isinstance(v, bool):
        return ""
    if isinstance(v, datetime.datetime):
        return v.strftime("%d.%m.%Y") if v.time() == datetime.time() else v.strftime("%d.%m.%Y %H:%M")
    if isinstance(v, datetime.date):
        return v.strftime("%d.%m.%Y")
    if isinstance(v, float):
        return str(int(v)) if v.is_integer() and abs(v) < 1e15 else f"{v:.2f}" if abs(v * 100 - round(v * 100)) < 1e-6 else f"{v:.10g}"
    return _line(str(v))


def _excel(path: Path) -> list:
    out, book = [], openpyxl.load_workbook(path, read_only=True, data_only=True, keep_links=False)
    try:
        for ws in book.worksheets:
            for n, row in enumerate(ws.iter_rows(values_only=True, max_col=200), 1):
                if n > ROWS:
                    break
                if text := " | ".join(x for v in row if (x := _cell(v))):
                    out.append((f"{ws.title}\t{n}", text))
    finally:
        book.close()
    return out


def _slides(path: Path) -> list:
    out = []
    with zipfile.ZipFile(path) as z:
        number = lambda n: int(re.search(r"(\d+)\.xml$", n)[1])
        for part in sorted((n for n in z.namelist() if re.fullmatch(r"ppt/(?:slides/slide|notesSlides/notesSlide)\d+\.xml", n)), key=number):
            words = [_line("".join(t.text or "" for t in p.iter(f"{_A}t"))) for p in _tree(z, part).iter(f"{_A}p")]
            out += [(str(number(part)), x) for x in words if x]
    return out


def _plain(path: Path) -> str:
    raw = path.read_bytes()[:LETTERS]
    for code in ("utf-8-sig", "utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8", "cp1257", "cp1251"):
        try:
            return raw.decode(code)
        except UnicodeDecodeError:
            pass
    return raw.decode("latin-1")


def _pdf(path: Path, scans: bool, stopped: Callable[[], bool]) -> tuple:
    """([(page, text)], a note)"""
    with pdf.open(path) as doc:
        pages = [p.text() for p in doc]
        bare = [i for i, t in enumerate(pages) if len(re.findall(r"\w", t)) <= 60 and ocr._bare(doc[i])]
        if bare and scans and ocr.ready():
            pictures = (doc[i].draw(dpi=1700 / 8.27) for i in bare[:SCANNED])
            for i, text in zip(bare, ocr.skim(pictures, stopped)):
                pages[i] = text
            return _paged(pages), "part" if len(bare) > SCANNED else ""
    return _paged(pages), "scan" if bare else ""


def _paged(pages: list) -> list:
    return [(str(i + 1), x) for i, t in enumerate(pages) for line in t.splitlines() if (x := _line(line))]


def _picture(path: Path, stopped) -> list:
    pages = ocr.skim(ocr._pictures(path)[:SCANNED], stopped)
    return [(place if len(pages) > 1 else "", x) for place, x in _paged(pages)]


def texts(path: Path, scans: bool = True, stopped: Callable[[], bool] = lambda: False) -> tuple:
    """([(where, text)], note). where: a page, a slide, or sheet and row. note: "scan" when a picture was not read, "part" when it was too long"""
    ext = path.suffix.lower()
    if ext in (".docx", ".pptx", ".xlsx", ".xlsm"):
        safe_zip_check(path)
    if ext == ".docx":
        out, note = _word(path), ""
    elif ext in (".xlsx", ".xlsm"):
        out, note = _excel(path), ""
    elif ext == ".pptx":
        out, note = _slides(path), ""
    elif ext == ".pdf":
        out, note = _pdf(path, scans, stopped)
    elif ext in KINDS["mail"]:
        m = letter_box.opened(path, ext)
        out, note = [("", _line(str(m.get("subject") or ""))), ("", _line(f"{m.get('from') or ''} {m.get('to') or ''} {m.get('date') or ''}")), *(("", _line(x)) for x in f"{m.get('body') or ''}\n{m.get('older') or ''}".splitlines()), *(("", name) for name, _ in m.get("files") or [])], ""
    elif ext in KINDS["picture"]:
        out, note = (_picture(path, stopped), "") if scans and ocr.ready() else ([], "scan")
    else:
        text = _plain(path)
        text = letter_box.plain_html(text) if ext in (".html", ".htm") else text
        out, note = [(str(i) if ext == ".csv" else "", _line(x)) for i, x in enumerate(text.splitlines(), 1)], ""
    got, size = [], 0
    for at, text in out:
        if text:
            size += len(text)
            if size > LETTERS:
                note = "part"
                break
            got.append((at, text[:4000]))
    return got, note


# ── the database ─────────────────────────────────────────────────────────────────────────────────
def _store() -> Path:
    return config.HOME / "found.db"


def _open() -> sqlite3.Connection:
    config.HOME.mkdir(parents=True, exist_ok=True)
    for again in (False, True):
        db = sqlite3.connect(_store(), timeout=20)
        try:
            if db.execute("PRAGMA user_version").fetchone()[0] not in (0, VERSION):
                raise sqlite3.DatabaseError("from another version")
            db.execute("CREATE TABLE IF NOT EXISTS files (path TEXT PRIMARY KEY, changed REAL, size INTEGER, scans INTEGER, note TEXT, words BLOB)")
            db.execute(f"PRAGMA user_version = {VERSION}")
            db.commit()
            return db
        except sqlite3.DatabaseError as e:                      # damaged or old: it is only a memory, the files are read again
            db.close()
            if again:
                raise
            log.info("found.db starts again: %s", e)
            _store().unlink(missing_ok=True)


def forget():
    """Nothing that was read is left. A file that another search still reads cannot be deleted on Windows, so it is emptied first."""
    if not _store().is_file():
        return
    db = _open()
    try:
        db.execute("DELETE FROM files")
        db.commit()
        db.execute("VACUUM")
    finally:
        db.close()
    try:
        _store().unlink(missing_ok=True)
    except OSError as e:
        log.info("found.db stays, empty: %s", e)


def _pack(rows: list) -> bytes:
    return zlib.compress(json.dumps(rows, ensure_ascii=False).encode("utf-8"), 3)


def _unpack(data: bytes) -> list:
    return [tuple(x) for x in json.loads(zlib.decompress(data))]


def walk(folder: Path) -> tuple:
    """([(path, changed, size)], {"old": files of old Office, "cloud": only in the cloud, "large": too large, "more": over the limit})"""
    out, left = [], dict.fromkeys(("old", "cloud", "large", "more"), 0)
    for root, folders, names in os.walk(folder):
        folders[:] = sorted(d for d in folders if not d.startswith((".", "~", "$")) and d.lower() not in _SKIP and Path(root, d) != config.HOME)
        for name in sorted(names):
            ext = Path(name).suffix.lower()
            if name.startswith((".", "~$")) or ext not in EXTS | OLD:
                continue
            if ext in OLD:
                left["old"] += 1
                continue
            try:
                st = os.stat(path := os.path.join(root, name))
            except OSError:
                continue
            if getattr(st, "st_file_attributes", 0) & _CLOUD:
                left["cloud"] += 1
            elif st.st_size > LARGEST:
                left["large"] += 1
            elif len(out) >= MOST:
                left["more"] += 1
            elif st.st_size:
                out.append((path, st.st_mtime, st.st_size))
    return out, left


def gather(folder: Path, scans: bool, say: Callable = lambda share, text: None, stopped: Callable[[], bool] = lambda: False) -> dict:
    """Reads what is new in a folder. {"files", "new", "scans": pictures that were not read, "wrong": files that could not be opened, …}"""
    say(0, "Looking through the folder")
    files, left = walk(folder)
    db = _open()
    try:
        prefix = str(folder).rstrip("\\/") + os.sep
        known = {p: (c, s, sc) for p, c, s, sc in db.execute("SELECT path, changed, size, scans FROM files")}
        now = {p for p, _, _ in files}
        gone = [(p,) for p in known if p.startswith(prefix) and p not in now]
        db.executemany("DELETE FROM files WHERE path = ?", gone)
        db.commit()
        todo = [(p, c, s) for p, c, s in files if known.get(p, ())[:2] != (c, s) or scans and not known[p][2] and ocr.ready()]

        def one(path: str, scans: bool) -> tuple:
            try:
                return texts(Path(path), scans, stopped)
            except Exception as e:  # noqa: BLE001 - whatever lies in a folder, the other files are still read
                log.info("%s was not read: %r", path, e)
                return [], "wrong"

        def keep(path, changed, size, seen, rows, note):
            db.execute("INSERT OR REPLACE INTO files VALUES (?, ?, ?, ?, ?, ?)", (path, changed, size, int(seen), note, _pack(rows)))
            db.commit()
        pictures = []                                           # they take much longer, so they come last, several at once
        for i, (path, changed, size) in enumerate(todo):
            if stopped():
                break
            say(0.9 * i / len(todo), f"Reading file {i + 1} of {len(todo)}")
            rows, note = one(path, False)
            keep(path, changed, size, note != "scan", rows, note)
            if note == "scan" and scans and ocr.ready():
                pictures.append((path, changed, size))
        if pictures and not stopped():
            say(0, f"Reading scan 1 of {len(pictures)}")
            with ThreadPoolExecutor(max(1, min(6, (os.cpu_count() or 2) - 1))) as pool:
                jobs = {pool.submit(one, path, True): (path, changed, size) for path, changed, size in pictures}
                for i, job in enumerate(as_completed(jobs), 1):
                    if stopped():
                        pool.shutdown(wait=False, cancel_futures=True)
                        break
                    keep(*jobs[job], True, *job.result())
                    say(i / len(pictures), f"Reading scan {min(i + 1, len(pictures))} of {len(pictures)}")
        notes = [n for p, n in db.execute("SELECT path, note FROM files") if p in now]
    finally:
        db.close()
    return {"files": len(files), "new": len(todo), "scans": notes.count("scan"), "wrong": notes.count("wrong"), **left}


def words_of(folder: Path) -> list:
    """[(path, changed, size, note, [(where, text)])] of a folder that was read"""
    prefix = str(folder).rstrip("\\/") + os.sep
    db = _open()
    try:
        return [(p, c, s, n, _unpack(w)) for p, c, s, n, w in db.execute("SELECT path, changed, size, note, words FROM files") if p.startswith(prefix)]
    finally:
        db.close()


# ── searching ────────────────────────────────────────────────────────────────────────────────────
class _Bare(dict):
    def __missing__(self, code: int) -> str:
        ch = chr(code)
        base = unicodedata.normalize("NFKD", ch)[0] if code > 127 else ch
        low = base.lower()
        self[code] = low if len(low) == 1 else base
        return self[code]


_BARE = _Bare({0xA0: " ", 0x202F: " ", 0x2009: " ", 0x2011: "-", 0x2013: "-", 0x2019: "'"})
_SEP = r"[\s.,']?"
_MONTH = ("jan(?:uar|v)", "feb", "mar(?:t|c|$|\\W)", "apr", "ma[yi]", "jun|июн", "jul|июл", "aug|авг", "sep|сен", "o[ck]t|окт", "nov|ноя", "de[cz]|дек")
_ALSO = ("янв", "фев", "март", "апр", "ма[ия]")


def bare(text: str) -> str:
    """Small letters without marks, as long as the text itself: "Rēķins" -> "rekins" """
    return text.translate(_BARE)


def _month(n: int) -> str:
    return f"(?:{_MONTH[n - 1]}{'|' + _ALSO[n - 1] if n <= len(_ALSO) else ''})\\w*"


def pattern(word: str, exact: bool = False) -> str:
    """How something is looked for. Words also with other endings, amounts and dates however they are written."""
    word = bare(word.strip())
    if m := re.fullmatch(r"(\d{1,2})[./-](\d{1,2})[./-](20\d\d|\d\d)\.?", word) or re.fullmatch(r"(?P<y>20\d\d)-(?P<m>\d\d)-(?P<d>\d\d)", word):
        d, mo, y = (int(m["d"]), int(m["m"]), m["y"]) if m.re.groupindex else (int(m[1]), int(m[2]), m[3])
        y = y if len(y) == 4 else f"20{y}"
        if 1 <= mo <= 12:
            return (rf"(?<!\d)(?:0?{d}[./-]\s?0?{mo}[./-]\s?(?:{y}|{y[2:]})|{y}-{mo:02d}-{d:02d}|{y}\.?\s*(?:gada|g\.)?\s*{d}\.?\s*{_month(mo)}|0?{d}\.?(?:st|nd|rd|th)?\s+{_month(mo)}\s*,?\s*{y}|{_month(mo)}\s+0?{d},?\s+{y})(?!\d)")
    if m := re.fullmatch(r"(-?\d[\d\s']*)(?:[.,](\d{1,2}))?", word) or re.fullmatch(r"(\d{1,3}(?:[,.]\d{3})+)(?:[.,](\d{1,2}))?", word):
        digits = re.sub(r"\D", "", m[1])
        end = rf"[.,]{m[2]}(?!\d)" if m[2] else r"(?!\d)"
        if m[2] and m[2].strip("0") == "":
            end = r"(?:[.,]0+)?(?![\d])"
        start = r"(?<!\d)(?<!\d[ .,'])" if len(digits) % 3 == 0 else r"(?<!\d)"      # 234 is not in 1 234
        return rf"{start}{_SEP.join(digits)}{end}"
    if exact:
        words = r"\s+".join(map(re.escape, word.split()))
        return rf"(?<!\w){words}(?!\w)"
    if re.search(r"\d", word) or not word.isalpha():            # HT-77, LV40001234567, 2027/14, name@mail.lv
        parts = r"[\W_]{0,2}".join(map(re.escape, re.findall(r"[^\W\d_]+|\d+", word)))
        return rf"(?<![^\W_]){parts}" + (r"(?!\d)" if word[-1:].isdigit() else "") if parts else ""
    stem = word
    if re.fullmatch(r"\w[^aeiouy\W][aeiu]", word):             # īre, īri, īres, but not "ir"
        return rf"(?<!\w){word[:2]}\w{{1,2}}(?!\w)"
    if len(word) > 3:
        cut = re.sub(r"(?:[aeiouyаеиоуыюяэйь]{1,2}[smх]?|s)$", "", word)
        stem = cut if len(cut) > 2 else word
    return rf"(?<!\w){re.escape(stem)}" + (r"\w*" if len(word) > 4 else r"\w{0,2}(?!\w)")


def terms(query: str) -> list:
    """rent "Jūras iela 5" 1 234,50 -> [(word, exact)]"""
    out = []
    for m in re.finditer(r"[\"“”„«]([^\"“”„»«]+)[\"“”»]|(?<!\S)(-?\d{1,3}(?:[ \u00a0]\d{3})+(?:[.,]\d{1,2})?)(?!\S)|(\S+)", query):
        word = (m[1] or m[2] or m[3]).strip(" ,;:!?()[]{}\"“”„«»")
        if bare(word).strip(" .-_/\\'*") and (len(word) > 1 or word.isdigit()):
            out.append((word, bool(m[1])))
    return out[:12]


def search(files: list, query: str, also: dict = None, folder: str = "") -> list:
    """Files in which all words stand, the best ones first: [{"path", "changed", "size", "places": [(where, text, [(from, to)])], "count", "name": whether only its name fits}]"""
    asked = [(w, [p for p in (pattern(w, e), *(pattern(x, " " in x) for x in (also or {}).get(w, ()))) if p]) for w, e in terms(query)]
    asked = [(re.compile("|".join(f"(?:{p})" for p in ps)), re.compile(rf"(?<!\w){re.escape(bare(w))}(?!\w)")) for w, ps in asked if ps]
    if not asked:
        return []
    out = []
    for path, changed, size, note, rows in files:
        name = bare(path[len(folder):].replace("\\", " ").replace("/", " ").replace("_", " "))
        named = [bool(p.search(name)) for p, _ in asked]
        there, places = list(named), []
        for k, (at, text) in enumerate(rows):
            low = bare(text)
            marks, hits, same = [], 0, 0
            for i, (p, own) in enumerate(asked):
                found = [m.span() for m in p.finditer(low)]
                if found:
                    marks += found
                    there[i], hits, same = True, hits + 1, same + bool(own.search(low))
            if marks:
                places.append((hits, same, -k, at, text, sorted(marks)))
        if all(there):
            best = max((p[:2] for p in places), default=(0, 0))
            shown = sorted(sorted(places, key=lambda p: p[:3], reverse=True)[:6], key=lambda p: -p[2]) if places else []
            shown = [p for p in shown if p[0] == best[0] or len(asked) > 1 and best[0] < len(asked)]
            out.append({"path": path, "changed": changed, "size": size, "count": len(places), "name": all(named), "rank": (best[0] + 0.5 * sum(named), best[1]), "places": [(p[3], *_around(p[4], p[5])) for p in shown]})
    return sorted(out, key=lambda f: (f["rank"], f["changed"]), reverse=True)


def _around(text: str, marks: list, room: int = 200) -> tuple:
    """The part of a long text where the words stand, and the places of the words in it"""
    if len(text) <= room:
        return text, _joined(marks)
    first = marks[0][0]
    start = max(0, min(first - 50, len(text) - room))
    if start:
        start = next((i + 1 for i in range(start, min(start + 25, first)) if text[i] == " "), start)
    end = min(len(text), start + room)
    if end < len(text):
        end = next((i for i in range(end, max(end - 25, first), -1) if text[i] == " "), end)
    lead, tail = "… " * bool(start), " …" * (end < len(text))
    move = len(lead) - start
    return lead + text[start:end] + tail, _joined([(max(a, start) + move, min(b, end) + move) for a, b in marks if a < end and b > start])


def _joined(marks: list) -> list:
    out = []
    for a, b in sorted(marks):
        if out and a <= out[-1][1]:
            out[-1][1] = max(b, out[-1][1])
        elif b > a:
            out.append([a, b])
    return out
