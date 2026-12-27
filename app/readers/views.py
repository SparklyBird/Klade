"""What a sheet of numbers has to say. A list with hundreds of rows fits no slide, so it is summed up here: by month,
by group, the largest ones. Every number is calculated by Klade, not by the model, and stands in a plain sentence that
the model can quote."""
import datetime
import re
from dataclasses import dataclass, replace
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Optional

from ..content import Block

MOST_POINTS, MOST_GROUPS, MOST_VIEWS = 14, 8, 6
_TOTAL = re.compile(r"^(?:grand )?total\b|^sum\b|^all\b|^kopā|^pavisam|^summa$|^итого|^всего|^gesamt|^insgesamt|^summe", re.I)
_MEAN = re.compile(r"%|percent|\brate\b|ratio|share|\bavg\b|average|\bmean\b|median|price|score|rating|\bage\b|temperature|degree|per |/|cena|vidēj|procent|likme|vecums|цена|средн|доля|процент|возраст|preis|durchschnitt|anteil|prix|moyen", re.I)
_ID = re.compile(r"^(?:id|nr\.?|no\.?|#|number|code|index|key|row|zip|post ?code|phone|sku|kods|numurs|номер|код)$|\bid$|_id$", re.I)
_MONEY = re.compile(r"revenue|sales|income|turnover|amount|cost|spend|budget|profit|value|total|salary|eur|usd|€|\$|£|ieņēm|izmaks|summa|apgroz|выручк|доход|расход|сумма|затрат|umsatz|kosten|erlös|chiffre|coût", re.I)
_UNIT = re.compile(r"^(.*\w)(?:,\s*|\s*[(\[])(EUR|USD|GBP|CHF|SEK|NOK|DKK|PLN|UAH|RUB|€|\$|£|руб|грн|kg|g|t|km|m|cm|m²|m2|m³|m3|l|h|min|kWh|MWh|GWh|kW|MW|pcs|gab|шт|кг|км|т|ч)\.?[)\]]?$", re.I)
_MONTHS = {m: i % 12 + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec "
                                               "jan feb mar apr mai jūn jūl aug sep okt nov dec "
                                               "янв фев мар апр май июн июл авг сен окт ноя дек".split())}


@dataclass
class Cell:
    text: str = ""
    value: Optional[float] = None               # of a number, percentages as 42 for 42%
    date: Optional[datetime.date] = None
    digits: int = 0                             # after the point, as the sheet shows it
    sign: str = ""                              # "%", or a currency in front
    unit: str = ""                              # words of the number format, like EUR


def rounded(value: float, digits: int) -> float:
    """2000.5 becomes 2001, like in Excel. Python alone would say 2000."""
    try:
        return float(Decimal(repr(float(value))).quantize(Decimal(1).scaleb(-digits), ROUND_HALF_UP))
    except InvalidOperation:                                              # more digits than a Decimal keeps
        return round(value, digits)


def shown(value: float, digits: int, sign: str) -> str:
    text = f"{abs(rounded(value, digits)):,.{digits}f}"
    return f"{'-' if value < 0 and float(text.replace(',', '')) else ''}{sign if sign in '€$£' else ''}{text}{'%' if sign == '%' else ''}"


@dataclass
class Column:
    at: int
    name: str
    kind: str                                   # number | date | text | none
    digits: int = 0
    sign: str = ""
    mean: bool = False                          # adding up percentages or prices makes no sense
    unit: str = ""

    def show(self, value: float) -> str:
        return shown(value, self.digits, self.sign)

    def say(self, value: float) -> str:
        return f"{self.show(value)} {self.unit}".strip()

    @property
    def named(self) -> str:
        """For the head of a table and the name of a chart, where no unit follows the numbers."""
        return f"{self.name}, {self.unit}" if self.unit and self.unit.lower() not in self.name.lower() else self.name


def _columns(head: list, body: list) -> list:
    out = []
    for c, h in enumerate(head):
        cells = [r[c] for r in body if r[c].text]
        name = h.text.strip()
        numbers, dates = [x for x in cells if x.value is not None], [x for x in cells if x.date is not None]
        if not cells or not name:
            out.append(Column(c, name, "none"))
        elif len(dates) >= 0.8 * len(cells):
            out.append(Column(c, name, "date"))
        elif len(numbers) >= 0.8 * len(cells):
            values = [x.value for x in numbers]
            whole = all(v == int(v) for v in values)
            if whole and all(1900 <= v <= 2100 for v in values):
                out.append(Column(c, name, "text"))                       # years are names
            elif _ID.search(name) or whole and len(set(values)) == len(values) > 20 and max(values) - min(values) == len(values) - 1:
                out.append(Column(c, name, "none"))
            else:
                signs = {x.sign for x in numbers}
                sign = signs.pop() if len(signs) == 1 else ""
                units = {x.unit for x in numbers}
                unit = units.pop() if len(units) == 1 else ""
                m = _UNIT.match(name)                      # "Revenue, EUR" and "Weight (kg)"
                if m and not unit and not sign:
                    name, unit = m[1], m[2]
                out.append(Column(c, name, "number", min(3, max(x.digits for x in numbers)), sign, sign == "%" or bool(_MEAN.search(name)), unit))
        else:
            out.append(Column(c, name, "text"))
    return out


def _header(rows: list) -> int:
    """Index of the row with the names of the columns, -1 when there is none."""
    for i, r in enumerate(rows[:4]):
        filled = [c for c in r if c.text]
        words = [c for c in filled if c.date is None and (c.value is None or 1900 <= c.value <= 2100 and not c.digits)]
        if len(filled) >= 2 and len(words) == len(filled) and len(filled) >= 0.6 * max(sum(bool(c.text) for c in x) for x in rows) \
                and any(c.value is None for c in filled):
            return i
    return -1


def _join(plain: bool, what: str, by: str) -> str:
    return f"{what} by {by}" if plain else f"{what}: {by}"      # "by" would look odd between Latvian or Russian words


def _coarse(col: Column, values: list, many: bool) -> Column:
    """Sums of thousands need no cents, and an average may need a digit more than its rows."""
    digits = max(col.digits, 1) if col.mean and many else col.digits
    if many and not col.mean and max(map(abs, values), default=0) >= 1000:
        digits = 0
    return replace(col, digits=digits)


def _combine(col: Column, cells: list) -> Optional[float]:
    values = [c.value for c in cells if c.value is not None]
    if not values:
        return None
    return sum(values) / len(values) if col.mean else sum(values)


def _start(text: str) -> str:
    return text[:1].upper() + text[1:]


def _facts(name: str, pairs: list, col: Column, in_time: bool, total: Optional[float]) -> list:
    """Sentences about a list of (name, value)."""
    show, out = col.say, []
    if len(pairs) < 2:
        return out
    high, low = max(pairs, key=lambda p: p[1]), min(pairs, key=lambda p: p[1])
    if in_time:
        (a, x), (b, y) = pairs[0], pairs[-1]
        change = f", a change of {(y - x) / x * 100:+.1f}%" if x > 0 and y >= 0 and col.sign != "%" else ""
        out.append(f"{name} went from {show(x)} in {a} to {show(y)} in {b}{change}." if show(x) != show(y) else f"{name} was {show(x)} in {a} and in {b}.")
        if high[0] not in (a, b):
            out.append(f"{name} was highest in {high[0]} with {show(high[1])}.")
        if low[0] not in (a, b):
            out.append(f"{name} was lowest in {low[0]} with {show(low[1])}.")
    elif high[1] != low[1]:
        share = f", {high[1] / total * 100:.1f}% of the total" if total and total > 0 and low[1] >= 0 and not col.mean else ""
        out.append(f"{high[0]} has the highest value for {name}: {show(high[1])}{share}.")
        out.append(f"{low[0]} has the lowest value for {name}: {show(low[1])}.")
    if total is not None and not col.mean and (in_time or high[1] == low[1]):
        out.append(f"The total for {name} is {show(total)}.")
    return [_start(t) for t in out]


def _period_of(d: datetime.date, step: str) -> tuple:
    return {"year": (d.year,), "quarter": (d.year, (d.month - 1) // 3 + 1), "month": (d.year, d.month), "day": (d.year, d.month, d.day)}[step]


def _period_name(key: tuple, step: str, plain: bool) -> str:
    if step == "month" and plain:
        return f"{datetime.date(*key, 1):%b} {key[0]}"
    return {"year": "{0}", "quarter": "Q{1} {0}", "month": "{0}-{1:02d}", "day": "{0}-{1:02d}-{2:02d}"}[step].format(*key)


class Views:
    """Collects the views of one file and numbers them."""

    def __init__(self, plain: bool):
        self.plain, self.n, self.blocks = plain, 0, []

    def table(self, name: str, rows: list, facts: list, heading: bool = True, role: str = "view"):
        self.n += 1
        if heading:
            self.blocks.append(Block("heading", name, 2))
        self.blocks += [Block("paragraph", f, role="calculated") for f in facts]
        self.blocks += [Block("paragraph", f"Table {self.n}. {name}"), Block("table", rows=rows, role=role)]

    def add(self, sheet: str, title: str, rows: list):
        """One table of a sheet. title: a line above it, if there was one."""
        i = _header(rows)
        texts = [[c.text for c in r] for r in rows]
        if i < 0:
            self.blocks.append(Block("table", rows=texts, role="rows" if len(rows) > 12 else ""))
            return
        head, name = rows[i], title or sheet
        self.blocks += [Block("paragraph", " ".join(c.text for c in r if c.text)) for r in rows[:i]]
        full = [r for r in rows[i + 1:]]
        body = [r for r in full if not _TOTAL.match(next((c.text for c in r if c.text), ""))]
        if not body:
            self.blocks.append(Block("table", rows=texts[i:]))
            return
        cols = _columns(head, body)
        numbers, label = [c for c in cols if c.kind == "number"], next((c for c in cols if c.kind in ("text", "date")), None)
        texts = texts[i:]
        numbers.sort(key=lambda c: (c.mean, not (c.sign in tuple("€$£") or _MONEY.search(c.name))))       # what people look for first
        if len(texts) <= 11 and len(cols) <= 5:
            self.table(name, texts, self.small_facts(label, numbers, body), bool(title) and title != sheet, "")
            return
        if not numbers or label is None:
            self.blocks.append(Block("table", rows=texts, role="rows"))
            return
        before = self.n
        self.in_time(cols, numbers, body)
        self.in_groups(cols, numbers, body, before)
        if self.n == before or len(body) <= MOST_POINTS:
            self.one_by_one(label, numbers, body, before)
        if self.n > before:
            self.blocks.append(Block("paragraph", f"{name} has {len(body):,} rows.", role="calculated"))
        self.blocks.append(Block("table", rows=texts, role="rows"))

    def small_facts(self, label, numbers, body) -> list:
        """A table that fits a slide as it is."""
        if label is None:
            return []
        out = []
        years = [c for c in numbers if re.search(r"\b(?:19|20)\d\d\b|^Q[1-4]\b", c.name)]
        if len(years) == len(numbers) >= 2 and len({re.sub(r"\d{4}", "", c.name) for c in years}) == 1:      # periods stand side by side
            a, b = years[0], years[-1]
            if not a.mean:
                x, y = _combine(a, [r[a.at] for r in body]), _combine(b, [r[b.at] for r in body])
                same = len({(r[c.at].sign, r[c.at].digits) for r in body for c in (a, b) if r[c.at].text}) == 1
                if x and y and x > 0 and same and all(r[a.at].value is not None and r[b.at].value is not None for r in body):
                    out.append(f"All rows together went from {a.say(x)} in {a.name} to {b.say(y)} in {b.name}, a change of {(y - x) / x * 100:+.1f}%.")
            for r in body[:8]:
                x, y = r[a.at], r[b.at]
                if x.value is not None and y.value is not None and r[label.at].text:
                    change = f", a change of {(y.value - x.value) / x.value * 100:+.1f}%" if x.value > 0 and y.value >= 0 and y.sign != "%" else ""
                    out.append(f"{r[label.at].text} went from {x.text} in {a.name} to {y.text} in {b.name}{change}.")
            return out
        for c in numbers[:3]:
            pairs = [(r[label.at].text, r[c.at].value) for r in body if r[label.at].text and r[c.at].value is not None]
            units = {(r[c.at].sign) for r in body if r[c.at].text}
            if len(units) == 1 and len({p for p, _ in pairs}) == len(pairs):
                out += _facts(c.name, pairs, c, label.kind == "date" or self._times(pairs), None if c.mean else sum(v for _, v in pairs))
        return out

    @staticmethod
    def _times(pairs) -> bool:
        return len(pairs) >= 2 and all(re.fullmatch(r"(?:19|20)\d\d(?:-\d\d)?(?:-\d\d)?|Q[1-4](?: (?:19|20)\d\d)?", p) or len(pairs) > 2 and p[:3].lower() in _MONTHS and len(p) <= 12 for p, _ in pairs)

    def show_pairs(self, name: str, by: str, col: Column, pairs: list, many: bool, in_time: bool, total=None):
        col = _coarse(col, [v for _, v in pairs], many)
        what = f"{'average' if self.plain else 'Ø'} {col.name}" if col.mean and many else col.name
        head = what + col.named[len(col.name):]
        pairs = [(p, rounded(v, col.digits)) for p, v in pairs]
        self.table(name.replace(col.name, _start(head), 1), [[by, _start(head)], *[[p, col.show(v)] for p, v in pairs]], _facts(what, pairs, col, in_time, total))

    def in_time(self, cols, numbers, body):
        when = next((c for c in cols if c.kind == "date"), None)
        if when is None:
            return
        rows = [r for r in body if r[when.at].date is not None]
        step = next((s for s in ("day", "month", "quarter", "year") if 2 <= len({_period_of(r[when.at].date, s) for r in rows}) <= MOST_POINTS), None)
        if step is None:
            return
        groups = {}
        for r in rows:
            groups.setdefault(_period_of(r[when.at].date, step), []).append(r)
        many = len(rows) > len(groups)
        for c in numbers[:3]:
            pairs = [(_period_name(k, step, self.plain), _combine(c, [r[c.at] for r in groups[k]])) for k in sorted(groups)]
            pairs = [(k, v) for k, v in pairs if v is not None]
            if len(pairs) >= 2:
                self.show_pairs(_join(self.plain, c.name, step if self.plain else when.name), when.name if not many else step.title() if self.plain else when.name, c, pairs, many, True,
                                None if c.mean else sum(v for _, v in pairs))

    def in_groups(self, cols, numbers, body, before):
        found = []
        for c in cols:
            if c.kind == "text":
                names = {r[c.at].text for r in body if r[c.at].text}
                if 2 <= len(names) <= max(12, 0.25 * len(body)) and len(names) <= 0.5 * len(body) and max(map(len, names)) <= 60:
                    found.append((c, len(names)))
        for c, _ in found[:3]:
            groups = {}
            for r in body:
                if r[c.at].text:
                    groups.setdefault(r[c.at].text, []).append(r)
            for m in numbers[:2]:
                if self.n - before >= MOST_VIEWS:
                    return
                pairs = [(k, _combine(m, [r[m.at] for r in rows])) for k, rows in groups.items()]
                pairs = [(k, v) for k, v in pairs if v is not None]
                if len(pairs) < 2:
                    continue
                total, name, in_time = None if m.mean else sum(v for _, v in pairs), _join(self.plain, m.name, c.name), self._times(pairs)
                if in_time:                                # months stay in the order of the sheet, years count up
                    pairs = (sorted(pairs) if re.match(r"\d", pairs[0][0]) else pairs)[-MOST_POINTS:]
                else:
                    pairs = sorted(pairs, key=lambda p: -p[1])
                    if len(pairs) > MOST_GROUPS + 1:
                        name = f"Top {MOST_GROUPS}: {name}" if self.plain else f"{name} (1-{MOST_GROUPS})"
                        pairs = pairs[:MOST_GROUPS]
                self.show_pairs(name, c.name, m, pairs, True, in_time, total)

    def one_by_one(self, label, numbers, body, before):
        """Rows that stand for themselves: every one when there are few, otherwise the largest."""
        named = [r for r in body if r[label.at].text]
        if len({r[label.at].text for r in named}) < len(named):
            return
        for c in numbers[:3]:
            if self.n - before >= MOST_VIEWS:
                return
            pairs = [(r[label.at].text[:60], r[c.at].value) for r in named if r[c.at].value is not None]
            if len(pairs) < 2:
                continue
            total, name = None if c.mean else sum(v for _, v in pairs), _join(self.plain, c.name, label.name)
            in_time = label.kind == "date" or self._times(pairs)
            if len(pairs) > MOST_POINTS:
                if in_time:
                    pairs = pairs[-MOST_POINTS:]
                else:
                    pairs, name = sorted(pairs, key=lambda p: -p[1])[:MOST_GROUPS], f"Top {MOST_GROUPS}: {name}" if self.plain else f"{name} (1-{MOST_GROUPS})"
            self.show_pairs(name, label.name, c, pairs, False, in_time, total)
