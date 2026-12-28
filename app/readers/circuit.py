"""Reads a circuit diagram out of a PDF: which part has which pins, and what each pin is connected to. The lines of the drawing are
followed, nothing is guessed: a pin whose line leads nowhere clear says so. Works for the files that EasyEDA, KiCad, Altium and
similar programs export. A photo or a scan has no lines to follow."""
import re
from bisect import bisect
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from math import hypot
from typing import Optional

from .. import pdf as pdfs

NEAR = 0.9                                      # points two ends may lie apart and still touch
REF = re.compile(r"[A-Z]{1,4}\d{1,4}(?:[.:]?[A-Z]|[.:]\d)?")
CHIP = re.compile(r"(?:U|IC|MOD)\d{1,4}(?:[.:]?[A-Z]|[.:]\d)?")          # what counts as an IC
USUAL = re.compile(r"(?:U|IC|Q|D|R|C|L|J|P|CN|X|Y|XTAL|K|F|FU|SW|S|TP|T|H|BT|BAT|LED|USB\w?|TF|RN|RP|FB|JP|M|MK|LS|DS|OLED|LCD|CON|HDR|MOD|REL|RL|RLY|ANT|BZ|VR|RV|TR|TVS|ESD|A|SD|CARD|EXT|PWR|CAN|RJ|DC|G|E|N|Z|AE)\d")
NUMBER = re.compile(r"[A-Z]{0,2}\d{1,3}|[A-Z]{1,2}\d{1,2}[AB]?|EP|PAD|EH|TAB|MP\d?")
VALUE = re.compile(r"[\d.,]+\s*(?:[pnuµμmkKMGR]|Meg)?\s*(?:[FHVAWΩR%]|Hz|ohm|Ohm)?(?:[\d]{0,2})(?:[/ ].*)?|\d+[RKMkun]\d*", re.U)
POWER = re.compile(r"[+-]?\d+(?:[.,V]\d+)?V\d*(?:[_-]?\w+)?|[AD]?V(?:CC|DD|EE|SS|BUS|BAT|IN|REF|OUT|M)\w*|[+-]?(?:3V3|5V|12V|24V|1V8|2V5)\w*|\+?BATT?\w*|PWR_?\w*", re.I)
GROUND = re.compile(r"(?:[A-Z]{0,2}|[A-Z]+_)GND\w*|GND[\w-]*|VSS\w*|EARTH|0V|PE", re.I)


@dataclass
class Text:
    text: str
    box: tuple
    size: float
    turn: int = 0
    base: float = 0                             # the line its letters stand on: y, or x when it is turned
    part: int = 0                               # when it was drawn. A symbol and its words come one after the other
    font: str = ""
    used: str = ""                              # what it turned out to be

    x = property(lambda s: (s.box[0] + s.box[2]) / 2)
    y = property(lambda s: (s.box[1] + s.box[3]) / 2)

    def above(self, line: float) -> float:
        """How far its letters stand above a line, negative when they stand below or on both sides of it"""
        return (line - self.base) * (1 if self.turn in (0, 270) else -1)


@dataclass
class Pin:
    number: str
    name: str
    side: str                                   # left | right | top | bottom of its part
    at: tuple = (0, 0)                          # where the wire begins
    net: int = -1
    open: bool = False                          # marked as not connected


@dataclass
class Part:
    ref: str
    kind: str                                   # "SSP3485", "10k"
    page: int
    box: tuple
    pins: list = field(default_factory=list)


@dataclass
class Net:
    names: list = field(default_factory=list)
    pins: list = field(default_factory=list)    # [(part, pin)]
    others: list = field(default_factory=list)  # names of small parts without numbered pins, like R4
    unclear: bool = False                       # names that do not go together, so none of them is told


@dataclass
class Leaf:
    """What a page says beside its circuit"""
    number: int
    title: str = ""
    facts: list = field(default_factory=list)   # "REV: 1.0", from the corner
    notes: list = field(default_factory=list)   # [(heading or "", [text])]


@dataclass
class Circuit:
    parts: list                                 # with pins, in the order of their names
    nets: list
    small: list = field(default_factory=list)   # [(name, value, page)] of all the others: R4, 10k
    loose: list = field(default_factory=list)   # those that have two ends, and one of them was not found
    leaves: list = field(default_factory=list)  # the pages that are a drawing and nothing else
    spots: dict = field(default_factory=dict)   # name -> (page, [x, y, width, height] in percent), where the part is drawn
    words: Counter = field(default_factory=Counter)             # every word on the pages, also those nobody understood

    def everything(self) -> list:
        """[(name, what it is, page)] of all parts, each once"""
        out = {}
        for ref, what, page in [*((p.ref, p.kind, p.page) for p in self.parts), *self.small]:
            if ref not in out or what and not out[ref][1]:
                out[ref] = ref, what, out.get(ref, (0, 0, page))[2]
        return sorted(out.values(), key=lambda x: _place(x[0]))

    @property
    def chips(self) -> list:
        return [p for p in self.parts if CHIP.fullmatch(p.ref)]

    def goes_to(self, part: Part, pin: Pin, most: int = 4) -> tuple:
        """(names of the line, what else is on it). Both empty when the drawing does not say."""
        if pin.net < 0:
            return [], []
        net = self.nets[pin.net]
        if any(GROUND.fullmatch(n) or POWER.fullmatch(n) for n in net.names):
            return net.names, []                                # half of the board is on it
        brief = lambda name: name if len(name) < 13 else name.split("/")[0].split("(")[0] or name[:12]      # IO20/ADC2_9/USB_D+ is IO20
        rest = [" ".join(x for x in (p.ref, q.number or q.name, f"({brief(q.name)})" if q.number and q.name and q.name != q.number else "") if x) for p, q in net.pins if q is not pin] + net.others
        rest = list(dict.fromkeys(rest))
        return net.names, rest[:most] + ([f"+{len(rest) - most}"] if len(rest) > most else [])


# ── the drawing ──────────────────────────────────────────────────────────────────────────────────
# How far letters reach above and below their line. A font that is not in the file is taken from the computer, and on Windows and
# on a Mac those are not the same. The drawing has to be read the same way everywhere.
_REACH = (("arial", 1.01, 0.32), ("verdana", 1.0, 0.21), ("times", 0.88, 0.25), ("", 0.945, 0.224))


def _box(x) -> tuple:
    """The place of a letter, the same on every computer"""
    size, name, _, turn = x.font
    if "+" in name:                                             # it came with the file
        return x.box
    up, down = next((a * size, b * size) for k, a, b in _REACH if k in name.lower())
    (l, t, r, b), (px, py) = x.box, x.at
    return {0: (l, py - up, r, py + down), 180: (l, py - down, r, py + up), 270: (px - up, t, px + down, b), 90: (px - down, t, px + up, b)}[turn]


def _texts(page) -> list:
    """Words as they were written into the file. What stands apart stays apart, a pin number and its name are two."""
    out, some, last = [], [], None

    def close():
        text = "".join((" " if x.apart and i else "") + x.text for i, x in enumerate(some)).strip()
        if text:
            boxes = [_box(x) for x in some if not x.text.isspace()]
            out.append(Text(text, (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)), some[0].font[0], some[0].font[3], some[0].at[some[0].font[3] in (0, 180)], some[0].part, some[0].font[1]))
        some.clear()
    for x in page.letters():
        if x.text.isspace() and not some or x.font[3] % 90:     # slanted words belong to no pin
            continue
        if last is not None and some:
            size, turn = x.font[0], x.font[3]
            along, across = (0, 1) if turn in (0, 180) else (1, 0)
            gap = max(x.box[along] - last.box[along + 2], last.box[along] - x.box[along + 2])
            if turn != last.font[3] or abs(size - last.font[0]) > 0.1 or abs(x.at[across] - last.at[across]) > 0.25 * size or gap > 0.45 * size or gap < -1.5 * size:
                close()
        some.append(x)
        last = x
    close()
    return out


@dataclass
class _Line:
    a: tuple
    b: tuple
    color: tuple
    shape: int                                  # lines of one shape were drawn together
    closed: bool = False                        # a shape with an inside, like a port

    def __post_init__(self):
        self.long = hypot(self.b[0] - self.a[0], self.b[1] - self.a[1])
        self.flat, self.steep = abs(self.a[1] - self.b[1]) < 0.3, abs(self.a[0] - self.b[0]) < 0.3
        self.box = min(self.a[0], self.b[0]), min(self.a[1], self.b[1]), max(self.a[0], self.b[0]), max(self.a[1], self.b[1])

    def has(self, p, near=NEAR) -> bool:
        """Whether the place lies on the line"""
        if not (self.box[0] - near <= p[0] <= self.box[2] + near and self.box[1] - near <= p[1] <= self.box[3] + near):
            return False
        if self.flat or self.steep or not self.long:
            return True
        (x0, y0), (x1, y1) = self.a, self.b
        return abs((x1 - x0) * (y0 - p[1]) - (x0 - p[0]) * (y1 - y0)) / self.long <= near


class _Map:
    """Finds what lies near a place without looking at everything."""

    def __init__(self, things, step=24.0):
        self.step, self.cells = step, defaultdict(list)
        for t in things:
            x0, y0, x1, y1 = (int(v // step) for v in t.box)
            for x in range(x0, x1 + 1):
                for y in range(y0, y1 + 1):
                    self.cells[x, y].append(t)

    def near(self, x0, y0, x1, y1) -> list:
        s, out = self.step, {}
        for x in range(int(x0 // s), int(x1 // s) + 1):
            for y in range(int(y0 // s), int(y1 // s) + 1):
                for t in self.cells.get((x, y), ()):
                    if t.box[0] <= x1 and t.box[2] >= x0 and t.box[1] <= y1 and t.box[3] >= y0:
                        out[id(t)] = t
        return list(out.values())

    def at(self, p, near=NEAR) -> list:
        return [t for t in self.near(p[0] - near, p[1] - near, p[0] + near, p[1] + near) if t.has(p, near)]


def _rounded(spots: list, box, straight=0.4) -> bool:
    """A box with round corners. All points of a circle lie on the edges of its box too, but it has no long straight sides."""
    x0, y0, x1, y1 = box
    if not _same(spots[0], spots[-1], 0.5) or any(min(abs(x - x0), abs(x - x1), abs(y - y0), abs(y - y1)) > 0.3 for x, y in spots):
        return False
    sides = [0.0] * 4
    for (ax, ay), (bx, by) in zip(spots, spots[1:]):
        for i, (one, other, level, along, whole) in enumerate(((ay, by, y0, abs(ax - bx), x1 - x0), (ay, by, y1, abs(ax - bx), x1 - x0), (ax, bx, x0, abs(ay - by), y1 - y0), (ax, bx, x1, abs(ay - by), y1 - y0))):
            if abs(one - level) < 0.3 and abs(other - level) < 0.3:
                sides[i] = max(sides[i], along / whole)
    return min(sides) > straight


def _same(a, b, near=NEAR) -> bool:
    return abs(a[0] - b[0]) <= near and abs(a[1] - b[1]) <= near


def _apart(box, p) -> float:
    """How far a place is from a box, 0 inside"""
    return hypot(max(box[0] - p[0], 0, p[0] - box[2]), max(box[1] - p[1], 0, p[1] - box[3]))


def _gap(a, b) -> float:
    return hypot(max(a[0] - b[2], 0, b[0] - a[2]), max(a[1] - b[3], 0, b[1] - a[3]))


class _Sheet:
    """One page of the drawing"""

    def __init__(self, page, number: int):
        self.number, self.area = number, page.rect.area
        self.page_box = page.rect.x0, page.rect.y0, page.rect.x1, page.rect.y1
        self.texts, there = [], defaultdict(list)
        for t in _texts(page):                                  # KiCad writes some words twice
            if not any(abs(t.x - x) < 1.5 and abs(t.y - y) < 1.5 for x, y in there[t.text]):
                self.texts.append(t)
                there[t.text].append((t.x, t.y))
        self.words = _Map(self.texts)
        self.lines, self.boxes, self.dots, self.bends = [], [], [], []
        drawn = [(shape, spots, color, curved, filled, (min(x for x, _ in spots), min(y for _, y in spots), max(x for x, _ in spots), max(y for _, y in spots)))
                 for spots, color, curved, filled, shape in page.strokes()]
        writing = {d[0] for d in drawn if not d[3] and not d[4] and self._in_word(d[5])}
        if len(writing) < 1.5 * sum(len(t.text) for t in self.texts):       # KiCad draws its letters with lines, the others do not
            writing = set()
        turn = {n: i for i, n in enumerate(sorted({d[0] for d in drawn if d[0] not in writing} | {t.part for t in self.texts}))}
        for t in self.texts:
            t.part = turn[t.part]
        drawn, writing = [(turn.get(d[0], -1), *d[1:]) for d in drawn], {-1} if writing else set()
        for shape, spots, color, curved, filled, box in drawn:
            wide, high = box[2] - box[0], box[3] - box[1]
            if curved and wide < 6 and high < 6 and _same(spots[0], spots[-1], 0.3) and (filled or writing):
                self.dots.append(((box[0] + box[2]) / 2, (box[1] + box[3]) / 2))
                continue
            if filled or shape in writing:
                continue
            if curved:
                if wide > 8 and high > 8 and _rounded(spots, box):
                    self.boxes.append((box, color))
                else:
                    self.bends.append((spots, box, shape))
                continue
            corners = {(round(x, 1), round(y, 1)) for x, y in spots}
            if len(spots) >= 4 and len(corners) == 4 and wide > 8 and high > 8 and all(min(abs(a[0] - b[0]), abs(a[1] - b[1])) < 0.3 for a, b in zip(spots, spots[1:])):
                self.boxes.append((box, color))
            closed = len(corners) > 2 and _same(spots[0], spots[-1], 0.2)
            for a, b in zip(spots, spots[1:]):
                if not _same(a, b, 0.05):
                    self.lines.append(_Line(a, b, color, shape, closed))
        self.usual_size = sorted(t.size for t in self.texts)[len(self.texts) // 2] if self.texts else 1
        plain = Counter((t.font, round(t.size, 1)) for t in self.texts if re.fullmatch(r"(?:R|C|U|Q|D|L)\d{1,3}", t.text))
        self.ref_style = plain.most_common(1)[0][0] if plain else None
        self.way = self._order()
        self._loose_boxes()
        self.map = _Map(self.lines)
        self.start(self.boxes)

    def share(self, box) -> list:
        """A box in percent of the page, as the window needs it"""
        x0, y0, x1, y1 = self.page_box
        return [round(100 * v, 2) for v in ((box[0] - 3 - x0) / (x1 - x0), (box[1] - 2 - y0) / (y1 - y0), (box[2] - box[0] + 6) / (x1 - x0), (box[3] - box[1] + 4) / (y1 - y0))]

    def start(self, boxes: list):
        self.boxes, self.taken, self.wires, self.wire_colors, self.wire_map = boxes, set(), [], set(), _Map([])
        for t in self.texts:
            t.used = ""

    def _order(self) -> int:
        """Some programs write R4 before they draw it (1), some after it (-1)."""
        by, votes = defaultdict(list), Counter()
        for s in self.lines:
            by[s.shape].append(s)
        for t in self.texts:
            if REF.fullmatch(t.text) and USUAL.match(t.text):
                gaps = {way: min((_gap(t.box, s.box) for k in range(1, 5) for s in by.get(t.part + way * k, ())), default=99) for way in (1, -1)}
                if gaps[1] != gaps[-1]:
                    votes[max(gaps, key=lambda w: -gaps[w])] += 1
        return votes.most_common(1)[0][0] if votes else 1

    def _in_word(self, box) -> bool:
        x, y, long = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2, max(box[2] - box[0], box[3] - box[1])
        return any(long < 1.2 * t.size and t.box[0] - 0.4 <= x <= t.box[2] + 0.4 and t.box[1] - 0.4 <= y <= t.box[3] + 0.4 for t in self.words.near(*box))

    def _loose_boxes(self):
        """Boxes that were drawn as four single lines"""
        known = {tuple(round(v) for v in b) for b, _ in self.boxes}
        down = defaultdict(list)
        for s in self.lines:
            if s.steep and s.long > 8:
                down[round(s.box[1]), round(s.box[3]), s.color].append(s)
        across = _Map([s for s in self.lines if s.flat and s.long > 8])
        for (_, _, color), some in down.items():
            some.sort(key=lambda s: s.a[0])
            for i, l in enumerate(some[:200]):
                for r in some[i + 1:i + 6]:
                    box = l.box[0], l.box[1], r.box[0], l.box[3]
                    if box[2] - box[0] < 8 or tuple(round(v) for v in box) in known:
                        continue
                    if all(any(s.color == color and s.box[0] - NEAR <= box[0] and s.box[2] + NEAR >= box[2] and s.long < box[2] - box[0] + 3 for s in across.at((box[0] + 0.5, y))) for y in (box[1], box[3])):
                        known.add(tuple(round(v) for v in box))
                        self.boxes.append((box, color))
                        break

    # ── parts with numbered pins ─────────────────────────────────────────────────────────────
    def pins_of(self, box) -> list:
        """[(_Line, side, its place on the edge, its outer end)]: short lines that stand on the edge of a box and point away from it"""
        x0, y0, x1, y1 = box
        found = []
        for side, near in (("left", (x0 - NEAR, y0, x0 + NEAR, y1)), ("right", (x1 - NEAR, y0, x1 + NEAR, y1)), ("top", (x0, y0 - NEAR, x1, y0 + NEAR)), ("bottom", (x0, y1 - NEAR, x1, y1 + NEAR))):
            level = side in ("left", "right")
            edge, way = {"left": (x0, -1), "right": (x1, 1), "top": (y0, -1), "bottom": (y1, 1)}[side]
            k = 0 if level else 1
            for s in self.map.near(near[0] - 5, near[1] - 5, near[2] + 5, near[3] + 5):
                if not (s.flat if level else s.steep) or not 1.5 < s.long < 60:
                    continue
                inner, outer = sorted((s.a, s.b), key=lambda p: way * p[k])
                off = way * (inner[k] - edge)
                between = (y0 - 0.1 < s.a[1] < y1 + 0.1) if level else (x0 - 0.1 < s.a[0] < x1 + 0.1)
                if between and way * (outer[k] - edge) > 1.5 and (abs(off) <= NEAR or NEAR < off < 6 and self._bubble(inner, box)):
                    found.append((s, side, s.a[1] if level else s.a[0], outer))
        most = Counter(f[0].color for f in found).most_common(1)
        some, seen = [], set()
        for f in sorted(found, key=lambda f: f[0].color != most[0][0]):         # one pin in another color is still a pin
            if not any(f[1] == side and abs(f[2] - at) < 0.6 for side, at in seen):
                seen.add((f[1], f[2]))
                some.append(f)
        return some

    def _bubble(self, p, box) -> bool:
        """The small circle of an inverted pin between it and the box"""
        return any(b[2] - b[0] < 8 and _apart(b, p) < 1.5 and _gap(b, box) < 1.5 for _, b, _ in self.bends)

    def read_parts(self) -> list:
        out = []
        for box, _ in sorted(self.boxes, key=lambda b: (b[0][2] - b[0][0]) * (b[0][3] - b[0][1])):
            area = (box[2] - box[0]) * (box[3] - box[1])
            if area > 0.4 * self.area or any(_gap(box, o.box) == 0 and (o.box[2] - o.box[0]) * (o.box[3] - o.box[1]) > 0.5 * area for o in out):
                continue
            found = self.pins_of(box)
            if len(found) < 2:
                continue
            numbers = self._numbers(found, box)
            pins = [(Pin(clean(n.text) if n else "", clean(m.text) if m else "", side, outer), n, m, s)
                    for (s, side, at, outer), n in zip(found, numbers) for m in [self._name_of(side, at, box)]]
            main = Counter(s.color for s, *_ in found).most_common(1)[0][0]
            pins = [p for p in pins if p[3].color == main or p[1]]
            numbered, named = sum(bool(p[1]) for p in pins), sum(bool(p[2]) for p in pins)
            if max(numbered, named) < 2 or 2 * sum(bool(p[1] or p[2]) for p in pins) < len(pins) or numbered < 2 and named < 3:
                continue
            part = Part("", "", self.number, box, [p[0] for p in pins])
            for p, number, name, line in pins:
                self.taken.add(id(line))
                for t, what in ((number, "number"), (name, "name")):
                    if t:
                        t.used = what
            out.append(part)
        return out

    def _numbers(self, found: list, box) -> list:
        """The numbers of all pins. They stand on the pins, always on the same side of the line. In a narrow drawing the number of the
        next pin is just as close, so the side is found out with all pins together."""
        best = []
        for below in (False, True):
            some, taken = [], set()
            for s, side, at, _ in found:
                level, hit = side in ("left", "right"), None
                for t in self.words.near(s.box[0] - (4 if level else 9), s.box[1] - (9 if level else 4), s.box[2] + (4 if level else 9), s.box[3] + (9 if level else 4)):
                    if t.used == "number" or id(t) in taken or not NUMBER.fullmatch(t.text) or x_in(box, t) and box[2] - box[0] > 12 and box[3] - box[1] > 12:
                        continue
                    if (t.turn in (0, 180)) == level:
                        off = t.above(at) if not below else -t.above(at) - 0.72 * t.size
                    else:                                       # a level number beside an upright pin
                        off = abs((t.y if level else t.x) - at) - 0.5 * t.size
                    along = max(s.box[0] - t.x, 0, t.x - s.box[2]) if level else max(s.box[1] - t.y, 0, t.y - s.box[3])
                    if -0.2 * t.size < off < 0.75 * t.size and along < 3.5 and (hit is None or abs(off) + along < hit[0]):
                        hit = abs(off) + along, t
                some.append(hit and hit[1])
                if hit:
                    taken.add(id(hit[1]))
            if sum(t is not None for t in some) > sum(t is not None for t in best) or not best:
                best = some
        return best

    def _name_of(self, side: str, at: float, box) -> Optional[Text]:
        """It stands inside of the box, beside the pin."""
        x0, y0, x1, y1 = box
        level, best = side in ("left", "right"), None
        half = (x1 - x0) if level else (y1 - y0)
        for t in self.words.near(*((x0, at - 6, x1, at + 6) if level else (at - 6, y0, at + 6, y1))):
            if t.used or (t.turn in (0, 180)) != level and len(t.text) > 2 or not (x0 - 1 <= t.x <= x1 + 1 and y0 - 1 <= t.y <= y1 + 1):
                continue
            off = abs(t.y - at) if level else abs(t.x - at)
            gap = {"left": t.box[0] - x0, "right": x1 - t.box[2], "top": t.box[1] - y0, "bottom": y1 - t.box[3]}[side]
            wider = 0.6 * t.size * 3 if "~{" in t.text else 0       # the signs for the line above it are not drawn
            if off < 0.55 * t.size and -2 - wider < gap < min(16, 0.5 * half) and (best is None or gap < best[0]):
                best = gap, t
        return best and best[1]

    # ── wires ────────────────────────────────────────────────────────────────────────────────
    def find_wires(self, parts: list, colors=()):
        """What begins where the pins end is a wire. That also tells its color."""
        votes = Counter()
        for p in parts:
            for pin in p.pins:
                votes.update({s.color for s in self.map.at(pin.at) if id(s) not in self.taken and (_same(s.a, pin.at) or _same(s.b, pin.at)) and s.long > 2 and (s.flat or s.steep)})
        pins = Counter(s.color for s in self.lines if id(s) in self.taken)
        main = pins.most_common(1)[0][0] if pins else None
        total = sum(votes.values())
        good = [c for c, n in votes.most_common() if c != main and n >= max(2, 0.2 * total)]
        if not good and votes:
            good = [votes.most_common(1)[0][0]]                 # everything in one color
        self.set_wires(parts, set(good) or colors, main)
        return votes, main

    def set_wires(self, parts: list, colors: set, main):
        self.wire_colors, self.early = colors, []
        inside = [p.box for p in parts]
        self.wires = [s for s in self.lines if s.color in self.wire_colors and id(s) not in self.taken and not any(b[0] + NEAR < s.box[0] and s.box[2] < b[2] - NEAR and b[1] + NEAR < s.box[1] and s.box[3] < b[3] - NEAR for b in inside)]
        if main in self.wire_colors:                            # then only straight lines that are no part of a closed shape
            shapes = Counter(s.shape for s in self.wires)
            self.wires = [s for s in self.wires if (s.flat or s.steep) and shapes[s.shape] < 3]
            self.early = self._signs(self.wires, "ground")

    # ── what hangs on the wires ──────────────────────────────────────────────────────────────
    def trace(self, parts: list) -> list:
        """The nets of this page. Every pin gets the number of its net."""
        self.wire_map = _Map(self.wires)
        join, crosses = _Groups(), self._crosses()
        for s in self.wires:
            join.find(id(s))
            for p in (s.a, s.b):
                for o in self.wire_map.at(p):
                    join.unite(id(s), id(o))
        for d in self.dots:                                     # where lines only cross, a dot says that they are connected
            some = self.wire_map.at(d, 1.2)
            for o in some[1:]:
                join.unite(id(some[0]), id(o))
        ends = []                                               # [(place, what it belongs to)]
        for part in parts:
            for pin in part.pins:
                join.find(id(pin))
                for o in self.wire_map.at(pin.at):
                    join.unite(id(pin), id(o))
                for at, other in ends:
                    if _same(at, pin.at):
                        join.unite(id(pin), other)
                ends.append((pin.at, id(pin)))
                pin.open = any(_same(pin.at, x, 1.2) for x in crosses)
        ends += [(p, id(s)) for s in self.wires for p in (s.a, s.b)]

        symbols = self._symbols(parts, ends, join)
        names, others = self._read_symbols(symbols, parts)
        self.held = Counter(r for some in others.values() for r in set(some))
        things = _Map([s for y in symbols for s in y.lines])
        pins = [p.at for part in parts for p in part.pins]
        self.parts = parts                                      # ends of wires where nothing is
        self.loose = [p for s in self.wires for p in (s.a, s.b) if not any(o is not s and not (_same(o.a, s.a) and _same(o.b, s.b) or _same(o.a, s.b) and _same(o.b, s.a)) for o in self.wire_map.at(p)) and not things.at(p) and not any(_same(p, q) for q in pins)]
        for group, name in self._labels(join):
            names[group].append(name)
        nets, number = [], {}
        for part in parts:
            for pin in part.pins:
                group = join.find(id(pin))
                if group not in number:
                    number[group] = len(nets)
                    nets.append(Net(list(dict.fromkeys(names.get(group, ()))), [], list(dict.fromkeys(others.get(group, ())))))
                pin.net = number[group]
                nets[pin.net].pins.append((part, pin))
        nets += [Net(list(dict.fromkeys(names[g])), [], list(dict.fromkeys(others[g]))) for g in names if g not in number and names[g] and others.get(g)]
        return nets

    def _crosses(self) -> list:
        """The middle of every small x: nothing is connected there. Their lines are taken out, they touch the ones beside them."""
        out, slanted = [], [s for s in self.lines if not s.flat and not s.steep and 2.5 < s.long < 16 and id(s) not in self.taken and abs(abs(s.a[0] - s.b[0]) - abs(s.a[1] - s.b[1])) < 0.6]
        mid = lambda s: ((s.a[0] + s.b[0]) / 2, (s.a[1] + s.b[1]) / 2)
        near = _Map(slanted)
        for s in slanted:
            if id(s) in self.taken:
                continue
            for o in near.near(*s.box):
                if o is not s and id(o) not in self.taken and _same(mid(s), mid(o), 0.5) and abs(s.long - o.long) < 0.6 and (s.a[0] - s.b[0]) * (s.a[1] - s.b[1]) * (o.a[0] - o.b[0]) * (o.a[1] - o.b[1]) < 0:
                    self.taken |= {id(s), id(o)}
                    out.append(mid(s))
                    break
        return out

    def _signs(self, some: list, only="") -> list:
        """Ground (stripes that get shorter) and supply (a line with a bar): [_Symbol]. Their lines are taken out."""
        out, near = [], _Map(some)
        flat, steep = defaultdict(list), defaultdict(list)
        for s in some:
            if s.long < 26 and not s.closed and s.flat != s.steep:
                (flat if s.flat else steep)[round(sum(p[0 if s.flat else 1] for p in (s.a, s.b)) / 2)].append(s)
        used = set()

        def lead(bar, level, beside=()):
            """The line that ends in the middle of the bar"""
            mid = (bar.a[0] + bar.b[0]) / 2, (bar.a[1] + bar.b[1]) / 2
            hits = [s for s in near.near(mid[0] - NEAR, mid[1] - NEAR, mid[0] + NEAR, mid[1] + NEAR)
                    if s is not bar and s not in beside and id(s) not in used and not s.closed and (s.steep if level else s.flat) and (_same(s.a, mid) or _same(s.b, mid)) and s.long < 30]
            if len(hits) != 1:
                return [], mid
            line, end = [hits[0]], hits[0].b if _same(hits[0].a, mid) else hits[0].a
            more = [s for s in near.near(end[0] - NEAR, end[1] - NEAR, end[0] + NEAR, end[1] + NEAR) if s is not hits[0]]
            if len(more) == 1 and more[0].shape != hits[0].shape and abs(more[0].shape - hits[0].shape) < 4 and not more[0].closed and more[0].long < 12 and (more[0].steep if level else more[0].flat) and (_same(more[0].a, end) or _same(more[0].b, end)):
                far = more[0].b if _same(more[0].a, end) else more[0].a
                if not self._ends_on(far, (hits[0], more[0])):  # otherwise it is the leg of a resistor or a capacitor
                    line, end = [*line, more[0]], far           # it was drawn in two pieces
            return line, end
        for level, columns in ((True, flat), (False, steep)):
            for k, column in columns.items():
                k = 1 if level else 0
                column = sorted(column, key=lambda s: s.a[k])
                for way in (1, -1):
                    row = []
                    for s in [*column[::way], None]:
                        if s is not None and row and 0.4 < abs(s.a[k] - row[-1].a[k]) < 4.5 and s.long < row[-1].long - 0.4:
                            row.append(s)
                            continue
                        if len(row) >= 3 and not any(id(x) in used for x in row):
                            used.update(map(id, row))
                            line, end = lead(row[0], level, row)
                            used.update(map(id, line))
                            row += line
                            out.append(_Symbol(row, sign="ground", end=end))
                        row = [s] if s is not None else []
        for level, columns in ((True, flat), (False, steep)):
            for s in (s for column in columns.values() for s in column if not only):
                if id(s) in used or s.long < 4:
                    continue
                line, end = lead(s, level)
                touching = [o for o in near.near(*s.box) if o is not s and o not in line and id(o) not in used and (o.has(s.a) or o.has(s.b) or s.has(o.a) or s.has(o.b))]
                if not line or touching:
                    continue
                k = 1 if level else 0
                away = 1 if s.a[k] > end[k] else -1             # another plate behind the bar: then it is a capacitor
                reach = (s.box[0], s.box[1] + min(0, away * 7.5), s.box[2], s.box[3] + max(0, away * 7.5)) if level else (s.box[0] + min(0, away * 7.5), s.box[1], s.box[2] + max(0, away * 7.5), s.box[3])
                if any(o.long > 0.4 * s.long and (o.flat if level else o.steep) or getattr(o, "bow", False) for o in near.near(*reach) if o is not s and o not in line):
                    continue
                used |= {id(s), *map(id, line)}
                out.append(_Symbol([s, *line], sign="supply", end=end))
        some[:] = [s for s in some if id(s) not in used]
        return out

    def _ends_on(self, p, but: tuple) -> bool:
        """Whether something begins there: a box, or a line that goes across"""
        some = [s for s in self.map.near(p[0] - NEAR, p[1] - NEAR, p[0] + NEAR, p[1] + NEAR) if s not in but and s.has(p)]
        return any(s.closed or not _same(s.a, p) and not _same(s.b, p) for s in some) or any(_rounded(spots, box, 0.25) and _apart(box, p) < NEAR for spots, box, _ in self.bends)

    def _symbols(self, parts: list, ends: list, join) -> list:
        """The other drawn things, each with the nets it touches: [_Symbol]"""
        wires = {id(s) for s in self.wires}
        inside = [p.box for p in parts]
        some = [s for s in self.lines if id(s) not in wires and id(s) not in self.taken and s.long < 70 and not any(_in(b, s.box) for b in inside)]
        for spots, box, shape in self.bends:
            if max(box[2] - box[0], box[3] - box[1]) < 40 and not any(_in(b, box) for b in inside):
                bow = _Line(spots[0], spots[-1], (), shape)
                bow.box, bow.bow, bow.round = box, True, _rounded(spots, box, 0.25)
                bow.ring = _same(spots[0], spots[-1], 0.3) and max(box[2] - box[0], box[3] - box[1]) < 6      # the contact of a switch
                some.append(bow)
        some.sort(key=lambda s: s.shape)
        known = {id(s) for y in self.early for s in y.lines}
        some = [s for s in some if id(s) not in known]
        out = self.early + self._signs(some)
        near, together = _Map(some), _Groups()
        refs = sorted(t.part for t in self.texts if self._is_ref(t))
        for s in some:
            together.find(id(s))
            for p in (s.a, s.b):
                for o in near.near(p[0] - NEAR, p[1] - NEAR, p[0] + NEAR, p[1] + NEAR):
                    if o is s or s.closed and o.closed and s.shape != o.shape or abs(s.shape - o.shape) > 14 or bisect(refs, s.shape) != bisect(refs, o.shape):
                        continue                                # drawn at another time: two things that only touch
                    if _same(p, o.a) or _same(p, o.b) or not getattr(o, "bow", False) and o.has(p) or getattr(o, "round", False) and _apart(o.box, p) < NEAR and not getattr(s, "bow", False) or o.shape == s.shape:
                        together.unite(id(s), id(o))
        groups = defaultdict(list)
        for s in some:
            groups[together.find(id(s))].append(s)
        out += [y for y in map(_Symbol, groups.values()) if 2.5 < max(y.box[2] - y.box[0], y.box[3] - y.box[1]) < 90]
        of = {id(s): y for y in out for s in y.lines}
        spots = []                                              # where a symbol can be connected: its loose ends
        for y in out:
            for p in [y.end] if y.end else y.loose_ends():
                spots.append((p, y, (id(y), p)))
        by_place = defaultdict(list)
        for p, y, key in spots:
            join.find(key)
            for w in self.wire_map.at(p):
                join.unite(key, id(w))
            for at, what in ends:
                if _same(at, p):
                    join.unite(key, what)
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for q, z, other in by_place[int(p[0] // 2) + dx, int(p[1] // 2) + dy]:
                        if z is not y and _same(p, q):
                            join.unite(key, other)
            by_place[int(p[0] // 2), int(p[1] // 2)].append((p, y, key))
        lines = _Map([s for y in out for s in y.lines])
        for at, what in ends:
            for s in lines.near(at[0] - NEAR, at[1] - NEAR, at[0] + NEAR, at[1] + NEAR):
                if not of[id(s)].end and (_same(at, s.a) or _same(at, s.b) or not getattr(s, "bow", False) and s.has(at) or getattr(s, "ring", False) and _apart(s.box, at) < NEAR):
                    of[id(s)].touch(at, join.find(what))
        size = Counter(join.find(k) for k in list(join.up))
        for p, y, key in spots:
            if size[join.find(key)] > 1 or y.end:
                y.touch(p, join.find(key))
        return out

    def _read_symbols(self, symbols: list, parts: list) -> tuple:
        """What the symbols say: names of nets (ports, supply, ground), and which small parts hang on them."""
        names, others = defaultdict(list), defaultdict(list)
        single, rest = [y for y in symbols if len(y.at) == 1], [y for y in symbols if len(y.at) > 1]
        plates = [y for y in single if not y.sign and not any(s.closed for s in y.lines) and len(y.lines) <= 8 and max(y.box[2] - y.box[0], y.box[3] - y.box[1]) < 28]
        used = set()
        for i, a in enumerate(plates):                          # a capacitor: two plates that do not touch
            for b in plates[i + 1:]:
                if id(a) in used or id(b) in used:
                    continue
                if 0.5 < _gap(a.box, b.box) < 7.5 and (abs(a.x - b.x) < 1.5 and a.flat and b.flat or abs(a.y - b.y) < 1.5 and a.steep and b.steep):
                    used |= {id(a), id(b)}
                    rest.append(_Symbol(a.lines + b.lines, {**a.at, **b.at}, a.spots + b.spots))
        single = [y for y in single if id(y) not in used]
        for some, fit in ((single, self._halves), ([y for y in [*single, *rest] if len(y.lines) > 3 and not any(s.closed for s in y.lines)], self._rails)):
            for i, a in enumerate(some):                        # a switch or a jumper: two halves, each with its own end
                for b in some[i + 1:]:
                    if abs(a.lines[0].shape - b.lines[0].shape) < 40 and id(a) not in used and id(b) not in used and not a.sign and not b.sign and fit(a, b):
                        used |= {id(a), id(b)}
                        rest.append(_Symbol(a.lines + b.lines, {**a.at, **b.at}, a.spots + b.spots))
        single, rest = [y for y in single if id(y) not in used], [y for y in rest if id(y) not in used]

        sure = []                                               # GND right below its sign, before a C4 beside it can get in between
        for i, y in enumerate(single):
            for t in self.words.near(y.box[0] - 5, y.box[1] - 5, y.box[2] + 5, y.box[3] + 5):
                if not t.used and (GROUND.fullmatch(t.text) or POWER.fullmatch(t.text) and y.sign != "ground" and not self._rated(t)):
                    sure.append((_gap(t.box, y.box) + (0 if y.sign else 2) + (0 if y.drawn(t, self.way) else 2), i, t))
        named = set()
        for _, i, t in sorted(sure, key=lambda x: x[:2]):
            if i not in named and not t.used:
                named.add(i)
                t.used = "net"
                names[list(single[i].at)[0]].append(clean(t.text))
        self._name_all(parts, rest, [y for i, y in enumerate(single) if not y.sign and i not in named])
        self._name_lights(rest)
        pairs = []
        for i, y in enumerate(single):
            if y.ref or i in named:
                continue
            for t in self.words.near(y.box[0] - 12, y.box[1] - 12, y.box[2] + 12, y.box[3] + 12):
                if t.used or not self._netlike(t) or t.text == "PWR_FLAG" or y.sign == "ground" and not GROUND.fullmatch(t.text):
                    continue
                far = 0 if _apart(t.box, y.spots[0]) > 2 else 4         # the name stands on the far side of the symbol, not at the wire
                pairs.append((_gap(t.box, y.box) + far + (0 if abs(t.x - y.x) < 6 or abs(t.y - y.y) < 4 else 3) - (3 if y.sign else 0) + (0 if y.drawn(t, self.way) or y.drawn(t, -self.way) else 6), i, t))
        for gap, i, t in sorted(pairs, key=lambda x: x[:2]):
            if i in named or t.used or gap > 15:
                continue
            named.add(i)
            t.used = "net"
            names[list(single[i].at)[0]].append(clean(t.text))
        for i, y in enumerate(single):
            if i not in named and y.sign == "ground":
                names[list(y.at)[0]].append("GND")
            elif i not in named and y.ref:
                others[list(y.at)[0]].append(y.ref)
        for y in rest:
            for net in y.at:
                if y.ref:
                    others[net].append(y.ref)
        return names, others

    @staticmethod
    def _halves(a, b) -> bool:
        shapes = [s.shape for y in (a, b) for s in y.lines]
        if len(a.spots) != 1 or len(b.spots) != 1 or len(a.lines) + len(b.lines) < 3 or _gap(a.box, b.box) > 4 or max(shapes) - min(shapes) > 23:
            return False
        (px, py), (qx, qy) = a.spots[0], b.spots[0]
        level, upright = abs(py - qy) < 1, abs(px - qx) < 1
        if not (level or upright) or not 15 < hypot(px - qx, py - qy) < 75:
            return False
        k, some = 0 if level else 1, sorted(((a.spots[0], a), (b.spots[0], b)), key=lambda x: x[0][0 if level else 1])
        return some[0][0][k] < some[0][1].box[k] + 1 and some[1][0][k] > some[1][1].box[k + 2] - 1       # both ends point away from each other

    @staticmethod
    def _rails(a, b) -> bool:
        """A button with four legs: two rails of the same length beside each other"""
        shapes = [s.shape for y in (a, b) for s in y.lines]
        return max(shapes) - min(shapes) < 24 and _gap(a.box, b.box) < 14 and any(abs(a.box[k] - b.box[k]) < 1 and abs(a.box[k + 2] - b.box[k + 2]) < 1 and a.box[k + 2] - a.box[k] > 25 for k in (0, 1))

    def _stacked(self, t: Text) -> Optional[Text]:
        """The type right below a name that is not like R4: "PWR" and "TL-1206" for a light"""
        if t.used or (t.font, round(t.size, 1)) != self.ref_style or not re.fullmatch(r"[A-Z][A-Z+-]{1,7}", t.text) or self._wire_of(t):
            return None
        for v in self.words.near(t.box[0], t.box[3] - t.size, t.box[2], t.box[3] + 1.4 * t.size):
            if v is not t and not v.used and (v.font, v.size) == (t.font, t.size) and 0 < v.y - t.y < 1.4 * t.size and abs(v.box[0] - t.box[0]) < t.size and abs(v.part - t.part) < 4 and re.fullmatch(r"(?=.*\d)(?=.*[A-Z])[^\W_](?:[^\W_]|[./()-]){4,}", v.text):
                return v
        return None

    def _name_lights(self, small: list):
        for t in self.texts:
            if self._stacked(t):
                near = [(_gap(t.box, y.box), i) for i, y in enumerate(small) if not y.ref and _gap(t.box, y.box) < 2.2 * t.size and (y.drawn(t, self.way) or y.drawn(t, -self.way))]
                if near:
                    small[min(near)[1]].ref, t.used = t.text, "ref"

    def _is_ref(self, t: Text) -> bool:
        """R12, and not the name of a line that only looks like it, "SW3". Those are often written in another font."""
        return bool(REF.fullmatch(t.text) and USUAL.match(t.text)) and ((t.font, round(t.size, 1)) == self.ref_style or not self._wire_of(t))

    def _rated(self, t: Text) -> bool:
        """25V below C7 is what the part can take, and no supply"""
        return bool(re.fullmatch(r"\d+(?:\.\d+)?V", t.text)) and any(o is not t and abs(o.part - t.part) < 4 and (REF.fullmatch(o.text) or VALUE.fullmatch(o.text)) and not POWER.fullmatch(o.text) and abs(o.x - t.x) < 4 * t.size and 0 < abs(o.y - t.y) < 1.7 * t.size
                                                                          for o in self.words.near(t.box[0] - 9, t.box[1] - 9, t.box[2] + 9, t.box[3] + 9))

    def _netlike(self, t: Text, late=False) -> bool:
        return 0 < len(t.text) <= 28 and " " not in t.text and not self._rated(t) and bool(re.search(r"[A-Za-z]", t.text)) and (late or POWER.fullmatch(t.text) or not self._is_ref(t)) \
            and (bool(POWER.fullmatch(t.text)) or not VALUE.fullmatch(t.text)) and t.size < 1.7 * self.usual_size

    def _labels(self, join) -> list:
        """[(net, name)] from words that stand on a wire or right at its end"""
        out = []
        for t in self.texts:                                    # when all parts have their names, a D3 that is left over is the name of a line
            if t.used or not self._netlike(t, True) or t.text == "PWR_FLAG" or any(x_in(p.box, t) for p in self.parts) or not (s := self._wire_of(t)):
                continue
            short = len(t.text) < 2 or bool(REF.fullmatch(t.text) and (USUAL.match(t.text) or len(t.text) < 3))
            if not short or any(_apart(t.box, p) < 1.5 * t.size for p in self.loose):
                t.used = "net"
                out.append((join.find(id(s)), clean(t.text)))
        return out

    def _wire_of(self, t: Text) -> Optional[_Line]:
        """The wire a name stands on"""
        x0, y0, x1, y1 = t.box
        level, best = t.turn in (0, 180), None
        for s in self.wire_map.near(x0 - 4, y0 - 4, x1 + 4, y1 + 4):
            if level and s.flat:
                off, common, long = t.above(s.a[1]), min(x1, s.box[2]) - max(x0, s.box[0]), x1 - x0
            elif not level and s.steep:
                off, common, long = t.above(s.a[0]), min(y1, s.box[3]) - max(y0, s.box[1]), y1 - y0
            else:
                continue
            if common <= 0.1 * long:                            # beside its end
                score = abs(off) + 1 if -0.15 * t.size < off < 0.6 * t.size and common > -1.5 else abs(off + 0.36 * t.size) + max(0, -common) + 1 if abs(off + 0.36 * t.size) < 0.45 * t.size and common > -4 else None
            elif common < 0.3 * min(long, s.long):
                score = None
            else:                                               # on the line, or right below it
                score = abs(off) if -0.15 * t.size < off < 0.6 * t.size else 6 - off - 0.72 * t.size if 0 < -off - 0.72 * t.size < 0.4 * t.size else None
            if score is not None and (best is None or score < best[0]):
                best = score, s
        return best and best[1]

    # ── names of parts ───────────────────────────────────────────────────────────────────────
    def _name_all(self, parts: list, small: list, single: list):
        """U4 and what it is: the names stand near the symbol. Every name belongs to the closest one."""
        pairs, things = [], [*parts, *small, *single]
        near = _Map(things)
        for t in self.texts:
            if t.used or not REF.fullmatch(t.text) or POWER.fullmatch(t.text) or GROUND.fullmatch(t.text):
                continue
            usual = bool(USUAL.match(t.text))
            if usual and not self._is_ref(t) or self._is_kind(t):
                continue
            for y in near.near(t.box[0] - 22, t.box[1] - 22, t.box[2] + 22, t.box[3] + 22):
                big, gap = isinstance(y, Part), _gap(t.box, y.box)
                if not usual and (not big or self.on_wire(t)) or not big and gap > 14 or not big and len(y.at) == 1 and (not usual or gap > 8):
                    continue
                gap += (0 if usual else 12) + (6 if len(re.findall(r"\d", t.text)) > 3 else 0)
                if big:
                    gap += (5 if x_in(y.box, t) else 0) + (16 if re.match(r"(?:R|C|L|FB)\d", t.text) and sum(bool(p.name) for p in y.pins) > 2 else 0) + (12 if self._wire_of(t) else 0)
                else:
                    gap += (5 if len(y.at) == 1 else 0) + (10 if CHIP.fullmatch(t.text) else 0) + (5 if self._wire_of(t) else 0)
                if gap > 26:
                    continue
                gap += 0 if big or y.drawn(t, self.way) else 9
                pairs.append((gap, id(y), y, t))
        titles = {}
        for _, key, y, t in sorted(pairs, key=lambda x: x[:2]):
            if key not in titles and not t.used:
                y.ref, t.used, titles[key] = t.text, "ref", t
        for _, key, y, t in sorted(pairs, key=lambda x: x[:2]):  # Q1 is left over because R10 took its symbol, and R10 would fit somewhere else too
            if not t.used and titles[key] is not t and not isinstance(y, Part) and USUAL.match(t.text) and (y.drawn(t, self.way) or y.drawn(t, -self.way)):
                other = min((p for p in pairs if p[3] is titles[key] and p[1] not in titles and not isinstance(p[2], Part)), key=lambda p: p[:2], default=None)
                if other:
                    _, key2, y2, t2 = other
                    y2.ref, titles[key2] = t2.text, t2
                    y.ref, t.used, titles[key] = t.text, "ref", t
        big = {id(titles[id(p)]) for p in parts if id(p) in titles}
        small_titles = [t for t in self.texts if id(t) not in big and (t.used == "ref" or not t.used and self._is_ref(t) and not self._wire_of(t))]
        for t in self.texts:                                    # 10k and BC547 are written right after R4 and Q1
            if not t.used and not POWER.fullmatch(t.text) and not GROUND.fullmatch(t.text) and not self._is_ref(t) and not (REF.fullmatch(t.text) and USUAL.match(t.text)) and any(abs(t.part - n.part) < 4 and (t.font, t.size) == (n.font, n.size) and _gap(t.box, n.box) < 1.6 * t.size for n in small_titles):
                t.used = "value"
        words = [t for t in self.texts if not t.used and len(t.text) > 2 and not (REF.fullmatch(t.text) and USUAL.match(t.text) and not self._is_kind(t) or VALUE.fullmatch(t.text) or POWER.fullmatch(t.text) or GROUND.fullmatch(t.text))
                 and len(t.text.split()) < 4 and re.search(r"[A-Za-z]{2}", t.text) and not self._wire_of(t)]
        pairs = [(_gap(t.box, p.box), id(p), p, t) for p in parts if id(p) not in titles for t in words if _gap(t.box, p.box) < 14 and not x_in(p.box, t) and 0.7 < t.size / self.usual_size < 1.5]
        for _, key, p, t in sorted(pairs, key=lambda x: x[:2]):  # no U4, but "Switch 1"
            if key not in titles and not t.used:
                p.ref, t.used, titles[key] = clean(t.text), "ref", t
        pairs = []
        for t in words:
            if t.used:
                continue
            for p in parts:
                title = titles.get(id(p))
                if title and _gap(t.box, p.box) < 18 and 0.75 < t.size / title.size < 1.35 and not self.on_wire(t):
                    gap = min(_gap(t.box, p.box) + 1, _gap(t.box, title.box)) + (0 if re.search(r"\d", t.text) else 8) + (0 if t.turn == title.turn else 8)
                    pairs.append((gap, id(p), p, t))
        for _, _, p, t in sorted(pairs, key=lambda x: x[:2]):
            if not p.kind and not t.used:
                p.kind, t.used = clean(t.text), "kind"

    def _is_kind(self, t: Text) -> bool:
        """TR485E right under U2 says what U2 is, although it looks like the name of a part itself."""
        return len(t.text) > 4 and not CHIP.fullmatch(t.text) and any(
            CHIP.fullmatch(o.text) and abs(o.part - t.part) < 4 and _gap(o.box, t.box) < 0.8 * t.size and (abs(o.box[0] - t.box[0]) < 2 or abs(o.x - t.x) < 2) for o in self.words.near(t.box[0], t.box[1] - 0.8 * t.size, t.box[2], t.box[3] + 0.8 * t.size))

    # ── what else is written on the page ─────────────────────────────────────────────────────────
    def values(self, parts: list) -> list:
        """[(name, value, page)]: 10k stands beside R4, in the same letters, and was written right after it"""
        told, big, style = {p.ref for p in parts if p.kind}, {p.ref for p in parts}, lambda t: (t.font, round(t.size, 1), t.turn)
        named = [t for t in self.texts if t.used in ("ref", "") and not self._corner(t) and t.text not in told and not re.match(r"A\d", t.text) and (REF.fullmatch(t.text) and self._is_ref(t) or t.used and t.text not in big)]
        free = [t for t in self.texts if t.used in ("value", "") and len(t.text) > 1 and not (REF.fullmatch(t.text) and self._is_ref(t)) and not self._corner(t) and not GROUND.fullmatch(t.text)
                and not re.fullmatch(r"[\d-]+|!.*", t.text)]
        near, pairs, order = _Map(free), [], Counter()
        for i, t in enumerate(named):
            for v in near.near(t.box[0] - 45, t.box[1] - 45, t.box[2] + 45, t.box[3] + 45):
                gap, later = _gap(t.box, v.box), abs(v.part - t.part)
                close = gap < 1.6 * t.size
                if style(v) == style(t) and (close and later < 40 or later < 4):
                    order[v.part - t.part] += close
                    pairs.append((gap + 3 * min(9, max(0, later - 1)), i, t, v, close))
        usual, of = max(order, key=order.get, default=0), {}
        for _, i, t, v, close in sorted(pairs, key=lambda x: x[:2]):
            if i not in of and v.used != "taken" and (close or v.part - t.part == usual):       # further away only when it was written in the same order as elsewhere
                of[i], v.used = clean(v.text), "taken"
        out = []
        for i, t in enumerate(named):
            if t.used or i in of:                               # otherwise nobody knows whether it is a part
                out.append((t.text, of.get(i, ""), self.number))
                t.used = "ref"
        for t in self.texts:
            if v := self._stacked(t):
                t.used, v.used = "ref", "taken"
                out.append((t.text, clean(v.text), self.number))
        return out

    def _corner(self, t: Text) -> bool:
        """The A and the 1 around the drawing, for finding places on it"""
        x0, y0, x1, y1 = self.page_box
        edge = 0.045 * min(x1 - x0, y1 - y0)
        return bool(re.fullmatch(r"[A-Z]|\d{1,2}", t.text)) and (t.x - x0 < edge or x1 - t.x < edge or t.y - y0 < edge or y1 - t.y < edge)

    def leaf(self) -> Optional[Leaf]:
        """Title, the facts in the corner and the notes. None when the page is mostly text with a circuit in between."""
        lines = self._sentences()
        words = sum(len(x.text.split()) for x in lines)
        drawn = sum(bool(t.used) for t in self.texts)
        if drawn < 15 or words > 1.5 * drawn:
            return None
        out, taken = Leaf(self.number), set()
        for i, a in enumerate(lines):                           # "Date:" and its date
            m = _FACT.fullmatch(a.text)
            if not m:
                continue
            taken.add(i)
            value = m[2].strip()
            if not value:
                sure = ":" in a.text                            # a word alone needs its value right beside it
                beside = [(b.box[0] - a.box[2], k) for k, b in enumerate(lines) if k not in taken and abs(b.y - a.y) < 0.6 * a.size and -1 < b.box[0] - a.box[2] < (6 if sure else 4) * a.size and not _FACT.fullmatch(b.text)]
                below = [(b.box[1] - a.box[3], k) for k, b in enumerate(lines) if sure and k not in taken and -0.3 * a.size < b.box[1] - a.box[3] < 1.2 * a.size and b.box[0] < a.box[2] + a.size and b.box[2] > a.box[0] and not _FACT.fullmatch(b.text)]
                if not (beside or below):
                    continue
                k = min(beside or below)[1]
                taken.add(k)
                value = lines[k].text
            name, fact = m[1].strip(), f"{m[1].strip()}: {value}"
            if name.lower() == "title":
                out.title = value
            elif re.search(r"\w", value) and len(value) < 60 and value[-1] not in ":=" and (not re.search("date|creat", name, re.I) or re.match(r"\W*\d|[A-Z][a-z]{2,8}\.? \d", value)) and fact not in out.facts and len(out.facts) < 8:
                out.facts.append(fact)
        rest = [x for i, x in enumerate(lines) if i not in taken and _WORD.search(x.text) and not all(GROUND.fullmatch(w) or POWER.fullmatch(w) for w in x.text.split()) and not any(x.text in f for f in [out.title, *out.facts]) and not x.text.startswith("KiCad E.D.A")]
        prose = Counter(round(x.size, 1) for x in rest if len(x.text.split()) > 3).most_common(1)
        body = prose[0][0] if prose else self.usual_size
        heads, plain = [x for x in rest if x.size > 1.3 * body], [x for x in rest if x.size <= 1.3 * body]
        if heads and (first := max(heads, key=lambda x: x.size)).size > 1.15 * max([x.size for x in heads if x is not first], default=0):
            heads.remove(first)                                 # one that is larger than all others is about the whole page
            if out.title:
                out.notes.append(("", [first.text]))
            else:
                out.title = first.text
        out.title = out.title or next((f.split(": ", 1)[1] for f in out.facts if f.lower().startswith("page: ")), "")
        notes = {id(h): (h, []) for h in heads}
        alone, said = [], set()
        x0, y0, x1, y1 = self.page_box
        fences = [s for s in self.lines if s.color not in self.wire_colors and s.long > 0.15 * min(x1 - x0, y1 - y0) and min(s.box[2] - s.box[0], s.box[3] - s.box[1]) < 8]
        for some in self._paragraphs(plain):
            above = [h for h in heads if h.y < some[0].y]       # the closest one, best without a line between the fields of the drawing
            far = lambda h: _gap(h.box, some[0].box) + 9999 * any(_cross((h.x, h.y), (some[0].x, some[0].y), s.a, s.b) for s in fences)       # noqa: B023
            text = _joined_lines(some)
            long = [len(x.split()) for x in text.split("\n")]
            if (max(long) > 2 or max(long) == 2 and sum(long) > 3) and len(_WORD.findall(text)) > 2 and not re.fullmatch(r"Page \d+ Total \d+", text) and text not in said:        # single words mean nothing without their place
                said.add(text)
                (notes[id(min(above, key=far))][1] if above else alone).append(text)
        if alone:
            out.notes.append(("", alone))
        row = 0.12 * (y1 - y0)
        out.notes += [(h.text, some) for h, some in sorted(notes.values(), key=lambda x: (x[0].y // row, x[0].x)) if some]
        return out

    def _sentences(self) -> list:
        """What belongs to no symbol, words of one line put together"""
        rows = sorted((t for t in self.texts if not t.used and not t.turn and not self._corner(t)), key=lambda t: (round(t.base / 2), t.box[0]))
        out = []
        for t in rows:
            last = out[-1] if out else None
            if last is not None and abs(last.base - t.base) < 0.25 * t.size and abs(last.size - t.size) < 0.35 * t.size and -0.5 * t.size < t.box[0] - last.box[2] < 1.3 * t.size:
                last.text += " " + t.text
                last.box = (last.box[0], min(last.box[1], t.box[1]), t.box[2], max(last.box[3], t.box[3]))
            else:
                out.append(Text(t.text, t.box, t.size, base=t.base, part=t.part, font=t.font))
        return [x for x in out if (_WORD.search(x.text) or re.fullmatch(r"[\d./-]{3,12}", x.text)) and len(x.text) > 2 and ((x.font, round(x.size, 1)) != self.ref_style or len(x.text.split()) > 2 or _FACT.fullmatch(x.text))]

    @staticmethod
    def _paragraphs(lines: list) -> list:
        out = []
        for x in sorted(lines, key=lambda x: (x.y, x.x)):
            for some in out:
                last = some[-1]
                if abs(last.size - x.size) < 0.5 and -0.6 * x.size < x.box[1] - last.box[3] < 0.6 * x.size and min(last.box[2], x.box[2]) - max(last.box[0], x.box[0]) > 0.3 * min(last.box[2] - last.box[0], x.box[2] - x.box[0]):
                    some.append(x)
                    break
            else:
                out.append([x])
        return out

    def on_wire(self, t: Text) -> bool:
        """The name of a line stands on it or at its end."""
        return any(s.long > 3 for s in self.wire_map.near(t.box[0] - 3, t.box[1] - 1, t.box[2] + 3, t.box[3] + 2))


class _Symbol:
    """A small drawn thing: a resistor, a port, the sign for ground"""

    def __init__(self, lines: list, at=None, spots=None, sign="", end=None):
        self.lines, self.at, self.spots, self.ref, self.sign, self.end = lines, dict(at or {}), list(spots or []), "", sign, end
        self.box = min(s.box[0] for s in lines), min(s.box[1] for s in lines), max(s.box[2] for s in lines), max(s.box[3] for s in lines)
        self.x, self.y = (self.box[0] + self.box[2]) / 2, (self.box[1] + self.box[3]) / 2
        self.flat = any(s.flat or getattr(s, "bow", False) and s.box[2] - s.box[0] > s.box[3] - s.box[1] for s in lines)
        self.steep = any(s.steep or getattr(s, "bow", False) and s.box[3] - s.box[1] > s.box[2] - s.box[0] for s in lines)

    def touch(self, at, net):
        if net not in self.at:
            self.spots.append(at)
        self.at[net] = True

    def drawn(self, t: Text, way: int) -> bool:
        """Whether the word was written right before (1) or after (-1) it was drawn"""
        return any(0 < way * (s.shape - t.part) < 6 for s in self.lines)

    def loose_ends(self) -> list:
        return [p for s in self.lines if not s.closed for p in (s.a, s.b)
                if not any(o is not s and (_same(p, o.a) or _same(p, o.b) or not getattr(o, "bow", False) and o.has(p)) for o in self.lines)]


class _Groups:
    """What belongs together"""

    def __init__(self):
        self.up = {}

    def find(self, x):
        self.up.setdefault(x, x)
        while self.up[x] != x:
            self.up[x] = self.up[self.up[x]]
            x = self.up[x]
        return x

    def unite(self, a, b):
        self.up[self.find(a)] = self.find(b)


def _in(big, box) -> bool:
    return big[0] - 0.1 <= box[0] and big[1] - 0.1 <= box[1] and big[2] + 0.1 >= box[2] and big[3] + 0.1 >= box[3]


def x_in(box, t: Text) -> bool:
    return box[0] < t.x < box[2] and box[1] < t.y < box[3]


_FACT = re.compile(r"((?:title|rev(?:ision)?|date|sheet|company|drawn(?: by)?|size|file|id|author|project|version|checked(?: by)?|approved(?: by)?|designed by|engineer|number|organi[sz]ation|created?(?: at| date)?|updated?(?: at| date)?|board|page|reviewed|schematic|document(?: number)?)(?=\s*:|$)):?\s*(.*)", re.I | re.S)


_WORD = re.compile(r"[^\W\d_]{2}")


def _cross(a, b, c, d) -> bool:
    """Whether the way from a to b crosses the line from c to d"""
    side = lambda p, q, r: (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
    return side(a, b, c) * side(a, b, d) < 0 and side(c, d, a) * side(c, d, b) < 0


def _joined_lines(some: list) -> str:
    """A line that goes on in small letters is the same sentence. The others keep their break."""
    text = some[0].text
    for x in some[1:]:
        text += (" " if x.text[:1].islower() else "\n") + x.text
    return text


def _place(ref: str) -> tuple:
    """C2 comes before C10."""
    parts = [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", ref)]
    return str(type(parts[0])), parts[0], [str(x).rjust(6) for x in parts[1:]]


def clean(text: str) -> str:
    """~{RESET} of KiCad is RESET# everywhere else."""
    text = re.sub(r"~\{([^}]*)\}|~([\w/+-]+)~?", lambda m: (m[1] or m[2]) + "#", text)
    return " ".join(text.split())[:60]


def read(path) -> Optional[Circuit]:
    """The circuit of a PDF file, or None when it is no circuit diagram."""
    parts, nets, small, leaves, loose, spots, words = [], [], [], [], [], {}, Counter()
    with pdfs.open(path) as doc:
        sheets = []
        for n, page in enumerate(doc, 1):
            if n > 40:
                break
            s = _Sheet(page, n)
            if len(s.lines) < 20 or not s.texts:
                continue
            some = s.read_parts()
            votes, main = s.find_wires(some)
            if any(c in s.wire_colors for _, c in s.boxes) and main not in s.wire_colors:
                s.start([b for b in s.boxes if b[1] not in s.wire_colors])      # four wires can look like a box
                some = s.read_parts()
                votes, main = s.find_wires(some)
            sheets.append((s, some, votes, main))
        whole = Counter()
        for _, _, votes, main in sheets:
            whole.update({c: v for c, v in votes.items() if c != main})
        colors = {c for c, v in whole.items() if v >= max(2, 0.15 * sum(whole.values()))}
        for s, some, votes, main in sheets:
            if colors and not s.wires:
                s.set_wires(some, colors, main)
            found = s.trace(some)
            for p in some:
                for q in p.pins:
                    q.net += len(nets)
            nets += found
            parts += some
            small += s.values(some)
            loose += [t.text for t in s.texts if t.used == "ref" and re.match(r"(?:R|C|L|D|F|FB|SW|LED|S|JP)\d", t.text) and s.held[t.text] < 2]
            leaves += [x for x in [s.leaf()] if x]
            words.update(w for t in s.texts for w in t.text.split())
            for ref, box in [*((p.ref, p.box) for p in some), *((t.text, t.box) for t in s.texts if t.used == "ref")]:
                spots.setdefault(ref, (s.number, s.share(box)))
    parts = [p for p in parts if p.ref]
    real = [p for p in parts if USUAL.match(p.ref) and REF.fullmatch(p.ref) and sum(q.number.isdigit() for q in p.pins) > 1]      # no table with "Q1", no chart
    if not real or sum(len(p.pins) for p in parts) < 4 or sum(bool(nets[q.net].names or nets[q.net].others or len(nets[q.net].pins) > 1) for p in real for q in p.pins) < 3:
        return None
    out = _joined(parts, nets)
    refs = {p.ref for p in parts}
    out.small, out.leaves = [x for x in small if x[0] not in refs or x[1]], leaves
    out.spots, out.words = spots, words
    out.loose = [r for r, _, _ in out.everything() if r in loose and r not in refs]
    return out


def _joined(parts: list, nets: list) -> Circuit:
    """Lines with the same name are one line, also on other pages."""
    join, first = _Groups(), {}
    for i, n in enumerate(nets):
        n.names = [x for x in n.names if x != "PWR_FLAG"]
        if len({x.lower() for x in n.names}) > 1 and not all(GROUND.fullmatch(x) for x in n.names) and not all(POWER.fullmatch(x) and not GROUND.fullmatch(x) for x in n.names):
            n.names, n.unclear = [], True                       # two names on one line: here something was read wrong
        join.find(i)
        for x in n.names:
            if x in first:
                join.unite(i, first[x])
            first.setdefault(x, i)
    out, number = [], {}
    for i, n in enumerate(nets):
        k = join.find(i)
        if k not in number:
            number[k] = len(out)
            out.append(Net())
        o = out[number[k]]
        o.names += [x for x in n.names if x not in o.names]
        o.pins += [(p, q) for p, q in n.pins if p.ref]
        o.others += [x for x in n.others if x not in o.others]
        o.unclear |= n.unclear
    for p in parts:
        for q in p.pins:
            q.net = number[join.find(q.net)]
    return Circuit(sorted(parts, key=lambda p: _place(p.ref)), out)
