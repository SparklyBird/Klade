"""Tables without lines between their columns. Many reports set them with white space only, and scans always do. The columns
are where words stand below each other, with a gap that runs down all rows."""
import re
from dataclasses import dataclass, field
from statistics import median

_NUMBER = re.compile(r"[-+\u2212(]?\s?[€$£]?\s?\d[\d\s.,'\u00a0\u202f]*\)?\s?[%€$£]?|[-\u2013\u2014]|\d{1,2}[./]\d{1,2}[./]\d{2,4}\.?|EUR|USD|GBP|%")


_DOTS = set("•●▪■◦○‣⁃\uf0b7\uf0a7\uf0d8\uf0fc\uf076")             # of lists. What stands behind one belongs to it
_HEAD = re.compile(r"(?:19|20)\d\d(?:[./-]\d{1,2}[./-]\d{1,2})?\.?|\d{1,2}[./]\d{1,2}[./]\d{2,4}\.?|\D*")          # what the head of a table says: words, years and dates
_YEAR = re.compile(r"(?:19|20)\d\d\.?|\d{1,2}[./]\d{1,2}[./]\d{2,4}\.?|EUR|USD|GBP|%")
_TITLE = re.compile(r"\d{1,2}[.)]\s+[^\W\d_]")              # "9. Taxes"


@dataclass
class Row:
    top: float
    end: float
    parts: list = field(default_factory=list)   # [x0, x1, text, number of words]


@dataclass
class Found:
    box: tuple                                  # x0, y0, x1, y1
    down: list                                  # x of the lines between columns
    across: list                                # y of the lines between rows, without the first and the last
    rows: list = field(default_factory=list)    # texts
    spans: list = field(default_factory=list)   # for every row: which of the lines in "down" a text runs across


def rows_of(words: list, walls: list = ()) -> list:
    """words: [(x0, y0, x1, y1, text)]. walls: x of real lines, (x, y0, y1), which always divide."""
    if not words:
        return []
    high = median(w[3] - w[1] for w in words)
    out = []
    for w in sorted(words, key=lambda w: (w[1] + w[3]) / 2):
        mid = (w[1] + w[3]) / 2
        if out and mid < out[-1][1] and mid - out[-1][2] < 0.55 * high:
            out[-1][0].append(w)
            out[-1][1] = max(out[-1][1], w[3])
        else:
            out.append([[w], w[3], mid])
    rows = []
    for found, _, _ in out:
        found.sort(key=lambda w: w[0])
        row = Row(min(w[1] for w in found), max(w[3] for w in found))
        for w in found:
            last = row.parts[-1] if row.parts else None
            gap = w[0] - last[1] if last else 0
            wall = last and gap > 0 and any(last[1] - 1 <= x <= w[0] + 1 and a <= (w[1] + w[3]) / 2 <= b for x, a, b in walls)
            if last and (gap < 1.0 * high and not wall or gap < 5 * high and last[2] in _DOTS):
                last[1], last[2], last[3] = max(last[1], w[2]), f"{last[2]} {w[4]}", last[3] + 1
            else:
                row.parts.append([w[0], w[2], w[4], 1])
        rows.append(row)
    return rows


def find(words: list, walls: list = (), bands: list = (), strict: bool = True, rules: list = ()) -> list:
    """All such tables of a page. bands: (y0, y1) of colored rows, whose lines belong together. strict: only tables with numbers.
    rules: [(y, left, right)], the lines between rows. Where they are, two rows without numbers are a table too."""
    if not words:
        return []
    high = median(w[3] - w[1] for w in words)
    rules = [x for x in _pieces(rules) if x[2] - x[1] > 60]
    out, run = [], []
    for row in [*rows_of(words, walls), None]:
        if run and (row is None or row.top - run[-1].end > 2.2 * high):
            out += _table(run, high, bands, strict, rules)
            run = []
        if row is not None:
            run.append(row)
    return out


def is_number(text: str) -> bool:
    """Also a date, a dash for \"nothing\" or the unit in the head of a column."""
    return bool(_NUMBER.fullmatch(text.strip()))


def _table(run: list, high: float, bands: list, strict: bool, rules: list) -> list:
    """The parts of a run of rows that are a table. Sentences above and below it do not belong to it."""
    out, i = [], 0
    while i < len(run):
        if len(run[i].parts) < 2:
            i += 1
            continue
        while i and not (out and run[i - 1].top < out[-1].box[3]) and any(a <= run[i - 1].top and run[i].end <= b for a, b in bands):
            i -= 1                                              # "Hours" above "in service", in a colored head
        last, k, gaps = i, i, []
        while k + 1 < len(run):
            k += 1
            row, gap = run[k], run[k].top - run[k - 1].end
            if len(row.parts) >= 2:
                last = k
            elif k - last > 3 or row.parts[0][3] > 14:          # a paragraph
                break
            elif len(gaps) >= 2 and gap > max(0.5 * high, 1.6 * median(gaps)) and (row.parts[0][3] >= 5 or _TITLE.match(row.parts[0][2])):
                break                                           # what stands between two tables
            gaps.append(gap)
        rows = run[i:last + 1]
        start = min(p[0] for r in rows if len(r.parts) >= 2 for p in r.parts)
        rows = [r for r in rows if len(r.parts) >= 2 or r.parts[0][1] > start - high]                       # a title beside the table
        left, right = min(p[0] for r in rows for p in r.parts), max(p[1] for r in rows for p in r.parts)
        ys = [y for y, a, b in rules if rows[0].top - high < y < rows[-1].end + high and min(b, right) - max(a, left) > 0.8 * (right - left)]
        between = [[r for r in rows if a <= (r.top + r.end) / 2 <= b] for a, b in zip(ys, ys[1:])]
        own = [(a, b) for (a, b), some in zip(zip(ys, ys[1:]), between) if 1 <= len(some) <= 4] if len(ys) > 2 and median(map(len, between)) <= 2 else []
        lined = len(ys) > 1 and any(rows[0].end - 0.3 * high < y < rows[-1].top + 0.3 * high for y in ys)
        head = [r for r in rows if ys and r.end < ys[0] + 0.3 * high]
        if 2 <= len(head) <= 4 and all(_HEAD.fullmatch(p[2]) for r in head for p in r.parts):
            own.append((head[0].top, ys[0]))                    # a head of several lines, with a line below it
        found = _columns(rows, high, [*bands, *own], strict and not lined and not _labels(rows, high), 2 if lined or _pair(rows) else 3)
        if found:
            out.append(found)
        i = last + 1
    return out


def _pair(rows: list) -> bool:
    """Two rows are enough when there are only numbers behind the first column, and they stand exactly below each other."""
    if len(rows) != 2:
        return False
    few, many = sorted((r.parts for r in rows), key=len)
    return len(many) >= 3 and len(few) >= 2 and all(is_number(p[2]) for p in [*few[1:], *many[1:]]) and all(any(p[0] < q[1] and q[0] < p[1] for q in many[1:]) for p in few[len(few) - len(many) + 1 or 1:])


def _labels(rows: list, high: float) -> bool:
    """A short name on the left and what it is on the right, both exactly below each other: "Address   Pier street 1"."""
    two = [r.parts for r in rows if len(r.parts) == 2]
    if len(two) < 4 or len(two) < 0.6 * len(rows) or sum(p[0][3] for p in two) > 4 * len(two) or sum(p[1][3] for p in two) > 7 * len(two):
        return False
    if sum(not p[0][2][:1].islower() for p in two) < 0.8 * len(two):                    # two columns of prose go on in small letters
        return False
    return all(max(xs) - min(xs) < 0.4 * high for xs in ([p[0][0] for p in two], [p[1][0] for p in two]))


def _columns(rows: list, high: float, bands: list, strict: bool, least: int = 3):
    many = [r for r in rows if len(r.parts) >= 2]
    if all(_YEAR.fullmatch(p[2]) for r in many for p in r.parts) or len(many) < least or len(many) < 0.4 * len(rows):
        return None
    if strict and sum(any(is_number(p[2]) for p in r.parts[1:]) for r in many) < 0.6 * len(many):
        return None
    if sum(p[3] > 9 for r in many for p in r.parts[1:]) > 0.2 * len(many):          # two columns of prose
        return None
    edges = sorted([(p[0], 1) for r in many for p in r.parts] + [(p[1], -1) for r in many for p in r.parts])
    allowed, depth, gaps, free = 0.12 * len(many) if len(many) >= 8 else 0, 0, [], None
    for x, step in edges:
        before, depth = depth, depth + step
        if before > allowed >= depth:
            free = x
        elif before <= allowed < depth and free is not None:
            if x - free > 0.5 * high:
                gaps.append((free, x))
            free = None
    if not gaps:
        return None
    x0, x1 = min(p[0] for r in rows for p in r.parts), max(p[1] for r in rows for p in r.parts)
    down = [(a + b) / 2 for a, b in gaps]

    def cell(row, c):
        left, right = ([x0 - 1] + down)[c], (down + [x1 + 1])[c]
        return " ".join(p[2] for p in row.parts if left <= (p[0] + p[1]) / 2 < right)
    c = 0
    while c <= len(down) and down:                              # a column with hardly anything in it belongs to its neighbour
        if sum(bool(cell(r, c)) for r in many) < max(2, 0.12 * len(many)):
            left = c > 0 and (c == len(down) or not any(cell(r, c - 1) and cell(r, c) for r in rows))           # the head of a column can stand a little beside it
            del down[c - 1 if left else c]
            c = 0
        else:
            c += 1
    for c in range(len(down) - 1, -1, -1):                      # a head in the middle and numbers on the right are one column
        if not any(cell(r, c) and cell(r, c + 1) for r in rows):
            del down[c]
    if not down:
        return None
    groups = []                                                 # rows that are one row of the table
    for r in rows:
        band = next((b for b in bands if b[0] - 2 <= (r.top + r.end) / 2 <= b[1] + 2), None)
        first, more = cell(r, 0), any(cell(r, c) for c in range(1, len(down) + 1))
        above = groups[-1] if groups else None
        if above and (band and above["band"] == band or r.top < above["rows"][-1].end - 0.35 * high):              # or a number in the middle of two lines
            above["rows"].append(r)
        elif above and first[:1].islower() and first[1:2] != ")" and not above["band"] and r.top - above["rows"][-1].end < 0.9 * high and (not more or not above["more"]):
            above["rows"].append(r)                             # a long name in two lines
            above["more"] |= more
        else:
            groups.append({"rows": [r], "band": band, "more": more})
    tops, ends = [min(r.top for r in g["rows"]) for g in groups], [max(r.end for r in g["rows"]) for g in groups]
    pad = 0.25 * high
    out = Found((x0 - pad, tops[0] - pad, x1 + pad, ends[-1] + pad), down, [(a + b) / 2 for a, b in zip(ends, tops[1:])])
    for g in groups:
        out.rows.append([" ".join(t for r in g["rows"] if (t := cell(r, c))) for c in range(len(down) + 1)])
        out.spans.append([k for k, x in enumerate(down) if any(p[0] < x - 0.2 * high and p[1] > x + 0.2 * high for r in g["rows"] for p in r.parts)])
    return out


# ── tables with lines ────────────────────────────────────────────────────────────────────────────
def together(lines: list) -> list:
    """Groups of lines (x0, y0, x1, y1) that hang together: one for every table."""
    left, out = [x for x in lines if x[1] == x[3]], []
    tall = [x for x in lines if x[0] == x[2]]
    while left:
        group, new = [], [left.pop(0)]
        while new:
            group += new
            rest = [x for x in tall + left if x not in group]
            new = [x for x in rest if any(_cross(x, y) for y in new)]
        left = [x for x in left if x not in group]
        out.append(group)
    return out


def _cross(a: tuple, b: tuple) -> bool:
    if (a[0] == a[2]) == (b[0] == b[2]):
        return False
    h, v = (a, b) if a[1] == a[3] else (b, a)
    return h[0] - 1.5 <= v[0] <= h[2] + 1.5 and v[1] - 1.5 <= h[1] <= v[3] + 1.5


def boxes(lines: list) -> list:
    """[(box, rows)]: every table with a box for each cell, or None where the cell beside it reaches over."""
    out = []
    for group in together(lines):
        flat, tall = [x for x in group if x[1] == x[3]], [x for x in group if x[0] == x[2]]
        xs, ys = _places([x[0] for x in tall]), _places([x[1] for x in flat])
        if len(xs) < 3 or len(ys) < 3:
            continue
        rows = []
        for top, end in zip(ys, ys[1:]):
            mid, row, start = (top + end) / 2, [], 0
            for c in range(1, len(xs)):
                if c == len(xs) - 1 or any(abs(v[0] - xs[c]) < 2.5 and v[1] <= mid <= v[3] for v in tall):
                    row += [(xs[start], top, xs[c], end)] + [None] * (c - start - 1)
                    start = c
            rows.append(row)
        out.append(((xs[0], ys[0], xs[-1], ys[-1]), rows))
    return out


def cells(down: list, across: list, near: float = 2.0) -> list:
    """[(box, rows)] from the lines of a printed page, [(x, top, bottom)] and [(y, left, right)]. A cell is where four lines meet
    in four corners, so bars of a chart make no table. None stands where no cell of a row begins."""
    down, across = _pieces(down), _pieces(across)
    xs, ys = sorted({x for x, _, _ in down}), sorted({y for y, _, _ in across})
    if len(xs) < 2 or len(ys) < 2 or len(xs) * len(ys) > 20_000:
        return []
    tall = {x: [(a, b) for v, a, b in down if v == x] for x in xs}
    flat = {y: [(a, b) for v, a, b in across if v == y] for y in ys}

    def runs(some, a, b):
        return any(s <= a + near and b - near <= e for s, e in some)
    corner = {(x, y) for x in xs for y in ys if runs(tall[x], y, y) and runs(flat[y], x, x)}
    found = []
    for i, x0 in enumerate(xs):
        for j, y0 in enumerate(ys):
            if (x0, y0) not in corner:
                continue
            right = [x for x in xs[i + 1:] if (x, y0) in corner and runs(flat[y0], x0, x)]
            low = [y for y in ys[j + 1:] if (x0, y) in corner and runs(tall[x0], y0, y)]
            box = next(((x0, y0, x1, y1) for y1 in low for x1 in right if (x1, y1) in corner and runs(flat[y1], x0, x1) and runs(tall[x1], y0, y1)), None)
            if box:
                found.append(box)
    tables, at = [], {}                                         # cells with a common corner belong to one table
    for box in found:
        spots = [(box[0], box[1]), (box[2], box[1]), (box[0], box[3]), (box[2], box[3])]
        own = list({id(at[s]): at[s] for s in spots if s in at}.values())
        group = own[0] if own else []
        if not own:
            tables.append(group)
        for other in own[1:]:
            group += other
            tables = [t for t in tables if t is not other]
            for b in other:
                at.update({s: group for s in ((b[0], b[1]), (b[2], b[1]), (b[0], b[3]), (b[2], b[3]))})
        group.append(box)
        at.update({s: group for s in spots})
    out = []
    for group in tables:
        lefts, tops = sorted({b[0] for b in group}), sorted({b[1] for b in group})
        at = {(b[1], b[0]): b for b in group}
        out.append(((lefts[0], tops[0], max(b[2] for b in group), max(b[3] for b in group)), [[at.get((y, x)) for x in lefts] for y in tops]))
    return out


def _pieces(lines: list) -> list:
    """[(place, start, end)]. Every cell draws its own piece of a line. Pieces that meet become one."""
    out, places = [], []
    for at, a, b in sorted(lines):
        if not places or at - places[-1][0] > 2:
            places.append((at, []))
        places[-1][1].append((a, b))
    for at, some in places:
        now = None
        for a, b in sorted(some):
            if now and a <= now[2] + 3:
                now[2] = max(now[2], b)
            else:
                out.append(now := [at, a, b])
    return [tuple(x) for x in out]


def _places(values: list) -> list:
    out = []
    for v in sorted(values):
        if not out or v - out[-1] > 2.5:
            out.append(v)
    return out
