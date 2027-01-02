"""Text recognition for scanned PDFs and photos, on this computer. Tesseract does it, and only its language files are missing.
They are downloaded once. A page becomes a PDF page with the scan on top and the words behind it. What a PDF cannot
say, where the tables are and which lines are bold, stands in a small file next to it for the reader."""
import hashlib
import json
import logging
import re
import sys
import time
from pathlib import Path
from typing import Callable, Optional

import httpx
import numpy as np
from PIL import Image, ImageFilter, ImageOps

from . import config, pdf
from .readers import columns
from .readers.pdf import notes_of
from .util import UserError, swap

log = logging.getLogger("klade.ocr")
PICTURES = config.PICTURES
SOURCE = "https://raw.githubusercontent.com/tesseract-ocr/tessdata_best/4.1.0/{}.traineddata"
FILES = {"lav": ("fc5b602bc21987e09468f9ec5baaef1d1a29e26eb334545531294a0af9407c69", 5_623_473),
         "eng": ("8280aed0782fe27257a68ea10fe7ef324ca0f8d85bd2fd145d1c2b560bcb66ba", 15_400_601),
         "rus": ("b617eb6830ffabaaa795dd87ea7fd251adfe9cf0efe05eb9a2e8128b7728d6b6", 15_301_764)}
MEGABYTES = round(sum(size for _, size in FILES.values()) / 1e6)
ALL = "+".join(FILES)
WAITS = 1, 4, 10                                # seconds before the next try, when the server is too busy for a moment
WIDE = 2500                                     # pixels across a page: 300 dpi of A4


class Missing(UserError):
    """The language files are not there yet. The window offers to download them."""


def folder() -> Path:
    return config.HOME / "tessdata"


def ready() -> bool:
    return all((f := folder() / f"{k}.traineddata").is_file() and f.stat().st_size == size for k, (_, size) in FILES.items())


def download(progress: Callable[[float], None] = lambda share: None):
    """Gets the language files. Each one is checked, so a broken download is never used."""
    folder().mkdir(parents=True, exist_ok=True)
    done, total = 0, sum(size for _, size in FILES.values())
    for name, (sha256, size) in FILES.items():
        target = folder() / f"{name}.traineddata"
        if target.is_file() and target.stat().st_size == size:
            done += size
            continue
        part, before = target.with_suffix(".part"), done
        for wait in (*WAITS, None):
            done = before
            try:
                seen = hashlib.sha256()
                with httpx.stream("GET", SOURCE.format(name), follow_redirects=True, timeout=60) as r, open(part, "wb") as f:
                    r.raise_for_status()
                    for piece in r.iter_bytes(1 << 18):
                        f.write(piece)
                        seen.update(piece)
                        done += len(piece)
                        progress(min(1, done / total))
                if seen.hexdigest() != sha256:
                    raise httpx.ReadError("the file is not complete")
                swap(part, target)
                break
            except (httpx.HTTPError, OSError) as e:
                part.unlink(missing_ok=True)
                busy = e.response.status_code in (408, 429) or e.response.status_code >= 500 if isinstance(e, httpx.HTTPStatusError) else isinstance(e, httpx.TransportError) and not isinstance(e, httpx.ConnectError)
                if wait is None or not busy:                    # without internet it does not help to try again
                    raise UserError(f"The download did not work: {e}") from None
                log.warning("text recognition: %s, next try in %s s", e, wait)
                time.sleep(wait)


def is_scan(path: Path, ext: str) -> bool:
    """A picture, or a PDF whose pages are pictures without text."""
    if ext in PICTURES:
        return True
    if ext != ".pdf":
        return False
    try:
        with pdf.open(path) as file:
            return any(_bare(p) for p in file)
    except Exception:  # noqa: BLE001 - the reader says what is wrong with the file
        return False


def _bare(page) -> bool:
    """A page that is a picture. A few letters, like a page number the scanner printed on it, do not count."""
    if len(re.findall(r"\w", page.text())) > 60:
        return False
    return sum(place.cut(page.rect).area for place, _, _ in page.pictures()) > 0.4 * page.rect.area


def recognise(path, ext: str, out: Path, progress: Callable[[float, str], None] = lambda share, text: None, cancelled: Callable[[], bool] = lambda: False) -> tuple:
    """Writes a PDF with text. path: also a list of pictures that are its pages. How many pages were looked at is the answer, and on how many
    of them there was text. Pages that have text already stay as they are."""
    if not ready():
        raise Missing("This is a scan or a photo. Klade needs its text recognition for it.")
    made, notes = pdf.Pdf(), {}
    source = pdf.open(path) if ext not in PICTURES else None
    try:
        if source is None:
            pictures = [im for p in (path if isinstance(path, list) else [path]) for im in _pictures(p)]
            pages = [(i, None) for i in range(len(pictures))]
        else:
            if len(source) > config.MAX_PAGES:
                raise UserError(f"PDF has more than {config.MAX_PAGES} pages.")
            pages = [(i, p.rect) for i, p in enumerate(source) if _bare(p)]

        def picture(i):
            if source is None:
                return pictures[i]
            page = source[i]
            return page.draw(dpi=72 * WIDE / min(page.rect.width, page.rect.height))
        progress(0, "Finding out the language")
        fullest = max(pages[:4], key=lambda p: _ink(picture(p[0])), default=(0,))[0]
        sample = _upright(_sized(picture(fullest)))
        if _on_its_head(sample):
            sample = sample.rotate(180)
        languages, at = _languages(_quick(sample, ALL, 1700)), 0
        for i, rect in pages:
            if cancelled():
                break
            if source is not None and at < i:
                made.add(source, range(at, i))                  # pages with text stay as they are
            progress(len(notes) / len(pages), f"Reading page {len(notes) + 1} of {len(pages)}" if len(pages) > 1 else "Reading the page")
            notes[i], at = _add(made, sample if i == fullest else picture(i), rect, languages), i + 1
        if source is not None:
            made.add(source, range(at, len(source)))
        made.save(out)
        notes_of(out).write_text(json.dumps(notes), "utf-8")
    finally:
        made.close()
        if source is not None:
            source.close()
    return len(notes), sum(not n.get("blank") for n in notes.values())


def _ink(picture: Image.Image) -> float:
    small = np.asarray(picture.convert("L").resize((200, 280), Image.BOX), np.float32)
    return float(np.abs(np.diff(small, axis=1)).mean())


def _sized(picture: Image.Image) -> Image.Image:
    scale = WIDE / min(picture.size)
    return picture if 0.8 < scale < 1.25 else picture.resize((round(picture.width * scale), round(picture.height * scale)), Image.LANCZOS)


def _legible(picture: Image.Image) -> Image.Image:
    """A receipt is no sheet of A4: made as wide as one, its letters are three times too big, and then the recognition sees only dots and
    strokes. So letters get the height they have on a scanned page."""
    part = _strip(picture)
    small = part if part.width <= 1250 else part.resize((1250, round(1250 * part.height / part.width)), Image.LANCZOS)
    rows = [y1 - y0 for _, y0, _, y1, word in _page(small, "eng")[0][0] if len(word) > 2]
    high = float(np.median(rows)) * part.width / small.width if len(rows) > 4 else 46
    if 28 <= high <= 66:
        return picture
    k = min(1.6, 46 / high)
    return picture.resize((round(picture.width * k), round(picture.height * k)), Image.LANCZOS)


def _real(text: str) -> int:
    """How many words and numbers it has, and not just signs"""
    return sum(bool(re.fullmatch(r"\W*(?:[^\W\d_][^\W\d_A-Z\u0410-\u042f]{2,}|[^\W\d_a-z\u0430-\u044f]{3,}|[\d.,/]*\d{2}[\d.,/]*)\W*", w)) for w in text.split())


def _quality(text: str) -> float:
    """How much of it looks like words and numbers. Letters on their side give a mess."""
    return _real(text) / max(12, len(text.split()))


def _has_text(text: str) -> bool:
    """In a picture without any text the recognition still sees a few signs: branches, windows, the edge of a cloud."""
    return _real(text) >= 8 or _real(text) > 0.3 * len(text.split())


def _quick(picture: Image.Image, languages: str = "eng", wide: int = 1250) -> str:
    small = picture if picture.width <= wide else picture.resize((wide, round(wide * picture.height / picture.width)), Image.LANCZOS)
    return _page(small, languages)[1]


def skim(pictures, stopped: Callable[[], bool] = lambda: False) -> list:
    """Only the words of pages, line by line, as fast as they can be had: to find a file, not to copy numbers from it."""
    out, languages = [], ALL
    for picture in pictures:
        if stopped():
            break
        picture = picture if picture.mode in ("RGB", "L") else picture.convert("RGB")
        text = _quick(picture, languages, 1700)
        if _quality(text) < 0.45:                               # it lies on its side, or on its head
            standing = _upright(picture)
            again = _quick(standing if standing.size != picture.size else picture.rotate(180), ALL, 1700)
            text = max(text, again, key=_quality)
        languages = _languages(text)
        out.append(text)
    return out


def _strip(picture: Image.Image) -> Image.Image:
    """The quarter of a page with the most text on it. That is enough to see which way it lies."""
    high = picture.height // 4
    return max((picture.crop((0, y, picture.width, y + high)) for y in range(high // 2, picture.height - high, high // 2)), key=_ink)


def _on_its_head(picture: Image.Image) -> bool:
    part = _strip(picture)
    now = _quality(_quick(part))
    return now < 0.7 and _quality(_quick(part.rotate(180))) > 1.25 * now


def _upright(picture: Image.Image) -> Image.Image:
    """A page that was photographed sideways is turned. Lines of text give stripes, and those must run from left to right."""
    small = np.asarray(_even(picture.convert("L")).resize((600, 600), Image.BOX), np.float32)[30:-30, 30:-30]

    def stripes(axis):
        sums = small.sum(axis=axis)
        return float(((sums[1:] - sums[:-1]) ** 2).sum())
    if stripes(0) < 1.6 * stripes(1):
        return picture
    turned = picture.rotate(90, expand=True)
    turned = turned.rotate(180) if _on_its_head(turned) else turned
    return turned if _quality(_quick(_strip(turned))) > _quality(_quick(_strip(picture))) else picture          # the columns of a receipt give stripes too


def _areas(mask: np.ndarray) -> tuple:
    """(runs of each connected area, their sizes): [(row, start, end)] by area. Row after row, runs that touch belong together."""
    boss, runs, last = [], [], []

    def head(i):
        while boss[i] != i:
            i = boss[i]
        return i
    for y, row in enumerate(np.pad(mask, ((0, 0), (1, 1))).astype(np.int8)):
        step = np.diff(row)
        now = []
        for x0, x1 in zip(np.nonzero(step == 1)[0].tolist(), np.nonzero(step == -1)[0].tolist()):
            n = len(boss)
            boss.append(n)
            runs.append((y, x0, x1))
            for a, b, k in last:
                if a < x1 and x0 < b:
                    boss[head(k)] = head(n)
            now.append((x0, x1, n))
        last = now
    out = {}
    for n, run in enumerate(runs):
        out.setdefault(head(n), []).append(run)
    return out, {k: sum(b - a for _, a, b in v) for k, v in out.items()}


def _largest(mask: np.ndarray) -> np.ndarray:
    """Only the largest light area of a photo, with its holes filled: a sheet, not the lamp beside it."""
    areas, sizes = _areas(mask)
    if not areas:
        return mask
    out = np.zeros(mask.shape, bool)
    for y, a, b in areas[max(sizes, key=sizes.get)]:
        out[y, a:b] = True
    holes, _ = _areas(~np.pad(out, 1))
    for runs in holes.values():
        if min(r[0] for r in runs) > 0:                         # the outside begins in the first row
            for y, a, b in runs:
                out[y - 1, a - 1:b - 1] = True
    return out


def _paper(picture: Image.Image) -> Image.Image:
    """A photo often shows the desk too, and the sheet at an angle. Only the sheet is needed, seen from straight above."""
    k = 400 / max(picture.size)
    small = np.asarray(picture.convert("L").resize((round(picture.width * k), round(picture.height * k)), Image.BOX))
    counts = np.bincount(small.ravel(), minlength=256).astype(np.float64)
    below, level = np.cumsum(counts), np.arange(256)
    with np.errstate(divide="ignore", invalid="ignore"):                                  # Otsu: the value that splits light and dark best
        m0, m1 = np.cumsum(counts * level) / below, (np.sum(counts * level) - np.cumsum(counts * level)) / (below[-1] - below)
        split = np.nan_to_num(below * (below[-1] - below) * (m0 - m1) ** 2)
    cut = int(split.argmax())
    light = Image.fromarray(((small > cut) * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.MinFilter(9)).filter(ImageFilter.MinFilter(5)).filter(ImageFilter.MaxFilter(5))
    whole = _largest(np.asarray(light) > 0)
    ys, xs = np.nonzero(whole)
    share = len(xs) / small.size
    if not 0.04 < share < 0.95 or not np.isfinite(m1[cut] - m0[cut]) or m1[cut] - m0[cut] < 45:
        return picture
    corners = [(int(xs[i]), int(ys[i])) for i in ((xs + ys).argmin(), (ys - xs).argmax(), (xs + ys).argmax(), (xs - ys).argmax())]      # top left, then against the clock
    area = abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(corners, corners[1:] + corners[:1]))) / 2
    if not 0.93 < len(xs) / max(1, area) < 1.07 or area < 0.04 * small.size:
        return picture                                          # not a sheet of paper with four corners
    tl, bl, br, tr = [(x / k, y / k) for x, y in corners]

    def far(a, b):
        return ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5
    wide, high = round(max(far(tl, tr), far(bl, br))), round(max(far(tl, bl), far(tr, br)))
    target = [(0, 0), (0, high), (wide, high), (wide, 0)]
    rows, goal = [], []
    for (x, y), (u, v) in zip(target, (tl, bl, br, tr)):
        rows += [[x, y, 1, 0, 0, 0, -u * x, -u * y], [0, 0, 0, x, y, 1, -v * x, -v * y]]
        goal += [u, v]
    return picture.transform((wide, high), Image.PERSPECTIVE, np.linalg.solve(np.array(rows, float), np.array(goal, float)).tolist(), resample=Image.BICUBIC)


def _pictures(path: Path) -> list:
    try:
        with Image.open(path) as im:
            out = []
            for i in range(min(getattr(im, "n_frames", 1), config.MAX_PAGES)):          # a TIFF can hold several pages
                im.seek(i)
                out.append(_paper(ImageOps.exif_transpose(im).convert("RGB")))
            return out
    except (OSError, ValueError, Image.DecompressionBombError) as e:
        raise UserError("This picture cannot be opened.") from e


def _add(made: pdf.Pdf, picture: Image.Image, rect: Optional[pdf.Rect], languages: str) -> dict:
    """One page. The words must stand straight, so the scan is turned a little when it lies askew. What comes back are the notes
    for the reader."""
    im = _upright(_sized(picture))
    if rect is None or rect.width < 480 or max(im.size) > 1.6 * min(im.size):
        im = _legible(im)
    page, text = _page(im, languages, rect is None)
    if _quality(text) < 0.75 and _on_its_head(im):
        im = im.rotate(180)
        page, text = _page(im, languages, rect is None)
    found, look, *page = page
    if blank := not _has_text(text):
        found = []
    if rect is None:                                            # a photo: as big as A4
        wide = 595 if im.width < im.height else 842
        size = wide, wide * im.height / im.width
    else:
        size = (rect.width, rect.height) if (rect.width < rect.height) == (im.width < im.height) else (rect.height, rect.width)
    k = size[0] / page[0][0]
    words = [(*(k * v for v in w[:4]), w[4]) for w in found]
    with pdf.open(pdf.sheet(look, size, words=words)) as one:
        made.add(one)
    drawn = [tuple(v * k for v in x) for x in page[1]]
    if blank:
        return {"lines": [], "drawn": [], "bold": [], "dots": [], "blank": True}
    lines = _tables(words, drawn, [(a * k, b * k) for a, b in page[2]])
    return {"lines": [[round(v, 1) for v in x] for x in lines], "drawn": [[round(v, 1) for v in x] for x in drawn], "bold": _bold(words, page[3], k), "dots": [[round(v * k, 1) for v in x] for x in page[4]]}


def _bold(words: list, clean: Image.Image, k: float) -> list:
    """The lines whose strokes are clearly thicker than usual on the page: [(x0, y0, x1, y1)]"""
    dark, found = np.asarray(clean) < 128, []
    for row in columns.rows_of(words):
        for x0, x1, text, _ in row.parts:
            spot = dark[int(row.top / k):int(row.end / k) + 1, int(x0 / k):int(x1 / k) + 1]
            edges = int((spot[:, 1:] != spot[:, :-1]).sum()) + int((spot[1:] != spot[:-1]).sum())
            if edges > 60 and re.search(r"[^\W\d_]{3}", text):
                found.append((2 * int(spot.sum()) / edges, len(text), (x0, row.top, x1, row.end)))
    if not found:
        return []
    found.sort()
    half, usual = 0.35 * sum(n for _, n, _ in found), found[-1][0]        # headings can be more than half of a page
    for thick, n, _ in found:
        half -= n
        if half <= 0:
            usual = thick
            break
    return [[round(v, 1) for v in box] for thick, _, box in found if thick > 1.18 * usual]


def _tables(words: list, lines: list, bands: list) -> list:
    """The lines that make tables of the page: those that are really there when they form boxes, otherwise some between the columns."""
    tall = [x for x in lines if x[0] == x[2]]
    boxed = [(min(x[0] for x in g), min(x[1] for x in g), max(x[2] for x in g), max(x[3] for x in g), g) for g in columns.together(lines)
             if sum(x[0] == x[2] for x in g) >= 3 and sum(x[1] == x[3] for x in g) >= 3]

    def inside(w):
        return any(b[0] <= (w[0] + w[2]) / 2 <= b[2] and b[1] <= (w[1] + w[3]) / 2 <= b[3] for b in boxed)
    out = [x for b in boxed for x in b[4]]
    for t in columns.find([w for w in words if not inside(w)], [(x[0], x[1], x[3]) for x in tall], bands, strict=False):
        x0, y0, x1, y1 = t.box
        edges = [y0, *t.across, y1]
        out += [(x0, y, x1, y) for y in edges] + [(x0, y0, x0, y1), (x1, y0, x1, y1)]
        out += [(x, a, x, b) for a, b, spans in zip(edges, edges[1:], t.spans) for i, x in enumerate(t.down) if i not in spans]
    return out


def _page(picture: Image.Image, languages: str, photo: bool = False) -> tuple:
    """((words, the picture to show, size in pixels, lines, dark rows, the cleaned page), text)"""
    gray = _even(_readable(picture.convert("L"))[0])
    angle = _askew(gray)
    if abs(angle) >= 0.1:
        picture = picture.rotate(angle, resample=Image.BICUBIC, fillcolor=(255, 255, 255))
    plain, bands = _readable(picture.convert("L"))
    lines, clean = _lines(_even(plain))
    clean, dots = _dots(clean)
    words, text = _words(clean, languages)
    if languages != ALL and _odd(text):                         # a page in another language
        words, text = _words(clean, ALL)
    small = picture if picture.width <= 1700 else picture.resize((1700, round(1700 * picture.height / picture.width)), Image.LANCZOS)
    return (words, _without_shadow(small) if photo else small, picture.size, lines, bands, clean, dots), text


def _words(picture: Image.Image, languages: str) -> tuple:
    """([(x0, y0, x1, y1, text)] in pixels, the text line by line). The words of one line are all as high as the line."""
    try:
        import tesserocr
    except ImportError as e:
        raise UserError("The text recognition is missing on this computer. Start Klade again, and it is installed.") from e
    out, text = [], ""
    try:
        with tesserocr.PyTessBaseAPI(path=_plain(folder()), lang=languages, psm=tesserocr.PSM.SINGLE_BLOCK) as machine:
            level, line = tesserocr.RIL.WORD, tesserocr.RIL.TEXTLINE

            def read(part: Image.Image, top: int = 0) -> tuple:
                machine.SetImage(part)
                machine.SetSourceResolution(300)
                machine.Recognize()
                found, said = [], ""
                for at in tesserocr.iterate_level(machine.GetIterator() or (), level):
                    if at.Empty(level) or not (word := (at.GetUTF8Text(level) or "").strip()) or not (box := at.BoundingBox(level)) or not (row := at.BoundingBox(line)):
                        continue
                    said += ("\n" if at.IsAtBeginningOf(line) else " ") + word
                    found.append((box[0], row[1] + top, box[2], row[3] + top, word))
                return found, said
            out, text = read(picture)
            for top, end in _left_out(picture, out):            # a title in much larger letters is taken for a picture, alone it is read
                machine.SetPageSegMode(tesserocr.PSM.SINGLE_LINE)
                found, said = read(picture.crop((0, max(0, top - 24), picture.width, end + 24)), max(0, top - 24))
                if re.search(r"[^\W\d_]{3}", said) and _quality(said) * 12 >= 0.6 * len(said.split()):
                    before = sum(w[3] <= top + 8 for w in out)
                    out[before:before] = found
                    text = f"{said}\n{text}" if not before else f"{text}\n{said}"
    except (RuntimeError, ValueError, OSError) as e:
        log.exception("text recognition")
        raise UserError(f"The text recognition did not work: {str(e)[:200]}") from None
    return out, text.strip()


def _left_out(picture: Image.Image, words: list) -> list:
    """[(top, end)] of rows with ink where no word was found, as high as large letters"""
    if len(words) < 8:
        return []
    ink = (np.asarray(picture.convert("L")) < 128).mean(axis=1) > 0.004
    for _, y0, _, y1, _ in words:
        ink[max(0, y0 - 4):y1 + 4] = False
    edges = np.flatnonzero(np.diff(np.pad(ink, 1).astype(np.int8)))
    return [(a, b) for a, b in zip(edges[::2].tolist(), edges[1::2].tolist()) if 40 <= b - a <= 260][:6]


def _plain(path: Path) -> str:
    """Tesseract cannot open C:\\Users\\Jānis. Windows has a second name without special letters for such folders."""
    if sys.platform == "win32" and not str(path).isascii():
        import ctypes
        short = ctypes.create_unicode_buffer(1024)
        if ctypes.windll.kernel32.GetShortPathNameW(str(path), short, 1024) and short.value.isascii():
            return short.value
    return str(path)


def _odd(text: str) -> bool:
    """Russian read as Latvian gives "OTyeT": capitals and digits in the middle of words."""
    found = re.findall(r"\w{3,}", text)
    return len(found) > 20 and sum(bool(re.search(r"[a-zāčēģīķļņšūžа-я](?=[A-ZА-Я\d])|\d[^\W\d_]{2}", w)) for w in found) > 0.12 * len(found)


def _languages(text: str) -> str:
    """One language reads better than three at once."""
    letters = re.findall(r"[^\W\d_]", text)
    if len(letters) < 200:
        return ALL
    if sum(c >= "\u0400" for c in letters) > 0.25 * len(letters):
        return "rus+eng"
    return "lav" if len(re.findall(r"[āčēģīķļņšūž]", text)) > 0.01 * len(letters) else "eng"


def _readable(gray: Image.Image) -> tuple:
    """(the page with dark areas turned around, [(top, end)] of these): the head of a table is often white on dark blue"""
    small = gray.resize((gray.width // 8, gray.height // 8), Image.BOX)
    paper = float(np.percentile(np.asarray(small), 80))
    dark = small.point(lambda v: 255 if v < 0.62 * paper else 0).filter(ImageFilter.MinFilter(3)).filter(ImageFilter.MaxFilter(3))
    mask = np.asarray(dark.filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.MinFilter(9))) > 0        # the letters are holes in it
    if not mask.any():
        return gray, []
    bands = []
    for x0, x1, y0, y1 in _bands(mask):
        full = np.nonzero(mask[y0:y1 + 1, x0:x1].mean(axis=1) > 0.5)[0]          # without letters below that touch it
        if x1 - x0 > 0.05 * small.width and len(full) >= 3:
            bands.append((x0, x1, y0 + int(full[0]), y0 + int(full[-1])))
    turned, real = np.asarray(gray).copy(), []
    for x0, x1, y0, y1 in bands:
        area = np.s_[max(0, y0 * 8 - 4):y1 * 8 + 12, max(0, x0 * 8 - 4):x1 * 8 + 4]
        spot = turned[area]
        full = (spot < 0.7 * paper).mean(axis=1)                # a dark area has dark rows above and below its words, very large black letters have not
        if min(full[:len(full) // 3].max(initial=0), full[-(len(full) // 3):].max(initial=0)) < 0.8:
            continue
        real.append((x0, x1, y0, y1))
        if mask[y0:y1 + 1, x0:x1].mean() > 0.8:
            low = float(np.percentile(spot, 20))                # the color of the area becomes white
            turned[area] = np.clip(255 - (spot.astype(np.float32) - low) * 1.3, 0, 255).astype(np.uint8)
        else:
            inside = np.asarray(Image.fromarray((mask[y0:y1 + 1, x0:x1] * 255).astype(np.uint8)).resize((spot.shape[1], spot.shape[0]), Image.NEAREST)) > 0
            turned[area] = np.where(inside, 255 - spot, spot)
    return Image.fromarray(turned), [(b[2] * 8, b[3] * 8 + 8) for b in real if (b[3] - b[2]) * 8 < 0.12 * gray.height]


def _even(gray: Image.Image) -> Image.Image:
    """White paper and black letters, also when a photo has a shadow on it."""
    small = gray.resize((gray.width // 8, gray.height // 8), Image.BOX)
    paper = small.filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.GaussianBlur(10)).resize(gray.size, Image.BILINEAR)
    a, b = np.asarray(gray, np.float32), np.maximum(np.asarray(paper, np.float32), 40)
    out = np.clip((a / b - 0.35) / 0.5, 0, 1) * 255
    return Image.fromarray(out.astype(np.uint8))


def _without_shadow(picture: Image.Image) -> Image.Image:
    """The same light on the whole sheet, so a photo looks like a scan and prints without gray clouds."""
    small = picture.convert("L").resize((picture.width // 8, picture.height // 8), Image.BOX)
    paper = small.filter(ImageFilter.MaxFilter(15)).filter(ImageFilter.GaussianBlur(8)).resize(picture.size, Image.BILINEAR)
    light = np.maximum(np.asarray(paper, np.float32), 90)[..., None]        # darker than that is no shadow
    return Image.fromarray(np.clip(np.asarray(picture, np.float32) * 250 / light, 0, 255).astype(np.uint8))


def _askew(gray: Image.Image) -> float:
    """By how many degrees the page has to be turned. Lines of text give sharp stripes when they are level."""
    small = gray.resize((800, round(800 * gray.height / gray.width)), Image.BOX)
    ink = ImageOps.invert(small)

    def sharp(angle):
        rows = np.asarray(ink.rotate(angle, resample=Image.BILINEAR), np.float32)[:, 40:-40].sum(axis=1)
        return float(((rows[1:] - rows[:-1]) ** 2).sum())
    best = max((a / 2 for a in range(-12, 13)), key=sharp)
    return max((best + a / 10 for a in range(-5, 6)), key=sharp)


def _lines(gray: Image.Image) -> tuple:
    """([(x0, y0, x1, y1)] of the lines of tables, the page without them). Lines through letters confuse the recognition."""
    dark = np.asarray(gray) < 150
    clean, out = np.asarray(gray).copy(), []
    for turned in (False, True):
        a = dark.T if turned else dark
        long = max(60, round(0.03 * (gray.width if not turned else gray.height)) if not turned else 70)
        runs = _runs(a, long)
        for start, end, first, last in _bands(runs):
            if last - first > 14 or end - start < 160 and _letter(a, start, end, first, last, out if turned else None):       # a dark area, not a line
                continue
            y = (first + last) / 2
            out.append((y, start, y, end) if turned else (start, y, end, y))
            view = clean.T if turned else clean
            view[max(0, first - 2):last + 3, start:end] = 255
    return _joined(out), Image.fromarray(clean)


def _dots(gray: Image.Image) -> tuple:
    """(the page without the rows of dots of a contents page, [(x0, y, x1)] of them). They would be read as "eeeeseesee"."""
    dark, clean, out = np.asarray(gray) < 128, np.asarray(gray).copy(), []
    high, wide = dark.shape
    down = np.cumsum(np.pad(dark, ((25, 25), (0, 0))).astype(np.int32), axis=0)
    above, below = down[12:12 + high] - down[3:3 + high], down[45:45 + high - 8] - down[36:36 + high - 8]
    small = dark & (above == 0)                                 # what has nothing above and below it is a dot, letters are higher
    small[:high - 8] &= below == 0
    near = np.cumsum(np.pad(small, ((0, 0), (14, 13))).astype(np.int32), axis=1)
    closed = near[:, 26:26 + wide] - near[:, :wide] > 0         # the gaps between the dots are bridged
    for start, end, first, last in _bands(_runs(closed, 160)):
        if last - first > 24:
            continue
        part = np.pad(small[first:last + 1, start:end].any(axis=0), 1).astype(np.int8)
        a, b = (np.flatnonzero(np.diff(part) == s) for s in (1, -1))
        run = []                                                # dots are all as wide, and all as far from each other
        for k in range(len(a) + 1):
            if k < len(a) and b[k] - a[k] < 15 and (not run or 5 < a[k] - a[run[-1]] < 28 and (len(run) < 2 or abs((a[k] - a[run[-1]]) - np.median(np.diff(a[run]))) < 3.5)):
                run.append(k)
                continue
            if len(run) > 11:
                x0, x1 = start + int(a[run[0]]), start + int(b[run[-1]])
                area = np.s_[max(0, first - 3):last + 4, max(0, x0 - 3):x1 + 3]
                clean[area][np.asarray(Image.fromarray(small[area]).filter(ImageFilter.MaxFilter(5)))] = 255
                out.append((x0, (first + last) / 2, x1))
            run = [k] if k < len(a) and b[k] - a[k] < 15 else []
    return Image.fromarray(clean), out


def _letter(a: np.ndarray, start: int, end: int, first: int, last: int, flat: Optional[list]) -> bool:
    """Whether a short line is a stroke of a large letter, like the "l" and the "p" of a title. The sides of a cell end at lines on both
    ends, and hardly anything touches a line under words. flat: the lines from left to right, when this one stands"""
    if flat is not None:
        return not all(any(x[1] == x[3] and abs(x[1] - at) < 12 and x[0] - 12 < first and last < x[2] + 12 for x in flat) for at in (start, end))
    beside = [a[i, start:end].mean() for i in (first - 4, last + 4) if 0 <= i < len(a)]
    return max(beside, default=0) > 0.08


def _runs(a: np.ndarray, long: int) -> np.ndarray:
    """What is dark for at least so many pixels in a row, with small gaps forgiven."""
    n = np.cumsum(np.pad(a, ((0, 0), (1, 0))).astype(np.int32), axis=1)
    full = (n[:, long:] - n[:, :-long]) >= 0.93 * long          # the window that begins here is dark
    spread = np.zeros((a.shape[0], a.shape[1] + 1), np.int32)
    spread[:, :full.shape[1]] += full
    spread[:, long:long + full.shape[1]] -= full
    return np.cumsum(spread, axis=1)[:, :-1] > 0


def _bands(runs: np.ndarray) -> list:
    """[(start, end, first row, last row)]: runs on rows next to each other belong to one line."""
    edges = np.diff(np.pad(runs, ((0, 0), (1, 1))).astype(np.int8), axis=1)
    rows, starts = np.nonzero(edges == 1)
    ends = np.nonzero(edges == -1)[1]
    open_, done = [], []
    for y, x0, x1 in zip(rows.tolist(), starts.tolist(), ends.tolist()):
        for b in open_:
            if y - b[3] <= 2 and x0 < b[1] and x1 > b[0]:
                b[0], b[1], b[3] = min(b[0], x0), max(b[1], x1), y
                break
        else:
            open_.append([x0, x1, y, y])
        if len(open_) > 200:
            done += [b for b in open_ if y - b[3] > 2]
            open_ = [b for b in open_ if y - b[3] <= 2]
    return [tuple(b) for b in done + open_]


def _whole(flat: list) -> list:
    """Flat lines, longest first. A shorter one on nearly the same height joins it."""
    out = []
    for x0, y, x1, _ in sorted(flat, key=lambda x: x[0] - x[2]):
        near = next((o for o in out if abs(o[1] - y) < 12 and x0 < o[2] + 40 and x1 > o[0] - 40), None)
        if near:
            near[0], near[2] = min(near[0], x0), max(near[2], x1)
        else:
            out.append([x0, y, x1, y])
    return [tuple(x) for x in out]


def _joined(lines: list) -> list:
    """Pieces of one line become one, and ends that nearly meet, meet. A table is found by its corners."""
    flat = [list(x) for x in _whole([x for x in lines if x[1] == x[3]])]
    tall = [[x, a, x, b] for a, x, b, _ in _whole([(b, a, d, c) for a, b, c, d in lines if a == c])]
    tall = [v for v in tall if v[3] - v[1] > 400 or any(abs(h[1] - v[1]) < 20 or abs(h[1] - v[3]) < 20 for h in flat)]       # not the letter l
    for h in flat:
        for v in tall:
            for end in (0, 2):
                if abs(h[end] - v[0]) < 14 and v[1] - 14 < h[1] < v[3] + 14:
                    h[end] = v[0]
            for end in (1, 3):
                if abs(v[end] - h[1]) < 14 and h[0] - 14 < v[0] < h[2] + 14:
                    v[end] = h[1]
    return [tuple(x) for x in flat + tall]


if __name__ == "__main__":                                      # python -m app.ocr: the download without the window
    download(lambda share: print(f"\r{share:.0%}", end="", flush=True))
    print(f"\nThe language files are in {folder()}")
