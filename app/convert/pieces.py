"""Everything in a document, in its order. Word files are read closer than for slides: merged cells, numbers of clauses and
rows, text boxes and tables inside tables all matter when nothing may get lost."""
import re
from collections import Counter
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Optional

from docx import Document as DocxDocument
from docx.oxml.ns import qn

from ..content import Document
from ..readers import read_document
from ..readers.office import _IMG_EXT, _chart_rows
from ..util import UserError, clean_text, normalize_ooxml, safe_zip_check
from . import book
from .dress import Dress, TableDress, Wardrobe, _val


_OFF = ("0", "false", "off")          # how Word writes "no"


@dataclass
class Cell:
    text: str = ""
    rows: int = 1                   # how many it covers
    cols: int = 1
    bold: bool = False
    align: str = ""                 # center | right | justify, when the document says so
    src: int = -1                   # which paragraph of the Word file it begins with
    look: Optional[Dress] = None    # what it looks like in the Word file
    tall: float = 0                 # and how high its row is at least, in points
    raw: object = None              # the full number behind it in an Excel file, where only two digits are shown


@dataclass
class Grid:
    rows: list                      # of lists with a Cell, or None where another cell reaches over
    header: int = 0                 # rows the document itself marks as header
    widths: tuple = ()              # of the columns, in points


@dataclass
class Piece:
    kind: str                       # title | heading | text | bullet | table | picture
    text: str = ""
    level: int = 1
    label: str = ""                 # "3.2" or "a)" of a numbered paragraph
    bold: bool = False
    align: str = ""
    grid: Optional[Grid] = None
    data: bytes = b""
    page: Optional[int] = None
    size: float = 0                 # of the letters, when the document says it
    italic: bool = False
    parts: tuple = ()               # a line in columns: "Anna Kalna" on the left, "Jānis Ozols" on the right
    new_page: bool = False          # the document starts a new page here
    gap: int = 0                    # empty lines above it
    air: float = 0                  # and how high they are together, in points
    src: int = -1                   # which paragraph of the Word file it is
    look: Optional[Dress] = None    # what it looks like in the Word file


@dataclass
class Content:
    title: str
    pieces: list
    warnings: list = field(default_factory=list)
    header: list = field(default_factory=list)       # lines on top of every page
    cover: bool = False             # the first page is a title page without them
    font: str = ""                  # of most of the text, and its size
    size: float = 0
    wide: float = 0                 # how wide the lines of the page are, in points
    plan = None                     # the parts and lines of a circuit diagram


def read(path: Path, ext: str, workdir: Path, data_json: Optional[bytes] = None) -> Content:
    if ext in book.EXTS:
        return book.read(path)
    if ext == ".docx":
        return _Word(path, workdir).content()
    return of(read_document(path, ext, workdir, data_json))


_SIGN = re.compile(r"([\u2022\u25aa\u00b7]|[-\u2013](?=\s)|\(?[^\W\d_]\)|\d{1,2}\))\s+(\S.*)", re.S)        # "a) ", typed by hand
_ITEM = re.compile(r"(\d{1,3}(?:\.\d{1,3}){0,3})[.)]?\s+(?=[^\W\d])")          # "7. Share capital"


def tidy(pieces: list, cover: int = 0) -> list:
    """Many documents have no real headings, only short bold lines. They become headings, except right above a table: there they
    are its caption. A bold line that was broken into two paragraphs is put together again. cover: so many lines at the
    beginning are the cover page."""
    out = pieces[:cover]
    for p in pieces[cover:]:
        last = out[-1] if out else None
        if last is not None and p.kind == last.kind == "text" and p.bold and last.bold and p.text[:1].islower() and not last.text.endswith((".", ":", ";", "!", "?")) and len(last.text) + len(p.text) < 240:
            last.text += " " + p.text
        elif p.kind == "text" and not p.bold and not p.parts and (m := _SIGN.fullmatch(p.text)):
            under = m[1] in "\u2022\u25aa\u00b7-\u2013" and last is not None and last.kind == "bullet" and (last.level or last.label[-1:] == ")")         # dots below "c)"
            out.append(Piece("bullet", m[2], int(bool(under)), m[1], page=p.page, new_page=p.new_page, gap=p.gap, air=p.air, src=p.src, look=p.look))
        else:
            out.append(p)
    real = [p.level for p in out if p.kind == "heading"]
    base = min(max(real) + 1, 4) if len(real) >= 3 else 2

    def short(p):
        return p.kind == "text" and (p.bold or p.italic and len(p.text) <= 80) and not p.parts and not p.text.startswith("(") and len(p.text) <= 160 and "\n" not in p.text and not p.text.endswith((".", ":", ";", ",")) and re.search(r"[^\W\d_]{2}", p.text)
    lines = [i for i, p in enumerate(out) if i >= cover and short(p) and not (i + 1 < len(out) and out[i + 1].kind == "table")]
    numbered = {i for i in lines if _ITEM.match(out[i].text)}
    for i in lines:
        out[i].kind, out[i].level = "heading", min(base + (not out[i].bold or i in numbered and len(numbered) < len(lines)), 4)
    return out


def _title(pieces: list) -> tuple:
    """(the biggest line on the first page before anything else begins, how many lines this page has)"""
    first = []
    for p in pieces[:12]:
        if p.kind not in ("text", "title") or len(p.text) > 160 or (first and p.new_page):
            break
        first.append(p)
    named = next((p for p in first if p.kind == "title"), None)
    big = max((p.size for p in first), default=0)
    if named is not None:
        return named.text, 0
    lines = [p for p in first if p.size >= 0.85 * big and re.search(r"[^\W\d]{4}|\d{4}", p.text)]
    if len(first) < 2 or big < 13 or not lines:
        return "", 0
    if first[-1].bold and len(first) < len(pieces) and pieces[len(first)].kind == "table":
        first.pop()                                             # the caption of the first table
    best = next((p for p in lines if _REPORT.search(p.text)), max(lines, key=lambda p: p.size))
    return " ".join(best.text.split()), len(first)


_REPORT = re.compile(r"report|statement|pārskat|atskait|отч[её]т|bericht|(?:19|20)\d\d", re.I)


def of(doc: Document) -> Content:
    out = []
    for b in doc.blocks:
        if b.kind == "table":
            wide = max((len(r) for r in b.rows), default=0)
            grid = Grid([[Cell(r[c] if c < len(r) else "") for c in range(wide)] for r in b.rows])
            if b.caption:
                out.append(Piece("text", b.caption, bold=True, page=b.page))
            out += _table(grid, b.page)
        elif b.kind == "image":
            out.append(Piece("picture", data=b.image, page=b.page))
            if b.caption:
                out.append(Piece("text", b.caption, page=b.page))
        elif b.text.strip():
            out.append(Piece({"heading": "heading", "bullet": "bullet"}.get(b.kind, "text"), b.text, b.level, label="\u2022" if b.kind == "bullet" else "", page=b.page))
    made = Content(doc.title, out, list(doc.warnings))
    made.plan = doc.plan
    return made


def _table(grid: Grid, page: Optional[int] = None) -> list:
    """A frame around some text is no table."""
    grid.rows = [r for r in grid.rows if any(c is not None and c.text for c in r)]
    wide = max((sum(c is not None and bool(c.text) for c in r) for r in grid.rows), default=0)
    if wide >= 2:
        return [Piece("table", grid=grid, page=page)]
    return [Piece("text", c.text, bold=c.bold, page=page, src=c.src, look=c.look) for r in grid.rows for c in r if c is not None and c.text]


_DASHES = ("-", "\u2013", "\u2014")


def _roman(n: int) -> str:
    out = ""
    for value, sign in ((1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"), (90, "xc"), (50, "l"), (40, "xl"), (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i")):
        while n >= value:
            out, n = out + sign, n - value
    return out


def _letters(n: int) -> str:                                    # Word goes on with aa, bb
    return chr(97 + (n - 1) % 26) * ((n - 1) // 26 + 1) if n > 0 else ""


class _Numbering:
    """The numbers Word writes in front of paragraphs. The file only says to which list a paragraph belongs."""
    SHAPES = {"decimal": str, "decimalZero": "{:02d}".format, "lowerRoman": _roman, "upperRoman": lambda n: _roman(n).upper(),
              "lowerLetter": _letters, "upperLetter": lambda n: _letters(n).upper()}

    def __init__(self, doc):
        self.levels, self.lists, self.now, self.places = {}, {}, {}, {}
        try:
            root = doc.part.numbering_part.element
        except (KeyError, NotImplementedError, AttributeError):
            return
        for a in root.iterchildren(qn("w:abstractNum")):
            self.levels[a.get(qn("w:abstractNumId"))] = {self._int(lv.get(qn("w:ilvl"))): self._level(lv) for lv in a.iterchildren(qn("w:lvl"))}
            self.places.update({(a.get(qn("w:abstractNumId")), self._int(lv.get(qn("w:ilvl")))): lv.find(qn("w:pPr")) for lv in a.iterchildren(qn("w:lvl"))})
        for n in root.iterchildren(qn("w:num")):
            link = n.find(qn("w:abstractNumId"))
            starts = {self._int(o.get(qn("w:ilvl"))): self._int(s.get(qn("w:val"))) for o in n.iterchildren(qn("w:lvlOverride")) for s in o.iterchildren(qn("w:startOverride"))}
            if link is not None:
                self.lists[n.get(qn("w:numId"))] = link.get(qn("w:val")), starts

    @staticmethod
    def _int(text) -> int:
        return int(text) if text and re.fullmatch(r"-?\d+", text) else 0

    def _level(self, lv) -> tuple:
        def val(tag, default=""):
            e = lv.find(qn(tag))
            return e.get(qn("w:val"), default) if e is not None else default
        return val("w:numFmt", "decimal"), val("w:lvlText"), self._int(val("w:start", "1"))

    def place(self, list_id: str, level: int):
        """Where the lines of a list begin."""
        return self.places.get((self.lists.get(list_id, ("", {}))[0], level))

    def label(self, list_id: str, level: int) -> str:
        if list_id not in self.lists:
            return ""
        abstract, starts = self.lists[list_id]
        levels = self.levels.get(abstract, {})
        if level not in levels:
            return ""
        now = self.now.setdefault(abstract, {})
        if starts and (abstract, list_id) not in self.now:      # a list that begins again
            self.now[abstract, list_id] = True
            for k in [k for k in now if k >= min(starts)]:
                del now[k]
        now[level] = now[level] + 1 if level in now else starts.get(level, levels[level][2])
        for deeper in [k for k in now if k > level]:
            del now[deeper]
        shape, text, _ = levels[level]
        if shape == "bullet":
            return text if text in _DASHES else "\u2022"
        if shape == "none":
            return ""

        def number(m):
            k = int(m[1]) - 1
            n = now.get(k, levels.get(k, ("", "", 1))[2])
            return self.SHAPES.get(levels.get(k, ("decimal",))[0], str)(n)
        return re.sub(r"%(\d)", number, text).strip()


class _Word:
    SKIP = {qn("w:del"), qn("w:moveFrom"), qn("w:txbxContent"), "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"}
    ALIGN = {"center": "center", "right": "right", "end": "right", "both": "justify", "distribute": "justify"}

    def __init__(self, path: Path, workdir: Path):
        safe_zip_check(path)
        try:
            self.doc = DocxDocument(str(normalize_ooxml(path, workdir)))
        except Exception as e:  # noqa: BLE001 - python-docx raises all kinds of errors for broken files
            raise UserError("Could not open the Word document. Is it damaged or protected with a password?") from e
        self.name, self.numbers, self.out, self.title = Path(path).stem, _Numbering(self.doc), [], ""
        self.page, self.empty, self.air = False, 0, 0.0         # a new page is due, and empty lines so far, and their height
        self.styles = {s.style_id: s for s in self.doc.styles}
        self.order = {p: i for i, p in enumerate(self.doc.element.body.iter(qn("w:p")))}
        self.wardrobe = Wardrobe(self.doc)

    def content(self) -> Content:
        self.walk(self.doc.element.body)
        fonts, sizes = Counter(), Counter()
        for p in self.order:
            runs = self.runs(p)
            for r in runs:
                fonts[self.wardrobe.font(r, p)] += sum(len(t.text or "") for t in r.iterchildren(qn("w:t")))
            if runs:
                sizes[self.wardrobe.of_text(runs, p).size] += len(self.raw(p))
        section = self.doc.sections[0] if len(self.doc.sections) else None
        try:
            wide = (section.page_width - section.left_margin - section.right_margin) / 12700
        except (AttributeError, TypeError):
            wide = 0
        title, cover = _title(self.out)
        title = title or (self.title if any(p.kind == "title" for p in self.out[:4]) else "")
        first = next((p for p in self.out if p.kind != "picture"), None)
        if not title and first is not None and first.kind == "heading":
            title = first.text
        header, plain = self.header()
        return Content(title, tidy(self.out, cover), header=header, cover=plain, font=fonts.most_common(1)[0][0] if fonts else "", size=sizes.most_common(1)[0][0] if sizes else 0, wide=wide)

    def header(self) -> tuple:
        """(the lines on top of every page, the first page has none)"""
        for section in reversed(self.doc.sections):
            try:
                lines = [t for p in section.header._element.iterchildren(qn("w:p")) if (t := self.text(p)) and re.search(r"[^\W\d_]{2}", t)]
            except (KeyError, AttributeError, ValueError):      # a header that is missing in the file
                continue
            if lines:
                return lines[:4], bool(section.different_first_page_header_footer)
        return [], False

    def walk(self, parent):
        for child in parent.iterchildren():
            if child.tag in (qn("w:p"), qn("w:tbl")):
                before, after = self.breaks(child) if child.tag == qn("w:p") else (False, False)
                self.page, start = self.page or before, len(self.out)
                (self.paragraph if child.tag == qn("w:p") else self.table)(child)
                if len(self.out) > start:
                    self.out[start].new_page, self.out[start].gap = self.out[start].new_page or self.page, self.out[start].gap or self.empty
                    self.out[start].air = self.out[start].air or round(self.air, 1)
                    self.page, self.empty, self.air = False, 0, 0.0
                elif child.tag == qn("w:p"):
                    look = self.dress(child)
                    self.empty, self.air = self.empty + 1, self.air + look.size * 1.2 + look.before + look.after
                self.page = self.page or after
            elif child.tag == qn("w:sdt"):                      # a field to fill in, or the table of contents
                if not any("table of contents" in (g.get(qn("w:val")) or "").lower() for g in child.iter(qn("w:docPartGallery"))):
                    for inner in child.iterchildren(qn("w:sdtContent")):
                        self.walk(inner)
            elif child.tag in (qn("w:ins"), qn("w:customXml"), qn("w:smartTag")):
                self.walk(child)

    def breaks(self, p) -> tuple:
        """Does a new page begin (before, after) the words of a paragraph?"""
        own = self._of_style(p, lambda ppr: ppr.find(qn("w:pageBreakBefore")))
        before, after, words = own is not None and own.get(qn("w:val"), "1") not in _OFF, False, False
        for e in self.inside(p):
            if e.tag == qn("w:t") and (e.text or "").strip():
                words = True
            elif e.tag == qn("w:br") and e.get(qn("w:type")) == "page":
                before, after = before or not words, after or words
        section = p.pPr.find(qn("w:sectPr")) if p.pPr is not None else None
        if section is not None:
            kind = section.find(qn("w:type"))
            after = after or kind is None or kind.get(qn("w:val")) not in ("continuous", "nextColumn")
        return before, after

    def inside(self, element):
        """Everything below an element except what was deleted, what stands in a text box, and second versions for old programs."""
        for child in element.iterchildren():
            if child.tag not in self.SKIP:
                yield child
                yield from self.inside(child)

    def runs(self, p) -> list:
        return [r for r in self.inside(p) if r.tag == qn("w:r") and any((t.text or "").strip() for t in r.iterchildren(qn("w:t")))]

    def dress(self, p, extra: tuple = ()) -> Dress:
        """What a paragraph looks like. extra: what the style of the table around it says."""
        look, raw, (ident, depth) = self.wardrobe.of_text(self.runs(p), p, extra), self.raw(p), self.listed(p)
        left, first, before, after = self.wardrobe.room(p, self.numbers.place(ident, depth) if ident else None)
        lead = re.match(r"[ \t\u00a0]*", raw)[0]                 # moved in by hand
        left += first if ident or first < 0 or len(raw) < 90 else 0
        left += 36 * lead.count("\t") + 0.25 * look.size * (len(lead) - lead.count("\t"))
        return replace(look, align=self.align(p), indent=round(max(0.0, left), 1), before=before, after=after)

    def text(self, p) -> str:
        return "\n".join(clean_text(line) for line in self.raw(p).split("\n")).strip()

    def parts(self, p) -> tuple:
        """Names next to each other for signatures. They were moved there with tabs or many spaces."""
        found = [clean_text(x) for x in re.split(r"\t+|\s{4,}", self.raw(p).strip())]
        found = [x for x in found if x]
        good = 2 <= len(found) <= 4 and all(len(x) <= 60 and (x[0].isupper() or x[0].isdigit() or set(x) <= set("_.\u2026")) for x in found) and not _SIGN.match(found[0] + " x") and not (found[-1].endswith(".") and set(found[-1]) - set("_. "))
        return tuple(found) if good and not re.fullmatch(r"[\d.]+", found[0]) else ()

    def raw(self, p) -> str:
        out = []
        for e in self.inside(p):
            if e.tag == qn("w:t"):
                out.append(e.text or "")
            elif e.tag == qn("w:tab") and e.getparent().tag == qn("w:r"):
                out.append("\t")
            elif e.tag in (qn("w:br"), qn("w:cr")) and e.get(qn("w:type")) != "page":
                out.append("\n")
            elif e.tag == qn("w:noBreakHyphen"):
                out.append("-")
        return "".join(out)

    def _of_style(self, p, look):
        """What the paragraph says itself, or else its style, or the one that is based on."""
        found = look(p.pPr) if p.pPr is not None else None
        style, seen = self.styles.get(p.style), set()
        while found is None and style is not None and style.style_id not in seen:
            seen.add(style.style_id)
            ppr = style.element.find(qn("w:pPr"))
            found = look(ppr) if ppr is not None else None
            style = getattr(style, "base_style", None)
        return found

    def listed(self, p) -> tuple:
        """(which list a paragraph belongs to, or "", and how deep)"""
        def number(ppr):
            n = ppr.find(qn("w:numPr"))
            if n is None:
                return None
            ident, level = n.find(qn("w:numId")), n.find(qn("w:ilvl"))
            return (ident.get(qn("w:val")) if ident is not None else None), (int(level.get(qn("w:val"), "0")) if level is not None else None)
        own = number(p.pPr) if p.pPr is not None else None
        ident, level = own or (None, None)
        if ident is None:
            ident, inherited = self._of_style(p, lambda ppr: (n if (n := number(ppr)) and n[0] else None)) or (None, None)
            level = level if level is not None else inherited
        return ("", 0) if not ident or ident == "0" else (ident, level or 0)

    def label(self, p) -> tuple:
        ident, level = self.listed(p)
        return (self.numbers.label(ident, level), level) if ident else ("", 0)

    def bold(self, p, tag: str = "w:b") -> bool:
        runs = self.runs(p)

        def on(r):
            b = r.rPr.find(qn(tag)) if r.rPr is not None else None
            if b is not None:
                return b.get(qn("w:val"), "1") not in _OFF
            style = self.styles.get(p.style)
            return bool(style is not None and getattr(style, "font", None) is not None and (style.font.bold if tag == "w:b" else style.font.italic))
        return bool(runs) and all(map(on, runs))

    def size(self, p) -> float:
        def points(props):
            e = props.find(qn("w:sz")) if props is not None else None
            return int(e.get(qn("w:val"))) / 2 if e is not None and (e.get(qn("w:val")) or "").isdigit() else 0
        own = [points(r.rPr) for r in self.inside(p) if r.tag == qn("w:r") and any((t.text or "").strip() for t in r.iterchildren(qn("w:t")))]
        if own and max(own):
            return max(own)
        style = self.styles.get(p.style)
        while style is not None:
            if found := points(style.element.find(qn("w:rPr"))):
                return found
            style = getattr(style, "base_style", None)
        return 0

    def align(self, p) -> str:
        jc = self._of_style(p, lambda ppr: ppr.find(qn("w:jc")))
        return self.ALIGN.get(jc.get(qn("w:val")), "") if jc is not None else ""

    def heading(self, p) -> int:
        """0 = no heading"""
        style = self.styles.get(p.style)
        name = (style.name or "").lower() if style is not None else ""
        if name == "title":
            return -1
        m = re.match(r"heading\s*(\d)", name)
        if m:
            return int(m[1])
        level = self._of_style(p, lambda ppr: ppr.find(qn("w:outlineLvl")))
        n = int(level.get(qn("w:val"), "9")) if level is not None else 9
        return n + 1 if n < 9 else 0

    def paragraph(self, p):
        (label, depth), text = self.label(p), self.text(p)
        style = self.styles.get(p.style)
        if text and not (style is not None and re.match(r"toc \d|toc heading", (style.name or "").lower())):
            level, look = self.heading(p), self.dress(p)
            if level == -1:
                self.title = self.title or text
                self.out.append(Piece("title", text, align=self.align(p), size=self.size(p), src=self.order.get(p, -1), look=look))
            elif level:
                self.out.append(Piece("heading", text, min(level, 4), label, src=self.order.get(p, -1), look=look))
            elif label:
                self.out.append(Piece("bullet", text, depth, label, self.bold(p), src=self.order.get(p, -1), look=look))
            else:
                self.out.append(Piece("text", text, bold=self.bold(p), align=self.align(p), size=self.size(p), italic=self.bold(p, "w:i"), parts=self.parts(p), src=self.order.get(p, -1), look=look))
        for rid in p.xpath(".//a:blip/@r:embed"):
            part = self.doc.part.related_parts.get(rid)
            if getattr(part, "content_type", "") in _IMG_EXT:
                self.out.append(Piece("picture", data=part.blob))
        for rid in p.xpath(".//*[local-name()='chart']/@r:id"):
            try:
                rows = _chart_rows(self.doc.part.related_parts[rid].blob)
            except Exception:  # noqa: BLE001 - unusual chart types are skipped
                continue
            if rows:
                self.out += _table(Grid([[Cell(str(c)) for c in r] for r in rows], 1))
        for box in p.iter(qn("w:txbxContent")):
            if not any(a.tag == "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback" for a in box.iterancestors()):
                self.walk(box)

    @staticmethod
    def _parts(parent, tag):
        """Rows of a table or cells of a row. Fields to fill in may stand around them."""
        for child in parent.iterchildren():
            if child.tag == qn(tag):
                yield child
            elif child.tag in (qn("w:sdt"), qn("w:sdtContent"), qn("w:ins"), qn("w:customXml")):
                yield from _Word._parts(child, tag)

    def table(self, tbl):
        rows, header, open_, nested = [], 0, {}, []
        lines = [tr for tr in self._parts(tbl, "w:tr") if tr.find(qn("w:trPr")) is None or tr.find(qn("w:trPr")).find(qn("w:del")) is None]
        edges = [int(w) if (w := c.get(qn("w:w")) or "").isdigit() else 0 for g in tbl.iterchildren(qn("w:tblGrid")) for c in g.iterchildren(qn("w:gridCol"))]
        across = max((sum(int(_val(tc.find(qn("w:tcPr")), "w:gridSpan") or 1) for tc in self._parts(tr, "w:tc")) for tr in lines), default=1)
        dresses = TableDress(tbl, self.wardrobe, len(lines))
        for tr in lines:
            trpr = tr.find(qn("w:trPr"))

            def setting(tag, default=None, props=trpr):
                e = props.find(qn(tag)) if props is not None else None
                return default if e is None else e.get(qn("w:val"), "1")
            row = [Cell() for _ in range(int(setting("w:gridBefore", "0")))]
            for tc in self._parts(tr, "w:tc"):
                pr = tc.find(qn("w:tcPr"))
                span = int(setting("w:gridSpan", "1", pr) or 1)
                merge = pr.find(qn("w:vMerge")) if pr is not None else None
                at, r = len(row), len(rows)
                if merge is not None and merge.get(qn("w:val")) != "restart" and at in open_:
                    open_[at].rows += 1
                    open_[at].look = replace(open_[at].look, bottom=dresses.cell(open_[at].look, pr, r, r, at, at + span - 1, across).bottom)
                    row += [None] * span
                    continue
                letters = dresses.letters(r, r, at, at + span - 1, across)
                lines, bolds, align, src, look, moved, above, below = [], [], "", -1, None, [], 0.0, 0.0
                for p in self._paragraphs(tc):
                    (label, _), text = self.label(p), self.text(p)
                    line, own = f"{label} {text}".strip() if label not in ("\u2022", *_DASHES) or text else "", self.dress(p, letters)
                    if not line:                                # an empty line above or below the words
                        above, below = above + (own.size * 1.2 if look is None else 0), below + (own.size * 1.2 if look is not None else 0)
                    if line:
                        above, below = above + (own.before if look is None else 0), own.after
                        look = look or own
                        moved += [round(own.indent - look.indent, 1)] * (line.count("\n") + 1)
                        lines.append(line)
                        align = align or self.align(p).replace("justify", "")
                        src = self.order.get(p, -1) if src < 0 else src
                        if text:
                            bolds.append(self.bold(p))
                nested += [t for t in self.inside(tc) if t.tag == qn("w:tbl")]
                look = replace(look or Dress(), align=align, before=above, after=below, inner=tuple(moved) if any(moved) else ())
                if not lines:                                   # an empty cell has one empty line anyway
                    look = replace(look, before=max(0.0, above - 13.2))
                cell = Cell("\n".join(lines), 1, span, bool(bolds) and all(bolds), align, src, dresses.cell(look, pr, r, r, at, at + span - 1, across), int(high) / 20 if (high := setting("w:trHeight", "0")).isdigit() else 0)
                for c in range(at, at + span):
                    open_.pop(c, None)
                if merge is not None:
                    open_[at] = cell
                row += [cell] + [None] * (span - 1)
            if setting("w:tblHeader", "0") not in _OFF and header == len(rows):
                header += 1
            rows.append(row)
        wide = max(map(len, rows), default=0)
        for r in rows:
            r += [Cell() for _ in range(wide - len(r))]
        if not any(c is not None and c.text for r in rows for c in r) and not nested:
            return
        if all(sum(c is not None and bool(c.text) for c in r) <= 1 for r in rows):          # a frame around some text is no table
            for tr in self._parts(tbl, "w:tr"):
                for tc in self._parts(tr, "w:tc"):
                    if any((t.text or "").strip() for t in tc.iter(qn("w:t"))):
                        self.walk(tc)
            return
        self.out += _table(_straight(_without_empty(Grid(rows, header, tuple(w / 20 for w in edges) if len(edges) == wide and all(edges) else ()))))
        top = [t for t in nested if not any(a in nested for a in t.iterancestors())]
        for t in top:                                           # a table inside a table is one of its own
            self.table(t)

    def _paragraphs(self, tc):
        for child in tc.iterchildren():
            if child.tag == qn("w:p"):
                yield child
            elif child.tag in (qn("w:sdt"), qn("w:sdtContent"), qn("w:ins"), qn("w:customXml")):
                yield from self._paragraphs(child)


def _straight(grid: Grid) -> Grid:
    """When borders were moved by hand, Word counts six columns although every row has the same four cells. Then the order counts."""
    own = [[c for c in r if c is not None] for r in grid.rows]
    n = len(own[0]) if own else 0
    if not 1 < n < len(grid.rows[0]) or any(len(r) != n or any(c.rows > 1 for c in r) for r in own):
        return grid
    widths = []
    for j in range(n) if grid.widths else ():
        shares = sorted(sum(grid.widths[(at := sum(c.cols for c in r[:j])):at + r[j].cols]) for r in own)
        widths.append(shares[len(shares) // 2])
    for r in own:
        for c in r:
            c.cols = 1
    return Grid(own, grid.header, tuple(widths))


def _without_empty(grid: Grid) -> Grid:
    """Rows and columns without any text go away. The merged cells across them get smaller."""
    rows, wide = grid.rows, max(map(len, grid.rows), default=0)

    def owner(r, c):
        """The cell that covers a place."""
        for up in range(r, -1, -1):
            for left in range(c, -1, -1):
                cell = rows[up][left]
                if cell is not None:
                    if up + cell.rows > r and left + cell.cols > c:
                        return up, left
                    break
        return None
    keep_r = [r for r in range(len(rows)) if any(c is not None and c.text for c in rows[r])]
    keep_c = [c for c in range(wide) if any(rows[r][c] is not None and rows[r][c].text for r in range(len(rows)))]
    if len(keep_r) == len(rows) and len(keep_c) == wide:
        return grid
    out = [[None] * len(keep_c) for _ in keep_r]
    for i, r in enumerate(keep_r):
        for j, c in enumerate(keep_c):
            o = owner(r, c)
            if o is None:
                out[i][j] = Cell()
                continue
            cell = rows[o[0]][o[1]]
            covered_r = [x for x in keep_r if o[0] <= x < o[0] + cell.rows]
            covered_c = [x for x in keep_c if o[1] <= x < o[1] + cell.cols]
            if covered_r[0] == r and covered_c[0] == c:
                out[i][j] = Cell(cell.text, len(covered_r), len(covered_c), cell.bold, cell.align, cell.src, cell.look, cell.tall)
    widths = [0.0] * len(keep_c)
    for c, w in enumerate(grid.widths):                         # a column that goes away leaves its room to the one before
        widths[max(sum(x <= c for x in keep_c) - 1, 0)] += w
    return Grid(out, sum(1 for r in keep_r if r < grid.header), tuple(widths) if grid.widths else ())
