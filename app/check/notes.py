"""Where the findings are on the page, and the file with them: the Word document with comments, or a list."""
import re
from pathlib import Path
from typing import Optional

from docx import Document as Docx
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor
from docx.text.paragraph import Paragraph

from .. import pdf as pdfs
from ..convert.tables import contents_pages
from ..util import UserError, normalize_ooxml
from .rules import LOOK, MAYBE, WRONG, Checked, Finding


def _words(text: str) -> list:
    return [w for w in re.sub(r"[\s\u00a0\u202f]+", " ", text).lower().split(" ") if w]


class Pages:
    """The words of a PDF and where they stand."""

    def __init__(self, pdf: Path):
        self.words, self.sizes, self.pdf, self.ruled = [], [], pdf, {}                        # (word, page, x0, y0, x1, y1)
        with pdfs.open(pdf) as doc:
            self.exact = "libreoffice" not in f"{doc.said('Producer')} {doc.said('Creator')}".lower()          # it breaks pages in other places than Word
            for n, page in enumerate(doc, 1):
                self.sizes.append((page.rect.width, page.rect.height))
                for x0, y0, x1, y1, text, *_ in page.words():
                    self.words += [(w, n, x0, y0, x1, y1) for w in _words(text)]
        self.at = {}
        for i, w in enumerate(self.words):
            self.at.setdefault(w[0], []).append(i)

    def find(self, text: str, after: int = 0, most: int = 14) -> tuple:
        """(position, how many words) of the first place after a position, or (-1, 0)"""
        want = _words(text)[:most]
        for i in self.at.get(want[0], []) if want else ():
            if i >= after and [w[0] for w in self.words[i:i + len(want)]] == want:
                return i, len(want)
        return -1, 0

    def search(self, pattern, most: int = 40) -> list:
        """[(page, box)] of everything a pattern finds. It sees each page as one line in small letters."""
        out = []
        for page in range(1, len(self.sizes) + 1):
            text, at = "", []
            for i in (i for i, w in enumerate(self.words) if w[1] == page):
                text += " " if text else ""
                at.append((len(text), len(text) + len(self.words[i][0]), i))
                text += self.words[i][0]
            for m in re.finditer(pattern, text):
                hit = [i for a, b, i in at if a < m.end() and m.start() < b]
                if hit and len(out) < most:
                    out.append(self.box(hit[0], hit[-1] - hit[0] + 1, False))
        return out

    def box(self, i: int, n: int, whole: bool = True) -> tuple:
        """(page, [x, y, width, height] in percent). whole: in a table all of the cell"""
        page = self.words[i][1]
        some = [w for w in self.words[i:i + n] if w[1] == page]
        x0, y0, x1, y1 = min(w[2] for w in some), min(w[3] for w in some), max(w[4] for w in some), max(w[5] for w in some)
        high = min(w[5] - w[3] for w in some)
        w, h = self.sizes[page - 1]
        x0, y0, x1, y1 = whole and self.cells(page, x0, y0 + 0.16 * high, x1, y1 - 0.04 * high) or (x0 - 3, y0 + 0.02 * high, x1 + 3, y1 + 0.06 * high)     # the room fonts keep for accents belongs to the row above
        x0, y0, x1, y1 = max(0, x0), max(0, y0), min(w, x1), min(h, y1)
        return page, [round(100 * v / full, 2) for v, full in zip((x0, y0, x1 - x0, y1 - y0), (w, h, w, h))]

    def rules(self, page: int) -> tuple:
        """([(x, top, bottom)], [(y, left, right)]): the lines drawn on a page"""
        if page not in self.ruled:
            try:
                with pdfs.open(self.pdf) as doc:
                    self.ruled[page] = doc[page - 1].lines()
            except (UserError, ValueError, OSError):                       # pages without lines are fine too
                self.ruled[page] = [], []
        return self.ruled[page]

    def cells(self, page: int, x0: float, y0: float, x1: float, y1: float) -> Optional[tuple]:
        """The table cells around some words, with their lines. None when the words stand in no table."""
        down, across = self.rules(page)
        middle, width = (y0 + y1) / 2, self.sizes[page - 1][0]
        left = [x for x, a, b in down if a - 1 <= middle <= b + 1 and x <= x0 + 2]
        right = [x for x, a, b in down if a - 1 <= middle <= b + 1 and x >= x1 - 2]
        if not left or not right:
            return None
        x0, x1 = max(left), min(right)
        top = [y for y, a, b in across if y <= y0 + 3 and a < x0 + 4 and b > x0 + 2]
        low = [y for y, a, b in across if y >= y1 - 3 and a < x0 + 4 and b > x0 + 2]
        if not top or not low or min(low) - max(top) > 12 * (y1 - y0) or x1 - x0 > 0.98 * width:
            return None
        return x0 - 2, max(top) - 2, x1 + 2, min(low) + 2


def locate(findings: list, pages: Pages):
    for f in findings:
        f.page, f.box = _where(pages, f.place, (f.mark, f.quote)) or (f.page, f.box)
        if f.pair:
            f.pair["page"], f.pair["box"] = _where(pages, f.pair["place"], (f.pair["mark"], f.pair["quote"])) or (f.pair["page"], f.pair["box"])


def _where(pages: Pages, place: str, texts: tuple) -> Optional[tuple]:
    """(page, box) of the first text that is found, best below its heading, otherwise of the heading"""
    start = pages.find(place)[0] if place else -1
    for text in texts:
        i, n = pages.find(text, max(start, 0)) if text else (-1, 0)
        if i < 0 and text:
            i, n = pages.find(text)
        if i >= 0:
            return pages.box(i, n)
    return pages.box(start, len(_words(place)[:14])) if start >= 0 else None


def contents(read, pages: Pages, say: dict) -> tuple:
    """([findings], how many entries were looked up). Page numbers may begin later than the pages: then all of them are off by
    the same number, and that is fine."""
    captions = {t.caption for t in read.tables}
    wanted, found = {i: n for i, n in contents_pages(read.content, read.tables).items() if (p := read.content.pieces[i]).kind in ("heading", "title") or p.bold or i in captions}, {}
    table = next((t for t in read.tables if wanted and t.at < min(wanted)), None)
    where = {}
    for i in wanted:
        text, hits = read.content.pieces[i].text, []
        at = pages.find(text)[0]
        while at >= 0 and len(hits) < 40:
            hits.append(pages.words[at][1])
            at = pages.find(text, at + 1)[0]
        where[i] = hits
    on = [n for hits in where.values() for n in set(hits)]
    itself = {n for n in set(on) if on.count(n) >= max(2, 0.6 * len(wanted))}                # the page with the contents names them all
    for i, said in wanted.items():
        hits = [n for n in where[i] if n not in itself] or where[i]
        if hits:
            found[i] = said, hits[0] if said not in hits else said
    off = [real - said for said, real in found.values()]
    usual = max(set(off), key=off.count) if off else 0
    usual = usual if off.count(usual) > len(off) / 2 else 0
    out = []
    for i, (said, real) in found.items():
        if real - said != usual:
            title, detail = say["contents"]
            name = " ".join(read.content.pieces[i].text.split())[:80]
            row = next((r for r in table.body if any(c is not None and c.text == str(said) for c in r)), None) if table is not None else None
            src = next((c.src for c in row if c is not None and c.text), -1) if row else read.content.pieces[i].src
            number = next((c for c in row if c is not None and c.text == str(said)), None) if row else None
            spots = [{"src": number.src, "label": name, "value": str(real - usual)}] if number is not None and number.src >= 0 else []
            values = dict(item=name, x=said, y=real - usual)
            out.append(Finding(WRONG if pages.exact else LOOK, "contents", title, detail.format(**values), table.title if table is not None else "", name, src, spots=spots, values=values))
    return out, len(found)


# ── the files ────────────────────────────────────────────────────────────────────────────────────
def commented(source: Path, workdir: Path, findings: list, say: dict, out: Path, fixes: list = ()):
    """The Word file with a comment at every finding, and at every correction made in the window: [{"src", "before", "after"}]."""
    doc = Docx(str(normalize_ooxml(source, workdir)))
    lines, last = list(doc.element.body.iter(qn("w:p"))), None
    # a finding about two places stands at both of them, each time with the words of the other one
    for src, title, detail in [x for f in findings for x in ((f.src, f.title, f.detail), *([(f.pair["src"], f.title, say["clash"][1].format(x=f.quote))] if f.pair else []))]:
        spots = [src, *range(src + 1, src + 4), *range(src - 1, max(src - 4, -1), -1)] if src >= 0 else range(min(len(lines), 5))
        runs = next((r for i in spots if 0 <= i < len(lines) and (r := Paragraph(lines[i], doc).runs)), last)
        if runs:
            last = last or runs
            doc.add_comment(runs, text=f"{title}{'' if title.endswith('?') else '.'} {detail}", author="Klade", initials="KL")
    for x in fixes:
        if 0 <= x["src"] < len(lines) and (runs := Paragraph(lines[x["src"]], doc).runs):
            doc.add_comment(runs, text=say["fixed"].format(before=x["before"], after=x["after"]), author="Klade", initials="KL")
    doc.save(str(out))


def listing(name: str, checked: Checked, say: dict, out: Path):
    """For files that cannot hold comments."""
    doc = Docx()
    doc.styles["Normal"].font.name, doc.styles["Normal"].font.size = "Calibri", Pt(11)
    doc.add_heading(f"{say['found']}: {name}", 1)
    if not checked.findings:
        doc.add_paragraph(say["none"])
    for level in (WRONG, LOOK, MAYBE):
        some = [f for f in checked.findings if f.level == level]
        if some:
            doc.add_heading(f"{say[level]} ({len(some)})", 2)
        for f in some:
            p = doc.add_paragraph()
            head = p.add_run(f.title)
            head.bold, head.font.color.rgb = True, RGBColor(0xB4, 0x23, 0x18) if level == WRONG else RGBColor(0x8A, 0x5A, 0x00)
            p.add_run(f"\n\u201c{f.quote}\u201d" if f.pair else "").italic = True
            p.add_run(f"\n{f.detail}")
            where = ", ".join(x for x in (f.place, f"{f.page}" if f.page else "") if x)
            if where:
                p.add_run(f"\n{say['where']}: {where}").italic = True
    doc.save(str(out))
