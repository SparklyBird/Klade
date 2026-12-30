"""Corrections in the Word file. Only the letters that change are touched: fonts, bold words, fields and everything else in the
document stay as they are. The user's own file is never written to, every correction makes a new copy."""
import re
from pathlib import Path

from docx import Document as Docx
from docx.oxml.ns import qn

from ..convert.pieces import _Word
from ..convert.values import read as read_number
from ..convert.values import shown
from ..util import UserError, normalize_ooxml

_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
_AMOUNT = re.compile(r"[-\u2212+(]?\s?\d[\d\s\u00a0\u202f.,]*(?<=\d)\s?\)?")


def _inside(element):
    for child in element.iterchildren():
        if child.tag not in _Word.SKIP:
            yield child
            yield from _inside(child)


def _pieces(p) -> list:
    """[(element or None, text)]: what can be changed, and between it tabs and line breaks, which cannot"""
    out = []
    for e in _inside(p):
        if e.tag == qn("w:t"):
            out.append((e, e.text or ""))
        elif e.tag == qn("w:tab") and e.getparent().tag == qn("w:r"):
            out.append((None, "\t"))
        elif e.tag in (qn("w:br"), qn("w:cr")) and e.get(qn("w:type")) != "page":
            out.append((None, "\n"))
        elif e.tag == qn("w:noBreakHyphen"):
            out.append((None, "-"))
    return out


def _text(p) -> str:
    return "".join(t for _, t in _pieces(p))


def put(p, new: str) -> str:
    """Another text for a paragraph. Only the letters that differ are touched, so everything keeps its look. The old text comes back."""
    parts = _pieces(p)
    old = "".join(t for _, t in parts)
    if re.sub(r"[^\t\n]", "", old) != re.sub(r"[^\t\n]", "", new):
        raise UserError("Tabs and line breaks have to stay where they are.")
    a = 0
    while a < min(len(old), len(new)) and old[a] == new[a]:
        a += 1
    b = 0
    while b < min(len(old), len(new)) - a and old[len(old) - 1 - b] == new[len(new) - 1 - b]:
        b += 1
    swap(parts, a, len(old) - b, new[a:len(new) - b])
    return old


def swap(parts: list, a: int, end: int, middle: str):
    """Letters a to end of a paragraph become middle. parts: what _pieces() gives"""
    at, done, spans, whole = 0, False, [], sum(len(t) for _, t in parts)
    if a == end and not middle:
        return
    for e, t in parts:
        spans.append((e, at, at + len(t), t))
        at += len(t)
    for e, x, y, t in spans:
        if e is None:
            if max(a, x) < min(end, y):
                raise UserError("Tabs and line breaks have to stay where they are.")
            continue
        touched = max(a, x) < min(end, y) or (not done and x <= a <= y and (a < y or a == end or y == whole))
        if not touched:
            continue
        e.text = t[:max(0, a - x)] + ("" if done else middle) + t[max(0, min(len(t), end - x)):]
        e.set(_SPACE, "preserve")
        done = True
    if not done:
        raise UserError("This text cannot be changed here. Change it in Word.")


class Paper:
    """An opened Word file and its paragraphs by number, the way the converter counts them."""

    def __init__(self, source: Path, workdir: Path):
        self.doc = Docx(str(normalize_ooxml(source, workdir)))
        self.lines = list(self.doc.element.body.iter(qn("w:p")))

    def text(self, src: int) -> str:
        return _text(self.lines[src]) if 0 <= src < len(self.lines) else ""

    def change(self, src: int, new: str) -> str:
        """Puts another text into a paragraph. The old one comes back."""
        if not 0 <= src < len(self.lines):
            raise UserError("This place is not in the document any more.")
        return put(self.lines[src], new)

    def save(self, out: Path):
        self.doc.save(str(out))


def _loose(text: str) -> str:
    return r"\s+".join(map(re.escape, text.split()))


def _like(old: str, number: str) -> str:
    """The new amount in the place of the old one: "3 450 EUR" -> "915 EUR"."""
    return _AMOUNT.sub(lambda m: _spaces(old, number), old, count=1) if _AMOUNT.search(old) else number


def _spaces(old: str, new: str) -> str:
    """With the same kind of space between thousands."""
    return new.replace("\u00a0", " ") if re.search(r"\d \d", old) else new


def fill(findings: list, paper: Paper):
    """Puts the present text and, where there is one, a proposal into every place that can be corrected."""
    for f in findings:
        places = []
        for s in f.spots:
            text = paper.text(s["src"])
            if not text.strip() or any(p["src"] == s["src"] for p in places):
                continue
            new = ""
            if s.get("value"):
                new = _like(text, s["value"])
            elif s.get("swap"):
                around, before, after = s["swap"]
                m = re.search(_loose(around), text)
                if m:
                    inner = re.sub(rf"(?<!\w){_loose(before)}(?!\w)", lambda _: after, m[0], count=1)
                    new = text[:m.start()] + inner + text[m.end():]
            places.append({"src": s["src"], "label": s["label"], "text": text.strip(), "suggest": new.strip() if new != text else ""})
        f.spots = places


def tidy_number(old: str, typed: str, marks: str) -> str:
    """"915" typed over "(3 450)" becomes "(915)", and "12500" becomes "12 500" like the other amounts. Spaces around stay."""
    head, tail = re.match(r"\s*", old)[0], re.search(r"\s*$", old)[0] if old.strip() else ""
    was, now = read_number(old, marks[1:] == ","), read_number(typed, marks[1:] == ",")
    if was is None or now is None or was.unit != now.unit or not re.fullmatch(r"\s*[-+\u2212]?\d+(?:[.,]\d+)?\s*", typed):
        return head + typed.strip() + tail
    digits = max(now.digits, was.digits if was.digits and float(now.number).is_integer() else 0)
    value = -abs(now.number) if was.brackets and "+" not in typed else now.number
    if len(re.sub(r"\D", "", typed)) == 4 and re.fullmatch(r"\s*(?:19|20)\d\d\s*", typed) and re.fullmatch(r"\s*(?:19|20)\d\d\s*", old):
        return head + typed.strip() + tail                      # a year
    return head + _spaces(old, shown(value, digits, "", was.grouped or abs(was.number) < 1000, marks, "brackets" if was.brackets else "minus", was.signed)) + tail
