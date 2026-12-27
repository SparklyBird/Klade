"""Tables of a document, ready for Excel: header, types of the columns, and totals that can be calculated again."""
import re
from dataclasses import dataclass, field
from typing import Optional

from ..content import TABLE_RE
from .pieces import Content, Grid
from .values import EMPTY, Value, american_dates, decimal_comma, grouping, read
from .words import RESERVED

_TOTAL = re.compile(r"^\W*(?:(?:grand |sub-?)?total|sum|kop[āa]|pavisam|summa kop[āa]|starpsumma|итого|всего|промежуточный итог|(?:zwischen|gesamt)?summe|gesamt|insgesamt|total g[ée]n[ée]ral|iš viso|kokku)(?!\w)", re.I)
_CODE = re.compile(r"(?:^|\W)(?:piezīmes?|piezīmju|numurs|note|notes|прим\w*|nr|no|№|#|id|code|kods|konts|konta|account|iban|reģ|reg|phone|tel|tālr|tālrunis|pasts|zip|index|indekss|sku|ean|номер|код|счет|счёт|тел|инн|art|artikul\w*|p\.?\s?k|n\.?\s?p\.?\s?k)\.?(?:\W|$)", re.I)
_MEAN = re.compile(r"price|rate|cena|likme|цена|ставка|preis|satz|prix|taux|average|vidēj|средн|%|percent|procent|процент|kurs|exchange", re.I)
_LAST = re.compile(r"(?<!\w)(?:kop[āa]|kopsumma|kopsavilkums|total|итого|всего|gesamt|insgesamt|iš viso|kokku)\W*$", re.I)        # "Current assets, total"
_YEARS = re.compile(r"(?:19|20)\d\d(?:\s?[/–-]\s?(?:19|20)?\d\d)?\.?\s*(?:g(?:ads|\.)?|г\.?|год|year)?\s*(?:\(?(?:EUR|USD|GBP|RUB|PLN|€|\$|%|tūkst\.? ?EUR|TEUR)\)?)?", re.I)
_LINK = ("un", "and", "и", "und", "par", "of", "the", "for", "vai", "or", "no", "ar", "pa", "uz", "pēc", "bez", "līdz", "to", "from", "with", "за", "от", "до", "на", "с", "для", "по", "in", "on", "von", "der", "die")


@dataclass
class Column:
    kind: str = "text"              # text | number | date
    digits: int = 0
    unit: str = ""
    grouped: bool = True
    choice: tuple = ()              # the few different words in it, like Paid and Open
    code: bool = False              # numbers nobody would add, like the number of a note
    signed: bool = False            # written with a plus, like +0.71
    own: bool = False               # every number keeps its own decimals: 20% above 33.3%


@dataclass
class Table:
    name: str                       # of its sheet
    title: str                      # what stands above it in the document
    section: str
    page: Optional[int]
    header: list                    # rows of Cell or None
    body: list                      # rows of Cell or None
    values: list                    # rows of Value or None, like body
    columns: list
    totals: dict = field(default_factory=dict)      # row -> its place in the table is a total
    sums: dict = field(default_factory=dict)        # (row, column) -> parts to add: [(first row, last row), ...]
    products: dict = field(default_factory=dict)    # (row, column) -> the two columns to multiply
    notes: dict = field(default_factory=dict)       # (row, column) -> what does not add up
    parts: dict = field(default_factory=dict)       # and the rows or columns it was calculated from
    at: int = 0                     # position among the pieces
    caption: int = -1               # and of the words above it that became its title
    widths: tuple = ()              # of the columns in the document, when it says them

    @property
    def heads(self) -> list:
        """One name for each column. With two header rows the lower one, or the upper one where it reaches down."""
        out = []
        for c in range(len(self.columns)):
            words = []
            for row in self.header:
                cell = row[c]
                k = c
                while cell is None and k > 0:                    # merged across
                    k -= 1
                    cell = row[k] if row[k] is None or k + row[k].cols > c else None
                    if row[k] is not None:
                        break
                if cell is not None and cell.text and cell.text not in words:
                    words.append(" ".join(cell.text.split()))
            out.append(" ".join(words))
        return out

    @property
    def merged(self) -> bool:
        return any(c is not None and (c.rows > 1 or c.cols > 1) for r in self.body for c in r)

    @property
    def facts(self) -> bool:
        """"Bank | Swedbank": names on the left, what belongs to them on the right."""
        filled = [sum(c is not None and bool(c.text) for c in r) for r in self.body]
        return not self.header and len(self.columns) <= 3 and sum(n <= 2 for n in filled) >= 0.7 * len(filled) and any(c is not None and c.text for r in self.body for c in r[:1])

    def label(self, r: int) -> str:
        return next((" ".join(c.text.split()) for c in self.body[r] if c is not None and c.text), "")


@dataclass
class Style:
    """How the document writes numbers."""
    comma: Optional[bool] = None
    american: bool = False
    group: str = ""                 # what stands between thousands
    brackets: bool = False          # negative numbers in brackets

    def marks(self, continental: bool) -> str:
        """1 234,50 -> space and comma. continental: how the language of the document does it, when no number shows it."""
        comma = self.comma if self.comma is not None else (continental and self.group != ",") or self.group == "."
        return (self.group or ("\u00a0" if comma else ",")) + ("," if comma else ".")


def collect(content: Content) -> tuple:
    """([tables], how numbers are written)"""
    texts = [c.text for p in content.pieces if p.grid for r in p.grid.rows for c in r if c is not None and c.text]
    more = [p.text for p in content.pieces if p.text]
    comma = decimal_comma(texts)
    how = Style(comma if comma is not None else decimal_comma(more), american_dates(texts), grouping(texts), sum(bool(re.fullmatch(r"\(\s*\d[\d\s.,]*\)", t)) for t in texts) > sum(bool(re.fullmatch(r"[-−–]\s*\d[\d\s.,]*", t)) for t in texts))
    out, above, names, last = [], {}, set(), -1
    for i, p in enumerate(content.pieces):
        if p.kind == "heading":
            above = {k: v for k, v in above.items() if k < p.level} | {p.level: p.text}
        if p.kind != "table":
            continue
        t, before = build(p.grid, how), _caption(content.pieces, i)
        if before is not None:
            t.caption = next(k for k in range(i - 1, -1, -1) if content.pieces[k] is before)
        words, level = before.text if before is not None else "", before.level if before is not None and before.kind == "heading" else 9
        t.title = TABLE_RE.sub("", words).strip(" .:") or words.strip(" :")
        if not words and out and last == i - 1:                 # right below another table: its own first words, or the same caption
            t.title = t.heads[0] if len(t.heads[0].split()) > 1 and len(t.heads[0]) <= 100 else out[-1].title
        if level == 9 and words and _NUMBERED.match(words):         # "8. Loans" belongs below the same heading as "7. Capital"
            level = next((k for k, v in sorted(above.items()) if _NUMBERED.match(v)), 9)
        inner = [v for k, v in sorted(above.items()) if k < level]
        t.section, t.page, t.at, last = inner[-1] if inner else "", p.page, i, i
        out.append(t)
    wishes = [t.title or t.section or next((h for h in t.heads if h), "") for t in out]
    for t, wish in zip(out, wishes):
        alike = [x for x, w in zip(out, wishes) if w == wish]
        first = t.heads[0]
        if len(alike) > 1 and 0 < len(first) <= 14 and len({x.heads[0] for x in alike}) == len(alike):         # "Assets" and "Liabilities" of one balance sheet
            wish = f"{first} \u2013 {wish}"
        t.name = sheet_name(wish or "Table", names)
    return out, how


_NUMBERED = re.compile(r"\d{1,3}(?:\.\d{1,3})*[.)]?\s+[^\W\d]")


def _caption(pieces: list, i: int):
    """The words right above a table. A remark in brackets may stand in between."""
    for p in reversed(pieces[max(0, i - 3):i]):
        if p.kind == "heading":
            return p
        if p.kind != "text" or "\n" in p.text or len(p.text) > 240:
            return None
        if p.bold or TABLE_RE.match(p.text) and len(p.text) <= 160 or p.text.endswith(":") and len(p.text) <= 120:
            return p
        if not (p.text.startswith("(") and len(p.text) <= 80):
            return None
    return None


def sheet_name(wish: str, taken: set) -> str:
    """Excel allows 31 characters, some of them never, and no name twice."""
    base = " ".join(re.sub(r"[\[\]:*?/\\\x00-\x1f]", " ", wish).split()).strip("' ") or "Table"
    if base.lower() in RESERVED:
        base += " 1"

    def cut(text, room):
        if len(text) <= room:
            return text
        words = text[:room + 1].rsplit(" ", 1)[0].split()
        while len(words) > 1 and words[-1].lower() in _LINK:
            words.pop()
        return " ".join(words).rstrip(" ,.-\u2013(")[:room]
    name, n = cut(base, 31), 1
    while name.lower() in taken:
        n += 1
        name = f"{cut(base, 28 if n < 10 else 27)} {n}"
    taken.add(name.lower())
    return name


def _label(c, v) -> bool:
    """Can this be the name of a column? Words, years, dates."""
    return v.number is None or bool(_YEARS.fullmatch(" ".join(c.text.split())))


_MONEY = re.compile(r"(?<![^\W\d_])(?:EUR|USD|GBP|RUB|PLN|SEK|CHF|euro|eiro|евро|руб)(?![^\W\d_])|[€$£₽]", re.I)


def _header_rows(grid: Grid, values: list) -> int:
    rows = grid.rows
    if 0 < grid.header <= max(1, len(rows) // 2):
        return min(grid.header, len(rows) - 1)
    if len(rows) < 2:
        return 0

    def own(r, start=0):
        return [(c, v) for c, v in list(zip(rows[r], values[r]))[start:] if c is not None and c.text]

    def bold(r):
        return all(c.bold for c, _ in own(r))

    def share(cells):                                           # how much of it is a number or a date
        return sum(v.number is not None or v.date is not None for _, v in cells) / len(cells) if cells else 0
    top = own(0)
    corner = rows[0][0] is not None and not rows[0][0].text      # an empty corner says that names follow to the right
    if not top or len(top) < (1 if corner else 2) or not all(_label(c, v) for c, v in top):
        return 0
    below = [x for r in range(1, len(rows)) for x in own(r, 1)]
    if not corner and (top[0][1].date is not None or top[0][1].number is not None) and share(below) < 0.6:
        return 0
    if any(v.date is not None and not c.bold for c, v in own(0, 1)) and not corner and share(below) >= 0.6 and any(v.date is not None for r in range(1, len(rows)) for _, v in own(r, 1)):
        return 0                                                # "Order | 01.02.2025" above more such rows
    few = sorted(len(own(r)) for r in range(len(rows)))[len(rows) // 2] <= 2
    if few and not corner and not (bold(0) and any(not c.bold for r in range(1, len(rows)) for c, _ in own(r)[:1])):
        if share(below) < 0.6 or rows[0][-1] is None or _TOTAL.match(rows[0][0].text if rows[0][0] else ""):
            return 0                                            # "Supplier | SIA Rīts" is no header, "Item | Price" is one
    n = max((c.rows for c in rows[0] if c is not None), default=1)
    if n == 1 and any(c is not None and c.cols > 1 for c in rows[0]) and len(rows) > 2:      # names of two columns, and below them the names of each
        split = any(c is not None and c.cols > 1 and sum(x is not None and bool(x.text) for x in rows[1][i:i + c.cols]) > 1 for i, c in enumerate(rows[0]))
        n = 2 if split and all(_label(c, v) for c, v in own(1)) else 1
    while n < min(len(rows) - 1, 4) and (corner or n > 1) and not (rows[n][0].text if rows[n][0] is not None else "") and own(n) and all(_label(c, v) and v.date is None for c, v in own(n)):
        n += 1                                                  # a row with "EUR | EUR"
    return min(n, len(rows) - 1, 4)


def build(grid: Grid, how: Style) -> Table:
    values = [[None if c is None else read(c.text, how.comma, how.american) for c in r] for r in grid.rows]
    n = _header_rows(grid, values)
    header, body, values = grid.rows[:n], grid.rows[n:], values[n:]
    t = Table("", "", "", None, header, body, values, [], widths=grid.widths)
    heads = _names(header, len(grid.rows[0]))
    t.totals = {r: True for r in range(len(body)) if _TOTAL.match(t.label(r)) or (_LAST.search(t.label(r)) and any(v is not None and v.number is not None for v in values[r]))}
    t.columns = [_column(t, c, heads[c]) for c in range(len(grid.rows[0]))]
    _sums(t, heads)
    _products(t)
    return t


def _names(header: list, wide: int) -> list:
    return Table("", "", "", None, header, [], [], [Column() for _ in range(wide)]).heads if header else [""] * wide


def _column(t: Table, c: int, head: str) -> Column:
    cells = [(r, row[c]) for r, row in enumerate(t.values) if row[c] is not None and row[c].text.strip().lower() not in EMPTY]
    if not cells:
        return Column()
    numbers = [v for _, v in cells if v.number is not None]
    dates = [v for _, v in cells if v.date is not None]
    versions = any(re.fullmatch(r"\d+(?:\.\d+){2,}\.?", v.text.strip()) for _, v in cells)
    coded = bool(_CODE.search(head)) and not any(v.money or v.unit == "%" or v.grouped for v in numbers)
    if len(dates) >= 0.6 * len(cells):
        return Column("date")
    units = {v.unit for v in numbers}
    odd = {u for u in units if u and u != "%" and not Value(unit=u).money}
    if len(numbers) >= 0.6 * len(cells) and not versions and not (coded and any(v.digits for v in numbers)):
        if len(odd) > 1 or (odd and len(units) > 1):            # "5 kg" next to "3 l": the unit is part of the text
            for _, v in cells:
                if v.unit in odd:
                    v.number = None
            numbers = [v for v in numbers if v.number is not None]
            if len(numbers) < 0.6 * len(cells):
                return _words(t, c, cells)
        whole = all(not v.digits for v in numbers)
        heads_money, money = bool(_MONEY.search(head)), any(v.money for v in numbers)           # 1234 below "EUR" is an amount
        loose = whole and not any(v.grouped for v in numbers) and any(abs(v.number) >= 1000 for v in numbers) and not (heads_money or money)       # years, accounts, order numbers
        return Column("number", max(v.digits for v in numbers), next(iter(units)) if len(units) == 1 else "", not (loose or coded), code=coded, signed=any(v.signed for v in numbers), own=units == {"%"} and sum(bool(v.digits) for v in numbers) < 0.6 * len(numbers))
    for r, v in cells:                                          # some numbers between words, as in a list of facts
        if v.number is not None and (versions or not (v.money or v.unit == "%" or v.grouped or v.digits) or v.unit in odd or _CODE.search(t.label(r))):
            v.number = None
    return _words(t, c, cells)


def _words(t: Table, c: int, cells: list) -> Column:
    words = [" ".join(v.text.split()) for r, v in cells if r not in t.totals and v.number is None and v.date is None]
    different = tuple(dict.fromkeys(words))
    few = c > 0 and len(words) >= 5 and 2 <= len(different) <= 6 and len(different) <= len(words) / 2 and all(len(w) <= 22 for w in different)
    return Column("text", choice=different if few else ())


def _near(a: float, b: float, digits: int) -> bool:
    return abs(a - b) < 0.5 * 10 ** -digits + 1e-9


def _sums(t: Table, heads: list):
    """Finds what has to be added to get each total, also with subtotals inside subtotals as in a balance sheet. Two columns that
    both add up are proof enough for a row without the word "total", like a gross profit. When only one column of a total fits,
    the difference in the other one is noted."""
    cols = [c for c, col in enumerate(t.columns) if col.kind == "number" and col.unit != "%" and not col.code]

    def number(r, c):
        v = t.values[r][c]
        return v.number if v is not None else None
    rows = [r for r in range(len(t.body)) if any(number(r, c) is not None for c in cols)]
    waiting, first = [], True                                   # rows that no total has taken yet
    for r in rows:
        given = {c: number(r, c) for c in cols if number(r, c) is not None}
        named = r in t.totals
        strong = any(x is not None and x.bold for x in t.body[r])
        best = None
        for k in range(1, min(len(waiting), 80) + 1):
            part = waiting[-k:]
            fits = [c for c in given if any(number(x, c) is not None for x in part) and _near(sum(number(x, c) or 0 for x in part), given[c], t.columns[c].digits)]
            big = [c for c in fits if abs(given[c]) >= 10]
            enough = bool(fits) if named else k > 1 and len(fits) == len(given) and (len(big) > 1 or (strong and big and abs(given[big[0]]) >= 100))
            if enough and (best is None or len(fits) > len(best[1])):
                best = part, fits
                if len(fits) == len(given):
                    break
        if best is not None:
            part, fits = best
            more = len(waiting) - len(part)
            while more and waiting[more - 1] not in t.totals and not any(number(waiting[more - 1], c) for c in cols):           # an empty first row belongs to it too
                more -= 1
            part = waiting[more:]
            for c in given:
                if c in fits:
                    t.sums[r, c] = runs(part, set(rows))
                elif len(part) > 1 and any(abs(given[x]) >= 10 for x in fits) and any(number(x, c) is not None for x in part) and not _MEAN.search(heads[c]):
                    t.notes[r, c], t.parts[r, c] = ("sum", sum(number(x, c) or 0 for x in part)), [x for x in part if number(x, c) is not None]
            t.totals[r] = True
            waiting = [*waiting[:more], r]
        elif named:
            since = [x for x in waiting if x > max((x for x in waiting if x in t.totals), default=-1)]
            if first and len(cols) == 1 and len(since) > 1 and len(given) == 1:
                c = cols[0]
                if t.columns[c].grouped and not _MEAN.search(heads[c]):
                    t.notes[r, c], t.parts[r, c] = ("sum", sum(number(x, c) or 0 for x in since)), [x for x in since if number(x, c) is not None]
            waiting = [*[x for x in waiting if x not in since], r]
        else:
            waiting.append(r)
        first = first and not named


def runs(rows: list, used: set = frozenset()) -> list:
    """Rows as ranges. A row without numbers in between does no harm."""
    out = []
    for r in rows:
        if out and (r == out[-1][1] + 1 or used and not any(x in used for x in range(out[-1][1] + 1, r))):
            out[-1] = out[-1][0], r
        else:
            out.append((r, r))
    return out


def _products(t: Table):
    """Quantity times price is the amount. When that holds, Excel can calculate it, and single rows that differ stand out."""
    cols = [c for c, col in enumerate(t.columns) if col.kind == "number"]
    rows = [r for r in range(len(t.body)) if r not in t.totals]

    def number(r, c):
        v = t.values[r][c]
        return v.number if v is not None else None
    for c in cols:
        if t.columns[c].unit == "%":
            continue
        for i, a in enumerate(cols):
            for b in cols[i + 1:]:
                if c in (a, b) or a > c or b > c:
                    continue
                full = [r for r in rows if None not in (number(r, a), number(r, b), number(r, c))]
                parts = 0.01 ** ((t.columns[a].unit == "%") + (t.columns[b].unit == "%"))
                good = [r for r in full if _near(number(r, a) * number(r, b) * parts, number(r, c), t.columns[c].digits)]
                real = [r for r in good if number(r, a) not in (0, 1) and number(r, b) not in (0, 1)]
                if len(real) < 2 or len(full) - len(good) > min(2, len(full) // 4):
                    continue
                for r in good:
                    t.products[r, c] = a, b
                for r in full:
                    if r not in good:
                        t.notes[r, c], t.parts[r, c] = ("product", number(r, a) * number(r, b) * parts), [a, b]
                break
            else:
                continue
            break


_CONTENTS = re.compile(r"\W*(?:saturs|satura rādītājs|(?:table of )?contents|содержание|оглавление|inhalt(?:sverzeichnis)?|зміст)\W*", re.I)


def contents_pages(content, tables: list) -> dict:
    """The page numbers a table of contents gives: {piece: page}"""
    def plain(text):
        return re.sub(r"^\W*(?:[ivxlc]+|\d+(?:\.\d+)*)[.)]\s+", "", " ".join(text.lower().split())).strip(" .:")
    found = {}
    for t in tables:
        if not _CONTENTS.fullmatch(t.title or (content.pieces[t.caption].text if t.caption >= 0 else "") or "-"):
            continue
        for row in t.body:
            words = [c.text for c in row if c is not None and c.text]
            if len(words) == 2 and (m := re.match(r"\d{1,3}(?!\d)", words[1])) and len(plain(words[0])) >= 4:
                name = plain(words[0])
                hit = next((i for i, p in enumerate(content.pieces) if i > t.at and i not in found and p.kind in ("heading", "title", "text") and len(p.text) <= 200 and plain(p.text).startswith(name)), None)
                if hit is not None:
                    found[hit] = int(m[0])
    return found
