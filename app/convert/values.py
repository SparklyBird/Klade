"""What a cell means: a number with its unit, a date, or just text. The rule for all of it: a value has to look the same in
Excel as it did in the document, otherwise the cell stays text."""
import datetime
import re
from collections import Counter
from dataclasses import dataclass
from typing import Optional

CURRENCIES = {"€": "EUR", "$": "USD", "£": "GBP", "₽": "RUB", "zł": "PLN", "kč": "CZK"}
_CODES = "EUR|USD|GBP|CHF|SEK|NOK|DKK|PLN|CZK|RUB|UAH|LVL|LTL|EEK|JPY|CNY|CAD|AUD|euro|eiro|евро|руб\\.?"
_MONEY = rf"[€$£₽]|zł|Kč|(?:{_CODES})(?![^\W\d])"
_DIGITS = r"\d{1,3}(?:[ \u00a0\u202f'’]\d{3})+(?:[.,]\d+)?|\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:[.,]\d+)?"
_NUMBER = re.compile(rf"(?P<open>\()?\s*(?P<minus>[-−–+])?\s*(?P<pre>{_MONEY})?\s*(?P<minus2>[-−–])?\s*(?P<num>{_DIGITS})\s*(?P<post>%|{_MONEY}|[^\W\d_]{{1,6}}\.?[²³]?)?\s*(?P<close>\))?", re.I)
_MONTHS = ("jan feb mar apr may jun jul aug sep oct nov dec", "jan feb mar apr mai jūn jūl aug sep okt nov dec", "янв фев мар апр мая июн июл авг сен окт ноя дек",
           "jan feb mär apr mai jun jul aug sep okt nov dez")
_ISO = re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})")
_DOTS = re.compile(r"(\d{1,2})\.\s?(\d{1,2})\.\s?(\d{4})\.?(?: ?[gг]\.)?")
_SLASH = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{4})")
_WORDS = re.compile(r"(?:(\d{1,2})(?:st|nd|rd|th)?\.? ([^\W\d]{3,10})\.?,? (\d{4})\.?|([^\W\d]{3,10})\.? (\d{1,2})(?:st|nd|rd|th)?,? (\d{4}))")
EMPTY = {"", "-", "–", "—", "−", "n/a", "x"}


@dataclass
class Value:
    text: str = ""
    number: Optional[float] = None
    date: Optional[datetime.date] = None
    digits: int = 0                 # behind the decimal point
    unit: str = ""                  # "%", "EUR", "kg"
    grouped: bool = False           # written like 1 234
    brackets: bool = False          # negative written as (12.00)
    signed: bool = False            # positive written as +12

    @property
    def money(self) -> bool:
        return self.unit in _KNOWN


_KNOWN = {*CURRENCIES.values(), *(c for c in _CODES.split("|") if c.isupper())}


def decimal_comma(texts) -> Optional[bool]:
    """True when the document writes 12,50 and False when it writes 12.50. None when it does not say."""
    votes = Counter()
    for t in texts:
        for m in re.finditer(rf"(?<![\w.,])(?:{_DIGITS})(?![\w]|[.,]\d)", t):
            n = m[0]
            if m2 := re.fullmatch(r"(\d{1,2})\.(\d{1,2})", n):
                if int(m2[2]) <= 12 and int(m2[1]):
                    continue                                    # could be a date without year, or number 1.2 of a clause
            comma, dot = n.rfind(","), n.rfind(".")
            if comma >= 0 and dot >= 0:
                votes[comma > dot] += 3
            elif max(comma, dot) >= 0 and len(n) - max(comma, dot) - 1 != 3:
                votes[comma >= 0] += 1
    return votes[True] > votes[False] if votes else None


def grouping(texts) -> str:
    """The sign between thousands: a space, a dot or a comma. "" when no number has one."""
    votes = Counter()
    for t in texts:
        for m in re.finditer(r"(?<![\w.,])\d{1,3}(?:([ \u00a0\u202f'’])\d{3})+(?!\d)|(?<![\w.,])\d{1,3}(?:([.,])\d{3}){2,}(?![\d])|(?<![\w.,])\d{1,3}(?:([.,])\d{3})+(?=[.,]\d{1,2}(?!\d))", t):
            sign = m[1] or m[2] or m[3]
            votes["\u00a0" if sign.isspace() else sign] += 1
    return votes.most_common(1)[0][0] if votes else ""


def _date(t: str, american: bool) -> Optional[datetime.date]:
    y = mo = d = 0
    if m := _ISO.fullmatch(t):
        y, mo, d = map(int, m.groups())
    elif m := _DOTS.fullmatch(t):
        d, mo, y = map(int, m.groups())
    elif m := _SLASH.fullmatch(t):
        d, mo, y = map(int, m.groups())
        if american:
            d, mo = mo, d
    elif m := _WORDS.fullmatch(t):
        d, name, y = (int(m[1]), m[2], int(m[3])) if m[1] else (int(m[5]), m[4], int(m[6]))
        mo = next((names.split().index(name[:3].lower()) + 1 for names in _MONTHS if name[:3].lower() in names.split()), 0)
    try:
        return datetime.date(y, mo, d) if y >= 1900 else None   # Excel knows no earlier dates
    except ValueError:
        return None


def read(text: str, comma: Optional[bool] = None, american: bool = False) -> Value:
    t = " ".join(text.split())
    if not t or len(t) > 40:
        return Value(text)
    day = _date(t, american)
    if day:
        return Value(text, date=day)
    m = _NUMBER.fullmatch(t)
    if not m or bool(m["open"]) != bool(m["close"]) or (m["pre"] and m["post"]):
        return Value(text)
    if re.fullmatch(r".*\d[^\W\d_]", t) and t[-1].lower() not in "mglhts":
        return Value(text)                                      # 12a is a house number
    raw = re.sub(r"[ \u00a0\u202f'’]", "", m["num"])
    spaced = len(raw) != len(m["num"])
    if re.match(r"0\d", raw) or (raw.isdigit() and len(raw) > 11):
        return Value(text)                                      # 007 is a code, and long numbers are accounts
    grouped = spaced
    if "," in raw and "." in raw:
        grouped, raw = True, raw.replace(".", "").replace(",", ".") if raw.rfind(",") > raw.rfind(".") else raw.replace(",", "")
    elif raw.count(",") > 1 or raw.count(".") > 1:
        grouped, raw = True, raw.replace(",", "").replace(".", "")
    elif "," in raw and not spaced and comma is not True and re.fullmatch(r"\d{1,3},\d{3}", raw):
        grouped, raw = True, raw.replace(",", "")
    elif "." in raw and not spaced and comma is True and re.fullmatch(r"\d{1,3}\.\d{3}", raw):
        grouped, raw = True, raw.replace(".", "")
    else:
        raw = raw.replace(",", ".")
    unit = m["pre"] or m["post"] or ""
    unit = CURRENCIES.get(unit.lower(), unit)
    if unit.upper() in _KNOWN:
        unit = unit.upper()
    elif re.fullmatch(r"euro|eiro|евро", unit, re.I):
        unit = "EUR"
    elif re.fullmatch(r"руб\.?", unit, re.I):
        unit = "RUB"
    plus = m["minus"] == "+"
    if plus and (len(raw.split(".")[0]) > 9 or m["open"]):
        return Value(text)                                      # +37120000000 is a phone number
    negative = bool((m["minus"] and not plus) or m["minus2"] or m["open"])
    return Value(text, -float(raw) if negative else float(raw), None, len(raw.split(".")[1]) if "." in raw else 0, unit, grouped, bool(m["open"]), plus)


def american_dates(texts) -> bool:
    """12/31/2025. Without a day above 12 the European order is taken."""
    found = [m for t in texts if (m := _SLASH.fullmatch(" ".join(t.split())))]
    return any(int(m[2]) > 12 for m in found) and not any(int(m[1]) > 12 for m in found)


def pattern(digits: int, unit: str = "", grouped: bool = True, negative: str = "minus", signed: bool = False) -> str:
    """The number format for Excel."""
    base = ("#,##0" if grouped else "0") + ("." + "0" * min(digits, 6) if digits else "")
    if unit == "%":
        base += "%"
    elif unit:
        base += ' "' + unit.replace('"', "") + '"'
    if signed:
        return f"+{base};-{base};{base}"
    if negative == "red":
        return f"{base};[Red]-{base}"
    if negative == "brackets":
        return f"{base}_);({base})"
    return base


def shown(value: float, digits: int, unit: str = "", grouped: bool = True, marks: str = ",.", negative: str = "minus", signed: bool = False) -> str:
    """The same for the preview and the PDF. marks: what stands between thousands and before the decimals."""
    text = f"{abs(value):,.{digits}f}".translate({44: marks[0] if grouped else None, 46: marks[1]})
    text += "%" if unit == "%" else f"\u00a0{unit}" if unit else ""
    if value < 0 and any(c in "123456789" for c in text):
        return f"({text})" if negative == "brackets" and not signed else "\u2212" + text
    if signed and value > 0:
        return "+" + text
    return text
