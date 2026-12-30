"""How the pages of a PDF are laid out, close enough to write them again as a Word file: lines become paragraphs with their indents and
gaps, words that stand side by side become columns, and tables keep their widths, borders and colors. Everything is measured, no model
takes part. What a scan does not say, like the font, is left open."""
import io
import json
import re
from collections import Counter
from dataclasses import dataclass, field, replace
from pathlib import Path
from statistics import median
from typing import Optional

from .. import config, pdf
from ..content import CAPTION_RE
from ..readers import circuit, columns
from ..readers.pdf import _em, _head, _Hyphens, _is_label, notes_of
from ..util import UserError

DOTS = "\u2022\u25cf\u25aa\u25a0\u25e6\u25cb\u2023\u2043\uf0b7\uf0a7\uf0d8\uf0fc\uf076"
_MARK = re.compile(rf"[{DOTS}\u00b7*+]|[-\u2013\u2014]|\(?\d{{1,3}}(?:\.\d{{1,3}}){{0,4}}[.)]|\d{{1,2}}(?:\.\d{{1,3}}){{1,4}}|\(?[^\W\d_]\)|\(?[ivxIVX]{{1,5}}[.)]")
_LEADER = re.compile(r"^(.*?[^\s.\u2026])\s*(?:[.\u2026]\s?){4,}\s*(\d{1,4}|[ivxlc]{1,6})$")
_LISTED = re.compile(r"\(?(?:[^\W\d_]|\d{1,2})\)\s+\S|\d{1,2}(?:\.\d{1,2})*\.\s+[^\W\d_]|[-\u2013\u2014]\s+\S")      # "a) other reserves": a line of its own
_FONTS = {"arialmt": "Arial", "helvetica": "Arial", "helveticaneue": "Arial", "liberationsans": "Arial", "arimo": "Arial", "liberationsansnarrow": "Arial Narrow", "timesnewromanpsmt": "Times New Roman", "timesnewromanps": "Times New Roman", "times": "Times New Roman",
          "timesroman": "Times New Roman", "liberationserif": "Times New Roman", "tinos": "Times New Roman", "nimbusromno9l": "Times New Roman", "nimbussanl": "Arial", "carlito": "Calibri", "caladea": "Cambria", "couriernewpsmt": "Courier New",
          "couriernewps": "Courier New", "courier": "Courier New", "liberationmono": "Courier New", "cousine": "Courier New", "dejavusans": "Verdana", "gelasio": "Georgia"}
HIGH = {"Calibri": 1.22, "Arial": 1.15, "Times New Roman": 1.15, "Cambria": 1.172, "Verdana": 1.215, "Segoe UI": 1.33, "Georgia": 1.136, "Courier New": 1.133, "Tahoma": 1.207, "Arial Narrow": 1.147, "Calibri Light": 1.22, "Candara": 1.22, "Corbel": 1.22, "Constantia": 1.22, "Consolas": 1.171, "Trebuchet MS": 1.161, "Comic Sans MS": 1.394, "Palatino Linotype": 1.349, "Open Sans": 1.362, "Noto Sans": 1.362, "Roboto": 1.172}      # a line in Word, for letters of size 1
CELL = 5.4                                          # how far words stand from the side of a cell


def high(font: str) -> float:
    return HIGH.get(font, 1.2)


def family(name: str) -> str:
    """"ABCDEF+TimesNewRomanPS-BoldMT" is Times New Roman. Names that say nothing, like F1, give ""."""
    name = re.sub(r"^[A-Z]{6}\+", "", name)
    base = re.split(r"[-,]", name)[0].strip()
    key = re.sub(r"[\s_]", "", base).lower()
    if key in _FONTS:
        return _FONTS[key]
    if not re.fullmatch(r"[^\W\d_][\w ]{2,40}", base) or re.fullmatch(r"(?:cid)?font\w*|f\d+|tt\w{0,4}|unknown|symbol\w*|wingding\w*|opensymbol", key) or not re.search(r"[a-z]", base):
        return ""
    base = re.sub(r"(?:PSMT|PS|MT|Regular|Roman)$", "", base)
    return re.sub(r"(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", base).strip() if " " not in base else base


@dataclass(frozen=True)
class Look:
    size: float = 11
    bold: bool = False
    italic: bool = False
    font: str = ""
    ink: str = ""
    under: bool = False


@dataclass
class Seg:
    """Words on one line without a wide gap between them, or a picture"""
    x0: float
    x1: float
    runs: list = field(default_factory=list)        # [(text, Look)]
    picture: Optional["Picture"] = None

    text = property(lambda s: "".join(t for t, _ in s.runs))


@dataclass
class Row:
    top: float
    end: float
    base: float                                     # the line the letters stand on
    segs: list
    size: float = 11
    page: int = 0

    x0 = property(lambda s: s.segs[0].x0)
    x1 = property(lambda s: s.segs[-1].x1)
    text = property(lambda s: " ".join(x.text for x in s.segs))
    bold = property(lambda s: all(k.bold for x in s.segs for t, k in x.runs if t.strip()))


@dataclass
class Picture:
    box: tuple
    data: bytes
    ext: str
    beside: bool = False                            # words stand next to it, so it keeps its place on the page


@dataclass
class Par:
    """A paragraph. parts: [(runs, where it begins, where it ends)] of a line with wide gaps in it"""
    runs: list = field(default_factory=list)
    align: str = ""                                 # "" | center | right | justify
    left: float = 0
    first: float = 0                                # of the first line, from left
    right: float = 0
    before: float = 0
    lines: float = 1                                # the height of its lines, 1 is the usual one
    mark: str = ""                                  # "•" or "a)" in front of it
    level: int = 0                                  # of a heading
    parts: list = field(default_factory=list)
    leader: str = ""                                # the page number behind the dots of a contents page
    fill: str = ""
    rule: str = ""                                  # the color of a line below it
    dot: Optional[Look] = None                      # the look of its mark
    away: float = 1                                 # and how far below
    roof: str = ""                                  # the color of a line above it
    lift: float = 1
    new_page: bool = False
    page: int = 0
    size: float = 11
    picture: Optional[Picture] = None
    extra: list = field(default_factory=list)       # pictures beside it

    text = property(lambda s: "".join(t for t, _ in s.runs) or "\t".join("".join(t for t, _ in p[0]) for p in s.parts))


@dataclass
class Cell:
    pars: list = field(default_factory=list)        # [Par], or a Tab when a table stands beside words
    cols: int = 1
    rows: int = 1
    fill: str = ""
    sides: str = ""                                 # which have a line: "tblr"
    middle: bool = False                            # the words stand in the middle of its height
    gap: float = 0                                  # how far from its top they begin


@dataclass
class Tab:
    """A table. rows of Cell, or None where another one reaches over"""
    rows: list
    widths: list
    heights: list
    left: float = 0
    before: float = 0
    plain: bool = False                             # only there to put words side by side
    head: bool = False                              # the first row comes again on the next page
    new_page: bool = False
    page: int = 0
    ink: str = "808080"
    pad: float = CELL                               # how far words stand from the sides of its cells

    text = property(lambda s: "\n".join(" | ".join(" ".join(p.text for p in c.pars) for c in r if c) for r in s.rows))


@dataclass
class Prose:
    """Text that flows from one column into the next, like in a magazine"""
    items: list
    count: int
    gap: float
    before: float = 0
    new_page: bool = False
    page: int = 0

    text = property(lambda s: "\n".join(i.text for i in s.items))


@dataclass
class Leaf:
    """Pages of the same size and margins"""
    wide: float
    high: float
    margins: tuple                                  # left, top, right, bottom
    items: list
    header: list = field(default_factory=list)
    footer: list = field(default_factory=list)
    bare: bool = False                              # its first page has no header and no footer


@dataclass
class Layout:
    leaves: list
    look: Look                                      # of most of the text
    pages: int
    title: str = ""
    warnings: list = field(default_factory=list)
    scan: bool = False


# ── the lines of a page ──────────────────────────────────────────────────────────────────────────
def _look(x) -> Look:
    size, name, bold, _ = x.font
    low = name.lower()
    return Look(round(size * 2) / 2 or 11, bold or "black" in low or "heavy" in low, "italic" in low or "oblique" in low, family(name), x.ink)


def _runs(letters: list, below: list = ()) -> list:
    out = []
    for x in letters:
        look = out[-1][1] if out and x.text.isspace() else _look(x)
        if below and not x.text.isspace() and any(a - 1 <= (x.box[0] + x.box[2]) / 2 <= b + 1 for _, a, b in below):
            look = replace(look, under=True)
        text = " " if x.text.isspace() else "-" if x.text in "\u2010\u00ad" else x.text
        if out and out[-1][1] == look:
            out[-1][0] += text
        else:
            out.append([text, look])
    return [(t, k) for t, k in out]


def _joined(runs: list) -> list:
    out = []
    for t, k in runs:
        if out and (out[-1][1] == k or not t.strip()):
            out[-1] = (out[-1][0] + t, out[-1][1])
        else:
            out.append((t, k))
    return [(re.sub(r" {2,}", " ", t), k) for t, k in out if t]


def _stripped(runs: list) -> list:
    runs = _joined(runs)
    if runs:
        runs[0] = (runs[0][0].lstrip(), runs[0][1])
        runs[-1] = (runs[-1][0].rstrip(), runs[-1][1])
    return [r for r in runs if r[0]]


def _rows(pieces: list, number: int) -> list:
    """pieces: [(x0, x1, top, end, base, size, runs)] -> [Row] from top to bottom. What stands on one line is put together."""
    out = []
    for p in sorted(pieces, key=lambda p: (p[4], p[0])):
        row = next((r for r in reversed(out[-4:]) if abs(r[0][4] - p[4]) < 0.4 * min(r[0][5], p[5])), None)
        if row is None:
            out.append([p])
        else:
            row.append(p)
    rows = []
    for some in out:
        some.sort(key=lambda p: p[0])
        size, segs = max(p[5] for p in some), []
        for x0, x1, _, _, _, _, runs in some:
            last = segs[-1] if segs else None
            if last and x0 - last.x1 < 1.25 * size and not (len(segs) == 1 and _MARK.fullmatch(last.text.strip()) and (x0 - last.x1 > 0.5 * size or last.text.strip() in DOTS)):
                space = [] if x0 - last.x1 < 0.12 * size or last.text.endswith(" ") or runs[0][0][:1] == " " else [(" ", last.runs[-1][1])]
                last.runs, last.x1 = [*last.runs, *space, *runs], max(last.x1, x1)
            else:
                segs.append(Seg(x0, x1, list(runs)))
        for s in segs:
            s.runs = _stripped(s.runs)
        segs = [s for s in segs if s.runs]
        if segs:
            rows.append(Row(min(p[2] for p in some), max(p[3] for p in some), some[0][4], segs, size, number))
    return sorted(rows, key=lambda r: r.base)


def _pieces(blocks: list, unders: list = ()) -> list:
    """unders: [(y, left, right)] of the lines below underlined words"""
    out = []
    for line in (x for b in blocks for x in b):
        real = [x for x in line.letters if x.text.strip()]
        if not real or real[0].font[3] in (90, 270) and len(real) > 2:
            continue
        base, letters = real[0].at[1], line.letters[next(i for i, x in enumerate(line.letters) if x.text.strip()):]
        below = [u for u in unders if base - 1 < u[0] < base + 0.35 * line.size]
        parts = [letters]
        k = next((i for i, x in enumerate(letters) if not x.text.strip()), 0)      # "•  Boats": the mark is a part of its own
        rest = next((i for i in range(k, len(letters)) if letters[i].text.strip()), 0) if k else 0
        if rest and _MARK.fullmatch(mark := "".join(x.text for x in letters[:k])) and (mark in DOTS or letters[rest].box[0] - letters[k - 1].box[2] > 0.5 * line.size):
            parts = [letters[:k], letters[rest:]]
        for some in parts:
            own = [x for x in some if x.text.strip()]
            runs = _runs(some, below)
            out.append((min(x.box[0] for x in own), max(x.box[2] for x in own), line.box[1], line.box[3], base, max(line.size, 1), runs))
    return out


def _underlines(across: list, blocks: list, boxes: list) -> tuple:
    """(lines below words, all others)"""
    lines, under, rest = [x for b in blocks for x in b if x.text.strip()], [], []
    for y, a, b in across:
        if b - a < 4 or any(_in((a, y, b, y), t, 3) for t in boxes):
            continue
        words = [o for x in lines if x.box[1] < y < x.box[3] + 4 for o in x.letters if o.box and o.text.strip() and o.at[1] - 1 < y < o.at[1] + 0.35 * o.font[0]]
        found = sum(max(0, min(b, o.box[2]) - max(a, o.box[0])) for o in words)
        (under if found > 0.6 * (b - a) else rest).append((y, a, b))
    return under, [x for x in rest if x[2] - x[1] >= 6]


def _turned(blocks: list) -> list:
    """Words that run up or down the page. Word would need a text box, so they stand below instead of getting lost."""
    return [(x.text.strip(), x.box) for b in blocks for x in b if (real := [o for o in x.letters if o.text.strip()]) and real[0].font[3] in (90, 270) and len(real) > 2]


def _scanned(page, note: dict, tables: list, within: Optional[tuple] = None, scale: Optional[tuple] = None) -> list:
    """The same from the words of a scan. Their sizes differ a little although the letters are the same. within: only those of a cell,
    scale: (how high, how wide) letters usually are on the page"""
    words = [w[:5] for w in page.words() if (_in(w, within) if within else not any(_in(w, t) for t in tables))]
    rows = columns.rows_of(words)
    if not rows:
        return []
    ems = [_em(" ".join(p[2] for p in r.parts), r.end - r.top) for r in rows]
    usual = scale[0] if scale else median(em for em, r in zip(ems, rows) for _ in range(sum(p[3] for p in r.parts)))
    real = usual if 7 <= usual <= 14 else 11
    out = []
    wide = scale[1] if scale else median((p[1] - p[0]) / max(1, len(p[2])) for r in rows for p in r.parts for _ in range(p[3]))
    for em, r in zip(ems, rows):
        ratio, broad = em / usual, sum(p[1] - p[0] for p in r.parts) / max(1, sum(len(p[2]) for p in r.parts)) / wide
        normal = 0.75 < ratio < 1.25 or ratio > 1 and (broad < 1.08 or ratio < 1.6 and broad < 1.35 and within) or within and sum(len(p[2]) for p in r.parts) < 9
        size = round(real * 2) / 2 if normal else round(real * ratio)
        for x0, x1, text, _ in r.parts:
            text = re.sub(r"^[+*\u00ab\u00bb\u00a2\u00ae\u00a9\u00b0]\s+(?=\w)", "\u2022 ", text)
            if not re.search(r"\w", text) and len(text) < 3 and text not in "-\u2013\u2014" and text not in DOTS:
                continue                                        # a speck
            bold = any(b[0] < (x0 + x1) / 2 < b[2] and b[1] < (r.top + r.end) / 2 < b[3] for b in note["bold"])
            out.append((x0, x1, r.top, r.end, r.end - 0.2 * em, size, [(text, Look(size, bold))]))
    return out


def _ink(strokes: list, box: tuple) -> str:
    """The color of most straight lines in a place"""
    seen = Counter()
    for x0, y0, x1, y1, color in strokes:
        if x0 >= box[0] - 3 and x1 <= box[2] + 3 and y0 >= box[1] - 3 and y1 <= box[3] + 3:
            seen[color] += max(x1 - x0, y1 - y0)
    return seen.most_common(1)[0][0] if seen else "000000"


def _bullets(page, lines: list) -> list:
    """Dots of lists that are drawn and not written, as browsers do it"""
    out = []
    for spots, color, curved, filled, _ in page.strokes(4000):
        x0, y0, x1, y1 = min(x for x, _ in spots), min(y for _, y in spots), max(x for x, _ in spots), max(y for _, y in spots)
        if not curved or not 1.8 < x1 - x0 < 7 or abs((x1 - x0) - (y1 - y0)) > 1:
            continue
        beside = next((b for b, _ in lines if b[1] < (y0 + y1) / 2 < b[3] and 1 < b[0] - x1 < 28), None)
        if beside and not any(b[1] < (y0 + y1) / 2 < b[3] and -40 < b[2] - x0 < 1 for b, _ in lines):
            size = round((beside[3] - beside[1]) / 1.2)
            out.append((x0, x1, beside[1], beside[3], beside[3] - 0.22 * (beside[3] - beside[1]), max(size, 1), [("\u2022", Look(size))]))
    return out


def _dotted(rows: list, dots: list):
    """The dots of a contents page are not read in a scan, but their places are known. They come back between the words and the number."""
    for r in rows:
        own = [d for d in dots if r.top < d[1] < r.end + 3]
        if own and len(r.segs) > 1 and re.fullmatch(r"\d{1,4}|[ivxlc]{1,6}", r.segs[-1].text) and r.segs[-2].x1 < min(d[0] for d in own) + 12:
            words = _joined([q for k, s in enumerate(r.segs[:-1]) for q in [*([(" ", s.runs[0][1])] if k else []), *s.runs]])
            words[-1] = words[-1][0].rstrip(" ."), words[-1][1]
            r.segs = [Seg(r.segs[0].x0, r.segs[-1].x1, [*words, (" ........ ", words[-1][1]), *r.segs[-1].runs])]


def _in(b, t, pad: float = 0) -> bool:
    x, y = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
    return t[0] - pad <= x <= t[2] + pad and t[1] - pad <= y <= t[3] + pad


# ── paragraphs ───────────────────────────────────────────────────────────────────────────────────
def _marked(row: Row) -> tuple:
    """(mark, where the words behind it begin, the row without it)"""
    first = row.segs[0]
    if len(row.segs) > 1 and _MARK.fullmatch(first.text.strip()) and row.segs[1].x0 - first.x1 < 60:
        return first.text.strip(), row.segs[1].x0, replace(row, segs=row.segs[1:])
    if (m := re.match(rf"([{DOTS}])\s+(?=\S)", first.text)) and len(first.text) > m.end():             # from a scan
        left, runs = m.end(), []
        for t, k in first.runs:
            runs += [(t[left:], k)] if len(t) > left else []
            left = max(0, left - len(t))
        return m[1], first.x0 + 1.1 * row.size, replace(row, segs=[replace(first, runs=runs), *row.segs[1:]])
    return "", row.x0, row


def _place(rows: list, x0: float, x1: float, alone: bool) -> tuple:
    """(alignment, left, first line, right) of the lines of a paragraph between x0 and x1. alone: nothing else says how wide it can be"""
    wide, a, b = x1 - x0, min(r.x0 for r in rows), max(r.x1 for r in rows)
    middle = max(abs((r.x0 + r.x1) / 2 - (x0 + x1) / 2) for r in rows)
    if middle < max(2.5, 0.012 * wide) and all(r.x0 - x0 > 0.04 * wide or len(rows) > 1 and r.x0 - x0 > -1 for r in rows) and (len(rows) == 1 or len({round(r.x0) for r in rows}) > 1) and min(r.x0 - x0 for r in rows) + max(r.x0 - x0 for r in rows) > 0.08 * wide:
        return "center", 0, 0, 0
    if x1 - b < max(2.5, 0.01 * wide) and all(x1 - r.x1 < max(2.5, 0.01 * wide) for r in rows) and a - x0 > 0.2 * wide and (len(rows) == 1 or len({round(r.x0) for r in rows}) > 1):
        return "right", 0, 0, 0
    left = min((r.x0 for r in rows[1:]), default=rows[0].x0)
    full = [r for r in rows[:-1]]
    even = len(full) >= 2 and max(r.x1 for r in full) - min(r.x1 for r in full) < 2 and not alone
    right = max(0, x1 - b) if len(rows) > 2 and even and x1 - b > 0.04 * wide else 0
    return "justify" if even else "", max(0, left - x0), rows[0].x0 - left, right


def paragraphs(rows: list, x0: float, x1: float, floor: float = 0, alone: bool = False, fills: list = (), rules: list = (), hyphens=_Hyphens()) -> list:
    """[Par] of rows between x0 and x1. floor: where the thing above them ends, 0 at the top of a page."""
    out, now, i = [], None, 0

    def close():
        nonlocal now
        if now is None:
            return
        rows_, mark, words = now
        now = None
        runs = rows_[0].segs[0].runs
        for r in rows_[1:]:
            a, b = "".join(t for t, _ in runs), r.segs[0].text
            whole = hyphens.join(a[-40:], b)
            cut = len(a[-40:]) + len(b) + 1 - len(whole)        # 1: they go together without a space, 2: and without the hyphen
            if cut == 2:
                runs = [*runs[:-1], (runs[-1][0][:-1], runs[-1][1])]
            runs = [*runs, *([(" ", runs[-1][1])] if not cut else []), *r.segs[0].runs]
        align, left, first, right = _place(rows_, x0, x1, alone)
        k, n = round(rows_[0].x0), round(rows_[0].x1)
        if align in ("right", "center") and starts[k] > 1 and starts[k] > (stops[n] if align == "right" else 2):
            align, left = "", max(0, rows_[0].x0 - x0)
        if mark:
            words = rows_[1].x0 if len(rows_) > 1 and abs(rows_[1].x0 - words) < 0.8 * rows_[0].size and rows_[1].x0 > mark[1] + 3 else words
            align, left, first = "justify" if align == "justify" else "", max(0, words - x0), min(0, mark[1] - words)
        size = max(r.size for r in rows_)
        pitch = median(b.base - a.base for a, b in zip(rows_, rows_[1:])) if len(rows_) > 1 else 0
        font = Counter(k.font for t, k in runs for _ in t).most_common(1)[0][0]
        lines = min(3.0, max(0.8, round(pitch / (size * high(font)), 2))) if pitch else 0
        out.append(p := Par(_joined(runs), align, left, first, right, 0, lines, mark[0] if mark else "", page=rows_[0].page, size=size))
        p.dot = mark[2] if mark else None
        p.fill = next((c for c, b in fills if _in((rows_[0].x0, rows_[0].top, rows_[-1].x1, rows_[-1].end), b, 1)), "")
        p._wide = max(r.x1 - r.x0 for r in rows_)
        p._top, p._end, p._base, p._last, p._font = rows_[0].top, rows_[-1].end, rows_[0].base, rows_[-1].base, font

    usual, starts, stops = _pitch(rows, x1), Counter(round(_marked(r)[1]) for r in rows), Counter(round(r.x1) for r in rows)
    while i < len(rows):
        row = rows[i]
        mark, words, bare = _marked(row)
        leader = _LEADER.match(row.text) if len(row.segs) <= 2 else None
        if leader or len(bare.segs) > 1:
            close()
            pars = [s.runs for s in bare.segs]
            p = Par([], parts=[(s.runs, s.x0 - x0, s.x1 - x0) for s in bare.segs], left=max(0, words - x0), first=min(0, row.x0 - words) if mark else 0, mark=mark, page=row.page, size=row.size, lines=0)
            if leader:
                p.parts, p.leader, rest = [], leader[2], len(leader[1])
                for t, k in [r for s in pars for r in s]:
                    p.runs += [(t[:rest], k)] if rest > 0 else []
                    rest -= len(t)
            p._top, p._end, p._base, p._last, p._font = row.top, row.end, row.base, row.base, next(k.font for s in bare.segs for _, k in s.runs)
            out.append(p)
            i += 1
            continue
        if now is not None:
            last = now[0][-1]
            step, before = bare.base - last.base, now[0][-1].base - now[0][-2].base if len(now[0]) > 1 else 0
            start = now[2]
            close_by = step < 1.12 * (before or usual.get(round(bare.size)) or 1.3 * bare.size)
            same = abs(bare.size - last.size) < 0.8 and (bare.bold == last.bold or not (bare.bold or last.bold) or len(now[0]) > 1 and not bare.bold)
            middle = alone and last.x0 - x0 > 4 and abs(last.x0 - x0 - x1 + last.x1) < 4                                 # in the middle of a cell: the room on both sides counts
            room = _room(last, bare, x1 + (last.x0 - x0 if middle else 0))
            wide = last.x1 - last.x0
            central = abs((last.x0 + last.x1) / 2 - (x0 + x1) / 2) < 3 and abs((bare.x0 + bare.x1) / 2 - (x0 + x1) / 2) < 3 and last.x0 - x0 > 8 and abs(bare.x0 - last.x0) > 2
            hangs = len(now[0]) == 1 and not room and (now[1] and now[1][1] < bare.x0 < start + 0.8 * row.size or not now[1] and _LISTED.match(last.text) and 3 < bare.x0 - last.x0 < 4 * row.size)
            below = hangs or abs(bare.x0 - (start if now[1] else now[0][1].x0 if len(now[0]) > 1 else last.x0)) < 2.5 or not now[1] and len(now[0]) == 1 and bare.x0 < last.x0 and last.x0 - bare.x0 < 60 or now[1] and len(now[0]) == 1 and abs(bare.x0 - x0) < 2.5
            ends = room and (last.segs[0].text.rstrip()[-1:] in ".!?:;" or not bare.segs[0].text[:1].islower())
            if mark or re.match(r"\(?[^\W\d_]\)\s", bare.segs[0].text) or _LISTED.match(bare.segs[0].text) and (ends or room) or not re.search(r"\w", bare.text) or not re.search(r"\w", last.text) or not close_by or not same or not (below or central) or central and middle and room or central and bare.segs[0].text[:1].isupper() and last.segs[0].text.rstrip()[-1:] in ".!?" or not central and (ends or room and wide < 0.45 * (x1 - x0) and not bare.segs[0].text[:1].islower()):
                close()
        if now is None:
            now = ([bare], (mark, row.x0, row.segs[0].runs[0][1]) if mark else None, words)
        else:
            now[0].append(bare)
        i += 1
    close()
    for p in out:                                               # lines that are alone are as high as those of their neighbours
        p.lines = p.lines or min(3.0, max(1.0, round(usual.get(round(p.size), 0) / (p.size * high(p._font)), 2)))
    last = None
    for p in out:
        up = 0.8 * p.size * high(p._font)                       # Word puts the room between lines below them
        if last is not None:
            p.before = max(0, p._base - last._last - up - (last.lines - 0.8) * last.size * high(last._font))
        elif floor:
            p.before = max(0, p._base - floor - up)
        rule = next((r for r in rules if p._last - 1 < r[0] < p._end + 16 and not any(q is not p and q._base > p._base and q._top < r[0] for q in out)), None)
        if rule:
            p.rule, p.away = rule[3], max(1, min(31, rule[0] - p._last - 0.24 * p.size))
        if last is not None and last.rule:
            p.before = max(0, p.before - last.away)
        last = p
    return out


def _room(last: Row, row: Row, x1: float) -> bool:
    """Whether the first word of this row would have had room in the one above. Then that one ended there on purpose."""
    said = sum(s.x1 - s.x0 for s in last.segs) / max(1, _breadth("".join(s.text for s in last.segs)))         # how wide this font is
    return x1 - last.x1 > 1.05 * _breadth(" " + row.segs[0].text.split(" ", 1)[0]) * said


def _breadth(text: str) -> float:
    return sum(0.28 if c in " .,:;'|!()[]/-ijlftI" else 0.7 if c.isupper() else 0.54 for c in text)


def _pitch(rows: list, x1: float) -> dict:
    """The usual distance of the lines of a paragraph, for every size of letters"""
    found = {}
    for a, b in zip(rows, rows[1:]):
        if abs(a.size - b.size) < 0.6 and 0.9 * b.size < b.base - a.base < 2.4 * b.size and not _room(a, b, x1) and b.x0 < x1:
            found.setdefault(round(b.size), []).append(round(b.base - a.base, 1))
    return {k: min(x for x, n in Counter(v).items() if n >= 0.35 * Counter(v).most_common(1)[0][1]) for k, v in found.items()}


# ── tables ───────────────────────────────────────────────────────────────────────────────────────
@dataclass
class _Frame:
    """Where the lines of a table are"""
    xs: list
    ys: list
    spots: dict                                     # {(row, column): (rows it covers, columns)}
    box: tuple


def _framed(box: tuple, rows: list) -> _Frame:
    """From the cells of a table with lines"""
    lefts = sorted({c[0] for r in rows for c in r if c})
    tops = sorted({c[1] for r in rows for c in r if c})
    xs, ys = _merged([*lefts, box[2]], 3), _merged([*tops, box[3]], 3)
    at = lambda v, some: min(range(len(some)), key=lambda i: abs(some[i] - v))
    spots = {}
    for r in rows:
        for c in r:
            if c:
                i, j, k, n = at(c[1], ys), at(c[0], xs), at(c[3], ys), at(c[2], xs)
                if k > i and n > j:
                    spots[i, j] = max(spots.get((i, j), (0, 0)), (k - i, n - j))
    return _Frame(xs, ys, spots, box)


def _merged(values: list, near: float) -> list:
    out = []
    for v in sorted(values):
        if not out or v - out[-1] > near:
            out.append(v)
        else:
            out[-1] = v if v == max(values) else out[-1]
    return out


def _free(f, rules: list) -> _Frame:
    """From a table that only has white space between its columns. Lines between its rows give their exact place."""
    x0, y0, x1, y1 = f.box
    xs, ys = [x0, *f.down, x1], [y0, *f.across, y1]
    real = sorted({y for y, a, b in rules if min(b, x1) - max(a, x0) > 0.5 * (x1 - x0) and y0 - 6 < y < y1 + 6})
    ys = [min(real, key=lambda r: abs(r - y)) if real and min(abs(r - y) for r in real) < 6 else y for y in ys]
    ys[-1] = next((y for y in real if 0 < y - y1 < 6), ys[-1])
    ys = [y for i, y in enumerate(ys) if not i or y > ys[i - 1]]
    if len(ys) < len(f.rows) + 1:
        ys = [y0, *f.across, y1]
    spots = {}
    for i, spans in enumerate(f.spans):
        c = 0
        while c < len(xs) - 1:
            n = 1
            while c + n - 1 in spans and c + n < len(xs) - 1:
                n += 1
            spots[i, c] = (1, n)
            c += n
    return _Frame(xs, ys, spots, (x0, ys[0], x1, ys[-1]))


def _jointed(across: list, areas: list, words: list) -> list:
    """[_Frame] of tables whose rows only have a line below them. Every cell draws its own piece of it, so the joints are the columns."""
    ys = {}
    for y, a, b in across:
        ys.setdefault(next((k for k in ys if abs(k - y) < 1.5), y), []).append((a, b))
    rows = []
    for y in sorted(ys):
        some = sorted(set((round(a, 1), round(b, 1)) for a, b in ys[y]))
        good = [some[0]]
        for a, b in some[1:]:
            if abs(a - good[-1][1]) < 1.6:
                good.append((a, b))
            elif a > good[-1][1]:
                good = [(a, b)] if len(good) < 2 else good
        if len(good) > 1 and good[-1][1] - good[0][0] > 80:
            rows.append((y, good))
    out, run = [], []

    def close():
        nonlocal run
        if len(run) > 1:
            left, right = min(g[0][0] for _, g in run), max(g[-1][1] for _, g in run)
            above = next((b for b in areas if abs(b[3] - run[0][0]) > 8 and b[3] < run[0][0] and run[0][0] - b[3] < 60 and b[2] - b[0] > 0.8 * (right - left)), None)
            tops = [w[1] for w in words if left - 2 < w[0] < right and w[3] < run[0][0] + 2 and w[1] > (above[3] - 1 if above else run[0][0] - max(26, 1.4 * (run[1][0] - run[0][0])))]
            edges = [*([above[1], above[3]] if above else [min(tops) - 3] if tops else []), *(y for y, _ in run)]
            xs = _merged([x for _, g in run for piece in g for x in piece], 3)
            at = lambda v: min(range(len(xs)), key=lambda i: abs(xs[i] - v))
            skip = len(edges) - len(run)
            spots = {(i + skip - 1, at(a)): (1, at(b) - at(a)) for i, (_, g) in enumerate(run) if i + skip for a, b in g if at(b) > at(a)}
            if above:
                spots |= {(0, c): v for (k, c), v in spots.items() if k == 1}
            if spots and len(xs) > 2 and len(edges) > 2:
                out.append(_Frame(xs, edges, spots, (xs[0], edges[0], xs[-1], edges[-1])))
        run = []
    for y, good in rows:
        if run and (y - run[-1][0] > 90 or good[0][0] > run[-1][1][-1][1] or good[-1][1] < run[-1][1][0][0]):
            close()
        run.append((y, good))
    close()
    return [f for f in out if sum(any(_in(w, (f.xs[c], f.ys[r], f.xs[c + m], f.ys[r + n])) for w in words) for (r, c), (n, m) in f.spots.items()) >= 0.4 * len(f.spots)]


def _split_heads(page, fr: _Frame, words: list):
    """A colored head often has no lines between its columns. When its words stand over the columns, each gets its own cell."""
    for (r, c), (rows, cols) in list(fr.spots.items()):
        if cols < 2 or rows > 1:
            continue
        box = fr.xs[c], fr.ys[r], fr.xs[c + cols], fr.ys[r + rows]
        parts = [p for row in columns.rows_of([w for w in words if _in(w, box)]) for p in row.parts]
        inner = fr.xs[c + 1:c + cols]
        if len(parts) > 1 and not any(p[0] < x - 1 and p[1] > x + 1 for p in parts for x in inner) and len({sum(x <= (p[0] + p[1]) / 2 for x in inner) for p in parts}) > 1:
            del fr.spots[r, c]
            for k in range(cols):
                fr.spots[r, c + k] = (1, 1)


def _drawn(line: tuple, lines: list, near: float = 2.5) -> bool:
    """Whether most of a side (place, from, to) is really drawn"""
    at, a, b = line
    return sum(max(0, min(b, e) - max(a, s)) for v, s, e in lines if abs(v - at) < near) > 0.6 * (b - a)


def _drawn_part(x: float, down: list, box: tuple) -> bool:
    """Whether a line between two columns is there, at least beside some rows"""
    return sum(max(0, min(b, box[3]) - max(a, box[1])) for at, a, b in down if abs(at - x) < 2.5) > min(0.3 * (box[3] - box[1]), 40)


def _colored(x: float, areas: list, box: tuple) -> bool:
    """Or whether colors change there"""
    return sum(b[3] - b[1] for b in areas if min(abs(b[0] - x), abs(b[2] - x)) < 2.5 and b[1] >= box[1] - 3 and b[3] <= box[3] + 3) > 0.5 * (box[3] - box[1])


def _table(page, fr: _Frame, pieces, down: list, across: list, fills: list, number: int, ink: str = "808080") -> Tab:
    xs, ys, rows = fr.xs, fr.ys, []
    owner = {}
    for (r, c), (n, m) in sorted(fr.spots.items()):             # no place twice, and none without a cell
        n, m = min(n, len(ys) - 1 - r), min(m, len(xs) - 1 - c)
        while m > 1 and any((r, c + k) in owner for k in range(m)):
            m -= 1
        while n > 1 and any((r + k, c + q) in owner for k in range(n) for q in range(m) if (k, q) != (0, 0)):
            n -= 1
        if (r, c) not in owner:
            owner.update({(r + k, c + q): (r, c, n, m) for k in range(n) for q in range(m)})
    own = {}
    for p in pieces:
        r = max(0, sum(y <= (p[2] + p[3]) / 2 for y in ys) - 1)
        c = max(0, sum(x <= (p[0] + p[1]) / 2 for x in xs) - 1)
        r, c = min(r, len(ys) - 2), min(c, len(xs) - 2)
        own.setdefault(owner.get((r, c), (r, c, 1, 1))[:2], []).append(p)
    sides, inset = {}, []
    for r in range(len(ys) - 1):
        row = []
        for c in range(len(xs) - 1):
            i, j, n, m = owner.get((r, c), (r, c, 1, 1))
            if (i, j) != (r, c):
                row.append(None)
                continue
            box = xs[c], ys[r], xs[c + m], ys[r + n]
            lines = _rows(own.get((r, c), []), number)
            cell = Cell(cols=m, rows=n)
            cell.sides = "".join(k for k, there in (("t", _drawn((box[1], box[0], box[2]), across)), ("b", _drawn((box[3], box[0], box[2]), across)), ("l", _drawn((box[0], box[1], box[3]), down)), ("r", _drawn((box[2], box[1], box[3]), down))) if there)
            cell.fill = next((k for k, b in reversed(fills) if _in(box, b) and b[2] - b[0] > 0.7 * (box[2] - box[0]) and b[3] - b[1] > 0.6 * (box[3] - box[1])), "")
            if lines:
                gap = lines[0].top - box[1], box[3] - lines[-1].end
                cell.middle, cell.gap = min(gap) > 3 and abs(gap[0] - gap[1]) < 0.35 * max(gap) + 1.5, gap[0]
                inset.append(min(lines[0].x0 - box[0], box[2] - max(x.x1 for x in lines)))
                sides[r, c] = [(x.x0 - box[0], box[2] - x.x1) for x in lines]
            row.append((cell, box, lines))
        rows.append(row)
    pad = max(1.0, min(CELL, median(sorted(inset)[:max(1, len(inset) // 2)]))) if inset else CELL
    for row in rows:                                            # when all cells begin on the same line, they do so on purpose
        some = [(cell, lines) for cell, _, lines in (x for x in row if x) if lines]
        if len(some) > 1 and len({len(lines) for _, lines in some}) > 1 and max(q[0].base for _, q in some) - min(q[0].base for _, q in some) < 1.5:
            for cell, _ in some:
                cell.middle = False
        for cell, _ in some:
            cell.gap = 0 if cell.middle or cell.gap < 2.5 else cell.gap - 1
    usual, off = {}, {}
    for c in range(len(xs) - 1):                                # amounts all stand on the right, a full cell does not say so itself
        some = [s for (r, k), v in sides.items() if k == c and r > 0 for s in v]
        lefts, rights = [a for a, _ in some], [b for _, b in some]
        if len(some) > 1 and max(rights) - min(rights) < 2.5 and max(lefts) - min(lefts) > 4:
            usual[c], off[c] = "right", max(0, median(rights) - pad)
        elif len(some) > 1 and max(abs(a - b) for a, b in some) < 4 and min(lefts) > pad + 2:
            usual[c] = "center"
    out = []
    for r, row in enumerate(rows):
        line = []
        for c, got in enumerate(row):
            if got is None:
                line.append(None)
                continue
            cell, box, lines = got
            for q in lines:
                if len(q.segs) > 1 and not _marked(q)[0]:
                    q.segs = [Seg(q.x0, q.x1, _joined([x for k, s in enumerate(q.segs) for x in ([(" ", s.runs[0][1])] if k else []) + s.runs]))]
            cell.pars = paragraphs(lines, box[0] + pad, box[2] - pad, alone=True)
            for k, p in enumerate(cell.pars):
                a, b = min(x.x0 for x in lines) - box[0], box[2] - max(x.x1 for x in lines)
                if not p.mark and not p.parts:
                    if r and c in usual:
                        p.align, p.left, p.first, p.right = usual[c], 0, 0, off.get(c, 0) if off.get(c, 0) > 2.5 else 0
                    elif p.align == "" and a > b + 3 and b < max(pad + 3, off.get(c, 0) + pad + 2) and a > pad + 6:
                        p.align, p.left, p.first, p.right = "right", 0, 0, b - pad if b - pad > 2.5 else 0
                    elif abs(a - b) < 3 and a > pad + 3:
                        p.align, p.left, p.first = "center", 0, 0
                    if p.left < 2.5:
                        p.left = 0
                    if p._wide > box[2] - box[0] - 2 * pad - 2:         # it just fits, and must not break in Word
                        p.right = box[2] - box[0] - 2 * pad - 3 - p._wide
                if k == 0:
                    p.before = cell.gap
            line.append(cell)
        out.append(line)
    return Tab(out, [b - a for a, b in zip(xs, xs[1:])], [b - a for a, b in zip(ys, ys[1:])], xs[0], page=number, pad=round(pad, 1), ink=ink)


def _find_tables(page, note: Optional[dict], pieces: list) -> tuple:
    """([_Frame], down, across)"""
    colored = []
    if note is not None:
        lines = [tuple(x) for x in note.get("drawn", note["lines"])]
        down, across = [(x0, y0, y1) for x0, y0, x1, y1 in lines if x0 == x1], [(y0, x0, x1) for x0, y0, x1, y1 in lines if y0 == y1]
        lined = columns.boxes(lines)
    else:
        down, across = page.lines()
        raw = across
        down, across = columns._pieces(down), columns._pieces(across)
        colored = page.areas()
        lined = columns.cells(down + [(x, b[1], b[3]) for b in colored for x in (b[0], b[2])], across + [(y, b[0], b[2]) for b in colored for y in (b[1], b[3])])
    words, out = [w[:5] for w in page.words()], []
    for box, rows in lined:
        frame = _framed(box, rows)
        inside = [w for w in words if _in(w, box)]
        if not inside or (box[2] - box[0]) * (box[3] - box[1]) > 0.8 * page.rect.area and len(frame.spots) < 3 or box[3] - box[1] < 7:
            continue
        if len(frame.xs) < 3 or len(frame.ys) < 3:
            if len(frame.spots) == 1 and (note is not None or not (_drawn((box[0], box[1], box[3]), down) and _drawn((box[1], box[0], box[2]), across))):
                continue                                        # a line of words on a colored ground
        elif note is None and not any(_drawn_part(x, down, box) or _colored(x, colored, box) for x in frame.xs[1:-1]):
            continue                                            # only lines between the rows, the columns are found by their words
        else:
            full = [any(_in(w, (frame.xs[c], frame.ys[r], frame.xs[c + m], frame.ys[r + n])) for w in inside) for (r, c), (n, m) in frame.spots.items()]
            if sum(full) < 0.2 * len(full) and len(full) > 8:
                continue                                        # the bars of a chart and the lines behind them
            _split_heads(page, frame, words)
            if note is None and (head := _head(page, box, sorted({c[0] for r in rows for c in r if c}))):
                frame.spots = {(r + 1, c): v for (r, c), v in frame.spots.items()} | {(0, c): (1, 1) for c in range(len(frame.xs) - 1)}
                frame.ys, frame.box = [head[0], *frame.ys], (box[0], head[0], *box[2:])
        out.append(frame)
    if note is None:
        for f in _jointed(raw, colored, words):
            if not any(min(f.box[2], o.box[2]) - max(f.box[0], o.box[0]) > 0 and min(f.box[3], o.box[3]) - max(f.box[1], o.box[1]) > 4 for o in out):
                out.append(f)
    dots = note.get("dots", []) if note else []
    left = [w for w in words if not any(_in(w, f.box) for f in out) and not any(w[1] < y < w[3] + 3 for _, y, _ in dots)]
    bands = [] if note is not None else [(y0, y1) for x0, y0, x1, y1 in page.areas() if x1 - x0 > 100 and y1 - y0 < 60]
    for f in columns.find(left, bands=bands, rules=across):
        out.append(_free(f, across))
    return sorted(out, key=lambda f: f.box[1]), down, across


# ── pictures ─────────────────────────────────────────────────────────────────────────────────────
def _shot(page, box, dpi: int, photo: bool) -> tuple:
    data = io.BytesIO()
    page.draw(dpi=dpi, part=box).save(data, *(("JPEG",) if photo else ("PNG",)), **({"quality": 90} if photo else {}))
    return data.getvalue(), "jpg" if photo else "png"


def _pictures(page, tables: list, lines: list) -> list:
    """Photos, logos and drawn things like charts. lines: [(box, text)] of the page"""
    out, area = [], page.rect.area
    for place, wide, _high in page.pictures():
        r = place.cut(page.rect)
        if r.width < 9 or r.height < 9 or r.area > 0.85 * area or any(r.cut(o.box).area > 0.6 * r.area for o in out):
            continue                                            # a dot, or paper behind everything
        out.append(Picture(tuple(r), *_shot(page, r, int(max(150, min(300, wide / (r.width / 72)))), wide * _high > 250_000)))
    captions = [pdf.Rect(*b) for b, t in lines if CAPTION_RE.match(t)]
    bent = [spots for spots, _, curved, _, _ in page.strokes(6000) if curved or any(min(abs(a[0] - b[0]), abs(a[1] - b[1])) > 2 for a, b in zip(spots, spots[1:]))]
    for r in page.drawings():
        r = r.cut(page.rect)
        words = [(b, t) for b, t in lines if _in(b, r)]
        lively = sum(1 for s in bent if _in((*s[0], *s[-1]), r, 1))
        near = any(c.x0 < r.x1 and c.x1 > r.x0 and min(abs(c.y0 - r.y1), abs(r.y0 - c.y1)) < 60 for c in captions)
        if r.width < 14 or r.height < 14 or r.area > 0.7 * area or any(r.cut(o.box).area > 0.3 * r.area for o in out) or any(r.cut(t).area > 0.3 * r.area for t in tables) \
                or not all(_is_label(t) for _, t in words) or not (lively or near and r.width > 100) or words and not near and lively < 3:
            continue
        near_by, grown = r.wider(40, 25), r
        for b, t in lines:                                      # the labels of the axes stand beside the drawn lines
            b = pdf.Rect(*b)
            if r.width > 100 and _is_label(t) and b.width < 0.5 * r.width and b.cut(near_by).area > 0.9 * b.area and not CAPTION_RE.match(t):
                grown = grown.around(b)
        out.append(Picture(tuple(grown), *_shot(page, grown, 220, False)))
    return out


# ── a page ───────────────────────────────────────────────────────────────────────────────────────
@dataclass
class _Page:
    number: int
    rect: object
    rows: list                                      # not in tables or pictures
    tables: list                                    # [(_Frame, Tab)]
    pictures: list
    fills: list
    rules: list                                     # lines of their own: [(y, left, right, color)]
    scan: bool = False
    drawing: bool = False
    bare: bool = False                              # without the header the others have


def _blanks(rows: list, rules: list, wide: float, number: int) -> tuple:
    """Lines somebody should write on: "Signature ________". Long ones stay lines."""
    rest = []
    for y, a, b in rules:
        row = next((r for r in rows if abs(r.base - y) < 0.6 * r.size), None)
        if b - a > 0.45 * wide and (row is None or any(min(b, s.x1) - max(a, s.x0) > 2 for s in row.segs)):
            rest.append((y, a, b))
            continue
        size = row.size if row else 11
        seg = Seg(a, b, [("_" * max(3, int((b - a) / (0.5 * size))), row.segs[0].runs[0][1] if row else Look(size))])
        if row and not any(min(b, s.x1) - max(a, s.x0) > 2 for s in row.segs):
            row.segs = sorted([*row.segs, seg], key=lambda s: s.x0)
        elif row is None:
            rows.append(Row(y - size, y + 2, y, [seg], size, number))
    return sorted(rows, key=lambda r: r.base), rest


def _is_drawing(page, blocks: list) -> bool:
    """A plan: many slanted and bent lines over much of the page, and hardly any sentences. It stays a picture."""
    lines = [x for b in blocks for x in b if x.text.strip()]
    if sum(len(x.text.split()) > 7 for x in lines) > 0.15 * len(lines) or sum(len(x.text) for x in lines) > 2500:
        return False
    spots = [s[0] for s, _, curved, _, _ in page.strokes(8000) if curved or any(min(abs(a[0] - b[0]), abs(a[1] - b[1])) > 1.5 for a, b in zip(s, s[1:]))]
    return len(spots) > 40 and len({(int(8 * x / page.rect.width), int(8 * y / page.rect.height)) for x, y in spots}) >= 16


def _circuits(path: Path, words: str) -> set:
    """The pages with a circuit diagram"""
    if len(set(re.findall(r"\b(?:R|C|U|D|Q|L|IC)\d{1,3}\b", words))) < 5:
        return set()
    try:
        plan = circuit.read(path)
    except Exception:  # noqa: BLE001 - then it is read like any other page
        return set()
    return {x.number for x in plan.leaves} if plan else set()


def _read_page(page, number: int, note: Optional[dict], drawn: bool = False) -> _Page:
    blocks = page.blocks()
    if note is None and (drawn or _is_drawing(page, blocks)):
        return _Page(number, page.rect, [], [], [Picture((0, 0, page.rect.width, page.rect.height), *_shot(page, page.rect, 200, False))], [], [], drawing=True)
    frames, down, across = _find_tables(page, note, [])
    fills = [] if note is not None else page.fills()
    strokes = [] if note is not None else [(min(x for x, _ in s), min(y for _, y in s), max(x for x, _ in s), max(y for _, y in s), "%02X%02X%02X" % color) for s, color, curved, _, _ in page.strokes() if not curved]
    strokes = [x for x in strokes if min(x[2] - x[0], x[3] - x[1]) < 2.5 or x[2] - x[0] > 20 and x[3] - x[1] > 8]
    boxes = [f.box for f in frames]
    lines = [(x.box, " ".join(x.text.split())) for b in blocks for x in b if x.text.strip()]
    unders, rules = _underlines(across, blocks, boxes) if note is None else ([], [])
    pieces = _pieces(blocks, unders) + _bullets(page, lines) if note is None else _scanned(page, note, boxes)
    whole = lambda p: (p[0], p[2], p[1], p[3])
    try:
        pictures = _pictures(page, boxes, lines) if note is None else []
    except Exception:  # noqa: BLE001 - a broken picture must not stop the text
        pictures = []
    pieces = [p for p in pieces if not any(_in(whole(p), o.box) for o in pictures)]
    tables, scale = [], None
    if note is not None and (all_ := columns.rows_of([w[:5] for w in page.words()])):
        scale = (median(_em(" ".join(p[2] for p in r.parts), r.end - r.top) for r in all_ for _ in range(sum(p[3] for p in r.parts))),
                 median((p[1] - p[0]) / max(1, len(p[2])) for r in all_ for p in r.parts for _ in range(p[3])))
    for f in frames:
        if note is not None:
            own = [q for r, c in f.spots for q in _scanned(page, note, [], _spot(f, r, c), scale)]
        else:
            letters = [x for x in page.letters() if _in(x.box, f.box)]
            own = [p for r, c in f.spots for p in _pieces(pdf._together([x for x in letters if _in(x.box, _spot(f, r, c))]))]
        tables.append((f, _table(page, f, own, down, across, fills, number, _ink([x for x in strokes if min(x[2] - x[0], x[3] - x[1]) < 2.5] or strokes, f.box))))
    rows = _rows([p for p in pieces if not any(_in(whole(p), b) for b in boxes)], number)
    for text, box in _turned(blocks):
        if not any(_in(box, b) for b in boxes) and not any(_in(box, o.box) for o in pictures):
            rows.append(Row(page.rect.height - 40, page.rect.height - 30, page.rect.height - 31, [Seg(box[0], box[0] + 5 * len(text), [(text, Look(9))])], 9, number))
    if note:
        _dotted(rows, note.get("dots", []))
    rules = [x for x in rules if not any(_in((x[1], x[0], x[2], x[0]), o.box, 3) for o in pictures)]
    rows, rules = _blanks(rows, [r for r in rules if not any(abs(r[0] - y) < 2 for _, b in fills for y in (b[1], b[3]))], page.rect.width, number)
    rules = [(y, a, b, _ink(strokes, (a, y, b, y))) for y, a, b in rules]
    return _Page(number, page.rect, rows, tables, pictures, [(k, b) for k, b in fills if not any(_in(b, t) for t in boxes)], rules, note is not None)


def _spot(f: _Frame, r: int, c: int) -> tuple:
    n, m = f.spots[r, c]
    return f.xs[c], f.ys[r], f.xs[min(c + m, len(f.xs) - 1)], f.ys[min(r + n, len(f.ys) - 1)]


# ── the document ─────────────────────────────────────────────────────────────────────────────────
def _margins(pages: list) -> tuple:
    """(left, top, right, bottom) of the text on pages of one size"""
    wide, tall = pages[0].rect.width, pages[0].rect.height
    lefts = [r.x0 for p in pages for r in p.rows] + [f.box[0] for p in pages for f, _ in p.tables]
    rights = [r.x1 for p in pages for r in p.rows] + [f.box[2] for p in pages for f, _ in p.tables]
    lefts, rights = sorted(lefts or [57]), sorted(rights or [wide - 57])
    common = Counter(round(x) for x in lefts)
    left = min((x for x, n in common.items() if n >= max(2, 0.04 * len(lefts))), default=lefts[0])
    ends = Counter(round(x / 2) * 2 for x in rights)
    right = max((x for x, n in ends.items() if n >= max(2, 0.03 * len(rights))), default=rights[-1])
    lines = [r.x1 for p in pages for r in p.rows if r.x1 - r.x0 > 0.55 * wide]
    most = Counter(round(x) for x in lines).most_common(1)[0][0] if lines else 0
    if sure := (same := sum(abs(x - most) < 2 for x in lines)) >= max(6, 0.4 * len(lines)) and sum(x > most + 2 for x in lines) < 0.1 * same:
        right = most                                            # justified lines say where the text ends, wide tables stick out
    else:
        right = max(right, rights[int(0.9 * (len(rights) - 1))], *(f.box[2] for p in pages for f, _ in p.tables), *(o.box[2] for p in pages for o in p.pictures if not p.drawing))
    mirrored = wide - left                                      # most pages have the same margin on both sides
    full = [r for p in pages for r in p.rows if r.x1 > right - 9 and r.x1 - r.x0 > 0.6 * (right - left)]
    if not sure and right < mirrored and (mirrored - right < 0.14 * wide or len(full) < 4):
        right = mirrored
    tops = [min([r.top for r in p.rows] + [f.box[1] for f, _ in p.tables] + [o.box[1] for o in p.pictures], default=57) for p in pages if not p.drawing] or [36]
    lows = [max([r.end for r in p.rows] + [f.box[3] for f, _ in p.tables] + [o.box[3] for o in p.pictures], default=tall - 57) for p in pages if not p.drawing] or [tall - 36]
    top = max(14, min(tops))
    return max(10, left), top, max(10, wide - right - 1.5), max(14, min(tall - max(lows) - 8, max(40, top)))


def _repeated(pages: list) -> tuple:
    """Takes the lines off the pages that come again on top and below: ({number of the page: [Row] on top}, the same below)"""
    if len(pages) < 2:
        p = pages[0]                                            # one page: only its number is known to be one
        foot = [r for r in p.rows if r.end > 0.93 * p.rect.height and re.fullmatch(r"\W*(?:\d{1,3}|(?:page|lpp\.?|lapa|стр\.?)\s*\d{1,3}.{0,12}|\d{1,3}\.?\s*(?:lpp\.?|lapa|стр\.?))\W*", r.text, re.I)]
        p.rows = [r for r in p.rows if r not in foot]
        return {}, {p.number: [_numbered(r, p.number, 1) for r in foot]}
    found = []
    for top in (True, False):
        there = lambda p, r: not _marked(r)[0] and (r.end < 0.13 * p.rect.height if top else r.top > 0.87 * p.rect.height)
        key = lambda r: re.sub(r"\d+", "#", r.text).replace(" ", "")
        seen = Counter(k for p in pages for k in {key(r) for r in p.rows if there(p, r)})
        full = {key(r) for p in pages for r in p.rows if sum(x.x1 - x.x0 for x in r.segs) > 0.6 * p.rect.width}                         # a whole line of text is rather a sentence
        good, own = {k for k, n in seen.items() if n >= max(3 if k[:1].islower() else 2, (0.8 if k in full else 0.6 if k[:1].islower() else 0.5) * len(pages))}, {}        # a small letter: rather the rest of a sentence
        for p in pages:
            own[p.number] = [_numbered(r, p.number, len(pages)) for r in p.rows if there(p, r) and key(r) in good]
            p.rows = [r for r in p.rows if not (there(p, r) and key(r) in good)]
        found.append(own)
    pages[0].bare = not found[0][pages[0].number] and not found[1][pages[0].number] and any(found[0].values() or found[1].values())
    return tuple(found)


PAGE, PAGES = "\ue000", "\ue001"                                 # signs for the number of the page and how many there are


def _numbered(row: Row, number: int, whole: int) -> Row:
    segs, done = [], [False, False]
    for s in row.segs:
        runs = []
        for t, k in s.runs:
            if not done[0] and (m := re.search(rf"(?<![\d.,]){number}(?![\d.,]\d|\d)", t)):
                t, done[0] = t[:m.start()] + PAGE + t[m.end():], True
            if done[0] and not done[1] and (m := re.search(rf"(?<=[/\s]){whole}(?!\d)", t)):
                t, done[1] = t[:m.start()] + PAGES + t[m.end():], True
            runs.append((t, k))
        segs.append(replace(s, runs=runs))
    return replace(row, segs=segs)


def _spans(rows: list) -> list:
    """[(from, to)] of the columns the words stand in"""
    out = []
    for a, b in sorted((s.x0, s.x1) for r in rows for s in r.segs):
        if out and a <= out[-1][1] + 0.9 * rows[0].size:
            out[-1] = out[-1][0], max(out[-1][1], b)
        else:
            out.append((a, b))
    return out


def _is_prose(rows: list) -> bool:
    """Whether the columns are text to read from top to bottom, and not addresses or signatures"""
    spans = _spans(rows)
    wide = [b - a for a, b in spans]
    if len(rows) < 10 or not 2 <= len(spans) <= 4 or max(wide) > 1.25 * min(wide) or min(wide) < 100:
        return False
    segs = [s for r in rows for s in r.segs]
    full = [sum(s.x1 - s.x0 > 0.8 * (b - a) for s in segs if a - 1 <= s.x0 and s.x1 <= b + 1) for a, b in spans]
    return min(full) > 3 and sum(full) > 0.5 * len(segs)


def _side_by_side(rows: list, start: int) -> int:
    """How many rows from here on are columns beside each other: 0 when they are not. A gap has to run down all of them."""
    n = _run(rows, start, 5)
    return n if n and _is_prose(rows[start:start + n]) else _run(rows, start, 2.1)


def _run(rows: list, start: int, near: float) -> int:
    spans, k, both, last = [], start, 0, None
    while k < len(rows):
        r = rows[k]
        if last is not None and r.base - last.base > near * max(r.size, last.size) or _LEADER.match(r.text):
            break
        now = sorted([*spans, *((s.x0, s.x1) for s in _marked(r)[2].segs), *([(r.x0, r.x0 + 1)] if _marked(r)[0] else [])])
        merged = []
        for a, b in now:
            if merged and a <= merged[-1][1] + 0.9 * r.size:
                merged[-1] = merged[-1][0], max(merged[-1][1], b)
            else:
                merged.append((a, b))
        if len(merged) < 2 and k > start:
            break
        spans, last = merged, r
        both += len(_marked(r)[2].segs) > 1
        k += 1
    return k - start if both and k - start >= 3 else 0


def _sized(row: Row) -> Row:
    """A row of which only a part is left: how high that part is"""
    size = max((k.size for s in row.segs for t, k in s.runs if t.strip()), default=row.size)
    return replace(row, size=size, top=max(row.top, row.base - 0.95 * size), end=min(row.end, row.base + 0.27 * size)) if size < row.size else row


def _columns_of(rows: list, x0: float, x1: float, number: int, hyphens) -> Tab:
    """Columns as a table without lines"""
    spans = _spans(rows)
    edges = [min(x0, spans[0][0]), *(b[0] - 1 for a, b in zip(spans, spans[1:])), max(x1, spans[-1][1])]
    top, cells = rows[0].top, []
    for a, b in zip(edges, edges[1:]):
        own = [_sized(replace(r, segs=some)) for r in rows if (some := [s for s in r.segs if a - 0.5 <= (s.x0 + s.x1) / 2 < b])]
        edge = max((r.x1 for r in own), default=b)
        end = min(b, max(edge + 2, a + 0.5 * (b - a))) if b != edges[-1] else b
        pars = paragraphs(own, a, end, hyphens=hyphens)
        for p in pars:
            p.right += b - end if len(p.text) > 30 else 0
        if pars and own[0].top - top > 3:
            pars[0].before = own[0].top - top
        cells.append(Cell(pars))
    if _is_prose(rows):
        pars, gap = [], sum(b[0] - a[1] for a, b in zip(spans, spans[1:])) / (len(spans) - 1)
        for c in cells:
            for p in c.pars:
                p.right, p.left = 0, p.left if p.left > 2.5 else 0
            if pars and c.pars and _goes_on(pars[-1], c.pars[0]):
                _join(pars[-1], c.pars[0], hyphens)
                c.pars = c.pars[1:]
            pars += c.pars
        return Prose(pars, len(cells), gap, page=number)
    return Tab([cells], [b - a for a, b in zip(edges, edges[1:])], [0], edges[0], plain=True, page=number)


def _goes_on(last, first) -> bool:
    """Whether a sentence runs on after a page or a column has ended"""
    return isinstance(last, Par) and isinstance(first, Par) and bool(last.runs and first.runs) and not first.mark and first.text[:1].islower() and abs(first.size - last.size) < 0.6 and not re.search(r"[.!?:;][\"\u201d\u00bb)]*$", last.text)


def _join(last: Par, first: Par, hyphens):
    whole = hyphens.join(last.text[-40:], first.text)
    cut = len(last.text[-40:]) + len(first.text) + 1 - len(whole)
    if cut == 2:
        last.runs[-1] = last.runs[-1][0][:-1], last.runs[-1][1]
    last.runs = _joined([*last.runs, *([(" ", last.runs[-1][1])] if not cut else []), *first.runs])
    last.extra += first.extra


def _besides(p: _Page, x0: float, x1: float, hyphens) -> tuple:
    """(rows, tables) of a page, with the words beside a table in a table around both"""
    rows, tables = list(p.rows), []
    for f, t in p.tables:
        own = [r for r in rows if f.box[1] - 3 < r.base < f.box[3] + 3]
        left, right = all(r.x1 < f.box[0] + 1 for r in own), all(r.x0 > f.box[2] - 1 for r in own)
        if not own or not (left or right) or any(o is not f and min(o.box[3], f.box[3]) - max(o.box[1], f.box[1]) > 3 for o, _ in p.tables):
            tables.append((f, t))
            continue
        rows = [r for r in rows if r not in own]
        top, cut = min(f.box[1], own[0].top), (max(r.x1 for r in own) + f.box[0]) / 2 if left else (f.box[2] + min(r.x0 for r in own)) / 2
        cut = max(cut, f.box[2] + 1) if right else cut
        a, b = (x0, cut) if left else (cut, x1)
        words = Cell(paragraphs(own, a, b, hyphens=hyphens))
        words.pars[0].before = max(0, own[0].top - top)
        start = min(x0, f.box[0]) if right else cut
        t.left, t.before = f.box[0] - start, max(0, f.box[1] - top)
        end = max(x1, f.box[2])
        whole = Tab([[words, Cell([t])]], [cut - x0, end - cut], [0], x0, plain=True, page=p.number) if left else Tab([[Cell([t]), words]], [cut - start, end - cut], [0], start, plain=True, page=p.number)
        low = max(f.box[3], own[-1].end)
        tables.append((replace(f, box=(min(f.box[0], x0), top, end, low), xs=[whole.left]), whole))
    return rows, tables


def _items(p: _Page, area: tuple, hyphens) -> list:
    """Everything of a page in its order, as Par and Tab"""
    x0, x1 = area[0], p.rect.width - area[2]
    out, floor, bucket = [], 0, []
    beside, alone = [], []
    for o in p.pictures:
        rows = [r for r in p.rows if min(r.end, o.box[3]) - max(r.top, o.box[1]) > 0.5 * (r.end - r.top)]
        o.beside = p.drawing or bool(rows) or any(min(f.box[3], o.box[3]) - max(f.box[1], o.box[1]) > 4 for f, _ in p.tables)
        (beside if o.beside else alone).append(o)
    rows, tables = _besides(p, x0, x1, hyphens)
    begins = lambda f: f.box[1] + max(1, min(10, 0.45 * (f.box[3] - f.box[1]) / max(1, len(f.ys) - 1)))        # the box of a table without lines is a little higher than its words
    things = sorted([(r.base - 0.35 * r.size, 0, r) for r in rows] + [(begins(f), 1, (f, t)) for f, t in tables] + [(o.box[1] + 1, 2, o) for o in alone], key=lambda x: (x[0], x[1]))

    def flush():
        nonlocal bucket, floor
        rows, bucket, i, plain = bucket, [], 0, []

        def text():
            nonlocal plain, floor
            if plain:
                got = paragraphs(plain, x0, x1, floor, fills=p.fills, rules=p.rules, hyphens=hyphens)
                out.extend(got)
                floor = plain[-1].end
                plain = []
        while i < len(rows):
            n = _side_by_side(rows, i) if len(_marked(rows[i])[2].segs) > 1 or i + 1 < len(rows) and len(_marked(rows[i + 1])[2].segs) > 1 and rows[i + 1].base - rows[i].base < 2.1 * rows[i].size else 0
            if n:
                text()
                some = rows[i:i + n]
                tab = _columns_of(some, x0, x1, p.number, hyphens)
                tab.before = max(0, some[0].top - floor) if floor else 0
                out.append(tab)
                floor = some[-1].end
                i += n
            else:
                plain.append(rows[i])
                i += 1
        text()
    for _, kind, x in things:
        if kind == 0:
            bucket.append(x)
            continue
        flush()
        if kind == 1:
            f, t = x
            t.before = max(0, f.box[1] - floor) if floor else 0
            out.append(t)
            floor = f.box[3]
        else:
            a, b = x.box[0] - x0, x1 - x.box[2]
            align = "center" if abs(a - b) < 6 and a > 6 else "right" if b < 6 < a else ""
            par = Par([], align, max(0, a) if not align else 0, before=max(0, x.box[1] - floor) if floor else 0, page=p.number, picture=x)
            out.append(par)
            floor = x.box[3]
    flush()
    if beside:
        host = next((i for i in out if isinstance(i, Par)), None)
        if host is None:
            out.insert(0, host := Par([("", Look(2))], page=p.number, size=2, new_page=p.drawing))
        host.extra += beside
    return out


def _headings(items: list, body: Look, sizes: list):
    """Lines in larger letters, or short bold ones, are headings. sizes: of all larger letters, the largest first"""
    pars = [p for p in items if isinstance(p, Par) and p.runs and not p.leader]
    for p in pars:
        text = p.text.strip()
        bold = all(k.bold for t, k in p.runs if t.strip())
        if len(text) > 200 or not re.search(r"[^\W\d_]{2}", text) or p.mark and p.mark in DOTS:
            continue
        if p.size in sizes:
            p.level = min(sizes.index(p.size) + 1, 3)
        elif bold and not body.bold and len(text) <= 90 and not text.endswith((".", ":", ";", ",")):
            p.level = min(len(sizes) + 1, 4)


def _lower(p: _Page, area: tuple) -> float:
    """How much further down than usual the page begins, like a title page"""
    tops = [r.top for r in p.rows] + [f.box[1] for f, _ in p.tables] + [o.box[1] for o in p.pictures if not o.beside]
    return gap if tops and (gap := min(tops) - area[1]) > 9 else 0


def _over_pages(pages: list, area: tuple, tall: float, hyphens) -> list:
    """The items of all pages in one row. A sentence or a table that goes on is put together, a page that ends early begins a new one."""
    out = []
    for i, (p, items) in enumerate(pages):
        if not items:
            continue
        last, first = out[-1] if out else None, items[0]
        if last is not None:
            before = pages[i - 1][0]
            end = max([r.end for r in before.rows] + [f.box[3] for f, _ in before.tables] + [o.box[3] for o in before.pictures], default=0)
            if isinstance(last, Tab) and isinstance(first, Tab) and not last.plain and not first.plain and len(last.widths) == len(first.widths) and all(abs(a - b) < 6 for a, b in zip(last.widths, first.widths)):
                words = lambda t: [" ".join(p.text for p in c.pars) if c else "" for c in t.rows[0]]
                again = words(last) == words(first)
                if again or not any(c and not columns.is_number(c) for c in words(first)[1:]):
                    last.rows, last.heights, last.head = last.rows + first.rows[again:], last.heights + first.heights[again:], last.head or again
                    items = items[1:]
                    out += items
                    continue
            if _goes_on(last, first):
                _join(last, first, hyphens)
                out += items[1:]
                continue
            if isinstance(last, Prose) and isinstance(first, Prose) and last.count == first.count and end > tall - area[3] - 0.12 * tall:
                if _goes_on(last.items[-1], first.items[0]):
                    _join(last.items[-1], first.items[0], hyphens)
                    first.items = first.items[1:]
                last.items += first.items
                out += items[1:]
                continue
            first.new_page = p.drawing or before.drawing or end < tall - area[3] - 0.12 * tall or isinstance(first, Par) and first.level > 0 and end < tall - area[3] - 0.02 * tall or isinstance(first, Tab) and end < tall - area[3] - 0.06 * tall
            first.before = _lower(p, area) if first.new_page else 0
        elif not p.drawing:
            first.before = _lower(p, area)
        out += items
    return out


def read(path: Path, say=lambda share: None, stopped=lambda: False) -> Layout:
    try:
        file = pdf.open(path)
    except pdf.Locked:
        raise UserError("PDF is password protected.") from None
    except (OSError, ValueError) as e:
        raise UserError("Cannot open PDF.") from e
    notes = json.loads(notes_of(path).read_text("utf-8")) if notes_of(path).is_file() else {}
    with file:
        if len(file) > config.MAX_PAGES:
            raise UserError(f"PDF has more than {config.MAX_PAGES} pages.")
        plans = set() if notes else _circuits(path, " ".join(page.text() for page in file) if len(file) < 40 else "")
        pages = []
        for n, page in enumerate(file, 1):
            if stopped():
                raise UserError("Stopped")
            say(n / len(file))
            pages.append(_read_page(page, n, notes.get(str(n - 1)), n in plans))
        title = " ".join(file.said("Title").split())
    looks = Counter()
    for p in pages:
        for r in p.rows:
            for s in r.segs:
                for t, k in s.runs:
                    looks[replace(k, under=False, bold=False, italic=False, ink="")] += len(t)
        for _, t in p.tables:
            for c in (c for row in t.rows for c in row if c):
                for q in c.pars:
                    for t_, k in q.runs:
                        looks[replace(k, under=False, bold=False, italic=False, ink="")] += 0.4 * len(t_)
    body = looks.most_common(1)[0][0] if looks else Look()
    body = replace(body, font=body.font or next((k.font for k, _ in looks.most_common() if k.font), ""))
    hyphens = _Hyphens([s.text for p in pages for r in p.rows for s in r.segs])
    header, footer = _repeated(pages)
    groups = []
    for p in pages:
        size = round(p.rect.width), round(p.rect.height)
        if groups and groups[-1][0] == size:
            groups[-1][1].append(p)
        else:
            groups.append((size, [p]))
    sizes = sorted({r.size for p in pages for r in p.rows if (r.size >= body.size + 1 or r.size >= 1.12 * body.size) and re.search(r"[^\W\d_]{2}", r.text)}, reverse=True)
    leaves = []
    for (wide, tall), some in groups:
        area = _margins(some)
        made = [(p, _items(p, area, hyphens)) for p in some]
        _headings([q for _, own in made for i in own for q in (i.items if isinstance(i, Prose) else [i])], body, sizes)
        items = _over_pages(made, area, tall, hyphens)
        for i in items:
            if isinstance(i, Tab):
                i.left -= area[0]
        leaf = Leaf(wide, tall, area, items, bare=some[0] is pages[0] and pages[0].bare)
        rows = [max((side.get(p.number, []) for p in some), key=len) for side in (header, footer)]
        leaf.header, leaf.footer = ([_line(r, area, wide) for r in x] for x in rows)
        _edge_lines(leaf, rows, some)
        leaf._spots = tuple([r.base for r in x] for x in rows)
        leaves.append(leaf)
    drawn = [p.number for p in pages if p.drawing]
    empty = not any(i.text.strip() for leaf in leaves for i in leaf.items)
    return Layout(leaves, body, len(pages), title, ["Drawings stay pictures: page " + ", ".join(map(str, drawn[:12])) + "."] if drawn else ["No text was found on the pages. Only pictures are in the Word file."] if empty else [], any(p.scan for p in pages))


def _edge_lines(leaf: Leaf, rows: list, pages: list):
    """The line below the header and the one above the footer, when most pages have it"""
    for n, own in enumerate(rows):
        if not own:
            continue
        near = own[-1].base if n == 0 else own[0].base - 0.8 * own[0].size
        far = lambda y: y - near if n == 0 else near - y
        found = [r for p in pages for r in p.rules if 0 < far(r[0]) < 34 and r[2] - r[1] > 0.4 * leaf.wide]
        if len(found) < 0.5 * len(pages) or not found:
            continue
        y, color = median(r[0] for r in found), found[0][3]
        if n == 0:                                              # it must not push the text down
            leaf.header[-1].rule, leaf.header[-1].away = color, max(1, min(31, far(y) - 0.24 * own[-1].size, leaf.margins[1] - near - 0.24 * own[-1].size - 1))
        else:
            leaf.footer[0].roof, leaf.footer[0].lift = color, max(1, min(31, far(y) - 0.15 * own[0].size))


def _line(row: Row, area: tuple, wide: float) -> Par:
    x0, x1 = area[0], wide - area[2]
    if len(row.segs) > 1:
        return Par([], parts=[(s.runs, s.x0 - x0, s.x1 - x0) for s in row.segs], size=row.size)
    align, left, first, _ = _place([row], x0, x1, False)
    return Par(row.segs[0].runs, align, left, first, size=row.size)
