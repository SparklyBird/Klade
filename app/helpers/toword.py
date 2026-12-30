"""A PDF or a scan as a Word file that can be changed: real paragraphs, lists, headings and tables, laid out like the pages. No model takes
part, so no word is invented, and Klade compares the words of both files afterwards."""
import copy
import re
import zipfile
from collections import Counter
from pathlib import Path

from docx import Document as Docx
from docx.oxml.ns import qn
from PIL import Image

from .. import pdf as pdfs
from ..convert import layout, wordfile
from ..convert.layout import Par, Prose, Tab
from ..util import UserError, file_name
from .base import Desk, Made, line
from .words import WORDFILE

SHOWN, WIDE = 30, 1000                              # pages in the preview, and the pixels of one of them


def _layouts(desk: Desk) -> list:
    """[(name, Layout or None, why not)] of all files"""
    if "layouts" not in desk.cache:
        out = []
        for i, (path, _, name) in enumerate(desk.files):
            say = lambda share, i=i, name=name: desk.say((i + share) / len(desk.files), f"Reading {name}")
            try:
                out.append((name, layout.read(path, say, desk.stopped), ""))
            except UserError as e:
                if len(desk.files) == 1 or desk.stopped():
                    raise
                out.append((name, None, str(e)))
        desk.cache["layouts"] = out
    return desk.cache["layouts"]


def _flat(items: list) -> list:
    """Words that only stood side by side one below the other"""
    out = []
    for x in items:
        if isinstance(x, Prose):
            out += x.items
        elif isinstance(x, Tab) and x.plain:
            out += _flat([p for row in x.rows for c in row if c for p in c.pars])
        else:
            out.append(x)
    return out


def simple(whole: layout.Layout) -> layout.Layout:
    """Only headings, paragraphs, lists and tables, in one font"""
    whole = copy.deepcopy(whole)
    size = min(12, max(10, whole.look.size))
    whole.look = layout.Look(size)

    def plain(p: Par, cell: bool = False):
        big = {1: 5, 2: 3, 3: 1}.get(p.level, 0)
        own = lambda k: layout.Look(size + big, k.bold or bool(p.level), k.italic, "", "", k.under)
        p.runs, p.parts = [(t, own(k)) for t, k in p.runs], [([(t, own(k)) for t, k in some], a, b) for some, a, b in p.parts]
        p.lines, p.before, p.right, p.fill, p.dot, p.new_page = 1 if cell else 1.1, 0 if cell else 12 if p.level else 6, 0, "", None, False
        p.align = p.align if p.align in ("center", "right") else ""
        p.left, p.first = (18 if p.mark else 0), (-18 if p.mark else 0)
        p.size = size + big
    for leaf in whole.leaves:
        leaf.items = _flat(leaf.items)
        for x in leaf.items:
            if isinstance(x, Par):
                plain(x)
            else:
                x.before, x.new_page, x.heights = 8, False, [0] * len(x.heights)
                for c in (c for row in x.rows for c in row if c):
                    c.pars = [p for p in _flat(c.pars) if isinstance(p, Par)]
                    c.gap = 0
                    for p in c.pars:
                        plain(p, True)
    return whole


# ── is everything there? ─────────────────────────────────────────────────────────────────────────
def _words(text: str) -> Counter:
    return Counter(re.findall(r"[^\W_]+", text.lower()))


def lost(source: Path, made: Path) -> list:
    """[(word, page)] of the PDF that the Word file does not have"""
    doc = Docx(str(made))
    whole = [doc.element.body] + [x._element for s in doc.sections for x in (s.header, s.footer)]
    texts = ["".join(t.text or "" if t.tag == qn("w:t") else " " for t in p.iter(qn("w:t"), qn("w:tab"), qn("w:fldSimple"))) for part in whole for p in part.iter(qn("w:p"))]
    have = _words("\n".join(texts))
    joined, out = re.sub(r"[\W_]+", "", "".join(texts).lower()), []
    with pdfs.open(source) as doc:
        for n, page in enumerate(doc, 1):
            for word, count in _words(page.text()).items():
                missing = count - have.get(word, 0)
                have[word] = max(0, have.get(word, 0) - count)
                if missing > 0 and len(word) > 2 and not word.isdigit() and word not in joined:         # numbers of pages count themselves, words cut in two were joined
                    out.append((word, n))
    return out


# ── the preview ──────────────────────────────────────────────────────────────────────────────────
def _beside(source: Path, made: Path, out: Path) -> int:
    """The pages of both files side by side as one PDF. How many there are is the answer."""
    with pdfs.open(source) as a, pdfs.open(made) as b:
        whole = pdfs.Pdf()
        for i in range(min(SHOWN, max(len(a), len(b)))):
            some = [x[i].draw(wide=WIDE) if i < len(x) else None for x in (a, b)]
            size = max((s.size for s in some if s), key=lambda s: s[1])
            sheet = Image.new("RGB", (2 * WIDE + 24, size[1]), (128, 128, 128))
            for k, s in enumerate(some):
                if s:
                    sheet.paste(s.convert("RGB"), (k * (WIDE + 24), 0))
            with pdfs.open(pdfs.sheet(sheet, (2 * WIDE + 24, size[1]))) as one:
                whole.add(one)
        whole.save(out)
        n = len(whole)
        whole.close()
    return n


# ── the helper ───────────────────────────────────────────────────────────────────────────────────
def read(desk: Desk) -> dict:
    if not any(x for _, x, _ in _layouts(desk)):
        raise UserError(next(why for _, _, why in _layouts(desk) if why))
    return {"simple": False}


def _count(x: layout.Layout) -> dict:
    items = [i for leaf in x.leaves for i in leaf.items]
    tables = sum(isinstance(i, Tab) and not i.plain for i in items) + sum(isinstance(p, Tab) for i in items if isinstance(i, Tab) for row in i.rows for c in row if c for p in c.pars)
    return {"pages": x.pages, "tables": tables, "pictures": sum(bool(i.picture) + len(i.extra) for i in items if isinstance(i, Par))}


def build(desk: Desk, state: dict) -> Made:
    n, say, made, files, warnings, taken = desk.cache.get("n", 0), WORDFILE[desk.lang], [], [], [], set()
    for i, (name, x, why) in enumerate(_layouts(desk)):
        if x is None:
            files.append({"name": name, "why": why})
            continue
        out = desk.folder / f"word{n}-{i}.docx"
        wordfile.write(simple(x) if state["simple"] else x, out)
        gone = [] if x.scan else lost(desk.files[i][0], out)
        drawn = next((w for w in x.warnings if w.startswith("Drawings")), "")
        files.append({"name": name, "why": "", **_count(x), "scan": x.scan, "lost": [line(w, 40) for w, _ in gone[:12]] if len(gone) > 2 and not drawn else []})
        warnings += [w for w in x.warnings if w not in warnings]
        stem = base = file_name(Path(name).stem, "document")
        while stem.lower() in taken:
            stem = f"{base} ({sum(t.startswith(base.lower()) for t in taken) + 1})"
        taken.add(stem.lower())
        made.append((out, f"{stem}.docx", desk.files[i][0]))
    whole = None
    printed = desk.printed(made[0][0], ".docx") if desk.printed else None
    if printed is not None:
        try:
            leaves = _beside(made[0][2], printed, whole := desk.folder / f"beside{n}.pdf")
        except UserError:
            whole = None
    if whole is None:
        with pdfs.open(made[0][2]) as doc:
            leaves = len(doc)
    if len(made) == 1:
        path, name, kind = made[0][0], made[0][1], "docx"
    else:
        path, name, kind = desk.folder / f"word{n}.zip", f"{say['files']}.zip", "zip"
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            for p, own, _ in made:
                z.write(p, own)
    return Made({"files": files, "simple": state["simple"], "beside": whole is not None, "shown": made[0][1], "pages": True, "leaves": leaves, "count": len(made)}, path, name, kind, pdf=whole or made[0][2], warnings=warnings)


def act(desk: Desk, state: dict, a: dict) -> dict:
    if a["do"] == "simple":
        return {**state, "simple": bool(a["off"]) if a.get("off") is not None else not state["simple"]}
    raise UserError("This is not possible here.")
