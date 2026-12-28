"""A Word file with corrected or translated words and everything else as it was. Corrections are written as tracked changes, so each of
them can be taken or refused in Word. Every number has to come out of the model as it went in, otherwise the old text stays.
Small models also "correct" what was right. What cannot be told from a mistake is shown, but not used until somebody clicks it."""
import copy
import datetime
import difflib
import os
import re
import time
import unicodedata
from collections import Counter
from pathlib import Path

from docx import Document as Docx
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from .. import spelling
from ..check.edit import _SPACE, _pieces, _text
from ..check.notes import Pages
from ..llm.base import LLMError
from ..util import UserError, file_name, normalize_ooxml
from . import kept
from .base import WORD, Desk, Made, line, many, obj
from .talk import Do, Talk, rows_of
from .letters import _parts

MOST_CHARS, MOST_LINES, MOST_SHOWN = 2800, 24, 600
_MARK = re.compile(r"\s?</?\s*(\d{1,2})\s*/?>")

PROOF = """You are a proofreader. You get numbered texts from one document and correct their mistakes.
Rules:
- Correct spelling, missing letters and accents, grammar, word endings, punctuation, doubled and missing words.
- Do not change style, words that are right, names, abbreviations or numbers. Do not translate. If you are not sure, leave it.
- Never put another word in the place of a right one. Terms of accounting and law, headings and names of table rows stay as they are.
- No full stop behind headings, names of table rows and lines in capital letters.
- Marks like <1> stay exactly where they are.
- Answer only with the texts that had a mistake: their number and the whole corrected text. No mistakes: an empty list.
- Reply with ONE JSON object only."""

JUDGE = """You are a strict proofreader. For every number you get two versions of the same piece of a text, A and B. They differ in one place.
- "A" when only A is correct, "B" when only B is correct, "both" when both can stand there or you are not sure.
- Reply with ONE JSON object only."""

TRANSLATE = """You are a professional translator. You get numbered texts from one document and translate each of them into {language}.
Rules:
- Translate the meaning, in the usual words of the field (accounting, law, technology). Headings stay short.
- Copy every number, amount, date in figures, code and company name exactly. Never add or leave out anything.
- Marks like <1> separate parts of a text. Keep every mark, in the same order, before the same part.
- Answer with every number and its whole translation. A text that is already in {language} is copied.
- Reply with ONE JSON object only."""


# ── the paragraphs ───────────────────────────────────────────────────────────────────────────────
class Doc:
    """An opened Word file: every paragraph with words, also those of headers, footers and footnotes."""

    def __init__(self, source: Path, workdir: Path):
        self.doc = Docx(str(normalize_ooxml(source, workdir)))
        self.lines = [p for part in _parts(self.doc) for p in part.iter(qn("w:p"))]

    def save(self, out: Path):
        self.doc.save(str(out))


def _look(r) -> str:
    """How the letters of a run look, as far as a reader notices."""
    pr, out = r.find(qn("w:rPr")), []
    for name in ("b", "i", "u", "color", "sz", "highlight", "vertAlign", "rStyle", "strike", "caps", "smallCaps") if pr is not None else ():
        e = pr.find(qn(f"w:{name}"))
        if e is not None and e.get(qn("w:val")) not in ("0", "false", "none", "auto"):
            out.append(f"{name}={e.get(qn('w:val')) or 1}")
    return ",".join(out)


def _segments(p, formats: bool) -> list:
    """[[text elements]] that belong together. Tabs and line breaks separate them, and where formats is set, a change of the look too."""
    out, last = [[]], None
    for e, text in _pieces(p):
        if e is None:
            out.append([])
            last = None
            continue
        look = _look(e.getparent()) if formats else ""
        if out[-1] and look != last and text.strip():
            out.append([])
        if text.strip() or last is None:
            last = look
        out[-1].append(e)
    return out


def _words_of(segment: list) -> str:
    return "".join(e.text or "" for e in segment)


def _coded(p, formats: bool) -> str:
    """The text for the model: "Total:<1>5 000 EUR"."""
    return "".join(("" if i == 0 else f"<{i}>") + _words_of(s) for i, s in enumerate(_segments(p, formats))).strip()


def _decoded(text: str, count: int) -> list:
    """The parts of an answer, or None when the marks are not the ones that went in."""
    parts = _MARK.split(text)
    marks = [int(m) for m in parts[1::2]]
    if marks != list(range(1, count)):
        return None
    return parts[0::2]


def _spaced(old: str, new: str) -> str:
    """The spaces around a part stay as they were."""
    return re.match(r"\s*", old)[0] + new.strip() + (re.search(r"\s*$", old)[0] if old.strip() else "")


def _figures(text: str) -> Counter:
    return Counter(re.findall(r"\d+", _dated(_MARK.sub(" ", text))))


_MONTHS = ("janv|jan(?:uary)?\\b|январ", "febr|feb(?:ruary)?\\b|феврал", "mart|mar(?:ch)?\\b|март", "apr|апрел", "maij|may\\b|ма[йя]\\b", "jūn|june?\\b|июн", "jūl|july?\\b|июл", "aug|август", "sept?|сентябр", "okt|oct|октябр", "nov|ноябр", "dec|декабр")
_SAID = re.compile(r"\b((?:19|20)\d\d)\. gada (\d{1,2})\. ([^\W\d_]+)|\b(\d{1,2})(?:st|nd|rd|th|\.)? (?:of )?([^\W\d_]+),? ((?:19|20)\d\d)\b|\b([^\W\d_]+) (\d{1,2})(?:st|nd|rd|th)?, ((?:19|20)\d\d)\b", re.I)


def _dated(text: str) -> str:
    """14.05.2025, "2025. gada 14. maijā" and "14 May 2025" become the same. A translator may write a date out."""
    def said(m):
        year, day, name = (m[1], m[2], m[3]) if m[1] else (m[6], m[4], m[5]) if m[4] else (m[9], m[8], m[7])
        month = next((i for i, x in enumerate(_MONTHS, 1) if re.match(x, name, re.I)), 0)
        return f"{int(day)}.{month}.{year}" if month else m[0]
    return re.sub(r"(?<![\d.])(\d{1,2})\.(\d{1,2})\.((?:19|20)\d\d)(?!\d)", lambda m: f"{int(m[1])}.{int(m[2])}.{m[3]}", _SAID.sub(said, text))


# ── the model ────────────────────────────────────────────────────────────────────────────────────
def _fine(old: str, new: str, task: str, wish: bool) -> bool:
    """Whether an answer may be used."""
    if not new.strip() or _figures(old) != _figures(new):
        return False
    a, b = _MARK.sub(" ", old).split(), _MARK.sub(" ", new).split()
    if task == "translate":
        return 0.25 < (len(" ".join(b)) + 12) / (len(" ".join(a)) + 12) < 4
    near = difflib.SequenceMatcher(None, " ".join(a), " ".join(b), autojunk=False).ratio()
    return near > (0.3 if wish else 0.7 if len(a) > 3 else 0.5)


def _asked(llm, system: str, texts: list, wish: str, note: str = "") -> dict:
    user = "\n".join(f"{i}. {t}" for i, t in enumerate(texts, 1))
    size = sum(map(len, texts))
    extra = f"WISH OF THE USER: {wish}\n\n" if wish else ""
    data = llm.complete_json(system, f"{extra}TEXTS\n{user}\n\n{note}JSON shape: {{\"items\":[{{\"n\":1,\"text\":\"...\"}}]}}", min(int(size / 1.6) + 26 * len(texts) + 120, max(600, llm.context_tokens // 2)),
                             obj(items=many(obj(n={"type": "integer"}, text=WORD), len(texts))))
    out = {}
    for x in data.get("items", []) if isinstance(data, dict) else []:
        if isinstance(x, dict) and isinstance(x.get("n"), int) and 1 <= x["n"] <= len(texts) and isinstance(x.get("text"), str):
            out[x["n"] - 1] = re.sub(rf"^{x['n']}\.\s", "", " ".join(x["text"].split())) if not re.match(rf"{x['n']}\.\s", texts[x["n"] - 1]) else " ".join(x["text"].split())
    return out


def _split(text: str) -> list:
    """A very long paragraph goes to the model in parts."""
    out = [""]
    for s in re.split(r"(?<=[.!?;])\s+", text):
        if out[-1] and len(out[-1]) + len(s) > MOST_CHARS:
            out.append("")
        out[-1] = f"{out[-1]} {s}".strip()
    return out


def rewrite(texts: list, llm, task: str, language: str, wish: str, say, stopped) -> tuple:
    """({text: new text}, [texts that stayed because the answer was wrong])"""
    into = spelling.NAMES.get(language.lower(), "") if task == "translate" else ""
    source = spelling.language(_MARK.sub(" ", " ".join(texts))) if into else ""

    def usual(some: list) -> str:
        found = spelling.terms(" ".join(some), source, into)
        return "The usual words here:\n" + "\n".join(f"{a} = {b}" for a, b in found) + "\n\n" if found else ""

    def invented(old: str, new: str) -> list:                   # small models make words up in languages they saw little of
        return spelling.unknown(_MARK.sub(" ", new), into, re.findall(r"[^\W\d_]+", old)) if into else []
    system = PROOF if task == "proof" else TRANSLATE.format(language=language)
    parts = [(t, i, s) for t in texts for i, s in enumerate(_split(t) if len(t) > MOST_CHARS else [t])]
    batches, size = [[]], 0
    for x in parts:
        if batches[-1] and (size + len(x[2]) > MOST_CHARS or len(batches[-1]) >= MOST_LINES):
            batches.append([])
            size = 0
        batches[-1].append(x)
        size += len(x[2])
    whole, done, new, bad = max(1, sum(len(s) for _, _, s in parts)), 0, {}, []
    for batch in batches:
        if stopped() or not batch:
            break
        say(0.05 + 0.85 * done / whole, f"{'Correcting' if task == 'proof' else 'Translating'} ({round(100 * done / whole)} %)")
        cuts = llm.cut_replies
        got = _asked(llm, system, [s for _, _, s in batch], wish, usual([s for _, _, s in batch]))
        read = max(got, default=-1) if llm.cut_replies > cuts else len(batch)         # a reply that was cut off says nothing about the rest
        for k, (t, i, s) in enumerate(batch):
            answer = got.get(k, s if task == "proof" and k <= read else "")
            if _fine(s, answer, task, bool(wish)):
                new[t, i] = answer
            if (t, i) not in new or invented(s, answer):
                bad.append((t, i, s))
            done += len(s)
    left = []
    for k, (t, i, s) in enumerate(bad[:60]):                    # once more, alone and with what matters
        if stopped():
            break
        say(0.9 + 0.08 * k / len(bad), f"Second try for {k + 1} of {len(bad)}")
        figures, before = ", ".join(_figures(s)), new.get((t, i), "")
        odd = invented(s, before) if before else []
        note = f"These figures must be in your answer unchanged: {figures}\n" if figures else ""
        note += f"These words do not exist in {language}: {', '.join(odd)}. Say it with common words.\n" if odd else ""
        answer = _asked(llm, system, [s], wish, usual([s]) + note).get(0, s if task == "proof" else "")
        if _fine(s, answer, task, bool(wish)) and (not odd or len(invented(s, answer)) < len(odd)):
            new[t, i] = answer
        elif not before:
            left.append(t)
    left += [t for t, i, _ in bad[60:] if (t, i) not in new]
    out = {}
    for t in texts:
        own = [new.get((t, i)) for i in range(sum(x[0] == t for x in parts) if len(t) > MOST_CHARS else 1)]
        if None not in own:
            out[t] = " ".join(own)
    return out, list(dict.fromkeys(left))


# ── differences, word by word ────────────────────────────────────────────────────────────────────
def differ(old: str, new: str) -> list:
    """[(from, to, new words)] in the old text"""
    out = []
    a, b = (re.findall(r"\s+|\w+|[^\w\s]", t) for t in (old, new))
    at = [0]
    for t in a:
        at.append(at[-1] + len(t))
    for kind, i, j, k, m in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if kind != "equal":
            if out and not old[out[-1][1]:at[i]].strip():                    # "in the" -> "at a" is one change, not two
                x, _, words = out.pop()
                out.append((x, at[j], words + old[_:at[i]] + "".join(b[k:m])))
            else:
                out.append((at[i], at[j], "".join(b[k:m])))
    return out


def shown(old: str, new: str) -> list:
    """[["=", text], ["-", text], ["+", text]] for the window"""
    out, last = [], 0
    for a, b, words in _changes(old, new):
        for kind, text in (("=", old[last:a]), ("-", old[a:b]), ("+", words)):
            if text:
                out.append([kind, text])
        last = b
    return [*out, *([["=", old[last:]]] if old[last:] else [])]


def _changes(old: str, new: str) -> list:
    """differ() between the tabs and line breaks, which never move."""
    out, at = [], 0
    for a, b in zip(re.split(r"[\t\n]", old), re.split(r"[\t\n]", new)):
        out += [(at + x, at + y, words) for x, y, words in differ(a, b)]
        at += len(a) + 1
    return out


# ── which of them are mistakes ───────────────────────────────────────────────────────────────────
OTHER, LABEL, CAPITALS, OFTEN, UNSURE = ("Another word, not a mistake in spelling.", "A short label. The AI could only guess.", "Only capital letters changed.",
                                         "It stands like this {n} times in the file.", "Asked again, the AI was not sure.")
NO_WORD, MEANT = "The new word is not in the dictionary.", "Not in the dictionary. This could be meant."
_NO = {"nav", "ne", "nevis", "bez", "not", "no", "without", "не", "нет", "без", "nicht", "kein"}


def _plain(text: str) -> str:
    """Without accents and capital letters."""
    return "".join(c for c in unicodedata.normalize("NFD", text.lower()) if not unicodedata.combining(c))


def _same_word(old: str, new: str) -> bool:
    """Whether one can be a misspelled or wrongly ended form of the other: "ilgtermiņa" and "īstermiņa" are two words."""
    a, b = _plain(old), _plain(new)
    if a == b or sorted(a) == sorted(b):
        return True
    start = len(os.path.commonprefix([a, b]))
    if start >= max(2, (min(len(a), len(b)) + 1) // 2):
        return True
    return min(len(a), len(b)) > 3 and sum(k != "equal" and max(j - i, m - n) or 0 for k, i, j, n, m in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes()) <= 1


def _pairs(text: str) -> Counter:
    words = re.findall(r"\w+", text.lower())
    return Counter(zip(words, words[1:]))


def _repaired(was: list, now: list, lang: str) -> bool:
    """Words that do not exist became words that do, and still look alike."""
    pairs = [(x, y) for x, y in zip(was, now) if x.lower() != y.lower()]
    return bool(lang and pairs) and len(was) == len(now) and all(not spelling.known(x, lang) and spelling.known(y, lang) and difflib.SequenceMatcher(None, _plain(x), _plain(y)).ratio() > 0.72 for x, y in pairs)


def _doubt(line: str, a: int, b: int, new: str, said: Counter, places: int, lang: str = "") -> str:
    """Why a change may be no correction at all, or empty. said: how often two words stand next to each other in the whole file."""
    old = line[a:b]
    was, now = re.findall(r"\w+", old), re.findall(r"\w+", new)
    if was == now:
        return ""                                               # spaces, commas, quotes
    if [w.lower() for w in was] == [w.lower() for w in now]:
        return "" if re.search(r"[.!?]\s*$", line[:a]) and new.strip()[:1].isupper() else CAPITALS
    if lang and was and any(not spelling.known(w, lang) for w in now if w.lower() not in {x.lower() for x in was}):
        return NO_WORD
    if _repaired(was, now, lang):
        return ""
    near = {w.lower() for w in [*re.findall(r"\w+", line[:a])[-1:], *re.findall(r"\w+", line[b:])[:1]]}
    if not now:
        return "" if all(w.lower() in near for w in was) else OTHER                # "the the"
    if not was:
        return OTHER if len(now) > 1 or now[0].lower() in _NO else LABEL if _label(line) else ""
    if "".join(was).lower() != "".join(now).lower():
        if len(was) != len(now) or not all(map(_same_word, was, now)):
            return OTHER
        if [_plain(w) for w in was] == [_plain(w) for w in now]:                    # a missing accent
            return ""
    if all(len(os.path.commonprefix([_plain(x), _plain(y)])) <= min(len(x), len(y)) - 2 for x, y in zip(was, now) if x != y):
        return ""                                               # a letter is wrong inside of the word, not its ending
    if _label(line):
        return LABEL
    before, behind = re.findall(r"\w+", line[:a].lower())[-1:], re.findall(r"\w+", line[b:].lower())[:1]
    for own, fresh in (([*before, was[0].lower()], [*before, now[0].lower()]), ([was[-1].lower(), *behind], [now[-1].lower(), *behind])):
        if len(own) == 2 and said[tuple(own)] > max(places, said[tuple(fresh)]):
            return OFTEN.format(n=said[tuple(own)])
    return ""


def _label(line: str) -> bool:
    """The name of a table row or a short heading: no sentence, so nothing tells which ending is right."""
    return len(re.findall(r"\w+", line)) <= 4 and not re.search(r"[.!?;,]\s*$", line)


def corrections(old: str, new: str, said: Counter, places: int = 1, heading: bool = False, lang: str = "") -> list:
    """The differences as [{"a", "b", "to", "off", "why"}], without those that would do harm."""
    out, gaps = [], len(re.findall(r" {3,}", old.strip()))
    for a, b, words in _changes(old, new):
        gone = old[a:b]
        if not gone.strip() and not words.strip() and (re.search("[\u00a0\u202f]", gone) or gaps > 1 and len(gone) > 2):
            continue                                            # a space that keeps a number together, or puts names above a line
        if words.strip() == "." and not old[b:].strip() and (heading or _label(old) or old.upper() == old or not re.search(r"[.,;:!?]", old)):
            continue
        why = _doubt(old, a, b, words, said, places, lang)
        out.append({"a": a, "b": b, "to": words, "off": bool(why), "why": why, **({"sure": True} if not why and _repaired(re.findall(r"\w+", gone), re.findall(r"\w+", words), lang) else {})})
    return out


def _looked_up(lines: list, items: dict, lang: str, names: set, stopped) -> list:
    """The words that no dictionary has and nobody corrected. What could be meant becomes a doubtful change, the rest is listed.
    items: {text of a paragraph: its item}, gets more of them."""
    odd, said, until = [], Counter(w.lower() for text, _ in lines for _, _, w in spelling.words(text)), time.monotonic() + 25
    for text, where in lines:
        if spelling.foreign(text, lang) or stopped():
            continue
        have = items[text]["changes"] if text in items else []
        for a, b, w in spelling.words(text):
            if w.lower() in names or not spelling.strange(w, lang) or any(c["a"] < b and a < c["b"] for c in have):
                continue
            ideas = (spelling.accents(w) if lang == "lv" else ()) or (spelling.near(w, lang) if time.monotonic() < until else ())
            if not ideas:
                odd.append(w)
                continue
            best = spelling.likeliest(ideas, said)
            have = sorted([*have, {"a": a, "b": b, "to": spelling.like(w, best), "off": True, "why": MEANT}], key=lambda c: c["a"])
        if have:
            items[text] = {**items.get(text, {"src": where, "old": text}), "changes": have}
    return list(dict.fromkeys(odd))[:60]


def _applied(old: str, changes: list) -> str:
    out, last = [], 0
    for c in changes:
        if not c["off"]:
            out += [old[last:c["a"]], c["to"]]
            last = c["b"]
    return "".join([*out, old[last:]])


def _second_look(llm, items: list, say, stopped):
    """Asked for one place alone, with both versions side by side, a small model decides better than while it corrects a whole page."""
    some = [(x["old"], c) for x in items for c in x["changes"] if not c["off"] and not c.get("sure") and re.findall(r"\w+", x["old"][c["a"]:c["b"]]) != re.findall(r"\w+", c["to"])][:120]
    for at in range(0, len(some), 12):
        if stopped():
            return
        say(0.93 + 0.05 * at / len(some), "Looking at the corrections again")
        part, lines = some[at:at + 12], []
        for i, (old, c) in enumerate(part, 1):
            left, right = re.sub(r"^\S*\s", "", old[max(0, c["a"] - 70):c["a"]]) if c["a"] > 70 else old[:c["a"]], re.sub(r"\s\S*$", "", old[c["b"]:c["b"] + 50]) if len(old) > c["b"] + 50 else old[c["b"]:]
            both = [f"{left}{x}{right}" for x in (old[c["a"]:c["b"]], c["to"])]
            lines.append("{0}. A: {1}\n{0}. B: {2}".format(i, *(both if i % 2 else both[::-1])))
        try:
            data = llm.complete_json(JUDGE, "\n".join(lines) + "\n\nJSON shape: {\"items\":[{\"n\":1,\"right\":\"A\"}]}", 40 + 16 * len(part), obj(items=many(obj(n={"type": "integer"}, right={"enum": ["A", "B", "both"]}), len(part))))
        except LLMError:
            return
        for x in data.get("items", []) if isinstance(data, dict) else []:
            if isinstance(x, dict) and isinstance(x.get("n"), int) and 1 <= x["n"] <= len(part) and x.get("right") in ("A", "B", "both") and x["right"] != ("B" if x["n"] % 2 else "A"):
                part[x["n"] - 1][1].update(off=True, why=UNSURE)


class _Pen:
    """Writes tracked changes into paragraphs."""

    def __init__(self, doc: Doc):
        used = [int(e.get(qn("w:id"))) for p in doc.lines for e in p.iter(qn("w:ins"), qn("w:del")) if (e.get(qn("w:id")) or "").isdigit()]
        self.id = max([9000, *used])
        self.now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.mine = []

    def mark(self, tag: str):
        e = OxmlElement(tag)
        self.id += 1
        for k, v in (("id", str(self.id)), ("author", "Klade"), ("date", self.now)):
            e.set(qn(f"w:{k}"), v)
        self.mine.append(e)
        return e

    @staticmethod
    def _split(r, move: list):
        """Puts some children of a run into a new run right behind it."""
        new = OxmlElement("w:r")
        if (pr := r.find(qn("w:rPr"))) is not None:
            new.append(copy.deepcopy(pr))
        for c in move:
            new.append(c)
        r.addnext(new)
        return new

    def _cut(self, p, at: int):
        """A border between two runs at this letter."""
        x = 0
        for e, t in _pieces(p):
            if e is not None and x < at < x + len(t):
                r = e.getparent()
                after = OxmlElement("w:t")
                e.text, after.text = t[:at - x], t[at - x:]
                e.set(_SPACE, "preserve")
                after.set(_SPACE, "preserve")
                e.addnext(after)
                kids = [c for c in r if c.tag != qn("w:rPr")]
                self._split(r, kids[kids.index(after):])
                return
            x += len(t)

    def _alone(self, p):
        """Every piece of text gets a run of its own."""
        for r in {id(e.getparent()): e.getparent() for e, _ in _pieces(p) if e is not None}.values():
            kids = [c for c in r if c.tag != qn("w:rPr")]
            for i in range(len(kids) - 1, 0, -1):
                self._split(r, [kids[i]])

    def write(self, p, new: str):
        changes = _changes(_text(p), new)
        self._alone(p)
        for a, b, words in reversed(changes):
            self._cut(p, a)
            self._cut(p, b)
            x, gone, before, behind = 0, [], None, None
            for e, t in _pieces(p):
                if e is not None and t:
                    if a <= x and x + len(t) <= b:
                        gone.append(e)
                    elif x + len(t) <= a:
                        before = e
                    elif behind is None and x >= b:
                        behind = e
                elif e is None and a <= x < b:
                    raise UserError("This text cannot be changed here. Change it in Word.")
                x += len(t)
            anchor = None
            for e in gone:
                r = e.getparent()
                e.tag = qn("w:delText")
                box = self.mark("w:del")
                r.addprevious(box)
                box.append(r)
                anchor = box
            if words:
                like = (gone or [before if before is not None else behind])[0]
                if like is None:
                    raise UserError("This text cannot be changed here. Change it in Word.")
                run = OxmlElement("w:r")
                if (pr := like.getparent().find(qn("w:rPr"))) is not None:
                    run.append(copy.deepcopy(pr))
                t = OxmlElement("w:t")
                t.text = words
                t.set(_SPACE, "preserve")
                run.append(t)
                host = (anchor if anchor is not None else like.getparent())
                inside = host.getparent().tag == qn("w:ins")           # somebody else's insertion: a second one inside it is not allowed
                box = run if inside else self.mark("w:ins")
                if not inside:
                    box.append(run)
                if anchor is not None or before is not None:
                    host.addnext(box)
                else:
                    host.addprevious(box)

    def accept(self):
        """The same file with every own change taken."""
        for e in self.mine:
            parent = e.getparent()
            if parent is None:
                continue
            if e.tag == qn("w:ins"):
                for child in list(e):
                    e.addprevious(child)
            parent.remove(e)


# ── the helper ───────────────────────────────────────────────────────────────────────────────────
def _source(desk: Desk) -> tuple:
    """(Word file, its name)"""
    if desk.text is not None:
        out = desk.folder / "pasted.docx"
        if not out.is_file():
            doc = Docx()
            for x in desk.text.replace("\r", "").split("\n"):
                doc.add_paragraph(x)
            doc.save(str(out))
        return out, "Text.docx"
    path, ext, name = desk.files[0]
    if ext != ".docx":
        raise UserError("This works with Word files (.docx) and with pasted text. Open an older file in Word and save it as .docx.")
    return path, name


def read(desk: Desk) -> dict:
    o = desk.options
    task, language, wish = o.task or "proof", o.language.strip() or "English", o.request.strip()[:400]
    path, name = _source(desk)
    doc = Doc(path, desk.folder)
    formats, texts = task == "translate", {}
    for i, p in enumerate(doc.lines):
        text = _coded(p, formats)
        if re.search(r"[^\W\d_]{2}", _MARK.sub(" ", text)):
            texts.setdefault(text, []).append(i)
    if not texts:
        raise UserError("The document has no readable content.")
    if task == "proof":                                         # what has only one answer needs no AI, and the AI reads better without it
        whole = "\n".join(texts)
        lang, names = spelling.language(whole), spelling.names_in(whole)
        clean = {t: spelling.mended(t, lang, names) if lang else t for t in texts}
        llm = desk.model(lang) if lang and spelling.books(lang) else desk.need_model()
        got, left = rewrite(list(dict.fromkeys(clean.values())), llm, task, language, wish, desk.say, desk.stopped) if llm else ({}, [])
        new, left = {t: got.get(c, c) for t, c in clean.items()}, [t for t, c in clean.items() if c in left]
    else:
        llm = desk.need_model(spelling.NAMES.get(language.lower(), ""))
        new, left = rewrite(list(texts), llm, task, language, wish, desk.say, desk.stopped)
    items, odd = [], []
    for text, where in texts.items():
        if text in new and " ".join(new[text].split()) != " ".join(text.split()):
            segments = _segments(doc.lines[where[0]], formats)
            parts = _decoded(new[text], len(segments))
            if parts is None and all(e is not None for e, _ in _pieces(doc.lines[where[0]])):       # the marks got lost: one look for all of it
                longest = max(range(len(segments)), key=lambda k: len(_words_of(segments[k])))
                parts = ["" if k != longest else _MARK.sub(" ", new[text]) for k in range(len(segments))]
            if parts is None:
                left.append(text)
                continue
            items.append({"src": where, "old": _text(doc.lines[where[0]]), "parts": parts, "off": False})
    order = sorted(items, key=lambda x: x["src"][0])
    if task == "proof":
        order = _proofread(doc, order, lang)
        if lang:
            seen = {x["old"]: x for x in order}
            lines = {}
            for i, p in enumerate(doc.lines):
                lines.setdefault(_text(p), []).append(i)
            desk.say(0.92, "Looking the words up")
            odd = _looked_up(list(lines.items()), seen, lang, names, desk.stopped)
            order = sorted(seen.values(), key=lambda x: x["src"][0])
        order = kept.without(order)
        if llm:
            _second_look(llm, order, desk.say, desk.stopped)
    elif (into := spelling.NAMES.get(language.lower(), "")):
        for x in order:
            if some := spelling.unknown(" ".join(x["parts"]), into, re.findall(r"[^\W\d_]+", x["old"])):
                x["odd"] = some[:6]
    return {"task": task, "odd": odd, "alone": llm is None, "language": language, "name": name, "items": order, "left": [_MARK.sub(" ", t)[:300] for t in left], "count": len(texts)}


def _new(p, item: dict, formats: bool) -> list:
    """[(text elements, new words)] for a paragraph"""
    segments = _segments(p, formats)
    if len(segments) != len(item["parts"]):
        return []
    return [(s, _spaced(_words_of(s), part) if part.strip() else "") for s, part in zip(segments, item["parts"]) if s]


def _whole(p, item: dict, formats: bool) -> str:
    """The paragraph as it will read."""
    segments, out = _segments(p, formats), []
    fresh = {id(s[0]): words for s, words in _new(p, item, formats)}
    start = {id(s[0]): s for s in segments if s}
    for e, text in _pieces(p):
        out.append(text if e is None else fresh.get(id(e), "") if id(e) in start else "")
    return "".join(out)


def _proofread(doc: Doc, items: list, lang: str = "") -> list:
    """What came from the model, change by change. Also for files that an older Klade kept."""
    said, out = Counter(), []
    for p in doc.lines:
        said.update(_pairs(_text(p)))
    for x in items:
        if "changes" not in x:
            p = doc.lines[x["src"][0]]
            new = x.get("text") or _whole(p, x, False)
            x = {"src": x["src"], "old": x["old"], "hand": bool(x.get("text")), "changes": corrections(x["old"], new, said, len(x["src"]), _heading(p), lang)}
        if x["changes"]:
            out.append(x)
    return out


def _heading(p) -> bool:
    style = p.find(f"{qn('w:pPr')}/{qn('w:pStyle')}")
    runs = [r for r in p.iter(qn("w:r")) if "".join(t.text or "" for t in r.iter(qn("w:t"))).strip()]
    return style is not None and bool(re.search(r"^\d$|head|virsrakst|title|заголов", style.get(qn("w:val")) or "", re.I)) or bool(runs) and all("b=" in f",{_look(r)}" for r in runs)


def _in(p, item: dict) -> str:
    """The corrected text for this paragraph. The same words can stand in several, with other spaces around them."""
    text, new = _text(p), _applied(item["old"], item["changes"])
    return new if text == item["old"] else _spaced(text, new)


def _where(view: list, pdf: Path):
    """Finds the changed paragraphs on the pages. There the old words stand beside the new ones."""
    pages, last = Pages(pdf), 0
    for x in view:
        both, clean, at = "", "", 0
        for c in x["changes"]:
            keep = x["old"][at:c["a"]]
            both, clean, at = both + keep + x["old"][c["a"]:c["b"]] + ("" if c["off"] else c["to"]), clean + keep + (x["old"][c["a"]:c["b"]] if c["off"] else c["to"]), c["b"]
        rest = x["old"][at:]
        runs = sorted((r for r in re.split("\0", "\0".join([x["old"][a:b] for a, b in zip([0, *(c["b"] for c in x["changes"])], [*(c["a"] for c in x["changes"]), len(x["old"])])]))), key=len, reverse=True)
        whole = [y for r in runs[:2] if len(inner := r.split()) > 3 for y in (" ".join(inner[1:-1]),)]
        for text in (both + rest, clean + rest, *whole, x["old"]):
            for start in (last, 0):
                i, n = pages.find(text, start, 60)
                if i >= 0:
                    break
            if i >= 0:
                x["leaf"], x["box"] = pages.box(i, n)
                last = i
                break


def _build_proof(desk: Desk, state: dict) -> Made:
    path, name = _source(desk)
    n, stem, doc = desk.cache.get("n", 0), file_name(Path(name).stem, "result"), Doc(path, desk.folder)
    items, pen = _proofread(doc, state["items"]), _Pen(doc)
    view = []
    for k, x in enumerate(items):
        words = [re.findall(r"\w+", x["old"][c["a"]:c["b"]]) != re.findall(r"\w+", c["to"]) for c in x["changes"]]
        kind = "ask" if any(c["why"] for c in x["changes"]) else "word" if any(words) else "mark"
        if len(view) < MOST_SHOWN:
            view.append({"n": k, "old": x["old"], "new": _applied(x["old"], x["changes"]), "off": all(c["off"] for c in x["changes"]), "hand": bool(x.get("hand")), "tabs": bool(re.search(r"[\t\n]", x["old"])), "kind": kind, "changes": x["changes"], "leaf": None, "box": None})
        for i in x["src"]:
            if any(not c["off"] for c in x["changes"]):
                pen.write(doc.lines[i], _in(doc.lines[i], x))
    out = desk.folder / f"language{n}.docx"
    doc.save(out)
    pen.accept()
    doc.save(clean := desk.folder / f"language{n}-clean.docx")
    pdf = desk.printed(out, ".docx") if desk.printed else None
    if pdf is not None:
        _where(view, pdf)
    changes = [c for x in items for c in x["changes"]]
    return Made({"task": "proof", "language": state["language"], "items": view, "more": len(items) - len(view), "used": sum(not c["off"] for c in changes), "ask": sum(c["off"] and bool(c["why"]) for c in changes), "count": state["count"], "left": state["left"], "odd": state.get("odd", []), "alone": state.get("alone", False)},
                out, f"{stem} - changes.docx", "docx", pdf=pdf, extra={"clean": (clean, f"{stem} - corrected.docx")})


def build(desk: Desk, state: dict) -> Made:
    if state["task"] == "proof":
        return _build_proof(desk, state)
    path, name = _source(desk)
    n, stem, view = desk.cache.get("n", 0), file_name(Path(name).stem, "result"), []
    doc = Doc(path, desk.folder)
    for k, item in enumerate(state["items"]):
        p = doc.lines[item["src"][0]]
        new = item.get("text") or _whole(p, item, True)
        if len(view) < MOST_SHOWN:
            view.append({"n": k, "old": item["old"], "new": new, "off": item["off"], "hand": bool(item.get("text")), "tabs": bool(re.search(r"[\t\n]", item["old"])), "kind": "word", "changes": [], "odd": [] if item.get("text") else item.get("odd", [])})
        if item["off"]:
            continue
        for i in item["src"]:
            p = doc.lines[i]
            if not item.get("text"):
                for segment, words in _new(p, item, True):
                    for j, e in enumerate(segment):
                        e.text = words if j == 0 else ""
                        e.set(_SPACE, "preserve")
            else:
                texts = [e for e, _ in _pieces(p) if e is not None]
                longest = max(texts, key=lambda e: len(e.text or ""))
                for e in texts:
                    e.text = new if e is longest else ""
    out = desk.folder / f"language{n}.docx"
    doc.save(out)
    used = sum(not x["off"] for x in state["items"])
    title = f"{stem} - {file_name(state['language'], 'translated')}.docx"
    return Made({"task": state["task"], "language": state["language"], "items": view, "more": len(state["items"]) - len(view), "used": used, "count": state["count"], "left": state["left"]}, out, title, "docx",
                pdf=desk.printed(out, ".docx") if desk.printed else None)


def _act_proof(desk: Desk, state: dict, a: dict) -> dict:
    items, n, k = state["items"], a.get("n"), a.get("column")
    if any("changes" not in x for x in items) or a["do"] == "text":
        doc = Doc(_source(desk)[0], desk.folder)
        items = _proofread(doc, items)
    items = [{**x, "changes": [dict(c) for c in x["changes"]]} for x in items]
    if a["do"] == "all" and isinstance(a.get("off"), bool):
        for x in items:
            for c in x["changes"]:
                c["off"] = a["off"] or bool(c["why"])
        return {**state, "items": items}
    if not isinstance(n, int) or not 0 <= n < len(items):
        raise UserError("This place is not in the document any more.")
    x = items[n]
    if a["do"] == "off" and isinstance(k, int) and 0 <= k < len(x["changes"]):
        x["changes"][k]["off"] = not x["changes"][k]["off"]
    elif a["do"] == "off":
        used, sure = any(not c["off"] for c in x["changes"]), any(not c["why"] for c in x["changes"])
        for c in x["changes"]:
            c["off"] = used or sure and bool(c["why"])
    elif a["do"] == "never":
        some = [c for c in x["changes"] if c["off"]] or x["changes"]
        if not any([kept.add(x["old"], c) for c in some]):
            raise UserError("Only words can be remembered, not spaces and punctuation.")
        items = kept.without(items)
    elif a["do"] == "text" and isinstance(a.get("text"), str) and a["text"].strip():
        if re.search(r"[\t\n]", x["old"]):
            raise UserError("Tabs and line breaks have to stay where they are.")
        new = _spaced(x["old"], " ".join(a["text"].split())[:20000])
        x.update(hand=True, changes=[{"a": i, "b": j, "to": w, "off": False, "why": ""} for i, j, w in _changes(x["old"], new)])
        if not x["changes"]:
            del items[n]
    else:
        raise UserError("This is not possible here.")
    return {**state, "items": items}


def act(desk: Desk, state: dict, a: dict) -> dict:
    if state["task"] == "proof":
        return _act_proof(desk, state, a)
    items, n = [dict(x) for x in state["items"]], a.get("n")
    if a["do"] == "all" and isinstance(a.get("off"), bool):
        return {**state, "items": [{**x, "off": a["off"]} for x in items]}
    if not isinstance(n, int) or not 0 <= n < len(items):
        raise UserError("This place is not in the document any more.")
    if a["do"] == "off":
        items[n]["off"] = not items[n]["off"]
    elif a["do"] == "text" and isinstance(a.get("text"), str) and a["text"].strip():
        if re.search(r"[\t\n]", items[n]["old"]):
            raise UserError("Tabs and line breaks have to stay where they are.")
        items[n].update(text=" ".join(a["text"].split())[:20000], off=False)
    else:
        raise UserError("This is not possible here.")
    return {**state, "items": items}

# ── the chat ─────────────────────────────────────────────────────────────────────────────────────
REWORD = """You change one text the way the user wants.
Rules:
- Keep the language of the text, and all names, numbers and facts in it.
- Do only what was asked. No explanations.
- Reply with ONE JSON object only."""


def talk(desk: Desk, state: dict) -> Talk:
    proof = state["task"] == "proof"

    def now(x) -> str:
        return _applied(x["old"], x["changes"]) if "changes" in x else x.get("text") or "".join(x["parts"]).strip()

    def off_of(x) -> bool:
        return all(c["off"] for c in x["changes"]) if "changes" in x else x["off"]

    def switch(off):
        def run(state, a):
            hits = rows_of(told, a)
            items = [{**x, "changes": [{**c, "off": off} for c in x["changes"]]} if "changes" in x and i in hits else {**x, "off": off} if i in hits else x for i, x in enumerate(state["items"])]
            return {**state, "items": items}, f"{'Left as it was' if off else 'Changed again'}: {len(hits)}"
        return run

    def put(state, i, text) -> dict:
        return act(desk, state, {"do": "text", "n": i, "text": text})

    def words(state, a):
        hits = rows_of(told, a)
        if len(hits) != 1 or not line(a.get("text")):
            raise UserError("Say which one row is meant.")
        return put(state, hits[0], str(a["text"])), f"New words: {line(a['text'], 80)}"

    def swap(state, a):
        old, new = line(a.get("old"), 200), line(a.get("new"), 200)
        way = re.compile(rf"(?<!\w){re.escape(old)}(?!\w)", re.I) if old else None
        hits = [i for i, x in enumerate(state["items"]) if way and way.search(now(x)) and not re.search(r"[\t\n]", x["old"])]
        if not hits:
            raise UserError("These words are not in the list.")
        for i in reversed(hits):                                # from the end: a text without changes leaves the list
            state = put(state, i, way.sub(lambda m: new[:1].upper() + new[1:] if m[0][:1].isupper() else new, now(state["items"][i])))
        return state, f"{old} → {new}: {len(hits)} ×"

    def rework(state, a):
        hits, llm = rows_of(told, a), desk.need_model("lv" if state["language"] == "Latvian" and not proof else "")
        if len(hits) > 12:
            raise UserError("At most 12 texts at once can be written anew.")
        done = 0
        for k, i in enumerate(reversed(hits)):
            desk.say(0.5 + 0.4 * k / len(hits), f"Writing {k + 1} of {len(hits)}")
            old = now(state["items"][i])
            got = llm.complete_json(REWORD, f"TEXT\n{old}\n\nWISH: {line(a.get('wish'), 300)}\n\nJSON shape: {{\"text\":\"...\"}}", 200 + len(old), obj(text=WORD))
            new = line(got.get("text"), 6000)
            if new and new != old and set(re.findall(r"\d+", new)) <= set(re.findall(r"\d+", old)) and not re.search(r"[\t\n]", state["items"][i]["old"]):
                state, done = put(state, i, new), done + 1
        if not done:
            raise UserError("The AI wrote nothing useful for these texts.")
        return state, f"Written anew: {done}"
    if proof and any("changes" not in x for x in state["items"]):
        state["items"] = _proofread(Doc(_source(desk)[0], desk.folder), state["items"])
    about = "Corrections in a text. Each row of the list is a text with its corrections." if proof else f"A text translated into {state['language']}. Each row of the list is a piece of it."
    told = Talk(about, [f"{line(x['old'], 90)} → {line(now(x), 110)}{' | NOT USED' if off_of(x) else ''}" for x in state["items"]],
                [Do("off", "leaves texts as they were", {"rows": WORD}, switch(True), '"rows":"3"'), Do("on", "uses the new texts again", {"rows": WORD}, switch(False), '"rows":"3"'), Do("text", "writes one text word for word as the user says", {"rows": WORD, "text": WORD}, words, '"rows":"3","text":"..."'),
                 Do("swap", "puts another word everywhere", {"old": WORD, "new": WORD}, swap, '"old":"...","new":"..."'), Do("rework", "writes texts of the list anew, for example shorter or more formal", {"rows": WORD, "wish": WORD}, rework, '"rows":"3","wish":"more formal"')])
    return told
