"""Calculations: the formulas, results that were worked out by hand, the rates and where they come from, the window's clicks and the chat.
LibreOffice, where it is installed, calculates every workbook once more. Names and amounts are invented."""
import datetime
import json
import random
import re
import shutil
import subprocess
import zipfile

import openpyxl
import pytest
import tabular
from test_helpers import act, book, client, run, send, wait, with_model  # noqa: F401 - client is a fixture

from app import config
from app.calc import formula as fo
from app.calc import kinds, rates, words, work
from app.convert import pieces
from app.helpers import calc
from app.helpers.base import Desk
from app.models import HelperOptions
from app.util import UserError

D = datetime.date
KNOWN = {"USD": {"from": "2026-12-01", "to": "2026-12-29", "values": {"2026-12-18": 1.1721, "2026-12-21": 1.1755}}, "SEK": {"from": "2026-12-01", "to": "2026-12-29", "values": {"2026-12-21": 10.912}}}


@pytest.fixture(autouse=True)
def december(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "HOME", tmp_path / "home")
    monkeypatch.setattr(rates, "today", lambda: D(2026, 12, 29))


def desk(folder, name, blob, lang="lv", **options):
    path = folder / f"in{len(list(folder.iterdir()))}.xlsx"
    path.write_bytes(blob)
    return Desk(folder, [(path, ".xlsx", name)], HelperOptions(window=lang, **options), content=lambda p, e, n: pieces.read(p, e, folder / "x"))


def begun(folder, kind, lang="lv"):
    if kind == "currency":
        rates._keep({"money": KNOWN})
    d = desk(folder, *tabular.listed(kind), lang)
    return d, calc.read(d)


def result(state, lang="lv") -> dict:
    r = work.Result(work.Case(state, lang))
    return {o.id: [round(v, 4) if isinstance(v, float) else v for v in r.values[o.id]] for o in r.outs}


# ── formulas ─────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("text, value", [("2+3*4", 14), ("-2^2", 4), ("2^3^2", 64), ("(2+3)*4", 20), ("10-3-2", 5), ("10-(3-2)", 9), ("ROUND(1.005,2)", 1.01), ("ROUND(-2.5,0)", -3), ("INT(-1.5)", -2), ("IF(1>2,1/0,7)", 7), ("0.1+0.2=0.3", True),
                                         ("21%*200", 42), ("NETWORKDAYS(DATE(2026,12,28),DATE(2027,1,3))", 5), ("EDATE(DATE(2026,1,31),1)", D(2026, 2, 28)), ("ROUND(-PMT(1%,12,1000),2)", 88.85), ('IF("Jā"="jā",1,2)', 1), ("MAX(DATE(2026,1,1),DATE(2025,1,1))", D(2026, 1, 1))])
def test_formulas_as_excel_calculates_them(text, value):
    got = fo.value(fo.parse(text), None, None)
    assert got == value or abs(got - value) < 1e-9


@pytest.mark.parametrize("text", ["", "2+", "(2", "2)", "**", "EXEC(1)", "[a", "1 2", "$", "IF(1,2)", "SUM(1", "=WEBSERVICE(\"http://x\")", "__import__('os')", "a.b"])
def test_what_is_no_formula(text):
    with pytest.raises(fo.FormulaError):
        fo.parse(text)


def test_written_for_excel_it_means_the_same():
    """Any formula, written with cells and read again, has the same value."""
    r = random.Random(4)

    def some(depth):
        if not depth or r.random() < 0.2:
            return r.choice([("num", float(r.randint(0, 9))), ("col", r.choice("abc")), ("num", 0.5)])
        return r.choice([lambda: ("op", r.choice("+-*/^"), some(depth - 1), some(depth - 1)), lambda: ("neg", some(depth - 1)), lambda: ("call", r.choice(["MAX", "MIN", "SUM"]), (some(depth - 1), some(depth - 1)))])()
    cells, seen = {"a": 2.0, "b": 3.5, "c": -4.0}, 0
    for _ in range(3000):
        node = some(4)
        text = fo.excel(node, lambda c: f"[{c}]", None)
        values = []
        for n in (node, fo.parse(text), fo.simple(node)):
            try:
                v = fo.value(n, cells.get, None)
                values.append("none" if isinstance(v, complex) or abs(v) > 1e12 else round(v, 6))
            except (fo.FormulaError, ZeroDivisionError, OverflowError):
                values.append("none")
        assert values[0] == values[1] and ("none" in values or values[0] == values[2]), text
        seen += "none" not in values
    assert seen > 1500


# ── by hand ──────────────────────────────────────────────────────────────────────────────────────
def test_salaries_of_january_2027(tmp_path):
    """820: 10.5% are 86.10, 570 are free, 25.5% of 163.90 are 41.79, net 692.11. The employer pays 23.59% and 0.36."""
    d, state = begun(tmp_path, "salary")
    assert state["calc"] == "salary" and state["day"] == "2027-01-01"
    r = result(state)
    assert r["social"] == [173.25, 86.1, 126, 92.5, 115.5, 42] and r["free"] == [1070, 570, 0, 500, 724, 1320] and r["iin"] == [103.72, 41.79, 273.87, 103.91, 66.43, 0]
    assert r["net"] == [1373.03, 692.11, 800.13, 803.59, 918.07, 358] and r["topay"] == [1173.03, 692.11, 800.13, 803.59, 918.07, 308]
    assert r["social_firm"] == [389.24, 193.44, 283.08, 207.7, 259.49, 94.36] and r["cost"][1] == 1013.8
    december = result({**state, "day": "2026-12-01"})
    assert december["free"][1] == 550 and december["iin"][1] == 46.89                                         # 25.5% of 183.90
    assert result({**state, "day": "2025-06-01"})["free"][1] == 510
    with pytest.raises(UserError, match="from 2025 on"):
        result({**state, "day": "2024-06-01"})


def test_part_of_a_month_and_a_bonus(tmp_path):
    d = desk(tmp_path, "x.xlsx", tabular.workbook([["Darbinieks", "Mēnešalga", "Nostrādātās dienas", "Darba dienas mēnesī", "Prēmija"], ["Anna", 1500, 11, 21, 100], ["Jānis", 1000, 21, 21, None]]))
    r = result(calc.read(d))
    assert r["pay"] == [885.71, 1000] and r["social"] == [93, 105]


def test_every_net_pay_has_its_gross_pay():
    """To the cent, for thousands of amounts"""
    r = random.Random(7)
    rows = [[round(r.uniform(40, 6000), 2), r.randint(0, 4)] for _ in range(3000)]
    col = {"kind": "number", "digits": 2, "unit": "", "grouped": True, "code": False}
    state = {"tables": [{"name": "x", "heads": ["Neto", "Apgādājamie"], "cols": [col, col], "rows": rows}], "table": 0, "calc": "upwards", "fields": {"want": {"col": 0}, "children": {"col": 1}}, "day": "2027-01-01", "rates": {}, "own": [], "by": None}
    got = result(state)
    assert [round(v, 2) for v in got["net"]] == [w for w, _ in rows]
    back = result({**state, "calc": "salary", "tables": [{**state["tables"][0], "rows": [[g, n] for g, (_, n) in zip(got["gross_of"], rows)]}], "fields": {"gross": {"col": 0}, "children": {"col": 1}}})
    assert [round(v, 2) for v in back["net"]] == [w for w, _ in rows]


def test_hours(tmp_path):
    d, state = begun(tmp_path, "hours")
    r = result(state)
    assert r["plain"] == [1193.33, 1092, 720] and r["overtime_pay"] == [29.83, 52, 0] and r["night_pay"] == [0, 52, 0] and r["holiday_pay"] == [0, 52, 0] and r["pay"] == [1223.16, 1248, 720]      # 7.4583, though Excel shows 7.46
    beside = result(calc.act(d, state, {"do": "field", "field": "inside", "text": "no"}))
    assert beside["overtime_pay"] == [59.67, 104, 0] and "iin" in beside
    assert "iin" not in result(calc.act(d, state, {"do": "field", "field": "tax", "text": "no"}))


def test_vacation_and_sick_pay(tmp_path):
    assert result(begun(tmp_path, "vacation")[1]) == {"mean": [78.57, 41], "vacation_pay": [785.7, 205]}
    r = result(begun(tmp_path, "sick")[1])
    # 14 to 18 December: 2 days at 75%, 2 at 80%. 21 December to 8 January: day 2 and 3 are Tuesday and Wednesday, of days 4 to 9 only 28 and 29 December are working days
    assert r["sick_a"] == [2, 2, 0] and r["sick_b"] == [2, 2, 0] and r["sick_pay"] == [243.57, 127.1, 0] and r["sick_state"] == [0, 10, 0]


def test_unused_vacation(tmp_path):
    r = result(begun(tmp_path, "unused")[1])
    assert r["months"] == [21, 11] and r["earned"] == [35, 18.33] and r["left"] == [10, 13.33] and r["worth"] == [785.7, 546.53]


def test_vat(tmp_path):
    d, state = begun(tmp_path, "vat")
    assert result(state) == {"vat_sum": [21, 12.59, 4.8, 0.51], "with": [121, 72.54, 44.8, 10.61]}
    out = result(calc.act(d, state, {"do": "field", "field": "way", "text": "out"}))
    assert out["without"] == [82.64, 49.55, 35.71, 9.62] and out["vat_sum"] == [17.36, 10.4, 4.29, 0.48]
    plain = desk(tmp_path, "PVN.xlsx", tabular.workbook([["Nr.", "Summa", "PVN likme"], ["A", 100, 21], ["B", 100, 12]], percent=False))
    assert result(calc.read(plain))["vat_sum"] == [21, 12]                                                       # 21 means 21%


def test_late_interest(tmp_path):
    """1000 from 31 May to 30 August 2025: 30 days at 3.15 + 8% and 61 days at 2.15 + 8%"""
    d, state = begun(tmp_path, "late")
    r = result(state)
    assert r["late_days"] == [91, 44, 0] and r["interest"] == [26.13, 31.35, 0] and r["until"][1] == D(2026, 12, 29)
    assert result(calc.act(d, state, {"do": "field", "field": "party", "text": "private"}))["interest"] == [14.96, 18.09, 0]
    contract = calc.act(d, state, {"do": "field", "field": "daily", "text": "0,2"})
    assert result(contract)["interest"] == [182, 220.04, 0]
    assert result(calc.act(d, contract, {"do": "field", "field": "cap", "text": "10"}))["interest"] == [100, 220.04, 0]


def test_debts_by_age(tmp_path):
    r = result(begun(tmp_path, "ages")[1])
    assert r["age"] == [0, 19, 58, 85, 727] and [r[k] for k in ("age0", "age30", "age60", "age90", "older")] == [[1000, 0, 0, 0, 0], [0, 250.5, 0, 0, 0], [0, 0, 300, 0, 0], [0, 0, 0, 80, 0], [0, 0, 0, 0, 999.99]]


def test_the_rest(tmp_path):
    get = lambda kind: result(begun(tmp_path, kind)[1])
    assert get("dividend") == {"uin": [2000, 308.64], "spent": [10000, 1543.2]}
    assert get("compare")["change"] == [0.045, -0.2, 0] and get("compare")["off"] == [450.2, -180, 50]
    assert get("margin")["markup_of"] == [0.4975, 0.4938, 0] and get("margin")["margin_of"][0] == 0.3322
    w = get("wear")
    assert w["monthly"] == [33.33, 333.33, 2.08, 8.33] and w["used_months"] == [33, 12, 48, 0] and w["worn"] == [1099.89, 3999.96, 100, 0] and w["worn_year"] == [399.96, 3999.96, 0, 0] and w["value"] == [100.11, 20000.04, 0, 500]
    assert get("loan")["instalment"] == [304.22, 500] and get("trip")["allowance"] == [24, 2.4] and get("fuel") == {"litres": [92.55, 5.37], "fuel_cost": [141.51, 8.21]}
    d, state = begun(tmp_path, "dividend")
    assert result(calc.act(d, state, {"do": "field", "field": "system", "text": "new"}))["uin"] == [1411.76, 217.86]


def test_a_split_cost_gives_exactly_the_whole(tmp_path):
    d, state = begun(tmp_path, "split")
    state = calc.act(d, calc.act(d, state, {"do": "calc", "text": "split"}), {"do": "field", "field": "whole", "text": "100"})
    assert round(sum(result(state)["piece"]), 2) == 100 and result(state)["piece"][0] == 30
    r = random.Random(3)
    for _ in range(200):
        rows = [[f"R{i}", round(r.uniform(0.1, 90), 2)] for i in range(r.randint(2, 12))]
        whole = round(r.uniform(1, 9999), 2)
        s = {**state, "tables": [{**state["tables"][0], "rows": rows}], "fields": {"basis": {"col": 1}, "whole": {"value": whole}}}
        assert round(sum(result(s)["piece"]), 2) == whole


def test_exchange_rates_of_the_day_before(tmp_path):
    """The rate that is in force when a day begins is the one of the working day before."""
    d, state = begun(tmp_path, "currency")
    r = result(state)
    assert r["fx"] == [1.1721, 10.912, 1] and r["in_euro"] == [853.17, 458.21, 70]
    rates._file().unlink()
    with pytest.raises(UserError, match="internet connection"):
        result(state)
    m = calc.build(d, state)
    assert "internet connection" in m.view["error"] and m.path is None and m.sheets                                # the table stays there


# ── the second opinion ───────────────────────────────────────────────────────────────────────────
@pytest.mark.skipif(not shutil.which("soffice"), reason="needs LibreOffice")
def test_libreoffice_calculates_the_same(tmp_path):
    folder, seen = tmp_path / "bare", 0
    folder.mkdir()
    own = {}
    for kind in [*tabular.LISTS, "sum"]:
        d, state = begun(tmp_path, "salary" if kind == "sum" else kind, ("en", "lv", "ru")[len(own) % 3])
        if kind == "split":
            state = {**state, "calc": kind, "fields": {"basis": {"col": 1}, "whole": {"value": 777.77}}}
        elif kind == "sum":
            state = {**state, "by": 1, "own": [{"name": "Per hour", "formula": "ROUND([Bruto alga]/[Apgādājamie]; 2)", "kind": "money"}, {"name": "Part", "formula": "[Bruto alga]/TOTAL([Bruto alga])*1,5", "kind": "percent"}]}
        elif kind == "late":
            state = {**state, "by": 2}                                                                           # by month
        elif state["calc"] != kind:
            state = calc._choose(state, kind)
        d.cache["n"] = kind
        m = calc.build(d, state)
        assert m.path, (kind, m.view["error"], m.view["missing"])
        own[kind] = m.path
        with zipfile.ZipFile(m.path) as z, zipfile.ZipFile(folder / m.path.name, "w", zipfile.ZIP_DEFLATED) as out:          # without the results it has to calculate them
            for i in z.infolist():
                data = z.read(i)
                out.writestr(i, re.sub(rb"(</f>)<v>.*?</v>", rb"\1", data) if i.filename.startswith("xl/worksheets/sheet") else data)
    (tmp_path / "lo").mkdir()
    subprocess.run(["soffice", "--headless", f"-env:UserInstallation=file://{tmp_path}/profile", "--convert-to", "xlsx:Calc MS Excel 2007 XML", "--outdir", str(tmp_path / "lo"), *map(str, folder.iterdir())], capture_output=True, timeout=300, check=True)
    for kind, path in own.items():
        mine, theirs, text = (openpyxl.load_workbook(p, data_only=v) for p, v in ((path, True), (tmp_path / "lo" / path.name, True), (path, False)))
        for a, b, f in zip(mine.worksheets, theirs.worksheets, text.worksheets):
            for x, y, g in zip((c for r in a.iter_rows() for c in r), (c for r in b.iter_rows() for c in r), (c for r in f.iter_rows() for c in r)):
                if str(g.value).startswith("="):
                    p, q = x.value, y.value
                    assert p == q or {p, q} <= {None, ""} or isinstance(p, (int, float)) and isinstance(q, (int, float)) and abs(p - q) < 1e-6, (kind, a.title, x.coordinate, p, q, g.value)
                    seen += 1
    assert seen > 300


# ── what stands in the columns ───────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("kind", tabular.LISTS)
def test_the_calculation_is_found_by_the_columns(tmp_path, kind):
    d, state = begun(tmp_path, kind)
    if kind in ("share", "split"):                              # one amount can be anything
        assert state["calc"] == ""
        return
    assert state["calc"] == kind
    names = tabular.LISTS[kind][1][0]
    need = [f.id for f in kinds.CALCS[kind].fields if f.need]
    assert all(f in state["fields"] for f in need) and len({v["col"] for v in state["fields"].values()}) == len(state["fields"]) <= len(names)


def test_words_and_gaps(tmp_path):
    rows = [["Vārds", "Bruto alga", "Apgādājamie", "Grāmatiņa"], ["Anna", 1000, "–", "x"], ["Jānis", "nezinu", 1, "x"], ["Līga", None, None, None], ["Pēteris", 1000, 1, "varbūt"], ["Kopā", 2000, None, None]]
    d = desk(tmp_path, "Algas.xlsx", tabular.workbook(rows))
    state = calc.read(d)
    m = calc.build(d, {**state, "day": "2027-01-01"})
    r = work.Result(work.Case({**state, "day": "2027-01-01"}, "lv"))
    assert len(state["tables"][0]["rows"]) == 4 and r.values["net"][0] is not None and r.values["net"][1] is None and r.values["net"][2] is None and r.values["free"][3] == 0
    assert m.view["wrong"] == 1 and any("varbūt" in n for n in m.view["notes"]) and any("nav aprēķinātas: 1" in n for n in m.view["notes"])
    ws = openpyxl.load_workbook(m.path).worksheets[0]
    assert "nav skaitlis" in ws["B3"].comment.text and ws["E3"].value is None and str(ws["E2"].value).startswith("=")


def test_all_texts_are_there_in_three_languages():
    source = (config.ROOT / "app" / "calc" / "kinds.py").read_text("utf-8") if hasattr(config, "ROOT") else open(kinds.__file__, encoding="utf-8").read()
    outs = set(re.findall(r'Out\("(\w+)"', source)) | {"overtime_pay", "night_pay", "holiday_pay"}
    fields = {f.id for c in kinds.CALCS.values() for f in c.fields}
    assert outs == set(words.OUTS) and fields == {k for k in words.FIELDS if ":" not in k} and set(kinds.CALCS) == set(words.CALCS) and set(rates.built_in()["rates"]) == set(words.RATES)
    for c in kinds.CALCS.values():
        for f in c.fields:
            for k, _ in f.picks:
                assert (k if f.kind == "yes" else f"{f.id} {k}") in words.PICKS
    for group in (words.CALCS, words.FIELDS, words.OUTS, words.RATES, words.PICKS, words.SAY, words.NOTES):
        for key, three in group.items():
            assert len(three) == 3 and all(three), key
            if group is words.NOTES:
                assert len({tuple(sorted(re.findall(r"\{\w+\}", t))) for t in three}) == 1, key


@pytest.mark.parametrize("wish, found", [("Calculate the salaries for January 2027", ("salary", "2027-01-01", True)), ("izrēķini slimības naudu", ("sick", "", True)), ("рассчитай отпускные за март 2027", ("vacation", "2027-03-01", True)),
                                         ("aprēķini neto uz bruto", ("upwards", "", True)), ("calculate net pay with 3 children", ("salary", "", False)), ("calculate", ("", "", True))])
def test_a_wish_without_the_model(wish, found):
    assert calc.heard(wish) == found


# ── rates ────────────────────────────────────────────────────────────────────────────────────────
VID = """<html><script>var a = "2026. gadā 1 eiro mēnesī (99 eiro gadā)"</script><p>2026.&nbsp;gadā neapliekamais minimums ir <b>550 eiro</b> mēnesī (6600 eiro gadā).</p>
<p>2027. gadā neapliekamais minimums ir 580 eiro mēnesī (6960 eiro gadā). 2028. gadā neapliekamais minimums ir 600 eiro mēnesī (6000 eiro gadā).</p></html>"""
LAW = """<p>1) 34,09 procenti, no kuriem 23,59 procentus maksā darba devējs un 10,50 procentus — darba ņēmējs;</p><p>37 procenti, no kuriem 28 procentus maksā darba devējs un 9 procentus — darba ņēmējs</p>
<p>40,00 procenti, no kuriem 23,60 procentus maksā darba devējs un 10,50 procentus — darba ņēmējs</p>"""
MORE = """<p>3. Obligāto iemaksu likme, ja darba ņēmējs ir sasniedzis vecumu, ir 30,02&nbsp;% no obligāto iemaksu objekta. Obligāto iemaksu likmes sadalījums starp darba devēju un darba ņēmēju ir attiecīgi 20,77 % un 9,25 %.</p>
<p>4. Obligāto iemaksu likme, ja darba ņēmējam ir piešķirta izdienas pensija, ir 31,80 % no obligāto iemaksu objekta. Obligāto iemaksu likmes sadalījums starp darba devēju un darba ņēmēju ir attiecīgi 22,00 % un 9,80 %.</p>"""
TAX = """<S:Envelope><S:Body><ns0:retrieveVatRatesRespMsg><ns0:vatRateResults><memberState>LV</memberState><type>STANDARD</type><rate><type>DEFAULT</type><value>21.0</value></rate></ns0:vatRateResults>
<ns0:vatRateResults><type>REDUCED</type><rate><type>REDUCED_RATE</type><value>12.0</value></rate></ns0:vatRateResults><ns0:vatRateResults><type>REDUCED</type><rate><type>REDUCED_RATE</type><value>5.0</value></rate></ns0:vatRateResults></S:Body></S:Envelope>"""


def answers(**other):
    def ask(url, body=None, headers=None):
        for key, page in {"MRR_FR": "KEY,TIME_PERIOD,OBS_VALUE\nX,2024-12-18,3.15\nX,2026-12-23,2.9\nX,2025-06-11,2.15\nX,2025-06-12,2.15\nX,2027-02-10,3.1\n", "tedb": TAX, "neapliekamais": VID, "45466": LAW, "319695": MORE,
                          "278067": "<p>Minimālā mēneša darba alga normālā darba laika ietvaros ir 780 <i>euro</i>.</p>", "raw.github": rates.BUILT_IN.read_text("utf-8"), **other}.items():
            if key in url:
                if page is None:
                    raise OSError("no connection")
                return page
        raise AssertionError(url)
    return ask


def test_the_sources_are_read(monkeypatch):
    monkeypatch.setenv("KLADE_RATES", "on")
    monkeypatch.setattr(rates, "ask", answers())
    assert rates.check() == {"at": "2026-12-29", "failed": []}
    assert rates.at("exempt", "2026-05-01") == 550 and rates.at("exempt", "2027-05-01") == 580 and rates.at("exempt", "2028-05-01") == 580        # 600 is no twelfth of 6000
    assert rates.at("social_firm_service", "2026-12-31") == 22 and rates.at("social_firm_service", "2026-01-01") == 21.94 and rates.at("social_firm", "2027-01-01") == 23.59
    assert rates.at("ecb", "2027-03-01") == 3.1 and rates.at("ecb", "2025-06-30") == 2.15 and rates.at("wage", "2027-01-01") == 820 and rates.at("vat_lowest", "2026-12-31") == 5
    facts = {f["key"]: f for f in rates.about(["exempt", "social", "iin", "vat", "ecb"], "2026-12-29", {"vat": 22})}
    assert facts["exempt"]["how"] == facts["social"]["how"] == facts["ecb"]["how"] == "checked" and facts["iin"]["how"] == "built in" and facts["vat"]["how"] == "own" and facts["vat"]["value"] == 22 and facts["vat"]["usual"] == 21
    monkeypatch.setattr(rates, "ask", lambda *a: pytest.fail("once a day is enough"))
    rates.check()


def test_a_page_that_changed_is_no_source(monkeypatch):
    monkeypatch.setenv("KLADE_RATES", "on")
    monkeypatch.setattr(rates, "ask", answers(MRR_FR="<html>Error</html>", tedb=TAX.replace("21.0", "210"), neapliekamais="<p>2026. gadā neapliekamais minimums ir 55 eiro mēnesī (660 eiro gadā)</p>", **{"45466": "<p>Lapa nav atrasta</p>", "319695": MORE.replace("30,02", "31,02"), "278067": None}))
    got = rates.check()
    assert sorted(got["failed"]) == sorted(rates.SOURCES)
    monkeypatch.setattr(rates, "ask", lambda *a: pytest.fail("not again within an hour"))
    assert rates.check()["failed"] == got["failed"]
    assert rates.at("exempt", "2026-05-01") == 550 and rates.at("vat", "2026-12-31") == 21 and rates.at("ecb", "2026-12-31") == 2.9 and rates.about(["vat"], "2026-12-31")[0]["how"] == "built in"


def test_the_table_of_klade_is_an_update(monkeypatch):
    monkeypatch.setenv("KLADE_RATES", "on")
    newer = json.loads(rates.BUILT_IN.read_text("utf-8"))
    newer["stand"] = "2027-06-20"
    newer["rates"]["dependant"]["values"].append(["2027-07-01", 300])
    monkeypatch.setattr(rates, "ask", answers(**{"raw.github": json.dumps(newer)}))
    rates.check()
    assert rates.at("dependant", "2027-06-30") == 250 and rates.at("dependant", "2027-07-01") == 300 and rates.about(["dependant"], "2027-07-01")[0]["at"] == "2027-06-20"


def test_exchange_rates_are_fetched_once(monkeypatch):
    monkeypatch.setenv("KLADE_RATES", "on")
    asked = []

    def ask(url, body=None, headers=None):
        asked.append(url)
        if "bank.lv" in url:                                    # its table of a day has the rate that was published on it
            day = re.search(r"date=(\d+)", url)[1]
            return f'<CRates><Date>{day}</Date><Currencies><Currency><ID>USD</ID><Rate>1.18{day[-2:]}</Rate></Currency></Currencies></CRates>'
        if "D.USD" in url and len(asked) > 2:
            raise OSError("down")
        return "KEY,TIME_PERIOD,OBS_VALUE\nX,2026-12-18,1.1721\nX,2026-12-21,1.1755\n"
    monkeypatch.setattr(rates, "ask", ask)
    assert rates.money({("USD", "2026-12-21"), ("EUR", "2026-12-21")}) == {("USD", "2026-12-21"): 1.1721, ("EUR", "2026-12-21"): 1.0} and len(asked) == 1 and "startPeriod=2026-12-09&endPeriod=2026-12-21" in asked[0]
    assert rates.money({("USD", "2026-12-21")})["USD", "2026-12-21"] == 1.1721 and len(asked) == 1                 # it is known already
    rates._file().unlink()
    asked += ["", ""]
    assert rates.money({("USD", "2026-12-22"), ("USD", "2026-12-28")}) == {("USD", "2026-12-22"): 1.1821, ("USD", "2026-12-28"): 1.1825}                                    # the ECB is down, Latvijas Banka has it
    assert not any(re.search(r"[^\w:/.?=&-]", u) for u in asked)


def test_free_days():
    assert [d.isoformat() for d in rates.holidays(2026) if d.weekday() < 5] == ["2026-01-01", "2026-04-03", "2026-04-06", "2026-05-01", "2026-05-04", "2026-06-23", "2026-06-24", "2026-11-18", "2026-12-24", "2026-12-25", "2026-12-31"]
    assert D(2025, 5, 5) in rates.holidays(2025) and D(2028, 11, 20) in rates.holidays(2028)                        # both holidays fell on a weekend


# ── in the window ────────────────────────────────────────────────────────────────────────────────
def test_from_the_file_to_the_workbook(client):
    s = run(client, "calc", [tabular.listed("salary")], window="lv")
    h = s["helper"]
    assert h["calc"] == "salary" and h["count"] == 6 and s["result"]["filename"] == "Algas 2027-01 aprēķins.xlsx" and [x["label"] for x in h["sums"]][-1] == "Darba devēja izmaksas" and h["rates"][0]["how"] == "built in"
    s = act(client, s, do="rate", field="iin", text="30")
    assert next(r for r in s["helper"]["rates"] if r["key"] == "iin")["how"] == "own"
    s = act(client, s, do="own", key="Ar 5 %", text="[Neto]*1,05", kind="money")
    s = act(client, s, do="by", column=1)
    wb = book(client, s)
    assert wb.sheetnames == ["Aprēķins", "Summas – Nodaļa", "Likmes"] and wb["Aprēķins"]["Q2"].value == "=M2*1.05" and wb["Summas – Nodaļa"]["C2"].value.startswith("=SUMIF(")
    assert ["Iedzīvotāju ienākuma nodoklis", 0.3] in [[c.value for c in r[:2]] for r in wb["Likmes"].iter_rows()]
    for body, why in ((dict(do="own", key="x", text="[Nav]*2"), "no column"), (dict(do="own", key="x", text=""), "Write a formula"), (dict(do="field", field="gross", text="abc"), "no number"), (dict(do="day", text="31.02.2026"), "not clear"), (dict(do="rate", field="iin", text="-3"), "negative"),
                      (dict(do="field", field="nope", column=1), "not possible"), (dict(do="drop", n=7), "not possible"), (dict(do="check"), "could not be reached")):
        r = client.post(f"/api/jobs/{s['id']}/helper", json=body)
        assert r.status_code == 400 and why in r.json()["detail"], (body, r.text)
    s = act(client, s, do="calc", text="vat")
    assert s["helper"]["calc"] == "vat" and s["helper"]["missing"] == ["amount"] and s["result"] is None and s["helper"]["own"]
    s = act(client, act(client, s, do="drop", n=0), do="field", field="amount", column=2)
    assert s["helper"]["missing"] == [] and s["result"] and s["helper"]["sums"][0]["value"] == 1295.7
    s = client.post(f"/api/jobs/{s['id']}/undo").json()
    assert s["helper"]["missing"] == ["amount"]


def test_nothing_fits_so_it_asks(client):
    s = run(client, "calc", [tabular.listed("share")])
    assert s["helper"]["calc"] == "" and s["result"] is None and s["helper"]["fields"] == [] and s["helper"]["error"] == ""
    s = act(client, s, do="calc", text="share")
    assert book(client, s)["Calculation"]["C2"].value == "=B2/SUM(B$2:B$4)"
    r = send(client, "calc", [("x.csv", b"only words here\n")])
    s = wait(client, r.json()["id"])
    assert s["status"] == "error" and "no table" in s["error"]


def test_the_chat_chooses_and_klade_calculates(client, monkeypatch):
    says = [{"actions": [{"do": "day", "day": "2026-06"}, {"do": "set", "field": "children", "value": "1"}]}, {"actions": [{"do": "add", "name": "Pēc avansa", "formula": "c3 - c8", "show": "amount"}, {"do": "by", "column": "Nodaļa"}]},
            {"actions": [{"do": "count", "rows": "birojs", "from": "", "to": "", "how": "sum", "amount": "Bruto alga"}]}, {"actions": [{"do": "add", "name": "x", "formula": "SHELL(1)", "show": "amount"}]},
            lambda user: {"actions": [{"do": "add", "name": "Vairāk", "formula": re.search(r"(c\d+) Net\b", user)[1] + " * 1.05", "show": "amount"}]}]
    script = with_model(monkeypatch, lambda system, user: x if isinstance(x := says.pop(0), dict) else x(user))
    s = run(client, "calc", [tabular.listed("salary")])

    def ask(text):
        r = client.post(f"/api/jobs/{s['id']}/chat", json={"text": text})
        assert r.status_code == 200, r.text
        for _ in range(400):
            now = client.get(f"/api/jobs/{s['id']}").json()
            if now["chat"][-1]["status"] != "working":
                return now
            import time
            time.sleep(0.02)
    now = ask("June 2026, one dependant for everybody")
    assert now["helper"]["day"] == "2026-06-01" and next(f for f in now["helper"]["fields"] if f["id"] == "children")["value"] == "1" and "c3 Bruto alga" in script.calls[-1]
    now = ask("subtract the advance and add up by department")
    assert now["helper"]["own"] == [{"name": "Pēc avansa", "formula": "[Bruto alga] - [Avanss]", "kind": "money"}] and now["helper"]["by"] == 1
    assert "3,250.00" in ask("how much does the office earn").get("chat")[-1]["done"][0].replace("\u00a0", ",").replace(",00", ".00")
    now = ask("run something")
    assert "does not know SHELL" in now["chat"][-1]["failed"][0] and len(now["helper"]["own"]) == 1
    now = ask("a column with 5% more than the net salary")           # what Klade has calculated can be named too
    assert now["helper"]["own"][-1]["formula"] == "[Net] * 1.05" and not now["helper"]["error"]
