"""Everything Klade does with PDF files, on top of PDFium, the PDF part of Chrome. All places are points from the top left corner
of the page as it is shown, also when the page is turned. PDFium can only do one thing at a time, so there is one lock for all."""
import base64
import ctypes
import io
import threading
import zlib
from functools import wraps
from math import atan2, cos, degrees, hypot, sin
from typing import NamedTuple, Optional

import pypdfium2 as _start  # noqa: F401 - it gets the library ready
import pypdfium2.raw as c
from PIL import Image

from .util import UserError

_lock = threading.RLock()
A4 = 595, 842
_BLANK = zlib.decompress(base64.b85decode(                       # a font without shapes, made for Klade: for the words behind a scan
    "c-muNWME)mXK-L(VlYV0sZ3)414a%Ik&&91qI+0&50G60#AX>l0p^#C-+=5bK&+CHTT;RJ1+3u*5VPgvCnrMng9x_V#EJq2W}wLo3^#ySp&-Aw1jq-;^MLqZWk4KXlxiQ("
    "Z}XLbnfV1s_IX%d9x@FD5R;(BLsUX-hgygP7{MY;a6S_Qx`HnZn1Go9F8}~opC7X"))


def _alone(f):
    @wraps(f)
    def inner(*a, **k):
        with _lock:
            return f(*a, **k)
    return inner


class Rect(NamedTuple):
    x0: float
    y0: float
    x1: float
    y1: float

    width = property(lambda s: s.x1 - s.x0)
    height = property(lambda s: s.y1 - s.y0)
    area = property(lambda s: max(0, s.x1 - s.x0) * max(0, s.y1 - s.y0))

    def cut(self, o) -> "Rect":
        """What both have in common. Its area is 0 when that is nothing."""
        x0, y0 = max(self[0], o[0]), max(self[1], o[1])
        return Rect(x0, y0, max(x0, min(self[2], o[2])), max(y0, min(self[3], o[3])))

    def around(self, o) -> "Rect":
        return Rect(min(self[0], o[0]), min(self[1], o[1]), max(self[2], o[2]), max(self[3], o[3]))

    def wider(self, x: float, y: float) -> "Rect":
        return Rect(self[0] - x, self[1] - y, self[2] + x, self[3] + y)


class Letter(NamedTuple):
    text: str
    box: tuple
    at: tuple                                   # where it begins on its line
    font: tuple                                 # (size, name, bold, direction)
    apart: bool = False                         # PDFium sees a space in front of it
    part: int = 0                               # which drawn thing of the page it is in
    ink: str = ""                               # its color, "" for black


class Line(NamedTuple):
    box: tuple
    letters: list                               # also the spaces nobody wrote, with a box of None

    text = property(lambda s: "".join(x.text for x in s.letters))
    size = property(lambda s: round(max((x.font[0] for x in s.letters if x.text.strip()), default=0), 1))
    bold = property(lambda s: any(x.font[2] for x in s.letters if x.text.strip()))


class Locked(ValueError):
    """The file needs a password."""


def _text(call, *args) -> str:
    """The functions of PDFium that give a text say first how long it is."""
    size = call(*args, None, 0)
    if size <= 2:
        return ""
    data = ctypes.create_string_buffer(size)
    call(*args, ctypes.cast(data, call.argtypes[-2]), size)
    return data.raw[:size - 2].decode("utf-16-le", "replace")


def _number(thing) -> int:
    return ctypes.cast(thing, ctypes.c_void_p).value


def _over(boxes) -> tuple:
    boxes = list(boxes)
    return min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)


class Page:
    def __init__(self, pdf: "Pdf", number: int):
        self.pdf, self.number, self._letters, self._lines, self._drawn = pdf, number, None, None, None
        with _lock:
            page, r = pdf._page(number), c.FS_RECTF()
            c.FPDF_GetPageBoundingBox(page, r)
            self.turn = c.FPDFPage_GetRotation(page) % 4
        self._in = r.left, r.bottom, r.right, r.top
        wide, high = r.right - r.left, r.top - r.bottom
        self.rect = Rect(0, 0, *((wide, high) if self.turn % 2 == 0 else (high, wide)))

    # ── places ───────────────────────────────────────────────────────────────────────────────
    def _shown(self, x: float, y: float) -> tuple:
        x0, y0, x1, y1 = self._in
        return ((x - x0, y1 - y), (y - y0, x - x0), (x1 - x, y - y0), (y1 - y, x1 - x))[self.turn]

    def _inside(self, x: float, y: float) -> tuple:
        x0, y0, x1, y1 = self._in
        return ((x0 + x, y1 - y), (x0 + y, y0 + x), (x1 - x, y0 + y), (x1 - y, y1 - x))[self.turn]

    def _box(self, x0, y0, x1, y1, m=None) -> Rect:
        spots = [self._shown(*(_moved(m, x, y) if m else (x, y))) for x, y in ((x0, y0), (x1, y0), (x0, y1), (x1, y1))]
        return Rect(min(x for x, _ in spots), min(y for _, y in spots), max(x for x, _ in spots), max(y for _, y in spots))

    # ── words ────────────────────────────────────────────────────────────────────────────────
    @_alone
    def letters(self) -> list:
        if self._letters is not None:
            return self._letters
        out, page = [], self.pdf._page(self.number)
        order = {_number(thing): i for i, (thing, kind, _) in enumerate(self._things()) if kind == c.FPDF_PAGEOBJ_TEXT}
        words = c.FPDFText_LoadPage(page)
        if not words:
            self._letters = out
            return out
        try:
            loose, x, y, m, flags, before, font, apart, half, ink = c.FS_RECTF(), ctypes.c_double(), ctypes.c_double(), c.FS_MATRIX(), ctypes.c_int(), 0, None, False, 0, ""
            rgba = [ctypes.c_uint() for _ in range(4)]
            for i in range(c.FPDFText_CountChars(words)):
                piece = c.FPDFText_GetTextObject(words, i)
                code = c.FPDFText_GetUnicode(words, i)
                if not piece or code < 32 and code not in (2, 9):         # PDFium adds spaces and line ends of its own
                    apart |= code == 32
                    continue
                if 0xd800 <= code < 0xdc00:                     # an emoji comes in two halves
                    half = code
                    continue
                at = _number(piece)
                if at != before:
                    before = at
                    size = c.FPDFText_GetFontInfo(words, i, None, 0, flags)
                    name = ctypes.create_string_buffer(max(1, size))
                    c.FPDFText_GetFontInfo(words, i, name, size, flags)
                    name = name.value.decode("utf-8", "replace")
                    c.FPDFText_GetMatrix(words, i, m)
                    (ax, ay), (bx, by) = self._shown(0, 0), self._shown(m.a, m.b)
                    font = round(c.FPDFText_GetFontSize(words, i) * (hypot(m.c, m.d) or 1), 2), name, "bold" in name.lower() or bool(flags.value & 1 << 18), round(degrees(atan2(by - ay, bx - ax))) % 360
                    ink = "%02X%02X%02X" % tuple(v.value for v in rgba[:3]) if c.FPDFText_GetFillColor(words, i, *rgba) and any(v.value > 24 for v in rgba[:3]) else ""
                c.FPDFText_GetLooseCharBox(words, i, loose)
                c.FPDFText_GetCharOrigin(words, i, x, y)
                if 0xdc00 <= code < 0xe000:
                    code = 0x10000 + (half - 0xd800 << 10) + code - 0xdc00 if half else 0xfffd
                text = "-" if code == 2 else chr(code)          # 2: PDFium's sign for a hyphen at the end of a line
                out.append((order.get(at, 0), Letter(text, tuple(self._box(loose.left, loose.bottom, loose.right, loose.top)), self._shown(x.value, y.value), font, apart, order.get(at, 0), ink)))
                apart, half = False, 0
        finally:
            c.FPDFText_ClosePage(words)
        out = [x for _, x in sorted(out, key=lambda x: x[0])]   # PDFium moves pieces of text around
        self._letters = out
        return out

    def blocks(self) -> list:
        """[[Line]]: lines close below each other belong together."""
        if self._lines is None:
            self._lines = _together(self.letters())
        return self._lines

    def words(self) -> list:
        """[(x0, y0, x1, y1, text, block, line)] in the order of the file"""
        out = []
        for b, block in enumerate(self.blocks()):
            for n, line in enumerate(block):
                some = []
                for x in [*line.letters, None]:
                    if x is not None and not x.text.isspace():
                        some.append(x)
                    elif some:
                        out.append((*_over(o.box for o in some), "".join(o.text for o in some), b, n))
                        some = []
        return out

    def text(self, within: Optional[tuple] = None) -> str:
        """Line by line in the order of the file. within: only letters whose middle is in that box"""
        blocks = self.blocks()
        if within:
            x0, y0, x1, y1 = within
            blocks = _together([x for x in self.letters() if x0 <= (x.box[0] + x.box[2]) / 2 <= x1 and y0 <= (x.box[1] + x.box[3]) / 2 <= y1])
        return "".join(line.text + "\n" for block in blocks for line in block)

    def lined_up(self) -> str:
        """The page as it looks: what stands side by side is one line, with wide gaps kept as several spaces."""
        rows = []
        for w in sorted(self.words(), key=lambda w: (w[3], w[0])):
            if rows and (abs(rows[-1][0][1] - w[1]) <= 3 or abs(rows[-1][0][3] - w[3]) <= 3):
                rows[-1].append(w)
            else:
                rows.append([w])
        out, end = "", None
        for row in rows:
            row.sort(key=lambda w: w[0])
            x0, y0, x1, y1 = _over(row)
            out += "" if end is None else "\n\n" if y0 - end > 0.9 * (y1 - y0) else "\n"
            for a, b in zip([None, *row], row):
                wide = (b[2] - b[0]) / len(b[4])
                out += ("" if a is None else " " * max(1, round((b[0] - a[2]) / max(wide, 1)))) + b[4]
            end = y1
        return out + "\n" if out else ""

    # ── lines and pictures ───────────────────────────────────────────────────────────────────
    def _things(self, within=None, m=None, deep: int = 0):
        """(object, kind, its matrix) of everything on the page, also inside of groups"""
        page = within or self.pdf._page(self.number)
        count, get = (c.FPDFFormObj_CountObjects, c.FPDFFormObj_GetObject) if within else (c.FPDFPage_CountObjects, c.FPDFPage_GetObject)
        for i in range(min(count(page), 60_000)):
            thing = get(page, i)
            kind = c.FPDFPageObj_GetType(thing)
            if kind == c.FPDF_PAGEOBJ_FORM:
                if deep < 8:
                    own = c.FS_MATRIX()
                    c.FPDFPageObj_GetMatrix(thing, own)
                    yield from self._things(thing, _after((own.a, own.b, own.c, own.d, own.e, own.f), m), deep + 1)
            else:
                yield thing, kind, m

    def _place(self, thing, m) -> Optional[Rect]:
        v = [ctypes.c_float() for _ in range(4)]
        return self._box(*(x.value for x in v), m) if c.FPDFPageObj_GetBounds(thing, *v) else None

    def lines(self) -> tuple:
        """([(x, top, bottom)], [(y, left, right)]): the lines drawn on the page. Programs often draw them as very thin boxes."""
        return self._draws()[:2]

    def areas(self) -> list:
        """The places with a color behind the text"""
        return [box for _, box in self._draws()[2]]

    def fills(self) -> list:
        """[(color, place)] of them"""
        return [("%02X%02X%02X" % color[:3], box) for color, box in self._draws()[2]]

    def _paths(self, thing, m) -> list:
        """[[places, whether it is bent]] of one drawn thing"""
        own, x, y, paths = c.FS_MATRIX(), ctypes.c_float(), ctypes.c_float(), []
        c.FPDFPageObj_GetMatrix(thing, own)
        whole = _after((own.a, own.b, own.c, own.d, own.e, own.f), m)
        for i in range(min(c.FPDFPath_CountSegments(thing), 5000)):
            part = c.FPDFPath_GetPathSegment(thing, i)
            kind = c.FPDFPathSegment_GetType(part)
            c.FPDFPathSegment_GetPoint(part, x, y)
            spot = self._shown(*_moved(whole, x.value, y.value))
            if kind == c.FPDF_SEGMENT_MOVETO or not paths:
                paths.append([[spot], False])
            else:
                paths[-1][0].append(spot)
                paths[-1][1] |= kind == c.FPDF_SEGMENT_BEZIERTO
            if c.FPDFPathSegment_GetClose(part):
                paths[-1][0].append(paths[-1][0][0])
        return paths

    @_alone
    def strokes(self, most: int = 60_000) -> list:
        """[(places, color, whether it is bent, whether it is only filled, which drawn thing it is in)] of all lines, also slanted ones"""
        out, fill, stroke, rgba = [], ctypes.c_int(), ctypes.c_int(), [ctypes.c_uint() for _ in range(4)]
        for number, (thing, kind, m) in enumerate(self._things()):
            if kind != c.FPDF_PAGEOBJ_PATH or len(out) > most:
                continue
            c.FPDFPath_GetDrawMode(thing, fill, stroke)
            if not fill.value and not stroke.value:
                continue
            (c.FPDFPageObj_GetStrokeColor if stroke.value else c.FPDFPageObj_GetFillColor)(thing, *rgba)
            color = tuple(v.value for v in rgba[:3])
            if min(color) <= 247 and rgba[3].value:
                out += [(spots, color, curved, not stroke.value, number) for spots, curved in self._paths(thing, m) if len(spots) > 1]
        return out

    @_alone
    def _draws(self, most: int = 40_000) -> tuple:
        if self._drawn:
            return self._drawn
        down, across, colored = [], [], []

        def add(xa, ya, xb, yb):
            xa, xb, ya, yb = min(xa, xb), max(xa, xb), min(ya, yb), max(ya, yb)
            if xb - xa < 2.5 < yb - ya:
                down.append(((xa + xb) / 2, ya, yb))
            elif yb - ya < 2.5 < xb - xa:
                across.append(((ya + yb) / 2, xa, xb))
            return xa, ya, xb, yb

        fill, stroke, rgba = ctypes.c_int(), ctypes.c_int(), [ctypes.c_uint() for _ in range(4)]
        for thing, kind, m in self._things():
            if kind != c.FPDF_PAGEOBJ_PATH or len(down) + len(across) > most:
                continue
            c.FPDFPath_GetDrawMode(thing, fill, stroke)
            if not fill.value and not stroke.value:
                continue
            if (c.FPDFPageObj_GetFillColor if fill.value else c.FPDFPageObj_GetStrokeColor)(thing, *rgba) and (min(v.value for v in rgba[:3]) > 247 or not rgba[3].value):
                continue                                        # white lines are there for the layout, nobody sees them
            for spots, curved in self._paths(thing, m):
                if curved or len(spots) < 2:
                    continue
                box = _over((*s, *s) for s in spots)
                square = len({(round(a, 1), round(b, 1)) for a, b in spots}) <= 4 and all(min(abs(a[0] - b[0]), abs(a[1] - b[1])) < 0.1 for a, b in zip(spots, spots[1:]))
                if len(spots) > 2 and square and box[2] - box[0] >= 2.5 and box[3] - box[1] >= 2.5 and len(spots) >= 4:
                    if stroke.value:                            # a box drawn as one
                        down += [(box[0], box[1], box[3]), (box[2], box[1], box[3])]
                        across += [(box[1], box[0], box[2]), (box[3], box[0], box[2])]
                    elif (box[2] - box[0]) * (box[3] - box[1]) < 0.8 * self.rect.area:
                        colored.append((tuple(v.value for v in rgba), box))
                elif len(spots) > 2 and square:
                    add(*box)
                elif stroke.value:
                    for a, b in zip(spots, spots[1:]):
                        add(*a, *b)
        self._drawn = down, across, _one_color(colored)
        return self._drawn

    @_alone
    def pictures(self) -> list:
        """[(place, width, height)] of the photos and scans, the size in pixels"""
        out = []
        for thing, kind, m in self._things():
            if kind == c.FPDF_PAGEOBJ_IMAGE and (box := self._place(thing, m)):
                w, h = ctypes.c_uint(), ctypes.c_uint()
                c.FPDFImageObj_GetImagePixelSize(thing, w, h)
                out.append((box, w.value, h.value))
        return out

    @_alone
    def drawings(self, near: float = 3) -> list:
        """The places of drawn things. What touches or nearly touches is one drawing."""
        out = []
        for thing, kind, m in self._things():
            if kind not in (c.FPDF_PAGEOBJ_PATH, c.FPDF_PAGEOBJ_SHADING) or not (box := self._place(thing, m)):
                continue
            while True:
                touched = [o for o in out if o[0] <= box[2] + near and o[2] >= box[0] - near and o[1] <= box[3] + near and o[3] >= box[1] - near]
                if len(touched) == 1 and touched[0].around(box) == touched[0]:
                    break
                for o in touched:
                    out.remove(o)
                    box = box.around(o)
                if not touched:
                    out.append(box)
                    break
        return [o for o in out if o.width > near and o.height > near]

    @_alone
    def draw(self, dpi: float = 0, wide: float = 0, part: Optional[tuple] = None) -> Image.Image:
        """The page as a picture, so many pixels wide or so fine. part: only that place of it"""
        k = wide / self.rect.width if wide else dpi / 72
        part = Rect(*part).cut(self.rect) if part else self.rect
        w, h = max(1, round(part.width * k)), max(1, round(part.height * k))
        data = ctypes.create_string_buffer(w * h * 4)
        sheet = c.FPDFBitmap_CreateEx(w, h, c.FPDFBitmap_BGRx, data, w * 4)
        try:
            c.FPDFBitmap_FillRect(sheet, 0, 0, w, h, 0xffffffff)
            c.FPDF_RenderPageBitmap(sheet, self.pdf._page(self.number), -round(part.x0 * k), -round(part.y0 * k), max(1, round(self.rect.width * k)), max(1, round(self.rect.height * k)), 0, c.FPDF_ANNOT)
        finally:
            c.FPDFBitmap_Destroy(sheet)
        return Image.frombuffer("RGB", (w, h), data, "raw", "BGRX", w * 4, 1).copy()

    # ── links and notes ──────────────────────────────────────────────────────────────────────
    @_alone
    def extras(self) -> list:
        """[(number, address of the link or None, what a note says)]"""
        out = []
        for i, note, kind in self._notes(True):
            address = None
            if kind == c.FPDF_ANNOT_LINK:
                link, address = c.FPDFAnnot_GetLink(note), ""
                if link and (action := c.FPDFLink_GetAction(link)) and (size := c.FPDFAction_GetURIPath(self.pdf._doc, action, None, 0)) > 1:
                    data = ctypes.create_string_buffer(size)
                    c.FPDFAction_GetURIPath(self.pdf._doc, action, data, size)
                    address = data.value.decode("utf-8", "replace")
            said = " ".join(_text(c.FPDFAnnot_GetStringValue, note, key) for key in (b"Contents", b"T", b"Subj", b"V"))
            out.append((i, address, said.strip()))
        return out

    def _notes(self, whole: bool = False):
        page = self.pdf._page(self.number)
        for i in range(c.FPDFPage_GetAnnotCount(page)):
            if note := c.FPDFPage_GetAnnot(page, i):
                kind = c.FPDFAnnot_GetSubtype(note)
                yield (i, note, kind) if whole else (i, kind)
                c.FPDFPage_CloseAnnot(note)

    @_alone
    def remove_extras(self, numbers: list):
        for i in sorted(numbers, reverse=True):
            c.FPDFPage_RemoveAnnot(self.pdf._page(self.number), i)

    @_alone
    def flatten(self):
        """What was typed into a form and what notes show becomes part of the page."""
        c.FPDFPage_Flatten(self.pdf._page(self.number), c.FLAT_NORMALDISPLAY)
        self.pdf._leave()
        self._letters = self._lines = self._drawn = None

    @_alone
    def turn_by(self, angle: int):
        c.FPDFPage_SetRotation(self.pdf._page(self.number), (self.turn + angle // 90) % 4)
        self.pdf._leave()
        self.__init__(self.pdf, self.number)

    @_alone
    def write(self, x: float, y: float, text: str, size: float):
        """A few letters in Helvetica, standing upright on the page as it is shown"""
        page = self.pdf._page(self.number)
        thing = c.FPDFPageObj_NewTextObj(self.pdf._doc, b"Helvetica", size)
        data = (text + "\0").encode("utf-16-le")
        c.FPDFText_SetText(thing, ctypes.cast(ctypes.create_string_buffer(data, len(data)), ctypes.POINTER(ctypes.c_ushort)))
        a, b = ((1, 0), (0, 1), (-1, 0), (0, -1))[self.turn]
        c.FPDFPageObj_Transform(thing, a, b, -b, a, *self._inside(x, y))
        c.FPDFPage_InsertObject(page, thing)
        c.FPDFPage_GenerateContent(page)
        self._letters = self._lines = self._drawn = None

    @_alone
    def put(self, piece: "Piece", x: float, y: float, k: float = 1):
        """A piece of another PDF on top of this page, upright as the page is shown. x, y: its upper left corner, k: how much larger"""
        page = self.pdf._page(self.number)
        thing = c.FPDF_NewFormObjectFromXObject(piece.x)
        if not thing:
            raise ValueError("This piece cannot be put on the page.")
        zero, right, up = self._inside(x, y + k * piece.high), self._inside(x + k, y + k * piece.high), self._inside(x, y + k * (piece.high - 1))
        c.FPDFPageObj_Transform(thing, right[0] - zero[0], right[1] - zero[1], up[0] - zero[0], up[1] - zero[1], *zero)
        c.FPDFPage_InsertObject(page, thing)
        if not c.FPDFPage_GenerateContent(page):
            raise ValueError("This page cannot be written.")
        self._letters = self._lines = self._drawn = None


def _one_color(areas: list) -> list:
    """Every cell of a row is colored on its own. Side by side and in the same color they are one area."""
    out = []
    for color, box in sorted(areas, key=lambda a: (a[0], round(a[1][1]), round(a[1][3]), a[1][0])):
        last = out[-1] if out else None
        if last and last[0] == color and abs(last[1][1] - box[1]) < 1.5 and abs(last[1][3] - box[3]) < 1.5 and box[0] < last[1][2] + 1.5:
            last[1] = (last[1][0], last[1][1], max(last[1][2], box[2]), last[1][3])
        else:
            out.append([color, tuple(box)])
    return [(color, tuple(box)) for color, box in out]


def _moved(m: tuple, x: float, y: float) -> tuple:
    return m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]


def _after(m: tuple, n: Optional[tuple]) -> tuple:
    """First m, then n"""
    if not n:
        return m
    return (m[0] * n[0] + m[1] * n[2], m[0] * n[1] + m[1] * n[3], m[2] * n[0] + m[3] * n[2], m[2] * n[1] + m[3] * n[3],
            m[4] * n[0] + m[5] * n[2] + n[4], m[4] * n[1] + m[5] * n[3] + n[5])


def _together(letters: list) -> list:
    """[[Line]]. A gap inside a line is a space, a wide one begins a new line, and a jump further down a new block. The next line of
    a paragraph begins below the first word, or below the word behind a bullet. When it goes on in small letters it may also stand a
    little aside, as below an indented first line."""
    blocks, line, last, end, begins, before = [], None, None, 0.0, [], None          # before: the last letter that is no space, and where it ends
    for x in letters:
        size, _, _, turned = x.font
        size = size or 1
        if turned:
            a, b = cos(turned * 0.017453292519943295), sin(turned * 0.017453292519943295)
            along, across = x.at[0] * a + x.at[1] * b, x.at[1] * a - x.at[0] * b
            over = along + 0.55 * size if turned % 90 else max(px * a + py * b for px in (x.box[0], x.box[2]) for py in (x.box[1], x.box[3]))
        else:
            (along, across), over = x.at, x.box[2]
        if last is not None and line[-1].at == x.at and line[-1].box == x.box:            # one shape for two letters, like "ti"
            line.append(x)
            continue
        if last is not None and last[2] == turned:
            gap, step = (along - end) / size, (across - last[1]) / size
            if abs(step) < 0.5 and -0.5 < gap < 0.8:
                if gap > (0.05 if x.apart else 0.15) and not x.text.isspace() and not line[-1].text.isspace():
                    line.append(Letter(" ", None, x.at, x.font))
                if not x.text.isspace():
                    if line[-1].text.isspace() and (along - before[1] > 0.5 * size or before[0] == ":" or len(line) <= 5 and len("".join(o.text for o in line).split()) == 1):
                        begins.append(along)                    # behind a bullet, a number or "Address:". The next line can begin there
                    before = x.text, over
                line.append(x)
                last, end = (along, across, turned), over
                continue
            if x.text.isspace():                                # between two pieces of text, it belongs to none
                continue
            if abs(step) < 0.5 or 0 < step <= 1.5 and (any(abs(along - b) < 0.5 for b in begins) or x.text.islower() and end - begins[0] > 20 * size and abs(along - begins[0]) < 12 * size):
                blocks[-1].append(line := [x])
            else:
                blocks.append([line := [x]])
        elif x.text.isspace():
            continue
        else:
            blocks.append([line := [x]])
        last, end, begins, before = (along, across, turned), over, [along], (x.text, over)
    return [[Line(_over(x.box for x in line if x.box and x.text.strip()), line) for line in block] for block in blocks]


class Piece(NamedTuple):
    """A page of another PDF, ready to be put on many pages. Its fonts and pictures are in the file only once."""
    x: object
    wide: float
    high: float


class Pdf:
    """with open(path) as pdf: for page in pdf"""

    def __init__(self, data: Optional[bytes] = None):
        self._data, self._at, self._now, self._pieces = data, None, None, []
        with _lock:
            if data is None:
                self._doc = c.FPDF_CreateNewDocument()
                return
            self._doc = c.FPDF_LoadMemDocument64(data, len(data), None)
            if not self._doc:
                raise Locked("password") if c.FPDF_GetLastError() == c.FPDF_ERR_PASSWORD else ValueError("This is no PDF, or it is damaged.")
            if c.FPDF_GetFormType(self._doc) != c.FORMTYPE_NONE:                         # what was typed into a form is text like all other text
                for page in self:
                    if any(kind == c.FPDF_ANNOT_WIDGET for _, kind in page._notes()):
                        page.flatten()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    @_alone
    def close(self):
        if self._doc:
            self._leave()
            for x in self._pieces:
                c.FPDF_CloseXObject(x)
            self._pieces = []
            c.FPDF_CloseDocument(self._doc)
            self._doc = self._data = None

    def _leave(self):
        if self._now:
            c.FPDF_ClosePage(self._now)
        self._at = self._now = None

    def _page(self, number: int):
        """The page PDFium works with. Only one is open at a time."""
        if self._at != number:
            self._leave()
            self._now = c.FPDF_LoadPage(self._doc, number)
            if not self._now:
                raise UserError(f"Page {number + 1} of this PDF is damaged and cannot be read.")
            self._at = number
        return self._now

    @_alone
    def __len__(self) -> int:
        return c.FPDF_GetPageCount(self._doc)

    def __getitem__(self, number: int) -> Page:
        count = len(self)
        if not -count <= number < count:
            raise IndexError(number)
        return Page(self, number % count)

    def __iter__(self):
        return (self[i] for i in range(len(self)))

    @_alone
    def said(self, key: str) -> str:
        """Title, Author, Creator, Producer …"""
        return _text(c.FPDF_GetMetaText, self._doc, key.encode())

    @_alone
    def attached(self) -> list:
        """[(name, bytes)] of the files inside"""
        out, size = [], ctypes.c_ulong()
        for i in range(c.FPDFDoc_GetAttachmentCount(self._doc)):
            file = c.FPDFDoc_GetAttachment(self._doc, i)
            name = _text(c.FPDFAttachment_GetName, file)
            if c.FPDFAttachment_GetFile(file, None, 0, size) and 0 < size.value < 50_000_000:
                data = ctypes.create_string_buffer(size.value)
                c.FPDFAttachment_GetFile(file, data, size.value, size)
                out.append((name, data.raw[:size.value]))
        return out

    @_alone
    def add(self, other: "Pdf", pages=None):
        """Pages of another file at the end of this one, all or the ones with these numbers."""
        pages = list(range(len(other)) if pages is None else pages)
        if pages:
            other._leave()                                      # what was changed on the open page is written down
            if not c.FPDF_ImportPagesByIndex(self._doc, other._doc, (ctypes.c_int * len(pages))(*pages), len(pages), len(self)):
                raise ValueError("These pages cannot be copied.")

    @_alone
    def piece(self, other: "Pdf", number: int = 0) -> Piece:
        """A page of another file, for Page.put"""
        size = other[number].rect
        other._leave()
        x = c.FPDF_NewXObjectFromPage(self._doc, other._doc, number)
        if not x:
            raise ValueError("This page cannot be used as a piece.")
        self._pieces.append(x)
        return Piece(x, size.width, size.height)

    @_alone
    def signed(self) -> bool:
        """Whether somebody signed this file electronically. Every change breaks such a signature."""
        return c.FPDF_GetSignatureCount(self._doc) > 0

    @_alone
    def data(self) -> bytes:
        self._leave()
        out = io.BytesIO()

        def write(_, data, size):
            out.write(ctypes.string_at(data, size))
            return 1
        target = c.FPDF_FILEWRITE(version=1)
        target.WriteBlock = type(target.WriteBlock)(write)
        if not c.FPDF_SaveAsCopy(self._doc, target, c.FPDF_NO_INCREMENTAL):
            raise ValueError("The PDF cannot be written.")
        return out.getvalue()

    def save(self, path):
        with open_file(path, "wb") as f:
            f.write(self.data())


open_file = open


def open(path) -> Pdf:  # noqa: A001 - pdf.open(path) reads like the files of Python
    """A file, or its bytes. The file itself is not kept open."""
    if isinstance(path, (bytes, bytearray)):
        return Pdf(bytes(path))
    with open_file(path, "rb") as f:
        return Pdf(f.read())


def sheet(picture: Image.Image, size: tuple, place: Optional[tuple] = None, words: list = (), quality: int = 78, jpeg: Optional[bytes] = None, sharp: bool = False) -> bytes:
    """A PDF of one page with a picture, and words behind it that can be searched and copied: [(x0, y0, x1, y1, text)].
    jpeg: the bytes of the picture, when it is one already. sharp: without losses, unless that is much larger"""
    wide, high = size
    x0, y0, x1, y1 = place or (0, 0, wide, high)
    if jpeg is None:
        data = io.BytesIO()
        picture = picture if picture.mode in ("L", "RGB") else picture.convert("RGB")
        picture.save(data, "JPEG", quality=quality)
        jpeg = data.getvalue()
    space, how = "DeviceGray" if picture.mode == "L" else "DeviceRGB", "/Filter /DCTDecode"
    if sharp:
        data = io.BytesIO()
        picture.save(data, "PNG")
        raw, at, own = data.getvalue(), 8, b""
        while at < len(raw):                                    # a PDF takes what stands inside of a PNG
            size = int.from_bytes(raw[at:at + 4], "big")
            own += raw[at + 8:at + 8 + size] if raw[at + 4:at + 8] == b"IDAT" else b""
            at += size + 12
        if len(own) < 2 * len(jpeg):
            jpeg, how = own, f"/Filter /FlateDecode /DecodeParms << /Predictor 15 /Colors {len(picture.mode)} /BitsPerComponent 8 /Columns {picture.width} >>"
    text = []
    for a, b, d, e, word in words:
        word = "".join(x if ord(x) < 0x10000 else "\ufffd" for x in word)
        tall = max(1.0, e - b)
        if word and d > a:
            text.append(f"/F {tall:.2f} Tf {200 * (d - a) / (len(word) * tall):.2f} Tz 1 0 0 1 {a:.2f} {high - e:.2f} Tm <{(word + ' ').encode('utf-16-be').hex()}> Tj")
    page = f"q {x1 - x0:.2f} 0 0 {y1 - y0:.2f} {x0:.2f} {high - y1:.2f} cm /I Do Q\n" + (f"BT 3 Tr\n{chr(10).join(text)}\nET" if text else "")
    names = ("/CIDInit /ProcSet findresource begin 12 dict begin begincmap /CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def /CMapName /Adobe-Identity-UCS def "
             "/CMapType 2 def 1 begincodespacerange <0000> <FFFF> endcodespacerange 1 beginbfrange <0000> <FFFF> <0000> endbfrange endcmap CMapName currentdict /CMap defineresource pop end end")

    def stream(data: bytes, more: str = "", packed: bool = True) -> bytes:
        data = zlib.compress(data, 6) if packed else data
        return f"<< {more} {'/Filter /FlateDecode ' if packed else ''}/Length {len(data)} >>\nstream\n".encode() + data + b"\nendstream"
    things = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
              f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {wide:.2f} {high:.2f}] /Contents 4 0 R /Resources << /XObject << /I 5 0 R >> {'/Font << /F 6 0 R >> ' if text else ''}>> >>".encode(), stream(page.encode()),
              stream(jpeg, f"/Type /XObject /Subtype /Image /Width {picture.width} /Height {picture.height} /ColorSpace /{space} /BitsPerComponent 8 {how}", False)]
    if text:
        things += [b"<< /Type /Font /Subtype /Type0 /BaseFont /KladeBlank /Encoding /Identity-H /DescendantFonts [7 0 R] /ToUnicode 10 0 R >>",
                   b"<< /Type /Font /Subtype /CIDFontType2 /BaseFont /KladeBlank /CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) /Supplement 0 >> /FontDescriptor 8 0 R /DW 500 /CIDToGIDMap 9 0 R >>",
                   b"<< /Type /FontDescriptor /FontName /KladeBlank /Flags 4 /FontBBox [0 0 500 1000] /ItalicAngle 0 /Ascent 1000 /Descent 0 /CapHeight 1000 /StemV 80 /FontFile2 11 0 R >>",
                   stream(b"\0\1" * 65536), stream(names.encode()), stream(_BLANK, f"/Length1 {len(_BLANK)}")]
    out, at = bytearray(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n"), []
    for i, thing in enumerate(things, 1):
        at.append(len(out))
        out += f"{i} 0 obj\n".encode() + thing + b"\nendobj\n"
    end = len(out)
    out += f"xref\n0 {len(at) + 1}\n0000000000 65535 f \n".encode() + b"".join(f"{x:010} 00000 n \n".encode() for x in at)
    return bytes(out + f"trailer\n<< /Size {len(at) + 1} /Root 1 0 R >>\nstartxref\n{end}\n%%EOF\n".encode())
