"""Formulas as Excel knows them, read once and used twice: Klade calculates them for the window, and Excel gets them with real cells. So both
always say the same. [name] is a column, $name a rate or another value that is the same for all rows, TOTAL([name]) the sum of a column and
SOFAR([name]) the sum down to this row."""
import calendar
import datetime
import re
from decimal import ROUND_UP, ROUND_DOWN, ROUND_HALF_UP, Decimal
from typing import Callable

_TOKEN = re.compile(r"\s*(?:(?P<num>\d+(?:\.\d+)?%?)|(?P<str>\"[^\"]*\")|\[(?P<col>[^\[\]]+)\]|\$(?P<rate>[A-Za-z]\w*)|(?P<name>[A-Za-z]\w*)(?=\s*\()|(?P<op><=|>=|<>|[-+*/^&=<>(),]))")
_LEVEL = [("=", "<>", "<", ">", "<=", ">="), ("&",), ("+", "-"), ("*", "/"), ("^",)]
ZERO, ONE, SUMS = ("num", 0.0), ("num", 1.0), ("TOTAL", "SOFAR")


class FormulaError(ValueError):
    """The formula cannot be read, or has no result"""


# ── reading ──────────────────────────────────────────────────────────────────────────────────────
def parse(text: str) -> tuple:
    """("num", 1.0) | ("str", "x") | ("col", name) | ("rate", name) | ("neg", a) | ("op", sign, a, b) | ("call", name, (arguments))"""
    text, tokens, at = text.strip().lstrip("="), [], 0
    while at < len(text.rstrip()):
        m = _TOKEN.match(text, at)
        if not m:
            raise FormulaError(f"This is not clear: {text[at:at + 20].strip()}")
        tokens.append((m.lastgroup, m[m.lastgroup]))
        at = m.end()
    if not tokens or len(tokens) > 400:
        raise FormulaError("The formula is empty." if not tokens else "The formula is too long.")
    pos = 0

    def peek(value=None):
        return pos < len(tokens) and (value is None or tokens[pos] == ("op", value))

    def take(value):
        nonlocal pos
        if not peek(value):
            raise FormulaError(f"A “{value}” is missing.")
        pos += 1

    def level(n: int):
        nonlocal pos
        if n == len(_LEVEL):
            return single()
        left = level(n + 1)
        while pos < len(tokens) and tokens[pos][0] == "op" and tokens[pos][1] in _LEVEL[n]:
            sign = tokens[pos][1]
            pos += 1
            left = ("op", sign, left, level(n + 1))
        return left

    def single():
        nonlocal pos
        if not peek():
            raise FormulaError("Something is missing at the end.")
        kind, value = tokens[pos]
        pos += 1
        if kind == "num":
            return ("num", float(value[:-1]) / 100 if value.endswith("%") else float(value))
        if kind == "str":
            return ("str", value[1:-1])
        if kind in ("col", "rate"):
            return (kind, value.strip())
        if kind == "name":
            name = value.upper()
            if name not in _CALLS and name not in ("IF", *SUMS):
                raise FormulaError(f"Klade does not know {name}.")
            take("(")
            args = [] if peek(")") else [level(0)]
            while peek(","):
                take(",")
                args.append(level(0))
            take(")")
            if name in SUMS and (len(args) != 1 or args[0][0] != "col") or name == "IF" and len(args) != 3:
                raise FormulaError(f"{name} is not complete.")
            return ("call", name, tuple(args))
        if value == "-":
            return ("neg", single())                            # -2^2 is 4 in Excel
        if value == "+":
            return single()
        if value == "(":
            inner = level(0)
            take(")")
            return inner
        raise FormulaError(f"“{value}” stands in a wrong place.")
    out = level(0)
    if pos < len(tokens):
        raise FormulaError(f"This is not clear: {tokens[pos][1]}")
    return out


def names(node, kind: str = "col") -> list:
    """The columns or rates a formula uses, in their order"""
    if node[0] == kind:
        return [node[1]]
    parts = node[2] if node[0] == "call" else node[2:] if node[0] == "op" else node[1:] if node[0] == "neg" else ()
    return list(dict.fromkeys(n for p in parts for n in names(p, kind)))


def put(node, values: dict):
    """The same formula with columns replaced: values[name] is a formula, too"""
    if node[0] == "col":
        return values.get(node[1], node)
    if node[0] == "neg":
        return ("neg", put(node[1], values))
    if node[0] == "op":
        return ("op", node[1], put(node[2], values), put(node[3], values))
    if node[0] == "call":
        if node[1] in SUMS and values.get(node[2][0][1], node)[0] not in ("col", "call"):
            raise FormulaError("There is nothing to add up.")
        return ("call", node[1], tuple(put(a, values) for a in node[2]))
    return node


def simple(node):
    """Without what does nothing: + 0, * 1, and whole parts that are always 0. A salary list without night work gets no column for it."""
    if node[0] == "neg":
        a = simple(node[1])
        return ("num", -a[1]) if a[0] == "num" else ("neg", a)
    if node[0] == "op":
        sign, a, b = node[1], simple(node[2]), simple(node[3])
        if a[0] == b[0] == "num" and sign != "&":
            try:
                return ("num", float(_two(sign, a[1], b[1])))
            except FormulaError:
                return ("op", sign, a, b)                       # the row will say it
        if sign == "+" and ZERO in (a, b) or sign == "-" and b == ZERO:
            return a if b == ZERO else b
        if sign == "*" and ZERO in (a, b) or sign == "/" and a == ZERO:
            return ZERO
        if sign == "*" and ONE in (a, b) or sign == "/" and b == ONE:
            return a if b == ONE else b
        if sign == "-" and a == ZERO:
            return ("neg", b)
        return ("op", sign, a, b)
    if node[0] == "call":
        args = tuple(simple(a) for a in node[2])
        if node[1] == "IF" and args[0][0] == "num":
            return args[1] if args[0][1] else args[2]
        if args and all(a[0] == "num" for a in args) and node[1] in ("ROUND", "MAX", "MIN", "SUM", "ABS", "INT"):
            return ("num", float(_CALLS[node[1]](*(a[1] for a in args))))
        if node[1] == "SUM" and any(a == ZERO for a in args):
            args = tuple(a for a in args if a != ZERO) or (ZERO,)
        return ("call", node[1], args)
    return node


# ── calculating ──────────────────────────────────────────────────────────────────────────────────
def _exact(x) -> Decimal:
    return Decimal(f"{x:.15g}")                                 # Excel, too, looks at 15 digits: 98.175 stays 98.175


def rounded(x: float, digits: float = 0, how=ROUND_HALF_UP) -> float:
    step = Decimal(1).scaleb(-int(digits))
    return float((_exact(x) / step).quantize(Decimal(1), how) * step)


def _day(x) -> datetime.date:
    if isinstance(x, datetime.date):
        return x
    if isinstance(x, (int, float)) and 0 < x < 80_000:
        return datetime.date(1899, 12, 30) + datetime.timedelta(days=int(x))
    raise FormulaError("A date is missing.")


def _number(x) -> float:
    if x is None:
        return 0.0
    if isinstance(x, datetime.date):
        return float((x - datetime.date(1899, 12, 30)).days)
    if isinstance(x, (int, float)):
        return float(x)
    raise FormulaError(f"“{str(x)[:30]}” is no number.")


def _two(sign: str, a, b):
    if sign == "&":
        return f"{a}{b}"
    if sign in _LEVEL[0]:
        if isinstance(a, str) or isinstance(b, str):
            a, b = str(a or "").lower(), str(b or "").lower()
        else:
            a, b = _exact(_number(a)), _exact(_number(b))
        return {"=": a == b, "<>": a != b, "<": a < b, ">": a > b, "<=": a <= b, ">=": a >= b}[sign]
    if sign in "+-" and isinstance(a, datetime.date) and not isinstance(b, datetime.date):
        return a + datetime.timedelta(days=int(_number(b)) * (1 if sign == "+" else -1))
    a, b = _number(a), _number(b)
    if sign == "/":
        if not b:
            raise FormulaError("Divided by zero.")
        return a / b
    if sign == "^":
        try:
            return float(a ** b)
        except (TypeError, OverflowError, ZeroDivisionError):   # the root of a negative number, 0 to the power of -1
            raise FormulaError("This cannot be calculated.") from None
    return a + b if sign == "+" else a - b if sign == "-" else a * b


def _months(day, n) -> datetime.date:
    d = _day(day)
    at = d.year * 12 + d.month - 1 + int(n)
    return datetime.date(at // 12, at % 12 + 1, min(d.day, calendar.monthrange(at // 12, at % 12 + 1)[1]))


def _workdays(start, end, free=()) -> int:
    a, b, off = _day(start), _day(end), {_day(x) for x in free or ()}
    if a > b:
        return -_workdays(b, a, free)
    return sum((a + datetime.timedelta(days=i)).weekday() < 5 and a + datetime.timedelta(days=i) not in off for i in range((b - a).days + 1))


def _pmt(rate, months, amount) -> float:
    rate, months, amount = _number(rate), _number(months), _number(amount)
    if not months:
        raise FormulaError("Divided by zero.")
    return -amount / months if not rate else -amount * rate / (1 - (1 + rate) ** -months)


_CALLS: dict[str, Callable] = {
    "ROUND": lambda x, n=0: rounded(_number(x), _number(n)), "ROUNDUP": lambda x, n=0: rounded(_number(x), _number(n), ROUND_UP), "INT": lambda x: float((_exact(_number(x))).quantize(Decimal(1), ROUND_DOWN) - (_exact(_number(x)) < _exact(_number(x)).quantize(Decimal(1), ROUND_DOWN))),
    "MAX": lambda *a: _most(max, a), "MIN": lambda *a: _most(min, a), "SUM": lambda *a: sum(_number(x) for x in a), "ABS": lambda x: abs(_number(x)), "AVERAGE": lambda *a: sum(_number(x) for x in a) / len(a),
    "AND": lambda *a: all(a), "OR": lambda *a: any(a), "NOT": lambda a: not a, "YEAR": lambda d: _day(d).year, "MONTH": lambda d: _day(d).month, "DAY": lambda d: _day(d).day,
    "DATE": lambda y, m, d: _months(datetime.date(int(y), 1, 1), m - 1) + datetime.timedelta(days=int(d) - 1), "EDATE": _months, "NETWORKDAYS": _workdays, "PMT": _pmt}


def _most(which, args):
    if any(isinstance(x, datetime.date) for x in args):
        return which(_day(x) for x in args)
    return which(_number(x) for x in args)


def value(node, col: Callable, rate: Callable, total: Callable = None):
    """The result. col(name), rate(name) and total(name, down to this row) give the values"""
    kind = node[0]
    if kind in ("num", "str"):
        return node[1]
    if kind == "col":
        return col(node[1])
    if kind == "rate":
        return rate(node[1])
    if kind == "neg":
        return -_number(value(node[1], col, rate, total))
    if kind == "op":
        return _two(node[1], value(node[2], col, rate, total), value(node[3], col, rate, total))
    name, args = node[1], node[2]
    if name in SUMS:
        return total(args[0][1], name == "SOFAR")
    if name == "IF":                                            # only the side that counts, so nothing is divided by zero
        return value(args[1 if value(args[0], col, rate, total) else 2], col, rate, total)
    try:
        return _CALLS[name](*(value(a, col, rate, total) for a in args))
    except (TypeError, OverflowError, ValueError) as e:
        raise e if isinstance(e, FormulaError) else FormulaError(f"{name} got something it cannot use.") from e


# ── for Excel ────────────────────────────────────────────────────────────────────────────────────
def _strong(node) -> int:
    if node[0] == "op":
        return next(i for i, signs in enumerate(_LEVEL) if node[1] in signs)
    return 5 if node[0] == "neg" else 9


def excel(node, col: Callable, rate: Callable, total: Callable = None) -> str:
    """The formula with real cells, without "=" in front"""
    kind = node[0]
    if kind == "num":
        return f"{node[1]:.15g}"
    if kind == "str":
        return '"' + node[1].replace('"', '""') + '"'
    if kind == "col":
        return col(node[1])
    if kind == "rate":
        return rate(node[1])
    if kind == "neg":
        inner = excel(node[1], col, rate, total)
        return f"-({inner})" if node[1][0] in ("op", "neg") else f"-{inner}"
    if kind == "op":
        me = _strong(node)
        left, right = (excel(p, col, rate, total) for p in node[2:])
        if _strong(node[2]) < me:
            left = f"({left})"
        if _strong(node[3]) < me or _strong(node[3]) == me and node[1] not in "+*&" or node[3][0] == "neg":
            right = f"({right})"
        return f"{left}{node[1]}{right}"
    if node[1] in SUMS:
        return total(node[2][0][1], node[1] == "SOFAR")
    return f"{node[1]}({','.join(excel(a, col, rate, total) for a in node[2])})"
