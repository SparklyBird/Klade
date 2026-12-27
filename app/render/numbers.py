"""Finds the one number in a statement that is worth showing big. It is copied from the text, never changed."""
import re

_NUM = r"\d{1,3}(?:[ \u00a0\u202f.,]\d{3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d+)?"
_SCALE = (r"million|billion|thousand|bn|mln|mio|milj(?:on\w*|\.)|miljard\w*|t[uū]kst\w*\.?|млн\.?|млрд\.?|тыс\.?|миллион\w*|миллиард\w*|тысяч\w*"
          r"|Millionen|Milliarden|millions?|milliards?|millones")
_CUR = r"EUR|USD|GBP|euros?|eiro|евро|dollars?"
_FIND = re.compile(rf"(?P<pre>[€$£]\s?)?(?P<num>{_NUM})(?P<pct>\s?%)?(?P<scale>[ \u00a0](?:{_SCALE})(?!\w))?(?P<post>\s?€|[ \u00a0](?:{_CUR})(?!\w))?", re.I)
_MONTH = (r"jan|feb|mar|apr|maijs?|mai|may|jun|jul|aug|sep|okt|oct|nov|dec|dez|янв|фев|мар|апр|ма[йя]|июн|июл|авг|сен|окт|ноя|дек")
_TO = re.compile(r"(?:\bto|līdz|\bдо|\bauf|\bà|\ba)\s[€$£]?$", re.I)
_RANGE = re.compile(rf"\b(?:between|starp|между|zwischen|entre)\s[€$£]?(?:(?:{_NUM})[^.;]{{0,25}}?\s(?:and|un|и|und|et|y)\s[€$£]?)?$", re.I)
_IF = re.compile(r"\s(?:rise|increase|growth|jump|hike|drop|fall|decline|decrease|reduction|cut|change)\b[^.]*\b(?:would|could|may|might)\b", re.I)

_APART = re.compile(r"(?<![\d.,])\d{1,3}(?: \d{3})+(?!\d)|(?<=\d) (?=(?:EUR|USD|GBP|[€%])(?!\w))")


def unbroken(text: str) -> str:
    """1 234 567 EUR stays on one line."""
    return _APART.sub(lambda m: m[0].replace(" ", "\u00a0"), text or "")


def headline_number(text: str):
    """(start, end, main part, unit) of the most telling number, or None."""
    best = None
    for m in _FIND.finditer(text):
        before, after = text[:m.start()], text[m.end():]
        plain = not (m["pre"] or m["pct"] or m["scale"] or m["post"])
        if re.search(r"[\w#№/\\:.,-]$", before) and not re.search(r"[(\s]$", before) and not m["pre"]:
            continue                                                   # part of a code, version, date or address
        if re.match(r"[:/\\]\d|\.\d|[-–]\d|[A-Za-z_]|\s?[ap]\.?m\.?\b|\s?°", after):
            continue                                                   # time, range, "3rd", "2x"
        if plain and (re.fullmatch(r"(19|20)\d\d", m["num"]) or re.match(rf"\.?\s*(?:{_MONTH})", after, re.I)
                      or re.search(rf"(?:{_MONTH})\w*\.?\s$|(?:page|table|figure|chapter|section|version|phase|step|lpp\.|tabula|attēls|рис\.|таблица)\s$", before, re.I)):
            continue
        if _RANGE.search(before):
            continue                                                   # half of "between 52 and 54" would mislead
        value = 5 * bool(m["pct"] or m["pre"] or m["post"]) or 4 * bool(m["scale"]) or (3 if len(re.sub(r"\D", "", m["num"])) > 3 else 2 if len(m["num"]) > 1 else 1)
        score = value + 0.5 * bool(_TO.search(before)) - m.start() / 1000 - 2 * bool(_IF.match(after))      # "a 10% rise would cost 0.7 million": the effect counts
        if best is None or score > best[0]:
            best = score, m
    if best is None:
        return None
    m = best[1]
    unit = (m["scale"] or "") + (m["post"] or "" if len(m["post"] or "") > 2 else "")
    whole = m.group(0)
    main = whole[:len(whole) - len(unit)] if unit else whole
    return m.start(), m.end(), main.strip(), unit.strip()
