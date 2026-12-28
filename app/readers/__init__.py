import logging
import re
from pathlib import Path

from ..content import Block, Document
from ..util import UserError, normalize_ooxml
from . import circuit
from .office import read_docx, read_pptx
from .pdf import read_pdf
from .sheets import read_csv, read_sheets
from .textish import parse_text, read_textual


log = logging.getLogger("klade.readers")
_ENTRY = re.compile(r"^(.{3,150}?)[\s.…·_]*\s?\d{1,4}$", re.S)
_CONTENTS = {"contents", "table of contents", "saturs", "satura rādītājs", "содержание", "оглавление", "зміст", "inhalt", "inhaltsverzeichnis", "sommaire",
             "table des matières", "índice", "contenido", "indice", "spis treści", "turinys", "sisukord"}


def drop_contents(doc: Document) -> Document:
    """A contents page repeats the headings with page numbers. It is neither a fact nor a slide."""
    def key(text):
        return " ".join(re.sub(r"[.…·_]{2,}", " ", text).lower().split())
    heads = {key(b.text) for b in doc.blocks if b.kind == "heading"}
    found = {i for i, b in enumerate(doc.blocks) if b.kind in ("paragraph", "bullet") and (m := _ENTRY.match(b.text)) and key(m[1]) in heads}
    if len(found) >= 3:
        found |= {i for i, b in enumerate(doc.blocks) if key(b.text) in _CONTENTS and {i + 1, i + 2} & found}
        doc.blocks = [b for i, b in enumerate(doc.blocks) if i not in found]
    at = next((i for i, b in enumerate(doc.blocks[:-1]) if b.kind in ("heading", "paragraph") and key(b.text) in _CONTENTS and doc.blocks[i + 1].kind == "table"), None)
    if at is not None and all(re.fullmatch(r"\d{0,4}(?:\s?[-–]\s?\d{1,4})?|\D{0,12}", r[-1]) for r in doc.blocks[at + 1].rows):       # the same as a table
        del doc.blocks[at:at + 2]
    return doc


def read_document(path: Path, ext: str, workdir: Path, data_json: bytes | None = None, plans: bool = False) -> Document:
    """plans: what the lines of a circuit diagram connect is told in words too, so questions about it can be answered"""
    doc = drop_contents(_read(path, ext, workdir, data_json))
    if ext.lower() == ".pdf" and len(set(re.findall(r"\b(?:R|C|U|D|Q|L|IC)\d{1,3}\b", doc.plain_text()))) > 4:
        try:
            doc.plan = circuit.read(path)
        except Exception:  # noqa: BLE001 - drawings can be anything, and the words of the page are there anyway
            log.exception("no circuit in %s", path.name)
        if doc.plan:
            _notes_only(doc)
            if plans:
                _connections(doc)
    return doc


def _notes_only(doc: Document):
    """The frame around a circuit diagram looks like a table with all its words in a few cells. What is worth reading are the notes."""
    leaves, new = {x.number: x for x in doc.plan.leaves}, []
    for n, x in leaves.items():
        some = [Block("heading", head, 2, page=n) if i else Block("paragraph", note, page=n) for head, notes in x.notes for i, note in [*([(1, "")] if head else []), *((0, t) for t in notes)]]
        if x.title or some:
            new += [Block("heading", x.title or f"{doc.title}, {n}", 1, page=n), *([Block("paragraph", ", ".join(x.facts), page=n)] if x.facts else []), *some]
    if leaves:
        rest = [b for b in doc.blocks if b.page not in leaves or b.kind == "image"]
        doc.blocks = sorted([*(new or [Block("heading", doc.title, 1, page=min(leaves))]), *rest], key=lambda b: b.page or 0)


def _connections(doc: Document):
    plan = doc.plan
    if plan.leaves:
        doc.blocks += [Block("heading", "Parts", level=2), Block("table", rows=[["Part", "Value or type", "Page"], *([a, b, str(n)] for a, b, n in plan.everything())])]
    for p in plan.parts[:40]:
        rows = [["Pin", "Name", "Connected to"]]
        for q in p.pins:
            names, others = plan.goes_to(p, q, 8)
            to = ": ".join(x for x in (" / ".join(names), ", ".join(others)) if x)
            rows.append([q.number or q.name, q.name or q.number, to or ("not connected" if q.open else "not clear in the drawing")])
        doc.blocks += [Block("heading", f"Connections of {p.ref} {p.kind}".strip(), level=2, page=p.page), Block("table", rows=rows, page=p.page)]


def _read(path: Path, ext: str, workdir: Path, data_json: bytes | None) -> Document:
    ext = ext.lower()
    if ext == ".pdf":
        return read_pdf(path)
    if ext == ".docx":
        return read_docx(path, workdir)
    if ext in (".pptx", ".potx"):
        return read_pptx(normalize_ooxml(path, workdir), workdir)
    if ext in (".xlsx", ".xlsm"):
        return read_sheets(path)
    if ext == ".csv":
        return read_csv(path)
    if ext in (".txt", ".md", ".markdown", ".html", ".htm", ".j2", ".jinja", ".jinja2"):
        return read_textual(path, ext, data_json)
    raise UserError(f"Unsupported file type: {ext or 'unknown'}. Legacy .ppt/.doc: save as .pptx/.docx first.")


__all__ = ["read_document", "parse_text"]
