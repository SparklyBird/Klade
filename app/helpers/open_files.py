"""The texts of Word, Excel, PowerPoint and text files, one by one, so that some words can be changed and everything else in the file stays
as it is. Excel and PowerPoint files are changed inside their package: charts, pictures and formulas are not even looked at."""
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from docx.oxml.ns import qn
from lxml import etree

from ..check.edit import _pieces, _text, swap
from ..util import UserError, normalize_ooxml, safe_zip_check
from .language import Doc

EXTS = {".docx", ".xlsx", ".xlsm", ".pptx", ".txt", ".md", ".csv"}
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
_CODE = re.compile(r'&(?:"[^"]*"|K[0-9A-F]{6}|\d{1,3}(?=\D)|[A-Z])')                    # in the header of a sheet: in the middle, bold, number of the page
_FALLBACK = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"


@dataclass
class Unit:
    """One text of a file: a paragraph, a cell or a line"""
    text: str
    kind: str = ""                                  # "" | header | table | cell | number | slide | notes | drawing: where it is. number: a cell with a number that may be a year, link: where a click leads
    at: str = ""                                    # "Sheet1 B4", "3"
    more: int = 0                                   # other cells with the very same text
    quiet: bool = False                             # a copy for old programs, it changes with the others
    parts: list = field(default_factory=list)       # [(element, text)]
    part: str = ""                                  # of the package
    link: object = None                             # what holds the address


class File:
    def __init__(self, path: Path, ext: str, workdir: Path):
        self.path, self.ext, self.trees = path, ext, {}
        if ext == ".docx":
            self.doc = Doc(path, workdir)
            self.units = [self._paragraph(p) for p in self.doc.lines]
            self.units += [Unit(r._target, "link", link=r) for part in self.doc.doc.part.package.iter_parts() for r in part.rels.values() if r.is_external and isinstance(r._target, str)]
        elif ext in (".xlsx", ".xlsm"):
            safe_zip_check(path)
            self.units = self._book()
        elif ext == ".pptx":
            self.path = normalize_ooxml(path, workdir)
            self.units = self._slides()
        elif ext in EXTS:
            raw = path.read_bytes()
            self.code = next((c for c in ("utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf-8", "utf-16", "cp1257", "cp1251") if _decodes(raw, c)), None)
            if self.code is None:
                raise UserError("Cannot detect text encoding.")
            self.whole = re.split(r"(\r\n|\n|\r)", raw.decode(self.code))
            self.units = [Unit(t, at=str(i + 1)) for i, t in enumerate(self.whole[::2])]
        else:
            raise UserError(f"Klade cannot change {ext} files here.")

    # ── Word ─────────────────────────────────────────────────────────────────────────────────────
    @staticmethod
    def _paragraph(p) -> Unit:
        kind = ""
        for e in p.iterancestors():
            if e.tag == qn("w:tc"):
                kind = kind or "table"
            elif e.tag in (qn("w:hdr"), qn("w:ftr")):
                kind = "header"
            elif e.tag == _FALLBACK:
                return Unit(_text(p), quiet=True, parts=_pieces(p))
        return Unit(_text(p), kind, parts=_pieces(p))

    # ── packages ─────────────────────────────────────────────────────────────────────────────────
    def _tree(self, z: zipfile.ZipFile, name: str):
        if name not in self.trees:
            try:
                self.trees[name] = etree.fromstring(z.read(name), etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True))
            except etree.XMLSyntaxError as e:
                raise UserError("This file cannot be opened.") from e
        return self.trees[name]

    def _book(self) -> list:
        out = []
        with zipfile.ZipFile(self.path) as z:
            names = z.namelist()
            if "xl/workbook.xml" not in names:
                raise UserError("This file cannot be opened.")
            links = {r.get("Id"): r.get("Target") for r in self._tree(z, "xl/_rels/workbook.xml.rels")} if "xl/_rels/workbook.xml.rels" in names else {}
            sheets = [(s.get("name"), "xl/" + links.get(s.get(f"{_R}id"), "").removeprefix("/xl/").removeprefix("xl/")) for s in self._tree(z, "xl/workbook.xml").iter(f"{_S}sheet")]
            used = {}
            for name, part in sheets:
                if part not in names:
                    continue
                tree = self._tree(z, part)
                for c in tree.iter(f"{_S}c"):
                    if c.get("t") == "s" and (v := c.find(f"{_S}v")) is not None and (v.text or "").isdigit():
                        used.setdefault(int(v.text), []).append(f"{name} {c.get('r')}")
                    elif c.get("t") == "inlineStr" and (inner := c.find(f"{_S}is")) is not None:
                        out.append(self._string(inner, part, [f"{name} {c.get('r')}"]))
                    elif c.get("t") in (None, "n") and c.find(f"{_S}f") is None and (v := c.find(f"{_S}v")) is not None and re.fullmatch(r"(?:19|20)\d\d", v.text or ""):
                        out.append(Unit(v.text, "number", f"{name} {c.get('r')}", parts=[(v, v.text)], part=part))
                for e in tree.iter(*(f"{_S}{k}" for k in ("oddHeader", "oddFooter", "evenHeader", "evenFooter", "firstHeader", "firstFooter"))):
                    out.append(Unit(_CODE.sub(lambda m: " " * len(m[0]), e.text or ""), "header", name, parts=[(e, e.text or "")], part=part))
            if "xl/sharedStrings.xml" in names:
                for i, s in enumerate(self._tree(z, "xl/sharedStrings.xml").findall(f"{_S}si")):
                    if i in used:
                        out.append(self._string(s, "xl/sharedStrings.xml", used[i]))
            order = {name: k for k, (name, _) in enumerate(sheets)}
            out.sort(key=lambda u: (order.get(u.at if u.kind == "header" else u.at.rsplit(" ", 1)[0], 99), u.kind == "header", _cell(u.at)))
            for part in sorted(n for n in names if re.fullmatch(r"xl/(?:drawings/drawing|charts/chart)\d+\.xml", n)):
                out += self._drawn(z, part, "drawing", "")
            out += self._links(z)
        return out

    @staticmethod
    def _string(e, part: str, cells: list) -> Unit:
        parts = [(t, t.text or "") for t in e.iter(f"{_S}t") if t.getparent().tag != f"{_S}rPh"]
        return Unit("".join(t for _, t in parts), "cell", cells[0], len(cells) - 1, parts=parts, part=part)

    def _slides(self) -> list:
        out = []
        with zipfile.ZipFile(self.path) as z:
            number = lambda n: int(re.search(r"(\d+)\.xml$", n)[1])
            for kind, find in (("slide", r"ppt/slides/slide\d+\.xml"), ("notes", r"ppt/notesSlides/notesSlide\d+\.xml"), ("header", r"ppt/slide(?:Layouts/slideLayout|Masters/slideMaster)\d+\.xml"), ("drawing", r"ppt/charts/chart\d+\.xml")):
                for part in sorted((n for n in z.namelist() if re.fullmatch(find, n)), key=number):
                    out += self._drawn(z, part, kind, str(number(part)) if kind in ("slide", "notes") else "")
            out += self._links(z)
        return out

    def _links(self, z) -> list:
        return [Unit(r.get("Target") or "", "link", link=r, part=part) for part in z.namelist() if re.fullmatch(r"(?:xl/worksheets|ppt/slides)/_rels/[^/]+\.rels", part) for r in self._tree(z, part) if r.get("TargetMode") == "External"]

    def _drawn(self, z, part: str, kind: str, at: str) -> list:
        out = []
        for p in self._tree(z, part).iter(f"{_A}p"):
            parts = [(e, e.text or "") if e.tag == f"{_A}t" else (None, "\n") for e in p.iter(f"{_A}t", f"{_A}br")]
            if any(e is not None for e, _ in parts):
                out.append(Unit("".join(t for _, t in parts), kind, at, quiet=any(e.tag == _FALLBACK for e in p.iterancestors()), parts=parts, part=part))
        return out

    # ── changing ─────────────────────────────────────────────────────────────────────────────────
    def change(self, i: int, spots: list) -> str:
        """spots: [(from, to, new words)] of one text, none over another. The new text is the answer."""
        u, whole = self.units[i], self.units[i].text
        for a, b, new in sorted(spots, reverse=True):           # from the back, so the places before it stay right
            new = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\t\r\n]", " ", new)
            if u.kind == "number" and not re.fullmatch(r"\d{1,9}", new):
                raise UserError("Only another number can stand here.")
            if u.kind == "header" and self.trees and self.ext != ".pptx":
                new = new.replace("&", "&&")
            if u.link is not None:
                new = new.replace(" ", "%20")
            elif u.parts:
                swap(u.parts, a, b, new)
                u.parts = [(e, (e.text or "") if e is not None else t) for e, t in u.parts]
            whole = whole[:a] + new + whole[b:]
        if u.link is not None and self.trees:
            u.link.set("Target", whole)
        elif u.link is not None:
            u.link._target = whole
        elif not u.parts:
            self.whole[2 * i] = whole
        u.text = whole
        return whole

    def save(self, out: Path):
        if self.ext == ".docx":
            self.doc.save(out)
        elif self.trees:
            if self.ext != ".pptx":
                self._tables()
            with zipfile.ZipFile(self.path) as old, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as new:
                for item in old.infolist():
                    data = old.read(item.filename)
                    if item.filename in self.trees:
                        data = etree.tostring(self.trees[item.filename], xml_declaration=True, encoding="UTF-8", standalone=True)
                    new.writestr(item, data)
        else:
            out.write_bytes("".join(self.whole).encode(self.code, "xmlcharrefreplace" if self.code.startswith("cp") else "strict"))

    def _tables(self):
        """The head of an Excel table is written twice, in the cell and in the table itself. When both differ, Excel repairs the file."""
        texts = {}                                              # part of the sheet -> {cell: text}
        with zipfile.ZipFile(self.path) as z:
            names = set(z.namelist())
            strings = ["".join(t.text or "" for t in s.iter(f"{_S}t") if t.getparent().tag != f"{_S}rPh") for s in self._tree(z, "xl/sharedStrings.xml").findall(f"{_S}si")] if "xl/sharedStrings.xml" in names else []
            for part in [n for n in names if re.fullmatch(r"xl/worksheets/_rels/sheet\d+\.xml\.rels", n)]:
                sheet = part.replace("_rels/", "").removesuffix(".rels")
                for link in etree.fromstring(z.read(part)):
                    target = "xl/tables/" + (link.get("Target") or "").rsplit("/", 1)[-1]
                    if not (link.get("Type") or "").endswith("/table") or target not in names or sheet not in names:
                        continue
                    if sheet not in texts:
                        texts[sheet] = {c.get("r"): strings[int(v.text)] for c in self._tree(z, sheet).iter(f"{_S}c") if c.get("t") == "s" and (v := c.find(f"{_S}v")) is not None and int(v.text) < len(strings)}
                        texts[sheet] |= {c.get("r"): "".join(t.text or "" for t in c.iter(f"{_S}t")) for c in self._tree(z, sheet).iter(f"{_S}c") if c.get("t") == "inlineStr"}
                    table = self._tree(z, target)
                    m, new = re.match(r"([A-Z]+)(\d+)", table.get("ref") or ""), {}
                    if not m or table.get("headerRowCount") == "0":
                        continue
                    for i, column in enumerate(table.iter(f"{_S}tableColumn")):
                        now = texts[sheet].get(f"{_letters(_index(m[1]) + i)}{m[2]}")
                        if now and now != column.get("name"):
                            new[column.get("name")] = now
                            column.set("name", now)
                    for tree in [self._tree(z, sheet), table] if new else []:
                        for f in tree.iter(f"{_S}f", f"{_S}calculatedColumnFormula", f"{_S}totalsRowFormula"):
                            for a, b in new.items():
                                f.text = (f.text or "").replace(f"[{a}]", f"[{b}]")


def _index(letters: str) -> int:
    n = 0
    for c in letters:
        n = 26 * n + ord(c) - 64
    return n


def _letters(n: int) -> str:
    out = ""
    while n:
        n, k = divmod(n - 1, 26)
        out = chr(65 + k) + out
    return out


def _decodes(raw: bytes, code: str) -> bool:
    try:
        text = raw.decode(code)
    except UnicodeError:
        return False
    return code != "utf-16" or raw[:2] in (b"\xff\xfe", b"\xfe\xff") and "\x00" not in text


def _cell(at: str) -> tuple:
    """Rows from top to bottom, then the columns"""
    m = re.fullmatch(r".* ([A-Z]{1,3})(\d+)", at)
    return (int(m[2]), len(m[1]), m[1]) if m else (0, 0, "")
