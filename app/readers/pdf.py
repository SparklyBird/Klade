import io
import json
import re
from collections import Counter
from pathlib import Path

from .. import config, pdf, spelling
from ..content import CAPTION_RE, Block, Document
from ..util import UserError, clean_text
from . import columns

BULLET_RE = re.compile(r"^\s*([•●▪■◦○–—·‣⁃*-])\s+(.*)$")


def _inside(b, t) -> bool:
    cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
    return t[0] <= cx <= t[2] and t[1] <= cy <= t[3]


def notes_of(path: Path) -> Path:
    """What the text recognition knows about the pages it made."""
    return path.with_suffix(".notes.json")


def _tables(page, note=None):
    if note is not None:
        words = page.words()
        found = [(box, [[_spaced(_words_in(words, c)) if c else "" for c in row] for row in rows]) for box, rows in columns.boxes([tuple(x) for x in note["lines"]])]
        return [(box, _digits(rows)) for box, rows in ((b, [r for r in rows if any(r)]) for b, rows in found) if len(rows) >= 2]
    down, across = page.lines()
    colored = page.areas()
    down = down + [(x, y0, y1) for x0, y0, x1, y1 in colored for x in (x0, x1)]                 # where a color ends is as good as a line
    across = across + [(y, x0, x1) for x0, y0, x1, y1 in colored for y in (y0, y1)]
    out = _with_lines(page, down, across)
    words = [w[:5] for w in page.words() if not any(_inside(w, t[0]) for t in out)]
    return sorted(out + [(t.box, t.rows) for t in columns.find(words, bands=[(y0, y1) for x0, y0, x1, y1 in colored if x1 - x0 > 100 and y1 - y0 < 60], rules=across)], key=lambda t: t[0][1])


def _words_in(words: list, box: tuple) -> str:
    """By their middle. Rows of a scan are so tight that letters reach into the next one."""
    return clean_text("\n".join(" ".join(p[2] for p in row.parts) for row in columns.rows_of([w[:5] for w in words if _inside(w, box)])).replace("\n", " "))


_ALIKE = str.maketrans("SsOoIl|B", "55001118")


def _digits(rows: list) -> list:
    """An S among numbers is a 5."""
    for c in range(1, max(map(len, rows))):
        cells = [r[c] for r in rows if c < len(r) and r[c]]
        if sum(bool(re.fullmatch(r"[\d\s.,()%+\u2212-]+", x)) for x in cells) >= 0.6 * len(cells):
            for r in rows:
                if c < len(r) and re.fullmatch(r"[\dSsOoIl|B\s.,()-]{1,16}", r[c]) and re.search(r"[SsOoIl|B]", r[c]):
                    r[c] = r[c].translate(_ALIKE)
    return rows


def _spaced(text: str) -> str:
    """"1234 567" was "1 234 567". Narrow gaps get lost in a scan."""
    return re.sub(r"(?<![\d.,])\d{4,}(?: \d{3})+(?![\d])", lambda m: f"{int(m[0].replace(' ', '')):,}".replace(",", " "), text)


def _with_lines(page, down: list, across: list) -> list:
    out = []
    for box, rows in columns.cells(down, across):
        if len(rows) < 2 or len(rows[0]) < 2:
            continue
        for i in range(len(rows[0]) - 2, -1, -1):               # columns that begin a little beside each other in different rows are one
            if not any(row[i] and row[i + 1] for row in rows):
                rows = [[*row[:i], row[i] or row[i + 1], *row[i + 2:]] for row in rows]
        lefts = [min(c[0] for c in column if c) for column in zip(*rows)]
        read = [_row(page, row, [*lefts, box[2]]) for row in rows]
        read = [r for r in read if any(r)]
        full = [bool(x) for r in read for x in r]
        if sum(full) < 0.25 * len(full) and sum(map(bool, read[0])) < 0.5 * len(read[0]) and sum(bool(r[0]) for r in read) < 0.5 * len(read):
            continue                                            # the bars of a chart and the lines behind them
        if read and (head := _head(page, box, lefts)):          # the head often stands above the lines
            box, read = (box[0], head[0], *box[2:]), [head[1], *read]
        if len(read) >= 2:
            out.append((box, read))
    return out


def _head(page, box: tuple, lefts: list):
    """(top, texts) of a row right above a table whose words stand over its columns, not only over the first one"""
    above = [w[:5] for w in page.words() if box[0] - 2 < (w[0] + w[2]) / 2 < box[2] + 2 and w[3] < box[1] + 3]
    row = next(reversed(columns.rows_of(above)), None)
    if row is None or len(lefts) < 2 or box[1] - row.end > 0.9 * (row.end - row.top) or not any(p[0] > lefts[1] - 2 for p in row.parts) or len(row.parts) < 2 and not columns.is_number(row.parts[0][2]):
        return None
    if any(p[0] < x - 2 and p[1] > x + 2 for p in row.parts for x in lefts[1:]):
        return None
    places = [sum(x <= (p[0] + p[1]) / 2 for x in lefts) - 1 for p in row.parts]
    return row.top - 1, [clean_text(" ".join(p[2] for p, at in zip(row.parts, places) if at == i)) for i in range(len(lefts))]


def _row(page, row: list, edges: list) -> list:
    """The texts of the cells. A colored head often has no lines between its columns, there the words say where they belong."""
    out = [clean_text(page.text(c).replace("\n", " ")) if c else "" for c in row]
    for i, c in enumerate(row):
        inner = [x for x in edges[i + 1:] if c and x < c[2] - 2]
        if inner and out[i]:
            words = [w[:5] for w in page.words() if _inside(w, c)]
            parts = [p for r in columns.rows_of(words) for p in r.parts]
            if len(parts) > 1 and not any(p[0] < x < p[1] for p in parts for x in inner):
                for k, (a, b) in enumerate(zip([c[0], *inner], [*inner, c[2]])):
                    out[i + k] = clean_text(" ".join(p[2] for p in parts if a <= (p[0] + p[1]) / 2 < b))
    return out


def _em(text: str, high: float) -> float:
    """The size of letters from the height of a line: "sums" is less high than "Kopā" and "pļava" reaches further down."""
    top = 0.92 if re.search("[ĀČĒĢĪĶĻŅŠŪŽЁЙ]", text) else 0.72 if re.search(r"[^\W_a-zа-я]|[bdfhkltāčēģīšūžёйб\d]", text) else 0.5
    return high / (top + (0.21 if re.search(r"[gjpqyļķģņруцщфд()]", text) else 0))


def _scan_blocks(page, tables: list, note: dict) -> list:
    """The text of a scan, like get_text gives it for other pages: every paragraph is a block. The recognition only knows lines,
    and their sizes differ a little although the letters are the same."""
    words = [w[:5] for w in page.words() if not any(_inside(w, t[0]) for t in tables)]
    rows = columns.rows_of(words)
    if not rows:
        return []
    ems = [_em(" ".join(p[2] for p in r.parts), r.end - r.top) for r in rows]
    high = sorted(em for em, r in zip(ems, rows) for _ in range(sum(p[3] for p in r.parts)))
    usual = high[len(high) // 2]
    wide = max(r.parts[-1][1] for r in rows)
    out, last = [], None
    for em, r in zip(ems, rows):
        x0, x1, text = r.parts[0][0], r.parts[-1][1], clean_text(" ".join(p[2] for p in r.parts))
        text = re.sub(r"^[+*\u00ab\u00bb\u00a2\u00ae\u00a9\u00b0]\s+(?=\w)", "\u2022 ", text)              # what dots of lists are read as
        text = re.sub(r"^[|\\/_~]\s+", "", text)
        if not re.search(r"\w", text) or len(text) == 1 and text.isalpha():
            continue                                            # a speck, or the edge of the paper
        ratio = em / usual
        line = {"text": text, "bbox": (x0, r.top, x1, r.end), "size": 11.0 if ratio < 1.25 else round(11 * ratio / 2) * 2.0,
                "bold": any(b[0] < (x0 + x1) / 2 < b[2] and b[1] < (r.top + r.end) / 2 < b[3] for b in note["bold"])}
        before = last and last["lines"][-1]
        if before and r.top - before["bbox"][3] < (1.4 if line["bold"] else 0.65) * usual and (before["bbox"][2] > 0.8 * wide or line["bold"] and text[:1].islower()) and before["size"] == line["size"] and before["bold"] == line["bold"] \
                and not BULLET_RE.match(text) and not re.match(r"[^\W\d_]\)|\d{1,2}[.)]\s", text):
            if line["bold"]:
                before.update(text=f"{before['text']} {text}", bbox=(before["bbox"][0], before["bbox"][1], x1, r.end))
            else:
                last["lines"].append(line)
        else:
            last = {"bbox": (x0, r.top, x1, r.end), "lines": [line]}
            out.append(last)
    return out


def _is_label(text) -> bool:
    """Axis label, legend or number inside a chart, as opposed to report text that merely stands close to it."""
    return len(text) <= 40 and not CAPTION_RE.match(text) and not text.endswith((".", ";", ":"))


def _snapshot(page, rect, dpi, jpeg=False):
    data = io.BytesIO()
    page.draw(dpi=dpi, part=rect).save(data, *(("JPEG",) if jpeg else ("PNG",)), **({"quality": 88} if jpeg else {}))
    return data.getvalue(), "jpg" if jpeg else "png"


def _pictures(page, tables, texts):
    """[(bbox, bytes, ext)]. Photos are copied as they look on the page. Vector charts are only taken when a
    'Figure 3' style caption sits next to them, otherwise boxes and lines would count as pictures."""
    out, area = [], page.rect.area
    for place, wide, high in page.pictures():
        r = place.cut(page.rect)
        if r.width < 60 or r.height < 45 or r.area > 0.85 * area or any(r.cut(o[0]).area > 0.6 * r.area for o in out):
            continue   # icon, full-page scan or duplicate
        dpi = int(max(110, min(260, wide / (r.width / 72))))
        out.append((r, *_snapshot(page, r, dpi, jpeg=wide * high > 250_000)))
    captions = [pdf.Rect(*b) for b, t in texts if CAPTION_RE.match(t)]
    if captions:
        for r in page.drawings():
            r = r.cut(page.rect)
            if r.width < 120 or r.height < 80 or r.area > 0.7 * area or any(r.cut(o[0]).area > 0.3 * r.area for o in out) \
                    or any(r.cut(t[0]).area > 0.3 * r.area for t in tables):
                continue
            if any(c.x0 < r.x1 and c.x1 > r.x0 and min(abs(c.y0 - r.y1), abs(r.y0 - c.y1)) < 60 for c in captions):
                near, grown = r.wider(40, 25), r
                for b, t in texts:   # axis labels sit just outside the drawn lines
                    b = pdf.Rect(*b)
                    if _is_label(t) and b.width < 0.5 * r.width and b.cut(near).area > 0.9 * b.area:
                        grown = grown.around(b)
                out.append((grown, *_snapshot(page, grown, 200)))
    return out


def _all_of(lines: list) -> tuple:
    return min(x.box[0] for x in lines), min(x.box[1] for x in lines), max(x.box[2] for x in lines), max(x.box[3] for x in lines)


class _Hyphens:
    """Decides what a hyphen at the end of a line means: "infor-mation" was split by the program, "self-service" is
    written that way. Only documents that split words themselves have many of them."""

    def __init__(self, lines=()):
        whole = [line if not cut else line.partition(" ")[2] for cut, line in zip([False, *(x.endswith("-") for x in lines)], lines)]
        self.words = {w.lower() for line in whole for w in re.findall(r"[^\W\d_]{3,}(?!-$)\b", line)}
        ends = sum(a.endswith("-") and b[:1].islower() for a, b in zip(lines, lines[1:]))
        self.splits = ends >= 4 and ends > 0.012 * len(lines)
        self.lang = spelling.language(" ".join(lines[:300])) if ends else ""

    def join(self, a: str, b: str) -> str:
        if not (a.endswith("-") and b[:1].islower()):
            return a + " " + b
        left, right = re.search(r"\w*(?=-$)", a)[0].lower(), re.match(r"\w*", b)[0].lower()
        if left + right in self.words or self.lang and spelling.known(left + right, self.lang) and not (spelling.known(left, self.lang) and spelling.known(right, self.lang)):
            return a[:-1] + b
        return a + b if not self.splits or left[-1:].isdigit() or right in self.words else a[:-1] + b


def _over_pages(blocks: list, hyphens=_Hyphens()) -> list:
    """A sentence that runs on after a page break becomes one paragraph again, and so does a table."""
    out = []
    for b in blocks:
        last = out[-1] if out else None
        if last and b.kind == last.kind == "table" and b.page == (last.end or last.page) + 1 and max(map(len, b.rows)) == max(map(len, last.rows)) and len(b.rows[0]) >= 2:
            again = b.rows[0] == last.rows[0]                   # the head is printed on both pages
            if again or not any(c and not columns.is_number(c) for c in b.rows[0][1:]):
                last.rows, last.end = last.rows + b.rows[again:], b.page
                continue
        if last and b.kind == "paragraph" and last.kind in ("paragraph", "bullet") and last.page != b.page \
                and b.text[:1].islower() and not re.search(r"[.!?:;][\"”»)]*$", last.text):
            last.text = hyphens.join(last.text, b.text)
        else:
            out.append(b)
    return out


def read_pdf(path: Path) -> Document:
    try:
        file = pdf.open(path)
    except pdf.Locked:
        raise UserError("PDF is password protected.") from None
    except (OSError, ValueError) as e:
        raise UserError("Cannot open PDF.") from e
    with file:
        return _read(file, path)


def _read(file: pdf.Pdf, path: Path) -> Document:
    if len(file) > config.MAX_PAGES:
        raise UserError(f"PDF has more than {config.MAX_PAGES} pages.")
    pages, sizes, margin_seen = [], Counter(), Counter()
    notes = json.loads(notes_of(path).read_text("utf-8")) if notes_of(path).is_file() else {}
    for pno, page in enumerate(file, start=1):
        h = page.rect.height
        note = notes.get(str(pno - 1))
        tables = _tables(page, note)
        blocks = []
        raw = page.blocks() if note is None else []
        for b in raw:
            lines = []
            for ln in b:
                if any(_inside(ln.box, t[0]) for t in tables):
                    continue
                text = clean_text(ln.text)
                margin = ln.box[1] < 0.07 * h or ln.box[3] > 0.93 * h
                if margin:
                    margin_seen[re.sub(r"\d+", "#", text)] += 1
                sizes[ln.size] += len(text)
                lines.append({"text": text, "size": ln.size, "bold": ln.bold, "margin": margin})
            if lines:
                blocks.append({"y0": min(ln.box[1] for ln in b), "bbox": _all_of(b), "lines": lines})
        if note is not None:
            for b in _scan_blocks(page, tables, note):
                for ln in b["lines"]:
                    ln["margin"] = ln["bbox"][1] < 0.07 * h or ln["bbox"][3] > 0.93 * h
                    if ln["margin"]:
                        margin_seen[re.sub(r"\d+", "#", ln["text"])] += 1
                    sizes[ln["size"]] += len(ln["text"])
                blocks.append({"y0": b["bbox"][1], **b})
        texts = [(_all_of(b), clean_text(" ".join(ln.text for ln in b))) for b in raw]
        try:
            images = _pictures(page, tables, texts)
        except Exception:  # noqa: BLE001 - a broken image must not stop the text
            images = []
        drawn = [i[0] for i in images]
        blocks = [b for b in blocks if not (any(_inside(b["bbox"], r) for r in drawn)
                                            and all(_is_label(ln["text"]) for ln in b["lines"]))]   # chart labels
        pages.append((pno, blocks, tables, images))

    repeated = {t for t, n in margin_seen.items() if n >= max(3, 0.35 * len(pages))}
    body = sizes.most_common(1)[0][0] if sizes else 11
    head_sizes = sorted({s for s in sizes if s >= body + 1 or s >= body * 1.12}, reverse=True)

    def hlevel(size, bold, single):
        if size in head_sizes:
            return min(head_sizes.index(size) + 1, 3)
        return 3 if bold and single else 0

    hyphens = _Hyphens([l["text"] for _, blocks, _, _ in pages for b in blocks for l in b["lines"]])
    out, title = [], ""
    for pno, blocks, tables, images in pages:
        pending = sorted([(t[0][1], Block("table", rows=t[1], page=pno)) for t in tables]
                         + [(i[0][1], Block("image", image=i[1], image_ext=i[2], page=pno)) for i in images],
                         key=lambda x: x[0])

        def flush_tables(upto):
            while pending and (upto is None or pending[0][0] <= upto):
                out.append(pending.pop(0)[1])

        for blk in blocks:
            lines = [l for l in blk["lines"]
                     if not (l["margin"] and (re.sub(r"\d+", "#", l["text"]) in repeated
                                              or re.fullmatch(r"\W*\d+\W*", l["text"])))]
            if not lines:                                       # the foot of the page. Some programs write it first, and then all tables would stand before the text
                continue
            flush_tables(blk["y0"])
            cur = None  # (kind, level, text)
            for l in lines:
                lvl = hlevel(l["size"], l["bold"], len(lines) == 1 and len(l["text"]) <= 90
                             and not l["text"].endswith((".", ":", ";", ",")))
                m = BULLET_RE.match(l["text"])
                if lvl:
                    if cur and cur[0] == "heading" and cur[1] == lvl:
                        cur = ("heading", lvl, cur[2] + " " + l["text"])
                        continue
                    kind = ("heading", lvl, l["text"])
                elif m:
                    kind = ("bullet", 0, m.group(2))
                elif cur and cur[0] in ("paragraph", "bullet"):
                    cur = (cur[0], cur[1], hyphens.join(cur[2], l["text"]))
                    continue
                else:
                    kind = ("paragraph", 0, l["text"])
                if cur:
                    out.append(Block(cur[0], cur[2], cur[1], page=pno))
                cur = kind
            if cur:
                out.append(Block(cur[0], cur[2], cur[1], page=pno))
        flush_tables(None)
    out = _over_pages(out, hyphens)

    for b in out:
        if b.kind == "heading" and b.level == 1:
            title = b.text
            break
    if notes:                                                   # sizes in a scan are rough, words say more
        first = [b.text for b in out[:12] if b.kind == "heading" and b.page == out[0].page]
        title = next((t for t in first if re.search(r"report|statement|p\u0101rskat|atskait|\u043e\u0442\u0447[\u0435\u0451]\u0442|bericht", t, re.I)), "") or title
    if not title:
        title = clean_text(file.said("Title"))
        if not title or re.fullmatch(r"\W*(?:untitled|unnamed|unspecified|anonymous|new document|document)\W*\d*\W*", title, re.I):
            title = Path(path).stem                             # what programs write when nobody gave a title
    doc = Document(title=title, blocks=out, kind="pdf", n_pages=len(file))
    if all(b.kind == "image" for b in out):
        doc.warnings.append("No text layer found. Scanned PDFs need OCR first.")
    return doc
