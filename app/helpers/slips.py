"""Payslips from a list of salaries: one page for each employee, with what the law wants on it (section 71 of the Labour Law): the pay, the taxes withheld,
the social contributions, and the hours worked with overtime, night and holiday hours. The amounts are those of the calculation, see calc.py."""
import re
import zipfile

from ..calc import work
from ..calc.formula import FormulaError
from ..calc.words import OUTS, RATES, said
from ..util import UserError, file_name
from . import calc, firm, papers
from .base import WORD, Desk, Made, money
from .talk import Do, Talk, named, rows_of
from .words import SLIPS

KINDS = ("salary", "hours", "upwards")
MOST = 400
HOURS = ("hours", "overtime", "night", "holiday")
FIND = {k: re.compile(v, re.I) for k, v in {
    "name": r"darbiniek|vārds|uzvārds|\bname\b|employee|worker|сотрудник|работник|фио|имя", "code": r"person\w* ?(?:kod|code|id|no)|\bp\.? ?k\.?$|перс\w* ?код|личный код", "job": r"amats|profesij|nodaļa|position|job|department|должност|отдел",
    "overtime": r"virsstund|overtime|сверхур", "night": r"nakt\w* st|nakts|night|ночн", "holiday": r"svētk\w*|holiday hours|праздн\w* час|час\w* в праздн", "hours": r"stund|hours|\bchas|час[ыо]в?\b"}.items()}
_RATE = re.compile(r"likme|rate|€|eur|ставк|piemaks|extra|summ", re.I)


def _columns(data: dict) -> dict:
    heads, cols, out = data["heads"], data["cols"], {}
    for k in ("overtime", "night", "holiday", "hours", "code", "name", "job"):
        for c, h in enumerate(heads):
            if c not in out.values() and FIND[k].search(h) and (k not in HOURS or cols[c]["kind"] == "number" and not _RATE.search(h)):
                out[k] = c
                break
    if "name" not in out:
        out |= next(({"name": c} for c, k in enumerate(cols) if k["kind"] == "text" and c not in out.values()), {})
    return out


def read(desk: Desk) -> dict:
    inner = calc.read(desk)
    if inner["calc"] not in KINDS:
        fits = [k for k in KINDS if all(f.need is False or f.id in calc.columns(k, inner["tables"][inner["table"]]) for f in calc.CALCS[k].fields)]
        inner = calc._choose(inner, fits[0] if fits else "salary")
        inner["day"] = calc.month_of(" ".join([*(n for *_, n in desk.files), inner["tables"][inner["table"]]["name"]])) or inner["day"]
    cols, fields = _columns(inner["tables"][inner["table"]]), inner["fields"]
    if inner["calc"] == "salary" and "norm" not in fields and fields.get("worked", {}).get("col") in (cols.get("hours", -1), cols.get("overtime", -1)):
        inner = {**inner, "fields": {k: v for k, v in fields.items() if k != "worked"}}          # hours are shown, only days are a part of the month
    return {"calc": inner, "cols": cols, "firm": firm.kept(), "lang": desk.lang, "off": []}


# ── one page ─────────────────────────────────────────────────────────────────────────────────────
def _percent(v: float, lang: str) -> str:
    text = f"{v * 100:.2f}".rstrip("0").rstrip(".")
    return f"{text.replace('.', ',')}\u00a0%" if lang != "en" else f"{text}%"


def _page(state: dict, case: work.Case, res: work.Result, i: int) -> papers.Sheet:
    lang, w, r = state["lang"], SLIPS[state["lang"]], case.rows[i]
    marks = ",." if lang == "en" else "\u00a0,"
    show = lambda v: money(v, marks)
    has = lambda k: k in res.values and res.values[k][i] is not None
    out = lambda k: res.values[k][i]
    given = lambda k: r[case.col(k)] if case.col(k) is not None else case.fixed.get(k)
    number = lambda v: "" if v is None else f"{v:g}".replace(".", "," if lang != "en" else ".")
    col = lambda k: work.plain(r[state["cols"][k]]) if state["cols"].get(k) is not None else ""
    used = lambda base, value, names: next((_percent(res.rates[n], lang) for n in names if n in res.rates and abs(round(base * res.rates[n], 2) - value) < 0.006), "")

    earned = []
    if case.calc.id == "salary":
        gross = given("gross") or 0
        if case.has("worked"):
            earned.append([w["agreed"], w["days"].format(a=number(given("worked") or 0), b=number(given("norm") or 0)), show(out("pay") - (given("bonus") or 0))])
        elif has("pay"):
            earned.append([w["agreed"], "", show(gross)])
        if case.has("bonus"):
            earned.append([w["bonus"], "", show(given("bonus") or 0)])
        whole = out("pay") if has("pay") else gross
    elif case.calc.id == "hours":
        times = {"plain": given("hours"), "overtime_pay": given("overtime"), "night_pay": given("night"), "holiday_pay": given("holiday")}
        earned = [[said(OUTS, k, lang), w["times"].format(n=number(n or 0)), show(out(k))] for k, n in times.items() if has(k) and (k == "plain" or out(k))]
        if case.has("bonus"):
            earned.append([w["bonus"], "", show(given("bonus") or 0)])
        whole = out("pay") if has("pay") else out("plain")
    else:
        whole = out("gross_of")
    earned.append([w["gross"], "", show(whole)])

    held = [[said(OUTS, "social", lang), used(whole, out("social"), ("social", "social_pension", "social_service")), show(out("social"))],
            [said(OUTS, "iin", lang), w["of"].format(a=_percent(res.rates["iin"], lang), b=show(out("base"))), show(out("iin"))]]
    less = (given("deduct") or 0) if case.has("deduct") else 0
    if less:
        held.append([w["deduct"], "", show(less)])
    held.append([w["held"], "", show(round(out("social") + out("iin") + less, 2))])
    risk = case.rate("risk")
    firm_ = [[said(OUTS, "social_firm", lang), used(whole, out("social_firm"), ("social_firm", "social_firm_pension", "social_firm_service")), show(out("social_firm"))], [said(RATES, "risk", lang), "", show(risk)], [w["cost"], "", show(out("cost"))]]

    hours = []
    for k in HOURS:
        v = given(k) if case.calc.id == "hours" and case.has(k) else r[state["cols"][k]] if state["cols"].get(k) is not None else None
        if isinstance(v, (int, float)) or k == "hours" and v not in (None, ""):
            hours.append([w[k], number(v) if isinstance(v, (int, float)) else work.plain(v)])
    money_ = [0, 150, 90]
    grids = [papers.Grid(earned, money_, right=(2,), strong=(len(earned) - 1,), title=w["earned"]), papers.Grid(held, money_, right=(2,), strong=(len(held) - 1,), title=w["withheld"]),
             (w["paid"], f"{show(round(whole - out('social') - out('iin') - less, 2))}\u00a0EUR"),
             *([papers.Grid(hours, [0, 90], right=(1,), title=w["time"])] if hours else []), papers.Grid(firm_, money_, right=(2,), strong=(2,), title=w["firm"])]
    f = state["firm"]
    who = col("name") or w["row"].format(n=i + 1)
    month = case.asof.strftime("%m.%Y")
    return papers.Sheet(f"{w['title']} {month}", f"{who}", [], [(w["employer"], f["name"], [x for x in (f"{w['reg']} {f['reg']}" if f["reg"] else "", ", ".join(y for y in (f["street"], f["city"]) if y)) if x]),
                                                              (w["employee"], who, [x for x in (f"{w['code']} {col('code')}" if col("code") else "", col("job")) if x])],
                        "", grids, [], [w["free"].format(a=show(out("free")))])


def build(desk: Desk, state: dict) -> Made:
    lang, n, w = state["lang"], desk.cache.get("n", 0), SLIPS[state["lang"]]
    inner = calc.build(desk, state["calc"])
    data = state["calc"]["tables"][state["calc"]["table"]]
    view = {"calc": inner.view, "cols": state["cols"], "heads": data["heads"], "firm": state["firm"], "lang": lang, "people": [], "count": 0, "hours": False, "notes": inner.view["notes"]}
    if inner.path is None:
        return Made(view)
    case = work.Case(state["calc"], lang)
    try:
        res = work.Result(case)
    except (UserError, FormulaError) as e:                      # an own column of the calculation, nothing for a payslip
        return Made(view, warnings=[str(e)])
    if "net" not in res.values:                                 # hours without taxes
        view["taxless"] = True
        return Made(view)
    name = state["cols"].get("name")
    sum_ = lambda i: round(res.values["net"][i] - ((case.rows[i][case.col("deduct")] if case.col("deduct") is not None else case.fixed.get("deduct")) or 0 if case.has("deduct") else 0), 2)
    all_ = [i for i in range(len(case.rows)) if i not in res.skip and res.values["net"][i] is not None]
    view["people"] = [{"row": i, "name": work.plain(case.rows[i][name]) if name is not None else "", "net": sum_(i), "off": i in state["off"]} for i in all_[:MOST]]
    view["hours"] = state["calc"]["calc"] == "hours" or state["cols"].get("hours") is not None
    chosen = [i for i in all_ if i not in state["off"]][:MOST]
    view["count"], warnings = len(chosen), []
    if len(all_) > MOST:
        warnings.append("Klade makes payslips for the first 400 people of a table.")
    if not chosen:
        return Made(view, warnings=warnings)
    firm.keep(state["firm"])
    sheets = [_page(state, case, res, i) for i in chosen]
    month = case.asof.strftime("%Y-%m")
    stem = file_name(f"{w['file']} {month}", "payslips")
    taken = set()
    with zipfile.ZipFile(singles := desk.folder / f"slips{n}.zip", "w", zipfile.ZIP_DEFLATED) as z:
        def each(k, data):
            own, at = file_name(f"{w['one']} {month} {sheets[k].name}", "payslip"), 1
            first = own
            while own.lower() in taken:
                at += 1
                own = f"{first} {at}"
            taken.add(own.lower())
            z.writestr(f"{own}.pdf", data)
            desk.say(0.9 * (k + 1) / len(sheets), "Writing the payslips")
        papers.pdf(sheets, out := desk.folder / f"slips{n}.pdf", w["page"], state["firm"]["name"], each)
    papers.word(sheets, doc := desk.folder / f"slips{n}.docx", state["firm"]["name"])
    return Made(view, out, f"{stem}.pdf", "pdf", pdf=out, extra={"zip": (singles, f"{stem}.zip"), "word": (doc, f"{stem}.docx"), "xlsx": (inner.path, inner.filename)}, warnings=warnings)


# ── clicks ───────────────────────────────────────────────────────────────────────────────────────
def act(desk: Desk, state: dict, a: dict) -> dict:
    do, data = a["do"], state["calc"]["tables"][state["calc"]["table"]]
    if do == "firm" and a.get("field") in firm.FIELDS:
        return {**state, "firm": firm.changed(state["firm"], a["field"], str(a.get("text") or ""))}
    if do == "lang" and a.get("text") in SLIPS:
        return {**state, "lang": a["text"]}
    if do == "column" and a.get("field") in FIND and isinstance(a.get("column"), int) and -1 <= a["column"] < len(data["heads"]):
        cols = {k: c for k, c in state["cols"].items() if k != a["field"]}
        return {**state, "cols": {**cols, **({a["field"]: a["column"]} if a["column"] >= 0 else {})}}
    if do == "switch" and isinstance(a.get("row"), int) and 0 <= a["row"] < len(data["rows"]):
        i = a["row"]
        return {**state, "off": [x for x in state["off"] if x != i] if i in state["off"] else sorted([*state["off"], i])}
    if do == "calc" and a.get("text") in KINDS or do in ("table", "field", "day", "rate", "check"):
        inner = calc.act(desk, state["calc"], a)
        new = {**state, "calc": inner}
        return {**new, "cols": _columns(inner["tables"][inner["table"]]), "off": []} if inner["table"] != state["calc"]["table"] else new
    raise UserError("This is not possible here.")


# ── the chat ─────────────────────────────────────────────────────────────────────────────────────
def talk(desk: Desk, state: dict) -> Talk:
    people = (desk.cache.get("view") or {}).get("people", [])

    def switch(off):
        def run(s, a):
            hits = rows_of(told, a)
            for k in hits:
                if (people[k]["row"] in s["off"]) != off:
                    s = act(desk, s, {"do": "switch", "row": people[k]["row"]})
            return s, f"{'Left out' if off else 'With a payslip'}: {named(told, hits)}"
        return run

    def lang(s, a):
        return act(desk, s, {"do": "lang", "text": a.get("language")}), {"en": "English", "lv": "Latviešu", "ru": "Русский"}[a["language"]]

    def day(s, a):
        text = str(a.get("day") or "")
        return act(desk, s, {"do": "day", "text": f"{text}-01" if re.fullmatch(r"\d{4}-\d\d", text) else text}), ".".join(reversed(text.split("-")))
    told = Talk("Payslips, one for each employee. The program calculates, never you.", [f"{p['name']} | {money(p['net'])} EUR{' | LEFT OUT' if p['off'] else ''}" for p in people],
                [Do("off", "makes no payslip for some people", {"rows": WORD}, switch(True), '"rows":"2"'), Do("on", "makes it again", {"rows": WORD}, switch(False), '"rows":"2"'),
                 Do("lang", "the language of the payslips", {"language": {"enum": ["lv", "en", "ru"]}}, lang, '"language":"lv"'), Do("day", "the month of the payslips", {"day": WORD}, day, '"day":"2027-01"')])
    return told
