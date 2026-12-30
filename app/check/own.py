"""What the user says himself: words that must not be in a report any more, like the name of last year's auditor, and words that have to
be in it. The commonest place for an old name is a header nobody looks at, so these are read too."""
import re
from pathlib import Path
from typing import Optional

from docx.oxml.ns import qn

from .edit import _text
from .rules import LOOK, Check, Finding

EACH = 40                                       # places of one word


def _same(word: str) -> re.Pattern:
    inner = r"\s+".join(map(re.escape, word.split()))
    return re.compile((r"(?<!\w)" if re.match(r"\w", word) else "") + inner + (r"(?!\w)" if re.search(r"\w$", word) else ""), re.I)


def _lines(check: Check, path: Optional[Path], ext: str, workdir: Path) -> tuple:
    """([(text, heading, paragraph, page)] of the document, [texts of headers, footers and footnotes])"""
    from ..helpers.open_files import File
    from ..helpers.language import Doc
    body, heading, where = [], "", {}
    for p in check.content.pieces:
        if p.kind in ("heading", "title"):
            heading = p.text
        for text, src in [(p.text, p.src)] if p.text else [(c.text, c.src) for r in (p.grid.rows if p.grid else ()) for c in r if c is not None and c.text]:
            body.append((text, heading, src, p.page))
            where[src] = heading, p.page
    if ext == ".docx" and path is not None:                     # text boxes are no pieces of the report
        doc, last, out, edges = Doc(path, workdir), ("", None), [], []
        inner = {id(e): i for i, e in enumerate(doc.doc.element.body.iter(qn("w:p")))}
        for p in doc.lines:
            text = _text(p)
            if any(e.tag.endswith("}Fallback") for e in p.iterancestors()) or not text.strip():
                continue
            if id(p) in inner:
                last = where.get(inner[id(p)], last)
                out.append((text, last[0], inner[id(p)], last[1]))
            else:
                edges.append(text)
        return out, edges
    if ext in (".xlsx", ".xlsm") and path is not None:
        return body, [u.text for u in File(path, ext, workdir).units if u.kind == "header"]
    return body, list(check.content.header)


def findings(check: Check, gone: list, there: list, path: Optional[Path], ext: str, workdir: Path, pages=None) -> list:
    """pages: the printed pages. The reader of a PDF leaves out what stands on top of every page."""
    gone, there = [[w for x in words if (w := " ".join(x.split()))] for words in (gone, there)]
    if not gone and not there:
        return []
    (body, edges), out = _lines(check, path, ext, workdir), []

    def say(kind, word, **more):
        title, detail = check.say[kind]
        out.append(Finding(LOOK, kind, title, detail.format(x=word), values={"x": word}, **more))
    for word in gone:
        find, seen = _same(word), 0
        for text, heading, src, page in body:
            if (m := find.search(text)) and seen < EACH:
                seen += 1
                say("unwanted", m[0], place=" ".join(heading.split())[:120], quote=" ".join(text.split())[:300], src=src, page=page, mark=" ".join(text.split()) if len(text) < 60 else m[0], spots=[check.words_at(src, text)] if src >= 0 else [])
        if hit := next((t for t in edges if find.search(t)), None):
            say("unwanted_top", find.search(hit)[0], quote=" ".join(hit.split())[:300])
        elif not seen and pages is not None and (hits := pages.search(_same(word.lower()), 1)):
            say("unwanted_top", word, page=hits[0][0], box=hits[0][1])
    for word in there:
        find = _same(word)
        if not any(find.search(t) for t in [*(x[0] for x in body), *edges]) and not (pages is not None and pages.search(_same(word.lower()), 1)):
            say("absent", word)
    return out
