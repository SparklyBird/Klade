"""What a Word file looks like: letters, colors, borders and indents of every paragraph and cell. A look can come from the text
itself, from its style, from the style of the table, or from the settings of the whole document, in this order."""
import re
from collections import Counter
from dataclasses import dataclass, replace
from typing import Optional

from docx.oxml.ns import qn
from lxml import etree

SIDES = ("top", "bottom", "left", "right")
_OFF = ("0", "false", "off", "none")
_HEX = re.compile(r"[0-9A-Fa-f]{6}")
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


@dataclass(frozen=True)
class Dress:
    size: float = 11                # of the letters, in points
    bold: bool = False
    italic: bool = False
    underline: bool = False
    ink: str = ""                   # "" = black
    fill: str = ""
    align: str = ""                 # center | right | justify, "" = left
    stands: str = ""                # top | center | bottom of a cell
    indent: float = 0               # points
    inner: tuple = ()               # how much further each line of a cell is moved in than the first one, in points
    before: float = 0               # empty room above and below, in points
    after: float = 0
    top: tuple = ()                 # borders of a cell: (thin | medium | double | dotted | dashed, color)
    bottom: tuple = ()
    left: tuple = ()
    right: tuple = ()
    font: str = ""


def _val(props, tag: str, name: str = "w:val"):
    e = props.find(qn(tag)) if props is not None else None
    return None if e is None else e.get(qn(name), "" if name != "w:val" or tag not in ("w:b", "w:i") else "1")


def _points(text: Optional[str]) -> float:
    return int(text) / 20 if text and re.fullmatch(r"-?\d+", text) else 0.0


def _color(text: Optional[str]) -> str:
    return text.upper() if text and _HEX.fullmatch(text) else ""


def _line(e) -> tuple:
    kind = e.get(qn("w:val")) or "nil"
    if kind in ("nil", "none"):
        return ()
    wide = int(e.get(qn("w:sz")) or 4) if (e.get(qn("w:sz")) or "4").isdigit() else 4
    shape = "double" if kind in ("double", "triple") else "dotted" if "dot" in kind.lower() and "ash" not in kind else "dashed" if "ash" in kind else "medium" if wide >= 12 else "thin"
    return shape, _color(e.get(qn("w:color"))) or "000000"


def _borders(e) -> dict:
    """{top: (thin, 000000), ...}. An empty line means: none here, whatever the table says."""
    names = {"start": "left", "end": "right"}
    return {names.get(x.tag.split("}")[1], x.tag.split("}")[1]): _line(x) for x in e} if e is not None else {}


class Wardrobe:
    """All styles of a document."""

    def __init__(self, doc):
        root = doc.styles.element
        self.styles = {s.get(qn("w:styleId")): s for s in root.iterchildren(qn("w:style"))}
        self.usual = {s.get(qn("w:type")): s.get(qn("w:styleId")) for s in root.iterchildren(qn("w:style")) if s.get(qn("w:default")) in ("1", "true")}
        base = root.find(qn("w:docDefaults"))
        self.rpr = base.find(f"{qn('w:rPrDefault')}/{qn('w:rPr')}") if base is not None else None
        self.ppr = base.find(f"{qn('w:pPrDefault')}/{qn('w:pPr')}") if base is not None else None
        self.themes, self.chains = _theme_fonts(doc), {}

    def chain(self, style_id: Optional[str], kind: str) -> list:
        """A style and those it is based on."""
        key = style_id or self.usual.get(kind), kind
        if key not in self.chains:
            out, now = [], key[0]
            while now in self.styles and self.styles[now] not in out:
                out.append(self.styles[now])
                link = out[-1].find(qn("w:basedOn"))
                now = link.get(qn("w:val")) if link is not None else None
            self.chains[key] = out
        return self.chains[key]

    # ── letters ──────────────────────────────────────────────────────────────────────────────────
    def _letters(self, r, p, get, extra: tuple = ()):
        """The first answer of: the text itself, its own style, the paragraph's style, the table's style, the document."""
        where = [r.rPr] if r is not None else [p.pPr.find(qn("w:rPr"))] if p.pPr is not None else []         # an empty line has a size too
        if r is not None and (own := _val(r.rPr, "w:rStyle")):
            where += [s.find(qn("w:rPr")) for s in self.chain(own, "character")]
        style = _val(p.pPr, "w:pStyle")
        ours = [s.find(qn("w:rPr")) for s in self.chain(style, "paragraph")]
        where += [*ours, *extra] if style else [*extra, *ours]      # a table may change what is only the default
        for props in (*where, self.rpr):
            if props is not None and (found := get(props)) is not None:
                return found
        return None

    def font(self, r, p) -> str:
        def get(props):
            e = props.find(qn("w:rFonts"))
            if e is None:
                return None
            theme = e.get(qn("w:asciiTheme")) or e.get(qn("w:hAnsiTheme"))
            return (self.themes.get("major" if theme.startswith("major") else "minor") if theme else None) or e.get(qn("w:ascii")) or e.get(qn("w:hAnsi"))
        return self._letters(r, p, get) or "Times New Roman"

    def of_text(self, runs: list, p, extra: tuple = ()) -> Dress:
        """How the words of a paragraph look. What only a part of them has does not count, except the size."""
        def each(tag, turn):
            return [turn(self._letters(r, p, lambda props: _val(props, tag), extra)) for r in runs or [None]]
        sizes = Counter()
        for r, size in zip(runs or [None], each("w:sz", lambda v: int(v) / 2 if v and v.isdigit() else 10.0)):
            sizes[size] += sum(len(t.text or "") for t in r.iter(qn("w:t"))) if r is not None else 1
        inks = set(each("w:color", _color))
        yes = [all(each(tag, lambda v: v is not None and v not in _OFF)) for tag in ("w:b", "w:i")]
        fonts = Counter(self.font(r, p) for r in runs or [None])
        return Dress(sizes.most_common(1)[0][0], *yes, all(each("w:u", lambda v: v not in (None, "", "none"))), inks.pop() if len(inks) == 1 else "", font=fonts.most_common(1)[0][0])

    # ── paragraphs ───────────────────────────────────────────────────────────────────────────────
    def room(self, p, level=None) -> tuple:
        """(left indent, how much further the first line begins, room above, room below), in points"""
        where = [p.pPr, level, *[s.find(qn("w:pPr")) for s in self.chain(_val(p.pPr, "w:pStyle"), "paragraph")], self.ppr]

        def get(tag, *names):
            for props in where:
                e = props.find(qn(tag)) if props is not None else None
                for name in names if e is not None else ():
                    if e.get(qn(name)) is not None:
                        return name, _points(e.get(qn(name)))
            return "", 0.0
        first = get("w:ind", "w:firstLine", "w:hanging")
        return get("w:ind", "w:left", "w:start")[1], -first[1] if first[0] == "w:hanging" else first[1], get("w:spacing", "w:before")[1], get("w:spacing", "w:after")[1]


def _theme_fonts(doc) -> dict:
    """{"major": font of headings, "minor": font of the text}"""
    for rel in doc.part.rels.values():
        if rel.reltype.endswith("/theme") and not rel.is_external:
            try:
                root = etree.fromstring(rel.target_part.blob, etree.XMLParser(resolve_entities=False, no_network=True))
            except (etree.XMLSyntaxError, AttributeError):
                return {}
            return {k: e.get("typeface") for k in ("major", "minor") if (e := root.find(f".//{_A}{k}Font/{_A}latin")) is not None and e.get("typeface")}
    return {}


class TableDress:
    """The borders and colors of one table, for each place in it."""
    PARTS = ("firstRow", "lastRow", "firstCol", "lastCol", "band1Horz", "band2Horz")
    FLAGS = {"firstRow": 0x20, "lastRow": 0x40, "firstCol": 0x80, "lastCol": 0x100}

    def __init__(self, tbl, wardrobe: Wardrobe, rows: int):
        props = tbl.find(qn("w:tblPr"))
        chain = wardrobe.chain(_val(props, "w:tblStyle"), "table")
        own = [s.find(qn("w:tblPr")) for s in chain]
        self.lines, self.rows = {}, rows
        for p in (*reversed(own), props):                       # the later one wins
            self.lines.update(_borders(p.find(qn("w:tblBorders")) if p is not None else None))
        self.whole = [(s.find(qn("w:tcPr")), s.find(qn("w:rPr"))) for s in chain]
        self.special = {name: [(e.find(qn("w:tcPr")), e.find(qn("w:rPr"))) for s in chain for e in s.iterchildren(qn("w:tblStylePr")) if e.get(qn("w:type")) == name] for name in self.PARTS}
        look = props.find(qn("w:tblLook")) if props is not None else None
        bits = int(look.get(qn("w:val")), 16) if look is not None and re.fullmatch(r"[0-9A-Fa-f]{1,4}", look.get(qn("w:val")) or "") else 0x04A0
        names = {"firstCol": "firstColumn", "lastCol": "lastColumn"}
        self.on = {k: (look.get(qn(f"w:{names.get(k, k)}")) in ("1", "true")) if look is not None and look.get(qn(f"w:{names.get(k, k)}")) else bool(bits & v) for k, v in self.FLAGS.items()}
        plain = (look.get(qn("w:noHBand")) in ("1", "true")) if look is not None and look.get(qn("w:noHBand")) else bool(bits & 0x200)
        self.on["band1Horz"] = self.on["band2Horz"] = not plain

    def _parts(self, r: int, last: int, c: int, end: int, wide: int) -> list:
        """The special styles that hold for a cell, the strongest first."""
        head = self.on["firstRow"] and bool(self.special["firstRow"])
        band = "band1Horz" if (r - head) % 2 == 0 else "band2Horz"
        here = {"firstRow": r == 0, "lastRow": last == self.rows - 1 and r > 0, "firstCol": c == 0, "lastCol": end == wide - 1, band: not (head and r == 0)}
        return [x for name in self.PARTS if self.on[name] and here.get(name) for x in self.special[name]]

    def letters(self, r: int, last: int, c: int, end: int, wide: int) -> tuple:
        """What the style of the table says about the letters in a cell."""
        return tuple(rpr for _, rpr in (*self._parts(r, last, c, end, wide), *self.whole) if rpr is not None)

    def cell(self, dress: Dress, tcpr, r: int, last: int, c: int, end: int, wide: int) -> Dress:
        styles = [t for t, _ in (*self._parts(r, last, c, end, wide), *self.whole) if t is not None]
        own = _borders(tcpr.find(qn("w:tcBorders")) if tcpr is not None else None)
        styled = {}
        for t in reversed(styles):
            styled.update(_borders(t.find(qn("w:tcBorders"))))
        edge = {"top": r == 0, "bottom": last == self.rows - 1, "left": c == 0, "right": end == wide - 1}
        lines = {s: next((x[k] for x, k in ((own, s), (styled, s), (self.lines, s if edge[s] else "insideH" if s in ("top", "bottom") else "insideV")) if k in x), ()) for s in SIDES}
        fill = next((_color(v) for t in (tcpr, *styles) if (v := _val(t, "w:shd", "w:fill")) is not None), "")
        stands = next((v for t in (tcpr, *styles) if (v := _val(t, "w:vAlign"))), "")
        return replace(dress, fill="" if fill == "FFFFFF" else fill, stands=stands if stands in ("center", "bottom") else dress.stands or "top", **lines)
