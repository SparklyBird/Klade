"""The timesheet of a month: who worked how many hours on which day, with vacations, sick leave and trips. Klade knows the public holidays of
Latvia, and that the working day before one is an hour shorter for people with normal working time (Labour Law, section 135). The sums are
the ones the law asks for (section 137): all hours, and apart from them overtime, night, weekly rest and public holidays."""
import calendar
import datetime
import json
import re
from pathlib import Path

from .. import config
from ..calc import rates
from ..calc.rates import holidays
from ..convert import paper, sheets, workbook
from ..util import UserError, file_name, swap
from . import firm
from .base import LOOK, WORD, Col, Desk, Made, line, preview, table_sheet
from .calc import _MONTHS, month_of
from .match import _tables
from .talk import Do, Talk, day as day_of, named, rows_of
from .words import HOURS

MOST, FULL = 200, 8.0
CODES = ("vacation", "sick", "trip", "unpaid", "away")
FIND = {k: re.compile(v, re.I) for k, v in {
    "unpaid": r"bezalg|unpaid|без (?:сохран|оплат|содерж)|за сво[йё] сч", "trip": r"komandēj|business trip|\btrip\b|командиров", "sick": r"\bslim|\bsick|\bill\b|darbnespēj|\bболе|больнич|нетрудоспос",
    "vacation": r"atvaļin|\bvacation|on leave|annual leave|\bholidays?\b|отпуск", "away": r"prombūt|absent|\baway\b|day off|brīvdien|\bbrīv[sa]\b|отсутств|отгул|выходной"}.items()}
_NAME = re.compile(r"darbiniek|vārds|\bname\b|employee|worker|person\b|сотрудник|работник|фио|имя", re.I)
_LAST = re.compile(r"uzvārds|surname|last name|фамилия", re.I)
_JOB = re.compile(r"amats|profesij|position|job|должност", re.I)
_LOAD = re.compile(r"slodz|noslodz|workload|\bload\b|\bfte\b|ставк\w* занят|занятост", re.I)
_EACH = re.compile(r"(?:stund\w* dien|hours (?:a|per) day|час\w* в день)", re.I)
_TIME = re.compile(r"(\d{1,2}(?:[.,]\d{1,2})?)\s*(?:h\b|st\b\.?|stund\w*|hours?\b|час\w*|ч\b\.?)", re.I)
_DAY = re.compile(r"(?<![\d.,:/])(\d{1,2})(?:\.\s?(1[0-2]|0?[1-9])\b(?:\.\s?(20\d\d))?)?(?:-?(?:st|nd|rd|th|ajā|jā|го|е)\b)?\.?(?![\d:])", re.I)
_TO = re.compile(r"\s*\.?\s*(?:[-–—]|līdz|to|till|until|through|по|до)\s*", re.I)


def _store() -> Path:
    return config.HOME / "staff.json"


def kept() -> list:
    """The people of the last timesheet, only on this computer"""
    try:
        d = json.loads(_store().read_text("utf-8"))
        return [_person(p["name"], p.get("job", ""), p.get("day", FULL)) for p in d if isinstance(p, dict) and isinstance(p.get("name"), str) and p["name"].strip()][:MOST]
    except (OSError, ValueError, TypeError, AttributeError):
        return []


def _keep(people: list):
    own = [{k: p[k] for k in ("name", "job", "day")} for p in people if p["name"]]
    if not own or own == [{k: p[k] for k in ("name", "job", "day")} for p in kept()]:
        return
    config.HOME.mkdir(parents=True, exist_ok=True)
    (new := _store().with_suffix(".new")).write_text(json.dumps(own, ensure_ascii=False, indent=1), "utf-8")
    swap(new, _store())


# ── the month ────────────────────────────────────────────────────────────────────────────────────
def _person(name: str, job: str = "", each=FULL) -> dict:
    return {"name": line(name, 80), "job": line(job, 60), "day": _number(each, FULL) or FULL, "marks": {}, "night": 0}


def _number(value, other=None, most: float = 24):
    """Hours as people type them: 7,5 or 7:30"""
    text = str(value if value is not None else "").strip().replace(",", ".")
    if m := re.fullmatch(r"(\d{1,2}):([0-5]\d)", text):
        text = str(int(m[1]) + int(m[2]) / 60)
    try:
        v = round(float(text), 2)
    except ValueError:
        return other
    return v if 0 <= v <= most else other


def days(state: dict) -> list:
    """[(date, work | short | rest | holiday)] of the month. moved: what the user changed, because the government or the company moved a day"""
    year, month = map(int, state["month"].split("-"))
    free = {*holidays(year), *holidays(year + 1)}
    out = []
    for n in range(1, calendar.monthrange(year, month)[1] + 1):
        d = datetime.date(year, month, n)
        own = state["moved"].get(str(n))
        kind = own or ("holiday" if d in free else "rest" if d.weekday() > 4 else "work")
        out.append((d, "short" if kind == "work" and d + datetime.timedelta(days=1) in free else kind))
    return out


def planned(p: dict, kind: str) -> float:
    """The hour less before a holiday is only for normal working time, so not for those with a part of it."""
    return 0.0 if kind in ("rest", "holiday") else p["day"] - 1 if kind == "short" and p["day"] >= FULL else p["day"]


def sums(p: dict, plan: list) -> dict:
    out = {"norm": 0.0, "hours": 0.0, "days": 0, "overtime": 0.0, "rest": 0.0, "holiday": 0.0, "away_h": 0.0, **{k: [0, 0] for k in CODES}}
    for d, kind in plan:
        due, mark = planned(p, kind), p["marks"].get(str(d.day))
        out["norm"] += due
        if isinstance(mark, str):
            out[mark][0] += due > 0                             # working days, and all days without holidays, as a vacation is counted
            out[mark][1] += kind != "holiday"
            if mark == "trip":
                out["away_h"] += due                            # paid like work, the cell only shows a letter
        value = due if mark is None or mark == "trip" else mark if not isinstance(mark, str) else 0.0
        out["hours"] += value
        out["days"] += value > 0
        if kind in ("rest", "holiday"):
            out[kind] += value
        else:
            out["overtime"] += max(0.0, value - due)
    return {k: round(v, 2) if isinstance(v, float) else v for k, v in out.items()}


# ── what somebody wrote ──────────────────────────────────────────────────────────────────────────
def _who(text: str, people: list) -> list:
    """The people in a sentence, by their first or last name, with any ending. When two share a first name, the last name decides."""
    hits = []
    for i, p in enumerate(people):
        got = [bool(re.search(rf"(?<!\w){re.escape(w[:max(3, len(w) - 2)] if len(w) > 3 else w)}\w{{0,3}}(?!\w)", text, re.I)) for w in p["name"].split() if len(w) > 1]
        if any(got):
            hits.append((sum(got), i))
    best = max((n for n, _ in hits), default=0)
    out = [i for n, i in hits if n == best]
    if best == 1 and len(hits) > 1:                             # "Anna and Peter": both, "Anna" with two of them: nobody can know
        words = {}
        for _, i in hits:
            for w in people[i]["name"].split():
                words.setdefault(w.lower(), []).append(i)
        if any(len(v) > 1 and set(v) <= set(out) and re.search(rf"(?<!\w){re.escape(w[:max(3, len(w) - 2)])}", text, re.I) for w, v in words.items()):
            return []
    return out


def _when(text: str, month: str) -> list:
    """The days of the month a sentence is about"""
    year, now = map(int, month.split("-"))
    last = calendar.monthrange(year, now)[1]
    text = _TIME.sub(lambda m: " " * len(m[0]), text)
    for n, look in enumerate(_MONTHS, 1):                       # "12 January", "12. janvārī"
        text = re.sub(rf"(\d{{1,2}})\.?\s+(?:{look})\w*", lambda m, n=n: f"{m[1]}.{n:02d}.", text, flags=re.I)
    found = [(m.start(), m.end(), int(m[1]), int(m[2] or 0), int(m[3] or 0)) for m in _DAY.finditer(text) if 1 <= int(m[1]) <= 31]
    out, k = set(), 0

    def at(d, mo, y) -> int:
        """Counted from the first day of the month: 0 and less lies before it"""
        if not mo or (mo == now and y in (0, year)):
            return d
        y = y or (year - 1 if mo - now > 6 else year + 1 if now - mo > 6 else year)
        try:
            return (datetime.date(y, mo, d) - datetime.date(year, now, 1)).days + 1
        except ValueError:
            return -999
    while k < len(found):
        a, b, d, mo, y = found[k]
        if k + 1 < len(found) and _TO.fullmatch(text[b:found[k + 1][0]]):
            _, _, d2, mo2, y2 = found[k + 1]
            first, end = at(d, mo or mo2, y or y2), at(d2, mo2 or mo, y2 or y)
            if not mo and d > d2 and mo2:                       # 28 - 5.01.: it began in the month before
                first = at(d, mo2 - 1 or 12, 0)
            out |= {n for n in range(max(1, first), min(last, end) + 1)} if first > -999 and end > -999 else set()
            k += 2
            continue
        if 1 <= at(d, mo, y) <= last:
            out.add(at(d, mo, y))
        k += 1
    return sorted(out)


def hear(state: dict, text: str) -> tuple:
    """Notes like "Anna atvaļinājumā 12.-16.01.; Pēteris 15.01. strādāja 10 stundas" -> (new state, lines nobody understands)"""
    people, left = [{**p, "marks": dict(p["marks"])} for p in state["people"]], []
    for part in re.split(r"[\n;]+|(?<=[^\W\d]{2}[.!])\s+(?=[^\W\d_])", text or ""):
        part = part.strip()
        if not part:
            continue
        who, code = _who(part, people), next((k for k in ("unpaid", "trip", "sick", "vacation", "away") if FIND[k].search(part)), "")
        if not who and re.search(r"\b(?:all|everybody|everyone|visi|visiem|все|всем|всех)\b", part, re.I):
            who = list(range(len(people)))
        when, time = _when(part, state["month"]), _TIME.search(part)
        if not who or not when or not (code or time):
            left.append(line(part, 160))
            continue
        for i in who:
            for d in when:
                people[i]["marks"][str(d)] = code or _number(time[1], 0.0)
    return {**state, "people": people}, left


# ── the three functions of a helper ──────────────────────────────────────────────────────────────
def _staff(t: dict) -> list:
    """People out of a table: a column with names, and the workload when there is one"""
    find = lambda look, skip=(): next((c for c, h in enumerate(t["heads"]) if c not in skip and look.search(h)), None)
    last, name = find(_LAST), None
    name = find(_NAME, () if last is None or _NAME.search(re.sub(_LAST, "", t["heads"][last])) else (last,))
    if name is None:
        name = next((c for c in range(len(t["heads"])) if c not in t["numbers"] and sum(bool(re.fullmatch(r"[^\W\d_]+(?:[ .-]+[^\W\d_]+){1,3}", r[c])) for r in t["rows"]) > len(t["rows"]) / 2), None)
    if name is None:
        return []
    job, load, each = find(_JOB), find(_LOAD), find(_EACH)
    out = []
    for r in t["rows"]:
        who = " ".join(x for x in (r[name], r[last] if last not in (None, name) else "") if x)
        hours = FULL
        if each is not None:
            hours = _number(r[each], FULL)
        elif load is not None and (m := re.search(r"\d+(?:[.,]\d+)?", r[load])):
            v = float(m[0].replace(",", "."))
            hours = round(FULL * (v / 100 if v > 2 else v), 2) or FULL
        if re.search(r"[^\W\d_]{2}", who):
            out.append(_person(who, r[job] if job is not None else "", hours))
    return out


def read(desk: Desk) -> dict:
    people, notes, words = [], [], [desk.options.request]
    for path, ext, name in desk.files:
        words.append(name)
        desk.say(0.3, f"Reading {name}")
        for t in _tables(desk, path, ext, name):
            if found := _staff(t):
                people += found
                words += [t["name"], *t["heads"]]
                break
        else:
            notes += [p.text for p in desk.content(path, ext, name).pieces if p.text]
    notes += (desk.text or "").splitlines()
    for x in notes:                                             # a line with nothing but a name is somebody new
        if re.fullmatch(r"\s*[^\W\d_]+(?:[ .-]+[^\W\d_]+){0,3}\s*[,;]?\s*", x) and not any(f.search(x) for f in FIND.values()):
            people.append(_person(x.strip(" ,;\t")))
    if desk.files and not people:
        raise UserError("There are no names of employees in this file.")
    now = rates.today()
    before = now.replace(day=1) - datetime.timedelta(days=1)
    month = month_of(" ".join(words + notes)) or (before if now.day < 8 else now).isoformat()       # in the first days it is the month that is over
    state = {"month": month[:7], "moved": {}, "firm": firm.kept(), "people": (people or kept())[:MOST], "left": []}
    said = "\n".join([*(x for x in notes if re.search(r"\d", x)), desk.options.request])
    if said.strip() and state["people"]:
        state, left = hear(state, said)
        state["left"] = left if desk.options.request.strip() else []
    return state


def _show(v: float, lang: str) -> str:
    text = f"{v:.2f}".rstrip("0").rstrip(".")
    return text if lang == "en" else text.replace(".", ",")


def _sheet(state: dict, w: dict, lang: str, plan: list, all_: list) -> sheets.Sheet:
    """The table as it is signed: one row for each employee, one column for each day"""
    codes, n = w["codes"], len(plan)
    s = sheets.Sheet(w["sheet"], w["sheet"], LOOK.font, gridlines=False, freeze=5)
    ink, wide = LOOK.ink, n + 9
    text = lambda t, **k: sheets.Box(t, t, **{"size": 11, "ink": ink, **k})
    row = lambda first, used=0: [first, *[None] * (used - 1), *[sheets.Box() for _ in range(wide - max(1, used))]]
    year, month = plan[0][0].year, plan[0][0].month
    s.rows.append(row(text(f"{w['title']}, {w['months'][month - 1].format(y=year)}", bold=True, size=15, cols=wide), wide))
    s.rows.append(row(text(state["firm"]["name"] + (f", {w['reg']} {state['firm']['reg']}" if state["firm"]["reg"] else ""), cols=wide), wide))
    s.rows.append(row(text(w["norm_is"].format(d=sum(k in ("work", "short") for _, k in plan), h=_show(sum(planned({"day": FULL}, k) for _, k in plan), lang)), ink="5B6672", cols=wide), wide))
    head = dict(fill=LOOK.header_fill, ink=LOOK.header_ink, bold=True, size=9, wrap=True)
    names = [w["days"], w["hours"], w["norm"], w["overtime"], w["night"], w["rest"], w["holiday"], w["absent"]]
    s.rows.append([sheets.Box(w["employee"], w["employee"], rows=2, **head), *[sheets.Box(str(d.day), d.day, align="center", **head) for d, _ in plan], *[sheets.Box(x, x, rows=2, align="center", **head) for x in names]])
    s.rows.append([None, *[sheets.Box(w["week"][d.weekday()], w["week"][d.weekday()], align="center", **{**head, "bold": False}) for d, _ in plan], *[None] * 8])
    shade, thin = {"rest": "ECEFF2", "holiday": "FBE3E1"}, ("thin", "D5DAE0")
    first, last = sheets.letter(1), sheets.letter(n)
    for i, (p, t) in enumerate(all_):
        r, out = len(s.rows) + 1, [sheets.Box(p["name"], p["name"], ink=ink, size=10, bottom=thin, wrap=True)]
        for d, kind in plan:
            mark = p["marks"].get(str(d.day))
            v = mark if mark is not None else planned(p, kind) or None
            box = dict(size=9, align="center", fill=shade.get(kind, ""), bottom=thin, side=thin, ink=ink)
            if isinstance(v, str):
                out.append(sheets.Box(codes[v], codes[v], bold=True, **{**box, "fill": "E4EDF6" if kind != "holiday" else shade["holiday"]}))
            else:
                out.append(sheets.Box("" if v is None else _show(v, lang), v, "0.##" if v is not None and v % 1 else "0", **{**box, "bold": mark is not None}))
        span = f"{first}{r}:{last}{r}"
        num = lambda v, formula="": sheets.Box(_show(v, lang), v, "0.##" if v % 1 else "0", formula=formula, size=10, align="center", bottom=thin, ink=ink)
        trips = [d.day for d, _ in plan if p["marks"].get(str(d.day)) == "trip"]
        count = f'=COUNTIF({span},">0")' + (f'+COUNTIF({span},"{codes["trip"]}")' if trips else "")
        exact = len(trips) + sum(not isinstance(v, str) and v > 0 for d, k in plan for v in [p["marks"].get(str(d.day), planned(p, k))]) == t["days"]      # a trip over a weekend
        out += [num(t["days"], count if exact else ""),
                num(t["hours"], f"=SUM({span})" + (f'+{t["away_h"]:g}' if t["away_h"] else "")), num(t["norm"]), num(t["overtime"]), num(p["night"]), num(t["rest"]), num(t["holiday"]),
                sheets.Box(x := _absent(t, codes), x, size=9, align="center", bottom=thin, ink=ink)]
        s.rows.append(out)
    s.rows.append(row(sheets.Box()))
    s.rows.append(row(text(" · ".join(f"{codes[k]} {w['named'][k]}" for k in CODES), size=9, ink="5B6672", cols=wide), wide))
    s.rows.append(row(sheets.Box()))
    s.rows.append(row(text(f"{w['made']}: ______________________________     {w['checked']}: ______________________________", size=10, cols=wide), wide))
    s.widths = [max(16, min(30, max(len(p["name"]) for p, _ in all_) + 2)), *[4.3] * n, 6, 7.5, 7.5, 9, 7, 9, 9, 11]
    s.heights = [24, 16, 16, 16, 16, *[0] * (len(s.rows) - 5)]
    return s


def _absent(t: dict, codes: dict) -> str:
    return " ".join(f"{codes[k]}{t[k][0]}" for k in CODES if t[k][0])


def _pdf(state: dict, w: dict, lang: str, plan: list, all_: list, out: Path):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase.pdfmetrics import stringWidth
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    plain, bold, codes, n = paper._font("Segoe UI", False), paper._font("Segoe UI", True), w["codes"], len(plan)
    style = lambda size, font=plain, **k: ParagraphStyle("x", fontName=font, fontSize=size, leading=size * 1.25, splitLongWords=0, **k)
    say = lambda t, size, font=plain, **k: Paragraph(paper._markup(t, font), style(size, font, **k))
    month, center = plan[0][0], {"alignment": 1}
    top = [say(f"{w['title']}, {w['months'][month.month - 1].format(y=month.year)}", 14, bold), say(state["firm"]["name"] + (f", {w['reg']} {state['firm']['reg']}" if state["firm"]["reg"] else ""), 9),
           say(w["norm_is"].format(d=sum(k in ("work", "short") for _, k in plan), h=_show(sum(planned({"day": FULL}, k) for _, k in plan), lang)), 9, textColor=colors.HexColor("#5B6672")), Spacer(1, 8)]
    names = [w["days"], w["hours"], w["norm"], w["overtime"], w["night"], w["rest"], w["holiday"], w["absent"]]
    white = colors.HexColor("#" + LOOK.header_ink)
    rows = [[say(w["employee"], 7.5, bold, textColor=white), *[str(d.day) for d, _ in plan], *[say(x, 6, bold, textColor=white, **center) for x in names]], ["", *[w["week"][d.weekday()] for d, _ in plan], *[""] * 8]]
    marks = [("FONT", (0, 0), (-1, -1), plain, 7), ("ALIGN", (1, 0), (-1, -1), "CENTER"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 1), ("RIGHTPADDING", (0, 0), (-1, -1), 1), ("LEFTPADDING", (0, 0), (0, -1), 4), ("TOPPADDING", (0, 0), (-1, -1), 2.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
             ("BACKGROUND", (0, 0), (-1, 1), colors.HexColor("#" + LOOK.header_fill)), ("TEXTCOLOR", (0, 0), (-1, 1), white), ("SPAN", (0, 0), (0, 1)), *[("SPAN", (c, 0), (c, 1)) for c in range(n + 1, n + 9)], ("GRID", (0, 2), (-1, -1), 0.4, colors.HexColor("#C9D0D8"))]
    for c, (_, kind) in enumerate(plan, 1):
        if kind in ("rest", "holiday"):
            marks.append(("BACKGROUND", (c, 2), (c, -1), colors.HexColor("#ECEFF2" if kind == "rest" else "#FBE3E1")))
    for r, (p, t) in enumerate(all_, 2):
        out_ = [say(p["name"], 7.5)]
        for c, (d, kind) in enumerate(plan, 1):
            mark = p["marks"].get(str(d.day))
            v = mark if mark is not None else planned(p, kind) or None
            out_.append(codes[v] if isinstance(v, str) else "" if v is None else _show(v, lang))
            if mark is not None:
                marks.append(("FONT", (c, r), (c, r), bold, 7))
        rows.append([*out_, *[_show(x, lang) for x in (t["days"], t["hours"], t["norm"], t["overtime"], p["night"], t["rest"], t["holiday"])], say(_absent(t, codes), 7, **center)])
    size = landscape(A4)
    ends = [max(24, max(stringWidth(x, bold, 6) for x in name.split()) + 5) for name in names]       # no word of a heading is broken
    each = min(15.2, (size[0] - 60 - sum(ends) - 96) / n)
    table = Table(rows, colWidths=[size[0] - 60 - sum(ends) - each * n, *[each] * n, *ends], repeatRows=2)
    table.setStyle(TableStyle(marks))
    foot = [Spacer(1, 8), say("  ·  ".join(f"{codes[k]} {w['named'][k]}" for k in CODES), 7.5, textColor=colors.HexColor("#5B6672")), Spacer(1, 26), say(f"{w['made']}: ______________________________&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;{w['checked']}: ______________________________".replace("&nbsp;", "\u00a0"), 9)]
    SimpleDocTemplate(str(out), pagesize=size, leftMargin=24, rightMargin=24, topMargin=28, bottomMargin=28, title=f"{w['title']} {state['month']}", author=state["firm"]["name"]).build([*top, table, *foot])


def build(desk: Desk, state: dict) -> Made:
    lang, n = desk.lang, desk.cache.get("n", 0)
    w, plan = HOURS[lang], days(state)
    all_ = [(p, sums(p, plan)) for p in state["people"] if p["name"]]
    year, month = map(int, state["month"].split("-"))
    view = {"month": state["month"], "firm": state["firm"], "norm": sum(planned({"day": FULL}, k) for _, k in plan), "workdays": sum(k in ("work", "short") for _, k in plan), "codes": w["codes"], "left": state["left"], "count": len(all_),
            "days": [{"d": d.day, "week": w["week"][d.weekday()], "kind": k, "moved": str(d.day) in state["moved"]} for d, k in plan],
            "people": [{"name": p["name"], "job": p["job"], "day": p["day"], "night": p["night"], "cells": [{"v": (w["codes"][m] if isinstance(m := p["marks"].get(str(d.day)), str) else _show(m, lang) if m is not None else _show(planned(p, k), lang) if planned(p, k) else ""), "code": m if isinstance(m, str) else "", "own": m is not None} for d, k in plan],
                        **{k: v for k, v in sums(p, plan).items()}} for p in state["people"]]}
    if not all_:
        return Made(view)
    _keep(state["people"])
    title = file_name(f"{w['title']} {w['months'][month - 1].format(y=year)}", "timesheet")
    cols = [Col(w["employee"], wide=34), Col(w["days"], "number", total=True), *[Col(w[k], "money", total=True) for k in ("hours", "norm", "overtime", "night", "rest", "holiday")], *[Col(x, "number", total=True) for k in CODES for x in ((w["named"][k], w["whole"].format(x=w["named"][k])) if k in ("vacation", "sick") else (w["named"][k],))]]
    rows = [[p["name"], t["days"], t["hours"], t["norm"], t["overtime"], float(p["night"]), t["rest"], t["holiday"], *[v for k in CODES for v in (t[k] if k in ("vacation", "sick") else t[k][:1])]] for p, t in all_]
    made = [_sheet(state, w, lang, plan, all_), table_sheet(w["sums"], cols, rows, ",." if lang == "en" else "\u00a0,", w["total"] if len(rows) > 1 else "")]
    workbook.write(made, out := desk.folder / f"hours{n}.xlsx", title)
    _pdf(state, w, lang, plan, all_, pdf := desk.folder / f"hours{n}.pdf")
    return Made(view, out, f"{title}.xlsx", "xlsx", sheets=preview(made), extra={"pdf": (pdf, f"{title}.pdf")})


def _code(text: str, lang: str) -> str:
    """A letter from the legend, or a word"""
    low = text.strip().lower()
    for own in (lang, "lv", "en", "ru"):
        if hit := next((k for k, v in HOURS[own]["codes"].items() if v.lower() == low), ""):
            return hit
    return text if text in CODES else next((k for own in (lang, "lv", "en", "ru") for k, v in HOURS[own]["named"].items() if v == low), "") or next((k for k, f in FIND.items() if len(low) > 2 and f.search(low)), "")


def _mark(state: dict, n: int, some: list, mark) -> dict:
    """mark: None = as planned"""
    p = state["people"][n]
    marks = {k: v for k, v in p["marks"].items() if int(k) not in some} | ({} if mark is None else {str(d): mark for d in some})
    return {**state, "people": [*state["people"][:n], {**p, "marks": marks}, *state["people"][n + 1:]]}


def act(desk: Desk, state: dict, a: dict) -> dict:
    do, n, text, people = a["do"], a.get("n"), line(a.get("text"), 4000), state["people"]
    last = calendar.monthrange(*map(int, state["month"].split("-")))[1]
    known = isinstance(n, int) and 0 <= n < len(people)
    if do == "month" and re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", text[:7]):
        return state if text[:7] == state["month"] else {**state, "month": text[:7], "moved": {}, "left": [], "people": [{**p, "marks": {}, "night": 0} for p in people]}
    if do == "firm" and a.get("field") in ("name", "reg"):
        new = firm.changed(state["firm"], a["field"], text)
        firm.keep(new)
        return {**state, "firm": new}
    if do == "add" and len(people) < MOST:
        names = [x for x in re.split(r"[;,\n]+", str(a.get("text") or "")) if x.strip()]
        return {**state, "people": [*people, *(_person(x) for x in names or [""])][:MOST]}
    if do == "moved" and isinstance(n, int) and 1 <= n <= last:
        kind = days(state)[n - 1][1]
        moved = {k: v for k, v in state["moved"].items() if k != str(n)}
        if str(n) not in state["moved"]:
            moved[str(n)] = "rest" if kind in ("work", "short") else "work"
        return {**state, "moved": moved}
    if do == "notes":
        if not people:
            raise UserError("Add the employees first.")
        new, left = hear(state, str(a.get("text") or "")[:4000])
        return {**new, "left": left}
    if do == "away":
        code, first, end = a.get("kind"), day_of(a.get("field")), day_of(a.get("text")) or day_of(a.get("field"))
        if code not in (*CODES, "plan") or not first or end < first or not (known or n is None and people):
            raise UserError("Choose who, why and from when.")
        some = [d for d in range(1, last + 1) if first <= f"{state['month']}-{d:02d}" <= end]
        if not some:
            raise UserError("These days are in another month.")
        for i in range(len(people)) if n is None else [n]:
            state = _mark(state, i, some, None if code == "plan" else code)
        return state
    if not known:
        raise UserError("This is not possible here.")
    p, rest = people[n], (people[:n], people[n + 1:])
    if do == "drop":
        return {**state, "people": [*rest[0], *rest[1]]}
    if do == "clear":
        return {**state, "people": [*rest[0], {**p, "marks": {}, "night": 0}, *rest[1]]}
    if do == "cell" and isinstance(a.get("row"), int) and 1 <= a["row"] <= last:
        kind = days(state)[a["row"] - 1][1]
        if not text:
            return _mark(state, n, [a["row"]], None)
        hours = _number(text) if text not in ("-", "–") else 0.0
        mark = hours if hours is not None else _code(text, desk.lang)
        if mark == "":
            raise UserError(f"“{line(text, 20)}” is neither hours nor one of the letters.")
        return _mark(state, n, [a["row"]], None if mark == planned(p, kind) and mark else mark)
    if do == "set" and a.get("field") in ("name", "job", "day", "night"):
        field = a["field"]
        value = line(text, 80) if field in ("name", "job") else _number(text, None, 24 if field == "day" else 400)
        if value is None or field == "day" and not value:
            raise UserError(f"“{line(text, 20)}” is no number of hours.")
        return {**state, "people": [*rest[0], {**p, field: value}, *rest[1]]}
    raise UserError("This is not possible here.")


# ── the chat ─────────────────────────────────────────────────────────────────────────────────────
def talk(desk: Desk, state: dict) -> Talk:
    plan, w = days(state), HOURS[desk.lang]

    def away(state, a):
        hits, code = rows_of(told, a), a.get("why")
        for i in hits:
            state = act(desk, state, {"do": "away", "n": i, "kind": code if code in CODES else "plan", "field": a.get("from"), "text": a.get("to") or a.get("from")})
        return state, f"{named(told, hits)}: {w['named'].get(code, w['norm'])}, {a.get('from')} – {a.get('to') or a.get('from')}"

    def worked(state, a):
        hits, first, end, hours = rows_of(told, a), day_of(a.get("from")), day_of(a.get("to")) or day_of(a.get("from")), _number(a.get("hours"))
        some = [d.day for d, _ in plan if first and first <= d.isoformat() <= end]
        if hours is None or not some:
            raise UserError("Say which days, and how many hours.")
        for i in hits:
            state = _mark(state, i, some, hours)
        return state, f"{named(told, hits)}: {_show(hours, desk.lang)} h, {first} – {end}"

    def field(name):
        def run(state, a):
            hits = rows_of(told, a)
            for i in hits:
                state = act(desk, state, {"do": "set", "n": i, "field": name, "text": a.get("hours")})
            return state, f"{named(told, hits)}: {a.get('hours')} h"
        return run

    def add(state, a):
        return act(desk, state, {"do": "add", "text": a.get("names")}), f"Added: {line(a.get('names'), 120)}"

    def drop(state, a):
        hits = rows_of(told, a)
        return {**state, "people": [p for i, p in enumerate(state["people"]) if i not in hits]}, f"Taken out: {named(told, hits)}"
    time = {"rows": WORD, "from": WORD, "to": WORD}
    said = [f"{p['name']} | {_show(p['day'], 'en')} h a day | worked {_show(t['hours'], 'en')} of {_show(t['norm'], 'en')} h" + "".join(f" | {k} {t[k][0]} days" for k in CODES if t[k][0]) for p in state["people"] for t in [sums(p, plan)]]
    told = Talk(f"The timesheet of {state['month']}: one row for each employee.", said,
                [Do("away", "somebody was not there. why: vacation, sick, trip, unpaid, away, or plan for worked as planned. Dates as 2027-01-12", {**time, "why": {"enum": [*CODES, "plan"]}}, away, '"rows":"Anna","why":"sick","from":"2027-01-12","to":"2027-01-14"'),
                 Do("hours", "hours worked on certain days", {**time, "hours": WORD}, worked, '"rows":"Peter","from":"2027-01-15","to":"2027-01-15","hours":"10"'),
                 Do("day", "usual hours a day of somebody, 4 for half time", {"rows": WORD, "hours": WORD}, field("day"), '"rows":"Laura","hours":"4"'), Do("night", "night hours in this month", {"rows": WORD, "hours": WORD}, field("night"), '"rows":"Peter","hours":"16"'),
                 Do("add", "adds employees", {"names": WORD}, add, '"names":"Laura Brown; Tom Green"'), Do("drop", "takes employees out", {"rows": WORD}, drop, '"rows":"Tom"')], file=False, key="people")
    return told
