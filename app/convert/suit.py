"""One conversion: which document, what it becomes and in which look. Every change makes a new suit, the old ones are kept for
"Undo"."""
import shutil
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path
from typing import Optional


from .. import pdf as pdfs
from ..render.preview import save_pdf
from ..readers.pdf import notes_of
from ..util import UserError
from . import book, extra, looks, paper, sheets, tables, workbook
from .pieces import Content
from .words import ENGLISH, LATVIAN, RUSSIAN, Words, of as words_of

EXTS = {".docx", ".pdf", ".pptx", ".txt", ".md", ".markdown", ".html", ".htm", *book.EXTS}
SAME = {".docx", ".pptx", ".xlsx", ".xlsm"}     # what Office can save as PDF as it is
MOST_ROWS, MOST_COLUMNS, MOST_PAGES, MOST_LETTERS = 600, 20, 60, 4000          # in the preview


@dataclass(frozen=True)
class Suit:
    kind: str = "xlsx"                          # xlsx | pdf
    paper: str = "same"                         # of a PDF: same = as in Word, own = in the look
    look: str = "word"                          # a built-in one, "ocean#1F4E79" with an own main color
    example: Optional[Path] = None              # or the look of this workbook
    example_key: str = ""
    example_name: str = ""
    changes: dict = field(default_factory=dict)       # wishes on top of the look
    layout: str = "one"
    live: bool = True
    text: str = ""                              # where lines of text end: left | justify | center | right, "" = as in the document
    names: dict = field(default_factory=dict)
    columns: dict = field(default_factory=dict)
    marks: tuple = ()
    extras: tuple = ()                          # sheets that were asked for in the chat, see extra.py

    @property
    def own(self) -> bool:
        return self.kind == "xlsx" or self.paper == "own"

    def with_changes(self, **new) -> "Suit":
        return replace(self, changes={**self.changes, **new})


@dataclass
class Read:
    """A document that was read once. Another look does not need it again."""
    content: Content
    tables: list
    marks: str                                  # how it writes numbers: "\u00a0," for 1 234,50
    brackets: bool = False                      # and (12) instead of -12
    words: Words = ENGLISH

    @classmethod
    def of(cls, content: Content) -> "Read":
        found, how = tables.collect(content)
        language = words_of(" ".join([p.text for p in content.pieces] + [c.text for p in content.pieces if p.grid for r in p.grid.rows for c in r if c is not None]))
        made = cls(content, found, how.marks(language in (LATVIAN, RUSSIAN)), how.brackets, language)
        if content.plan:
            made.plan = content.plan                            # the chat need not read the drawing again
        return made


@lru_cache(maxsize=16)
def _example(path: Path, _changed: float) -> looks.Look:
    return looks.from_example(path)


def look_of(suit: Suit, read: Optional[Read] = None) -> looks.Look:
    base = _example(suit.example, suit.example.stat().st_mtime) if suit.example else looks.built_in(suit.look)
    if base.doc and read is not None and read.content.font:
        base = replace(base, font=read.content.font, size=read.content.size, header_size=read.content.size)
    if suit.changes.get("main"):
        base = looks.tinted(base, suit.changes["main"])
    return looks.changed(base, {**suit.changes, "text_align": suit.text})


def problems(read: Read) -> list:
    """What does not add up, in words."""
    out = []
    for t in read.tables:
        if t.notes:
            rows, _ = sheets.table_rows(t, looks.Look(), read.marks, 0, choices_of(Suit(), read))
            out += [f"{t.title or t.name}: {b.note}" for row in rows for b in row if b is not None and b.note]
    return out[:20]


def choices_of(suit: Suit, read: Read) -> sheets.Choices:
    names, plan = suit.names, read.content.plan
    if plan and plan.leaves and {p.page for p in read.content.pieces} <= {x.number for x in plan.leaves}:
        names = {"": read.words.notes, **names}                 # beside "Parts" and "IC pins" the name of the file says nothing
    return sheets.Choices(suit.layout, suit.live, names, suit.columns, list(suit.marks), read.words, read.brackets)


def make(read: Read, suit: Suit, source: Optional[Path], out: Path) -> dict:
    """Writes the file. What comes back is for the window."""
    look = look_of(suit, read)
    if suit.kind == "xlsx":
        if source is not None and source.suffix.lower() in book.EXTS:
            raise UserError("This is an Excel file already. It can become a PDF.")
        made = sheets.compose(read.content, read.tables, look, read.marks, choices_of(suit, read))
        made += extra.sheets_of(suit.extras, look, read.marks, choices_of(suit, read), {s.name for s in made})
        workbook.write(made, out, read.content.title)
        return {"sheets": [_view(s) for s in made]}
    if suit.paper == "own" and (content := extra.on_paper(read.content, suit.extras, read.words)) is not read.content:
        more = Read.of(content)
        return {"sheets": [], "remarks": paper.write(more.content, more.tables, look, read.marks, choices_of(suit, read), out) + (["The charts stand only in the Excel file."] if any(e["kind"] == "chart" for e in suit.extras) else [])}
    if suit.paper == "own":
        return {"sheets": [], "remarks": paper.write(read.content, read.tables, look, read.marks, choices_of(suit, read), out)}
    elif source is not None and notes_of(source).is_file():     # a scan that can be read now
        shutil.copyfile(source, out)
    elif source is None or source.suffix.lower() not in SAME:
        raise UserError("Only Word, Excel and PowerPoint files can keep their look. Choose \"Klade style\" for this one.")
    else:
        if source.suffix.lower() in SAME & book.EXTS:
            fitted = out.with_name(f"{out.stem}-fitted{source.suffix.lower()}")
            book.fit_to_width(source, fitted)
            source = fitted
        try:
            save_pdf(source, out, True)
        except UserError:
            raise UserError(f"This needs {'Excel' if source.suffix.lower() in book.EXTS else 'Word'} or LibreOffice on this PC, and neither of them could save the file. \"Klade style\" works without them.") from None
    return {"sheets": []}


def draw_pages(pdf: Path, out: Path, wide: int = 1100) -> list:
    """The pages as pictures for the window."""
    out.mkdir(parents=True, exist_ok=True)
    files = []
    with pdfs.open(pdf) as doc:
        for i, page in enumerate(doc):
            if i >= MOST_PAGES:
                break
            files.append(out / f"page{i + 1}.png")
            page.draw(wide=wide).save(files[-1])
    return files


def draw_page(pdf: Path, number: int, out: Path, wide: int = 1100) -> bool:
    with pdfs.open(pdf) as doc:
        if number > len(doc):
            return False
        doc[number - 1].draw(wide=wide).save(out)
    return True


def _view(s: sheets.Sheet) -> dict:
    """A sheet for the preview: the first rows, only with what the window draws."""
    def box(b):
        if b is None:
            return None
        stands = "h" if b.high or b.stands == "top" else "l" if b.stands == "bottom" else ""
        out = {"t": b.text[:MOST_LETTERS], "a": b.align[0], "s": b.size, "i": b.ink}
        if b.mark:
            out["f"], out["i"] = looks.mix(b.mark, "FFFFFF", 0.72), looks.mix(b.mark, "000000", 0.45)
        elif b.fill:
            out["f"] = b.fill
        if b.chart:
            out["g"] = {**{k: b.chart[k] for k in ("type", "labels", "colors")}, "series": [{k: s[k] for k in ("name", "values", "texts")} for s in b.chart["series"]]}
        for key, value in (("b", b.bold), ("n", b.note), ("x", b.formula), ("l", b.link), ("r", b.rows if b.rows > 1 else 0), ("c", b.cols if b.cols > 1 else 0),
                           ("T", list(b.top)), ("B", list(b.bottom)), ("S", list(b.side)), ("L", list(b.left)), ("R", list(b.right)), ("w", b.wrap), ("h", stands[:1] == "h"), ("v", stands[:1] == "l"), ("e", b.italic), ("u", b.underline),
                           ("d", b.indent), ("o", b.font)):
            if value:
                out[key] = value
        return out
    wide = min(len(s.widths), MOST_COLUMNS)
    return {"name": s.name, "font": s.font, "widths": [round(w, 1) for w in s.widths[:wide]], "rows": [[box(b) for b in row[:wide]] for row in s.rows[:MOST_ROWS]], "heights": s.heights[:MOST_ROWS],
            "kind": "table" if s.source is not None else "added" if s.added else "", "total": len(s.rows), "gridlines": s.gridlines, "filter": list(s.filter) if s.filter else None, "notes": sum(b is not None and bool(b.note) for r in s.rows for b in r)}


def own_copy(path: Path, workdir: Path, number: int) -> Path:
    """An example that is attached in the chat stays where it is. Klade works with a copy."""
    copy = workdir / f"example{number}{path.suffix.lower()}"
    shutil.copyfile(path, copy)
    return copy
