"""What is checked. Every rule compares things the report itself says, so a finding is never an opinion. Only words are compared with a dictionary."""
import datetime
import itertools
import hashlib
import re
import time
from collections import Counter
from dataclasses import asdict, dataclass, field
from typing import Optional

from .. import spelling
from ..convert.suit import Read
from ..convert.values import shown
from ..models import RULES
from . import words as W
from .words import EN

WRONG, LOOK, MAYBE = "wrong", "look", "maybe"   # a mistake for sure, something a person has to decide, a hint of the model


@dataclass
class Finding:
    level: str
    kind: str
    title: str
    detail: str
    place: str = ""                             # the table or heading it belongs to
    quote: str = ""
    src: int = -1                               # paragraph of the Word file
    page: Optional[int] = None
    mark: str = ""                              # the words to mark on the page
    box: Optional[list] = None                  # and where they stand, in percent
    spots: list = field(default_factory=list)   # what could be corrected in the Word file, see edit.fill
    sure: bool = False                          # another table has the same total, so one of the rows is wrong
    values: dict = field(default_factory=dict)  # what the sentence is filled with
    pair: Optional[dict] = None                 # the other place, when a finding is about two: {"quote", "place", "src", "page", "mark", "box"}
    why: str = ""                               # what the model says about them

    @property
    def key(self) -> str:
        """The same finding when the file is checked again."""
        return hashlib.sha1(f"{self.kind}|{self.quote}|{self.pair['quote'] if self.pair else self.detail}".encode()).hexdigest()[:16]

    def view(self) -> dict:
        """For the window, in English: it translates every text itself. title and detail are in the language of the report."""
        title, detail = EN[self.kind]
        return {**{k: v for k, v in asdict(self).items() if k not in ("src", "mark", "values", "pair")}, "pair": self.pair and {k: self.pair[k] for k in ("quote", "place", "page", "box")}, "title": title, "detail": detail.format(**self.values), "key": self.key}


@dataclass
class Checked:
    """What a check looked at. "Nothing found" means little without it."""
    findings: list = field(default_factory=list)
    counts: dict = field(default_factory=dict)


_YEAR = re.compile(r"(?<!\d)(?:19|20)\d\d(?!\d)")
_NOTE_HEAD = re.compile(r"piezīm|\bnotes?\b|прим|anmerk|\bnr\b", re.I)
_NOTE = re.compile(r"(\d{1,2})[.)]\s+(?=[^\W\d])")
_ASSETS = re.compile(r"(?:aktīvu kopsumma|aktīvi kopā|kopā aktīvi|bilance \(aktīvs\)|total assets|итого актив\w*|актив\w* всего|summe aktiva)", re.I)
_FUNDS = re.compile(r"(?:pasīvu kopsumma|pasīvi kopā|kopā pasīvi|bilance \(pasīvs\)|total (?:equity and |liabilities and )?(?:liabilities|equity)|итого пассив\w*|summe passiva)", re.I)
# both sides in one sum. "Total equity" or "Total liabilities" alone is one of them, or in some translations the whole
_BOTH = re.compile(r"(?:pasīvu kopsumma|pasīvi kopā|kopā pasīvi|bilance \(pasīvs\)|total [\w ,’']*(?:equity|capital|funds)[\w ,’']* (?:and|&) [\w ,’']*liabilities|total [\w ,’']*liabilities[\w ,’']* (?:and|&) [\w ,’']*(?:equity|capital|funds)|итого пассив\w*|summe passiva)", re.I)
_KEPT = re.compile(r"iepriekšējo gadu nesadal|retained (?:earnings|profit)|нераспредел\w+ прибыль прошл", re.I)
_PROFIT = re.compile(r"^(?:\W*\w\)\s*)?pārskata gada peļņa|^profit (?:for|of) the (?:year|period)|^(?:чистая )?прибыль (?:отч[её]тного|за) (?:года?|период)", re.I)
_AMOUNT = re.compile(r"(?<![\d.,/])(?:\d{1,3}(?:[ \u00a0\u202f]\d{3})+|\d{1,3}(?:[.,]\d{3})+(?![\d])|\d{4,})(?:[.,]\d{1,2})?(?![\d/]|[.,]\d)")
_DATE = re.compile(r"(?<![\d.])(\d{1,2})\.(\d{1,2})\.((?:19|20)\d\d)(?!\d)")
_START = re.compile(r"sāk|begin|start|opening|начал|anfang|salīdz|compar|\bthan\b|\bpret\b|сравн|\bчем\b|vergl", re.I)          # the year may belong to something else
_SHEETS = re.compile(r"(?:uz|на|on)\s+(\d{1,3})\s+(?:lap\w+|страниц\w*|pages)\s*\(\s*(?:no|с|from|pages?)?\s*(\d{1,3})\.?\s*(?:līdz|по|to|[-–])\s*(\d{1,3})", re.I)
_LEFT = re.compile(r"\bX{3,}\b|\bTODO\b|\?{3,}|\[\s*(?:\.{2,}|…|_{2,}|aizpildīt|fill in|заполнить)\s*\]|lorem ipsum", re.I)
SENTENCES = re.compile(r"(?<=[^\W\d]{3}[.!?])\s+(?=[^\W\d_a-zа-яāčēģīķļņšūž])")
_TWICE = re.compile(r"(?<![\w-])([^\W\d_]{2,}) \1(?![\w-])")


def _digits(text: str) -> str:
    return re.sub(r"\D", "", re.sub(r"[.,]\d{1,2}$", "", text))


def _one_off(a: str, b: str) -> bool:
    """Differs in one digit, or two neighbours changed places."""
    if len(a) != len(b) or a == b:
        return False
    off = [i for i in range(len(a)) if a[i] != b[i]]
    return len(off) == 1 or len(off) == 2 and off[1] == off[0] + 1 and a[off[0]] == b[off[1]] and a[off[1]] == b[off[0]]


class Check:
    ASSETS, FUNDS = _ASSETS, _FUNDS

    def __init__(self, read: Read, slack: float = 0):
        """slack: differences up to this come from rounding"""
        self.read, self.content, self.tables, self.slack = read, read.content, read.tables, slack
        self.say, self.out, self.counts = W.of(read.words), [], {}
        self.years = {id(t): [self._year(h) for h in t.heads] for t in self.tables}
        self.note_col = {id(t): next((c for c, h in enumerate(t.heads) if c and _NOTE_HEAD.search(h) and t.columns[c].kind in ("number", "text")), None) for t in self.tables}
        self.statements = [t for t in self.tables if self.note_col[id(t)] is not None and any(self.years[id(t)])]
        self.notes = self._notes()

    # ── helpers ──────────────────────────────────────────────────────────────────────────────────
    @staticmethod
    def _year(head: str) -> Optional[int]:
        found = set(_YEAR.findall(head))
        return int(found.pop()) if len(found) == 1 else None

    def number(self, t, r, c) -> Optional[float]:
        v = t.values[r][c]
        return v.number if v is not None else None

    def show(self, x: float, digits: int = 0) -> str:
        return shown(x, digits, "", True, self.read.marks) if x is not None else ""

    def digits(self, t, c) -> int:
        return t.columns[c].digits

    def place(self, t) -> str:
        return t.title or t.section or t.name

    def words(self, t, r, c) -> str:
        """A row as it is printed, up to the amount that is wrong."""
        return " ".join(x.text for x in t.body[r][:c + 1] if x is not None and x.text)

    def src(self, t, r, c) -> int:
        cell = t.body[r][c] or next((x for x in t.body[r] if x is not None and x.text), None)
        return cell.src if cell is not None else -1

    def add(self, level, kind, place="", quote="", src=-1, page=None, mark="", spots=(), sure=False, pair=None, gap=None, **values):
        """gap: how much an amount is off"""
        if gap is not None and self.slack and gap <= self.slack + 0.005:
            return self.count("rounded")
        title, detail = self.say[kind]
        f = Finding(level, kind, title, detail.format(**values), " ".join(place.split())[:120], " ".join(quote.split())[:300], src, page, mark or quote, spots=[s for s in spots if s and s["src"] >= 0], sure=bool(sure), values=values, pair=pair or None)
        if not any((g.kind, g.detail, g.place) == (f.kind, f.detail, f.place) and (g.quote == f.quote or kind not in ("rose", "fell")) for g in self.out):
            self.out.append(f)

    def elsewhere(self, t, c, amount) -> bool:
        """Does another table have the same amount for the same year?"""
        year = self.years[id(t)][c]
        return abs(amount) >= 10 and any(u is not t and z == year and abs(abs(x) - abs(amount)) < 0.005 for u, _, _, x, z in self.cells())

    def spot(self, t, r, c, right=None) -> Optional[dict]:
        """An amount in a table that can be corrected. right: what it would have to be, when that is known."""
        cell, v = t.body[r][c], t.values[r][c]
        if cell is None or cell.src < 0:
            return None
        head = " ".join(t.heads[c].split())
        value = shown(right, self.digits(t, c), "", True, self.read.marks, "brackets" if v.brackets or self.read.brackets else "minus", v.signed) if right is not None and v is not None and v.number is not None else ""
        return {"src": cell.src, "label": ", ".join(x for x in (" ".join(t.label(r).split()), head) if x)[:120], "value": value}

    @staticmethod
    def words_at(p, around: str, before: str = "", after: str = "", label: str = "") -> dict:
        """A sentence that can be corrected, with a proposal for one word in it."""
        return {"src": p if isinstance(p, int) else p.src, "label": label, "swap": (around, before, after) if before and after else None}

    def count(self, what, n=1):
        self.counts[what] = self.counts.get(what, 0) + n

    def cells(self):
        """(table, row, column, number, year) of every amount"""
        for t in self.tables:
            for r in range(len(t.body)):
                for c, col in enumerate(t.columns):
                    x = self.number(t, r, c)
                    if x is not None and col.unit != "%" and not col.code:
                        yield t, r, c, x, self.years[id(t)][c]

    def _notes(self) -> dict:
        """The numbered notes of a report: {number: {"tables": [...], "text": "..."}}"""
        by_at, found, now = {t.at: t for t in self.tables}, {}, None
        captions = {t.caption for t in self.tables}
        for i, p in enumerate(self.content.pieces):
            m = _NOTE.match(f"{p.label} {p.text}".strip()) if p.kind in ("heading", "bullet") or i in captions or p.bold else None
            if m and len(p.text) <= 200:
                now = found.setdefault(int(m[1]), {"tables": [], "text": "", "title": p.text})
            elif p.kind in ("heading", "title") and p.level <= 2:
                now = None
            elif now is not None and p.kind == "table" and i in by_at:
                now["tables"].append(by_at[i])
            elif now is not None and p.text:
                now["text"] += " " + p.text
        return found if len(found) >= 2 and self.statements else {}

    # ── the rules ────────────────────────────────────────────────────────────────────────────────
    def totals(self):
        for t in self.tables:
            self.count("totals", len({r for r, _ in t.sums} | {r for (r, _), (kind, _) in t.notes.items() if kind == "sum"}))
            for (r, c), (kind, right) in t.notes.items():
                said, d = self.number(t, r, c), self.digits(t, c)
                parts = t.parts.get((r, c), [])
                sure = kind == "sum" and self.elsewhere(t, c, said)       # then a row is wrong, not the total
                spots = [self.spot(t, r, c, None if sure else right), *([self.spot(t, x, c, self.number(t, x, c) + said - right if sure else None) for x in parts] if kind == "sum" else [self.spot(t, r, x) for x in parts])]
                self.add(WRONG, "sum" if kind == "sum" else "product", self.place(t), self.words(t, r, c), self.src(t, r, c), t.page, spots=spots, sure=sure, gap=abs(right - said), right=self.show(right, d), said=self.show(said, d), off=self.show(abs(right - said), d))

    def rows(self):
        """Opening balance + added - paid = closing balance. The table shows by itself how its rows are calculated."""
        for t in self.tables:
            cols = [c for c, col in enumerate(t.columns) if col.kind == "number" and col.unit != "%" and not col.code]
            rows = [r for r in range(len(t.body)) if self.number(t, r, cols[-1]) is not None] if cols else []
            if not 3 <= len(cols) <= 8 or len(rows) < 4:
                continue
            last, first = cols[-1], cols[:-1]
            tell = {r: [self.number(t, r, c) or 0 for c in first] for r in rows}
            near = 0.5 * 10 ** -max(self.digits(t, c) for c in cols) * 2.1
            best, fits = None, []
            for signs in itertools.product((1, -1, 0), repeat=len(first)):
                if sum(map(abs, signs)) < 2:
                    continue
                good = [r for r in rows if abs(sum(s * x for s, x in zip(signs, tell[r])) - self.number(t, r, last)) <= near]
                if len(good) > len(fits):
                    best, fits = signs, good
            busy = [r for r in fits if sum(x != 0 for x in tell[r]) >= 2]
            if best is None or len(busy) < 3 or len(fits) < 0.7 * len(rows) or len(fits) == len(rows) and not busy:
                continue
            self.count("rows", len(rows))
            for r in rows:
                if r not in fits:
                    right, said, d = sum(s * x for s, x in zip(best, tell[r])), self.number(t, r, last), self.digits(t, last)
                    self.add(WRONG, "line", self.place(t), self.words(t, r, last), self.src(t, r, last), t.page, spots=[self.spot(t, r, last, right), *[self.spot(t, r, c) for s, c in zip(best, first) if s]], gap=abs(right - said), right=self.show(right, d), said=self.show(said, d), off=self.show(abs(right - said), d))

    def balance(self):
        found = {}
        alone = not any(re.search(r"total [\w ’']*(?:equity|capital|funds)\W*$", t.label(r), re.I) for t in self.tables for r in range(len(t.body)))        # then "Total liabilities" is all of them
        for t in self.tables:
            for r in range(len(t.body)):
                side = "a" if _ASSETS.search(t.label(r)) else "b" if _BOTH.search(t.label(r)) or alone and _FUNDS.search(t.label(r)) else "maybe" if _FUNDS.search(t.label(r)) else ""
                for c, y in enumerate(self.years[id(t)]) if side else ():
                    if y and self.number(t, r, c) is not None:
                        found.setdefault(y, {}).setdefault(side, []).append((t, r, c))
        for y, sides in sorted(found.items(), reverse=True):
            if "b" not in sides and "a" in sides:               # not sure what these sums are, so they can only agree
                x = self.number(*sides["a"][0])
                self.count("balance", any(abs(self.number(*m) - x) <= 0.005 for m in sides.get("maybe", ())))
            elif "a" in sides:
                (t, r, c), (u, s, d) = sides["a"][0], sides["b"][0]
                x, z = self.number(t, r, c), self.number(u, s, d)
                self.count("balance")
                if abs(x - z) > 0.005:
                    self.add(WRONG, "balance", self.place(u), self.words(u, s, d), self.src(u, s, d), u.page, spots=[self.spot(t, r, c), self.spot(u, s, d)], gap=abs(x - z), year=y, a=t.label(r), b=u.label(s), x=self.show(x), y=self.show(z), off=self.show(abs(x - z)))

    def statements_agree(self):
        """The profit of the year stands in the balance sheet and in the profit statement."""
        seen = {}
        for t in self.statements:
            for r in range(len(t.body)):
                key = re.sub(r"[^\w ]", "", t.label(r).lower())
                for c, y in enumerate(self.years[id(t)]):
                    x = self.number(t, r, c)
                    if y is None or x is None or len(key) < 12:
                        continue
                    if (key, y) in seen and seen[key, y][0] is not t:
                        u, s, d = seen[key, y]
                        z = self.number(u, s, d)
                        self.count("same")
                        if abs(abs(x) - abs(z)) > 0.005:
                            self.add(WRONG, "same", self.place(t), self.words(t, r, c), self.src(t, r, c), t.page, spots=[self.spot(t, r, c, z if x * z > 0 else -z), self.spot(u, s, d, x if x * z > 0 else -x)], gap=abs(abs(x) - abs(z)), year=y, item=t.label(r), x=self.show(z), y=self.show(x), a=self.place(u), b=self.place(t))
                    seen.setdefault((key, y), (t, r, c))

    def carried_over(self):
        kept, profit = {}, {}
        for t in self.statements:
            for r in range(len(t.body)):
                into = kept if _KEPT.search(t.label(r)) else profit if _PROFIT.search(t.label(r)) else None
                for c, y in enumerate(self.years[id(t)]) if into is not None else ():
                    if y and self.number(t, r, c) is not None:
                        into.setdefault(y, (t, r, c))
        for y, (t, r, c) in kept.items():
            if y - 1 in kept and y - 1 in profit:
                have, right = self.number(t, r, c), self.number(*kept[y - 1]) + self.number(*profit[y - 1])
                self.count("carried")
                if abs(have - right) > 1:
                    self.add(LOOK, "carried", self.place(t), self.words(t, r, c), self.src(t, r, c), t.page, spots=[self.spot(t, r, c, right)], gap=abs(have - right), year=y, x=self.show(have), y=self.show(right), off=self.show(abs(have - right)))

    def notes_agree(self):
        """An amount in a statement has to turn up in the note it refers to: as an amount, or as the sum of what is owed and what is
        overpaid."""
        for t in self.statements if self.notes else ():
            for r, row in enumerate(t.body):
                refs = [int(n) for n in re.findall(r"\d{1,2}", row[self.note_col[id(t)]].text)] if row[self.note_col[id(t)]] is not None else []
                amounts = [(c, y, self.number(t, r, c)) for c, y in enumerate(self.years[id(t)]) if y and c != self.note_col[id(t)] and self.number(t, r, c)]
                for n in refs:
                    if n not in self.notes and amounts:
                        self.add(LOOK, "no_note", self.place(t), t.label(r), self.src(t, r, self.note_col[id(t)]), t.page, spots=[self.spot(t, r, self.note_col[id(t)])], n=n)
                known = [self.notes[n] for n in refs if n in self.notes]
                if not known or not amounts:
                    continue
                for c, y, x in amounts:
                    pool, total, there = {round(float(re.sub(r"\D", "", m[0])), 2) for k in known for m in _AMOUNT.finditer(k["text"])}, None, None
                    for u in (u for k in known for u in k["tables"]):
                        cols = [d for d, z in enumerate(self.years[id(u)]) if z == y] or [d for d, col in enumerate(u.columns) if col.kind == "number"]
                        for d in cols:
                            values = [(s, self.number(u, s, d)) for s in range(len(u.body)) if self.number(u, s, d) is not None]
                            pool |= {round(abs(v), 2) for _, v in values}
                            single = [v for s, v in values if s not in u.totals]
                            pool |= {round(abs(sum(v for v in single if v > 0)), 2), round(abs(sum(v for v in single if v < 0)), 2)}
                            if values and len(cols) == 1 and (values[-1][0] in u.totals or len(values) == 1):
                                total, there = (values[-1][1], (u, values[-1][0], d)) if total is None else (total, there)
                    self.count("notes")
                    if any(abs(abs(x) - v) < max(0.5, self.slack + 0.005) for v in pool):
                        continue
                    ref = ", ".join(str(n) for n in refs if n in self.notes)
                    if total is not None:
                        self.add(WRONG, "note", self.place(t), self.words(t, r, c), self.src(t, r, c), t.page, spots=[self.spot(t, r, c, abs(total) * (1 if x > 0 else -1)), self.spot(*there, abs(x) * (1 if total > 0 else -1))], year=y, n=ref, x=self.show(abs(x)), y=self.show(abs(total)), off=self.show(abs(abs(x) - abs(total))))
                    else:
                        self.add(LOOK, "note_lost", self.place(t), self.words(t, r, c), self.src(t, r, c), t.page, spots=[self.spot(t, r, c)], year=y, n=ref, x=self.show(abs(x)))

    def text_agrees(self):
        """Amounts in sentences: the year they are said for, and whether one digit slipped."""
        known, plain = {}, set()
        for t, r, c, x, y in self.cells():
            key = str(int(round(abs(x))))
            plain.add(key)
            if y:
                known.setdefault(key, set()).add(y)
        heading = ""
        for p in self.content.pieces:
            if p.kind in ("heading", "title"):
                heading = p.text
            if p.kind not in ("text", "bullet"):
                continue
            for part in SENTENCES.split(p.text):
                years, alone = {int(y) for y in _YEAR.findall(part)}, len(list(_AMOUNT.finditer(_YEAR.sub("", part)))) == 1
                for m in _AMOUNT.finditer(part):
                    key = _digits(m[0])
                    if len(key) < 4 or _YEAR.fullmatch(m[0]) or re.search(r"(?:nr\.?|no\.?|№|LV-|tālr\.?|tel\.?|reģ\.?\s*nr\.?|konts?\w*)\s*$", part[:m.start()], re.I):
                        continue
                    self.count("text")
                    if key in known:
                        if alone and len(years) == 1 and not years & known[key] and not _START.search(part) and key.strip("0") not in ("1", "2", "5"):
                            said = str(next(iter(years)))
                            self.add(WRONG, "year", heading, part, p.src, p.page, spots=[self.words_at(p, part, said, str(next(iter(known[key]))) if len(known[key]) == 1 else "")], x=m[0], a=next(iter(years)), b=", ".join(map(str, sorted(known[key], reverse=True))))
                    elif len(key.rstrip("0")) >= 5 and key not in plain:            # round numbers look alike by chance
                        near = sorted(k for k in plain if _one_off(key, k) and len(k.rstrip("0")) >= 5)
                        if len(near) == 1:
                            self.add(LOOK, "typo", heading, part, p.src, p.page, spots=[self.words_at(p, part, m[0], self.show(float(near[0])))], x=m[0], y=self.show(float(near[0])))

    def ways_agree(self):
        """A sentence says that something fell, and the tables show that it rose."""
        from .ways import Ways, other_way
        ways, heading = Ways(self), ""
        for p in self.content.pieces if ways.items else ():
            if p.kind in ("heading", "title"):
                heading = p.text
            if p.kind not in ("text", "bullet"):
                continue
            for part in SENTENCES.split(p.text):
                seen, wrong = ways.of(part)
                if seen:
                    self.count("ways", seen)
                for sure, up, word, x in wrong:
                    self.add(WRONG if sure else LOOK, "rose" if up else "fell", heading, part, p.src, p.page, spots=[self.words_at(p, part, word, other_way(word))], item=x["name"], a=ways.last, x=x["show"](x["before"]), b=ways.year, y=x["show"](x["now"]))

    def small_things(self):
        codes, heading = {}, ""
        for p in self.content.pieces:
            if p.kind in ("heading", "title"):
                heading = p.text
            texts = [(p.text, p.src)] if p.text else [(c.text, c.src) for r in (p.grid.rows if p.grid else ()) for c in r if c is not None and c.text]
            for text, src in texts:
                for m in _DATE.finditer(text):
                    self.count("dates")
                    try:
                        datetime.date(int(m[3]), int(m[2]), int(m[1]))
                    except ValueError:
                        self.add(WRONG, "date", heading, text, src, p.page, spots=[self.words_at(src, text)], x=m[0])
                for m in _SHEETS.finditer(text):
                    n, a, b = map(int, m.groups())
                    if b >= a and n != b - a + 1:
                        self.add(LOOK, "sheets", heading, text, src, p.page, spots=[self.words_at(src, m[0], str(n), str(b - a + 1))], x=n, a=a, b=b, y=b - a + 1)
                for m in _LEFT.finditer(text):
                    self.add(LOOK, "left", heading, text, src, p.page, spots=[self.words_at(src, text)], x=m[0])
                for m in _TWICE.finditer(text):
                    if m[1].lower() not in ("that", "had"):
                        self.add(LOOK, "twice", heading, text, src, p.page, spots=[self.words_at(src, text, m[0], m[1])], x=m[1])
                for m in re.finditer(r"(?<![\d.,-])\d{11}(?!\d|[.,-]\d)", text):
                    codes.setdefault(m[0], (heading, text, src, p.page))
        for a, b in itertools.combinations(sorted(codes), 2):
            if _one_off(a, b):
                self.add(LOOK, "code", *codes[b][:2], codes[b][2], codes[b][3], b, spots=[self.words_at(codes[b][2], b, b, a, codes[b][0]), self.words_at(codes[a][2], a, a, b, codes[a][0])], x=b, y=a)

    def typing(self):
        """Words that no dictionary has, when another one is meant for sure or nearly so. The rest are names and rare words, those are not mentioned."""
        lines, heading = [], ""
        for p in self.content.pieces:
            if p.kind in ("heading", "title"):
                heading = p.text
                if re.fullmatch(r"Slide \d+", p.text):          # the name Klade gives to a slide without a title
                    continue
            lines += [(t, src, heading, p.page) for t, src in ([(p.text, p.src)] if p.text else [(c.text, c.src) for r in (p.grid.rows if p.grid else ()) for c in r if c is not None and c.text])]
        whole = "\n".join(x[0] for x in lines)
        lang = spelling.language(whole)
        if not lang or not spelling.books(lang):
            return
        names, said, seen, until = spelling.names_in(whole), Counter(), set(), time.monotonic() + 8
        for text, *_ in lines:
            said.update(w.lower() for _, _, w in spelling.words(text))
        for text, src, heading, page in lines:
            if spelling.foreign(text, lang):
                continue
            for _, _, w in spelling.words(text):
                self.count("words")
                if w.lower() in seen or w.lower() in names or len(seen) >= 40 or not spelling.strange(w, lang):
                    continue
                seen.add(w.lower())
                ideas = (spelling.accents(w) if lang == "lv" else ()) or (spelling.near(w, lang) if said[w.lower()] < 3 and time.monotonic() < until else ())
                if ideas:                                       # a rare word that stands there again and again is no slip
                    best = spelling.like(w, spelling.likeliest(ideas, said))
                    self.add(LOOK, "spelling", heading, text, src, page, spots=[self.words_at(src, text, w, best)], x=w, y=best)

    def drawing(self):
        """The notes of a circuit diagram against its lines."""
        if self.content.plan:
            from .drawing import compare
            compare(self)

    def run(self, groups: tuple = RULES) -> Checked:
        self.drawing()
        rules = {"sums": (self.totals, self.rows), "statements": (self.balance, self.statements_agree, self.carried_over, self.notes_agree), "text": (self.text_agrees, self.ways_agree), "small": (self.small_things,), "typing": (self.typing,)}
        for rule in (rule for group in RULES if group in groups for rule in rules[group]):
            rule()
        self.out.sort(key=lambda f: f.level != WRONG)
        return Checked(self.out, self.counts)


def check(read: Read, groups: tuple = RULES, slack: float = 0) -> Checked:
    return Check(read, slack).run(groups)
