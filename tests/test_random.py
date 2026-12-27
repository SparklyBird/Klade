"""Random reports, lists, invoices and statements, and what has to come out of them whatever the numbers are. A few of each run every
time. KLADE_SEEDS=500 tries many more, KLADE_FIRST=1000 begins with other ones. A failure names its seed, so it can be repeated."""
import csv
import datetime
import io
import json
import os
import random
import re
from collections import Counter
from decimal import Decimal
from pathlib import Path

import openpyxl
import pytest
from docx import Document as Docx
from fastapi.testclient import TestClient

from app import config, jobs, pdf as pdfs, server
from app.check.rules import WRONG, check
from app.convert import pieces
from app.convert.suit import Read, Suit, make
from app.helpers import back, bill, hide, invoices, language, match, nextyear
from app.helpers.base import Desk
from app.models import HelperOptions
from app.server import app
from prints import Print

SEEDS = range(first := int(os.getenv("KLADE_FIRST", "0")), first + int(os.getenv("KLADE_SEEDS", "6")))
seeds = pytest.mark.parametrize("seed", SEEDS)
WORDS = "harbour boat pier rope sail anchor crane storm rent repair fuel wages office guard lamp paint dock ferry island winter summer ticket cargo bridge".split()
LATVIAN = "laiva osta mols virve bura enkurs celtnis vētra noma remonts degviela algas birojs sargs lampa krāsa piestātne prāmis sala ziema vasara biļete krava tilts".split()
NAMES = ["Jānis Ozoliņš", "Anna Bērziņa", "Pēteris Krūms", "Līga Kalniņa", "Mārtiņš Egle", "Ilze Liepa"]
FIRMS = ["Zilā Laiva", "Pūce", "Ziemeļu Krasts", "Dienvidu Osta", "Mola Serviss"]


def written(value: int, style: int) -> str:
    """The same number as different people write it."""
    if value == 0:
        return "-"
    text = f"{abs(value):,}".replace(",", [" ", "\u00a0", ",", "", " "][style])
    return (f"({text})" if style % 2 else f"-{text}") if value < 0 else text


def desk(tmp_path, *files, lang="en", **options) -> Desk:
    (tmp_path / "x").mkdir(exist_ok=True)
    return Desk(tmp_path, [(p, p.suffix, p.name) for p in files], HelperOptions(window=lang, **options), content=lambda p, e, n: pieces.read(p, e, tmp_path / "x"))


def table(doc, rows):
    t = doc.add_table(len(rows), len(rows[0]))
    for r, row in enumerate(rows):
        for c, v in enumerate(row):
            t.cell(r, c).text = v


def random_report(r: random.Random, path: Path, wrong=False, year=2025) -> dict:
    """Tables whose totals are right, and one that is not when wanted."""
    d, words, style, numbers, spoiled = Docx(), r.choice([WORDS, LATVIAN]), r.randrange(5), [], ""
    total = "Kopā" if words is LATVIAN else "Total"
    d.add_paragraph(f"{r.choice(words)} {year}".capitalize(), style="Title")
    tables = r.randint(2, 6)
    bad = r.randrange(tables) if wrong else -1
    for t in range(tables):
        d.add_heading(f"{t + 1}. {r.choice(words)} {r.choice(words)}".capitalize(), 1)
        names = r.sample(words, r.randint(3, 8))
        values = [[r.choice([r.randint(1, 99), r.randint(100, 9999), r.randint(10_000, 2_000_000), -r.randint(1, 5000)]) for _ in range(2)] for _ in names]
        sums = [sum(v[c] for v in values) for c in range(2)]
        if t == bad:
            sums[0] += r.choice([1, 9, 90, 900, -9, -90])
            spoiled = written(sums[0], style)
        rows = [["", f"{year}\nEUR", f"{year - 1}\nEUR"], *([name.capitalize(), written(a, style), written(b, style)] for name, (a, b) in zip(names, values)), [total, written(sums[0], style), written(sums[1], style)]]
        numbers += [v for row in values for v in row] + sums
        table(d, rows)
        if r.random() < 0.6:
            d.add_paragraph(" ".join(r.choice(words) for _ in range(r.randint(5, 20))).capitalize() + ".")
    d.save(path)
    return {"numbers": [n for n in numbers if n], "wrong": spoiled, "tables": tables}


def cells(sheet_file) -> list:
    return [c.value for ws in openpyxl.load_workbook(sheet_file).worksheets for row in ws.iter_rows() for c in row if c.value is not None]


# ── Word to Excel, PDF and the check ─────────────────────────────────────────────────────────────
@seeds
def test_no_number_and_no_word_gets_lost(tmp_path, seed):
    r = random.Random(seed)
    made = random_report(r, path := tmp_path / "r.docx")
    read = Read.of(pieces.read(path, ".docx", tmp_path))
    d = Docx(path)
    words = Counter(w for p in d.paragraphs for w in p.text.split()) + Counter(w for t in d.tables for row in t.rows for w in row.cells[0].text.split())
    for look, layout, live in (("word", "one", True), (r.choice(["slate", "ledger", "ocean", "grid"]), r.choice(["one", "tables"]), r.random() < 0.5)):
        make(read, Suit("xlsx", look=look, layout=layout, live=live), None, out := tmp_path / f"{look}.xlsx")
        results = openpyxl.load_workbook(out, data_only=True)                       # what Excel shows before it calculates
        values = cells(out)
        shown = [c.value for ws in results.worksheets for row in ws.iter_rows() for c in row if isinstance(c.value, (int, float))]
        assert not Counter(map(float, made["numbers"])) - Counter(map(float, shown)), (look, layout)
        plain = Counter(w for v in values if isinstance(v, str) and not v.startswith("=") for w in v.split())
        assert not {w for w in words if not re.search(r"\d", w)} - set(plain), (look, layout)
        if live:                                                # a formula comes to what stood there
            for ws in openpyxl.load_workbook(out).worksheets:
                own = results[ws.title]
                for row in ws.iter_rows():
                    for c in row:
                        if isinstance(c.value, str) and c.value.startswith("=") and (m := re.fullmatch(r"=SUM\((\w+):(\w+)\)", c.value)):
                            assert abs(sum(x.value for area in own[f"{m[1]}:{m[2]}"] for x in area if isinstance(x.value, (int, float))) - own[c.coordinate].value) < 0.01
    make(read, Suit("pdf", "own", look="slate"), None, pdf := tmp_path / "r.pdf")
    with pdfs.open(pdf) as doc:
        text = re.sub(r"[\s,]", "", "".join(p.text() for p in doc))
    assert not [n for n in made["numbers"] if str(abs(n)) not in text]


@seeds
def test_a_right_report_has_no_mistakes_and_a_wrong_total_is_found(tmp_path, seed):
    r = random.Random(seed)
    random_report(r, right := tmp_path / "a.docx")
    found = [f for f in check(Read.of(pieces.read(right, ".docx", tmp_path))).findings if f.level == WRONG]
    assert not found, found
    made = random_report(random.Random(seed + 10_000), bad := tmp_path / "b.docx", wrong=True)
    found = [f for f in check(Read.of(pieces.read(bad, ".docx", tmp_path))).findings if f.level == WRONG]
    assert len(found) == 1 and re.sub(r"\s", " ", made["wrong"]) in re.sub(r"\s", " ", found[0].quote), (made["wrong"], found)


# ── next year's report ───────────────────────────────────────────────────────────────────────────
@seeds
def test_last_years_column_holds_this_years_amounts(tmp_path, seed):
    r = random.Random(seed)
    random_report(r, path := tmp_path / "r.docx")
    d = desk(tmp_path, path)
    made = nextyear.build(d, nextyear.read(d))
    old, new = Docx(path), Docx(made.path)
    for a, b in zip(old.tables, new.tables):
        assert "2026" in b.cell(0, 1).text and "2025" in b.cell(0, 2).text
        for x, y in zip(a.rows[1:], b.rows[1:]):
            assert y.cells[2].text == x.cells[1].text and y.cells[0].text == x.cells[0].text and not re.search(r"\d", y.cells[1].text)


# ── hidden names and the way back ────────────────────────────────────────────────────────────────
def private(r: random.Random) -> tuple:
    people, firms = r.sample(NAMES, 3), [f"SIA “{f}”" for f in r.sample(FIRMS, 2)]
    codes = [f"{r.randint(10, 28)}{r.randint(10, 12)}{r.randint(50, 99)}-{r.randint(10000, 29999)}", f"LV{r.randint(10, 99)}HABA{r.randint(10 ** 12, 10 ** 13 - 1)}", f"+371 2{r.randint(1000000, 9999999)}", f"{r.choice(WORDS)}@{r.choice(WORDS)}.example", f"4000{r.randint(1000000, 9999999)}"]
    lines = [f"Līgumu paraksta valdes loceklis {people[0]} un direktore {people[1]}.", f"{firms[0]} maksā {firms[1]} par remontu {r.randint(100, 9000)},50 EUR.", f"Personas kods {codes[0]}, konts {codes[1]}.", f"Tālrunis {codes[2]}, pasts {codes[3]}.", f"{firms[1]}, reģ. Nr. {codes[4]}.",
             f"Grāmatvede {people[2]} pārbauda rēķinus.", f"{firms[0]} birojs ir slēgts.", "Līgums ir spēkā vienu gadu.", f"Valdes loceklis {people[0]} atbild par drošību."]
    r.shuffle(lines)
    return people, firms, codes, lines


@seeds
@pytest.mark.parametrize("style", ["labels", "bars"])
def test_what_is_hidden_is_gone_and_comes_back(tmp_path, monkeypatch, seed, style):
    monkeypatch.setattr(config, "HOME", tmp_path / "home")
    people, firms, codes, lines = private(random.Random(seed))
    d = Docx()
    for line in lines:
        p = d.add_paragraph()
        for part in re.split(r"(?<=\s)", line):                 # Word cuts a line into many pieces
            p.add_run(part)
    d.save(path := tmp_path / "source.docx")
    work = desk(tmp_path, path)
    state = {**hide.read(work), "style": style}
    made = hide.build(work, state)
    text = "\n".join(p.text for p in Docx(made.path).paragraphs)
    for secret in (*people, *(p.split()[1] for p in people), *(f.split("“")[1][:-1] for f in firms), *codes):
        assert secret not in text, secret
    from app import recent
    recent.keep_files("a" * 32, "source.docx", "hide", {"state": state, "text": None}, {"source.docx": path}, None)
    work = desk(tmp_path, made.path)
    again = back.build(work, back.read(work))
    assert [p.text for p in Docx(again.path).paragraphs] == lines


# ── two lists ────────────────────────────────────────────────────────────────────────────────────
@seeds
def test_two_lists_against_a_plain_count(tmp_path, seed):
    r = random.Random(seed)
    n, sign = r.randint(5, 60), r.choice([1, -1])
    numbers = r.sample(range(1000, 9999), n)
    a = {f"R-{x}": round(r.uniform(1, 5000), 2) for x in numbers}
    b = {k: v for k, v in a.items() if r.random() < 0.85}
    b = {k: round(v + r.choice([0.01, -1, 10, 100]), 2) if r.random() < 0.15 else v for k, v in b.items()} | {f"R-{x}": 7.77 for x in r.sample(range(10_000, 19_999), r.randint(0, 4))}
    if len(b) < 3:
        return
    book = openpyxl.Workbook()
    order = list(a.items())
    r.shuffle(order)
    for row in [["Date", "Number", "Company", "Amount"], *(["01.02.2026", k, r.choice(FIRMS), v] for k, v in order)]:
        book.active.append(row)
    book.save(one := tmp_path / "one.xlsx")
    with open(two := tmp_path / "two.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["Invoice", "Sum"])
        w.writerows([k.replace("R-", "r ") if seed % 2 else k, f"{sign * v:.2f}".replace(".", ",")] for k, v in r.sample(list(b.items()), len(b)))
    d = desk(tmp_path, one, two)
    v = match.build(d, match.read(d)).view
    want = {"same": sum(b.get(k) == x for k, x in a.items()), "other": sum(k in b and b[k] != x for k, x in a.items()), "a": len(set(a) - set(b)), "b": len(set(b) - set(a))}
    if want["same"] > want["other"]:
        assert v["count"] == want and abs(v["off"] - (sum(a.values()) - sum(b.values()))) < 0.01 and v["turned"] == (sign < 0)


# ── invoices ─────────────────────────────────────────────────────────────────────────────────────
@seeds
def test_an_invoice_reads_back_what_was_written(tmp_path, monkeypatch, seed):
    monkeypatch.setattr(config, "HOME", tmp_path / "home")
    r, d = random.Random(seed), desk(tmp_path)
    s = bill.read(d)
    s["lang"], s["kind"], s["why"] = r.choice(["lv", "en", "ru"]), r.choice(["invoice", "advance"]), r.choice(bill.WHY)
    s["seller"].update(name="SIA “Ziemeļu Krasts”", reg="40000000000", vat=r.choice(["LV40000000000", "LV40000000000", ""]), street="Jūras iela 1", city="Rīga", iban="LV80BANK0000435195001")
    s["buyer"].update(name="AS “Dienvidu Osta”", reg="50000000002", vat="LV50000000002", street="Ostas iela 15")
    s["rows"] = [{"name": r.choice(WORDS), "unit": r.choice(list(bill.UNITS)), "count": bill.number(str(r.choice([1, 2, 7.5, 0.333, 12, 100]))), "price": bill.number(f"{r.uniform(0.01, 3000):.{r.randrange(5)}f}"), "rate": r.choice(bill.RATES)} for _ in range(r.randint(1, 25))]
    made, sums = bill.build(d, s), bill.sums(s)
    assert sums["net"] == sum(sums["lines"]) and sums["total"] == sums["net"] + sum((net * Decimal(rate) / 100).quantize(Decimal("0.01"), "ROUND_HALF_UP") for rate, net, _ in sums["rates"])
    [got] = invoices._xml(made.extra["xml"][0].read_bytes())      # Klade reads electronic invoices too
    assert got["number"] == s["number"] and abs(got["total"] - float(sums["total"])) < 0.005 and got["supplier"] == s["seller"]["name"] and got["date"] == s["date"]
    digits = re.sub(r"\D", "", f"{sums['total']:.2f}")
    with pdfs.open(made.path) as doc:
        assert digits in re.sub(r"[^\d]", "", "".join(p.text() for p in doc))
    assert digits in re.sub(r"\D", "", "".join(c.text for t in Docx(made.extra["word"][0]).tables for row in t.rows for c in row.cells))


# ── through the window's own door ────────────────────────────────────────────────────────────────
@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "HOME", tmp_path / "home")
    monkeypatch.setattr(server, "_provider", lambda: server.ProviderConfig())
    with TestClient(app, base_url="http://127.0.0.1", headers={"X-Klade": "1"}) as c:
        yield c


def run(client, mode, *files, **helper):
    r = client.post("/api/jobs", data={"options": json.dumps({"mode": mode, "helper": helper})}, files=[("source" if i == 0 else "others", (p.name, p.read_bytes())) for i, p in enumerate(files)] or None)
    assert r.status_code == 200, r.text
    while (s := client.get(f"/api/jobs/{r.json()['id']}").json())["status"] not in ("done", "error"):
        pass
    assert s["status"] == "done", s["error"]
    return s


@seeds
def test_a_bank_statement_in_any_dress(client, tmp_path, seed):
    r = random.Random(seed)
    sign, comma, code = r.choice([";", ",", "\t"]), r.random() < 0.6, r.choice(["utf-8", "utf-8-sig", "cp1257", "utf-16"])
    comma = comma and sign != ","
    day, rows = datetime.date(2025, 1, 2), []
    for _ in range(r.randint(5, 60)):
        day += datetime.timedelta(days=r.randint(0, 3))
        rows.append([day, r.choice(FIRMS), r.choice(LATVIAN), r.randint(1, 500_000) / 100 * r.choice([1, -1])])
    money = lambda v: f"{abs(v):.2f}".replace(".", "," if comma else ".")
    dates = r.choice(["%d.%m.%Y", "%Y-%m-%d"])
    signed = r.random() < 0.5
    lines = [["Datums", "Partneris", "Informācija", "Summa", *([] if signed else ["Debets/Kredīts"])]]
    lines += [[d.strftime(dates), who, what, ("-" if signed and v < 0 else "") + money(v), *([] if signed else ["K" if v > 0 else "D"])] for d, who, what, v in rows]
    b = io.StringIO()
    csv.writer(b, delimiter=sign, quoting=r.choice([csv.QUOTE_MINIMAL, csv.QUOTE_ALL])).writerows(lines)
    (path := tmp_path / "konts.csv").write_bytes(b.getvalue().encode(code))
    v = run(client, "bank", path)
    assert v["helper"]["count"] == len(rows)
    got = [p["amount"] for p in server.manager.get(v["id"]).state["rows"]]
    assert sorted(round(x, 2) for x in got) == sorted(round(x[3], 2) for x in rows)


@seeds
def test_every_letter_has_the_values_of_its_row(client, tmp_path, seed):
    r = random.Random(seed)
    heads = r.sample(["Name", "Street", "Fee", "Day", "Boat", "Place"], r.randint(2, 5))
    rows = [[f"{r.choice(WORDS)} {i}" if h not in ("Fee", "Day") else (f"{r.randint(1, 9000)},{r.randint(10, 99)}" if h == "Fee" else f"{r.randint(10, 28)}.0{r.randint(1, 9)}.2026") for h in heads] for i in range(r.randint(1, 25))]
    d = Docx()
    way = r.choice(["{%s}", "{{%s}}", "[%s]", "«%s»"])
    for h in heads:
        p = d.add_paragraph("The ")
        for sign in f"value is {way % h}, thank you.":          # one run for every letter
            p.add_run(sign)
    d.save(letter := tmp_path / "letter.docx")
    with open(values := tmp_path / "rows.csv", "w", encoding="utf-8", newline="") as f:
        csv.writer(f, delimiter=";").writerows([heads, *rows])
    s = run(client, "letters", letter, values)
    whole = "\n".join(p.text for p in Docx(io.BytesIO(client.get(f"/api/jobs/{s['id']}/download").content)).paragraphs)
    assert s["helper"]["count"] == len(rows) and not re.search(r"[{}«»\[\]]", whole)
    assert [m for m in re.findall(r"The value is (.*), thank you\.", whole)] == [v for row in rows for v in row]


@seeds
def test_pages_keep_their_words_in_any_order(client, tmp_path, seed):
    r, files, words = random.Random(seed), [], []
    for f in range(r.randint(1, 4)):
        d = Print()
        for p in range(r.randint(1, 6)):
            words.append(f"file{f}page{p}")
            d.page(width=r.choice([595, 842]), height=r.choice([842, 595])).write((60, 80), words[-1])
        d.save(path := tmp_path / f"{f}.pdf")
        files.append(path)
    s = run(client, "pages", *files)
    for _ in range(12):
        n = len(s["helper"]["pages"])
        do = r.choice(["turn", "drop", "move", "copy", "undo"])
        some = sorted(r.sample(range(n), r.randint(1, n)))
        if do == "drop" and len(some) == n:
            continue
        body = {"turn": {"do": "turn", "some": some}, "drop": {"do": "drop", "some": some}, "copy": {"do": "copy", "some": some}, "move": {"do": "move", "some": some, "n": r.randint(0, n)}}.get(do)
        if body is None:
            continue
        got = client.post(f"/api/jobs/{s['id']}/helper", json=body)
        if got.status_code == 200:
            s = got.json()
    with pdfs.open(client.get(f"/api/jobs/{s['id']}/download").content) as doc:
        texts = [p.text().strip() for p in doc]
    assert len(texts) == len(s["helper"]["pages"]) and set(texts) <= set(words)


# ── corrections ──────────────────────────────────────────────────────────────────────────────────
@seeds
def test_differences_put_together_give_the_new_text(seed):
    r = random.Random(seed)
    for _ in range(200):
        old = " ".join(r.choice([*WORDS, "12,5", "2025.", "a", "–", "(x)"]) for _ in range(r.randint(1, 25)))
        parts = old.split(" ")
        for _ in range(r.randint(0, 5)):
            i = r.randrange(len(parts))
            parts[i:i + r.randint(0, 2)] = [r.choice([*WORDS, parts[i].capitalize(), parts[i] + ",", parts[i][:-1] or "b"]) for _ in range(r.randint(0, 2))]
            parts = parts or ["x"]
        new = " ".join(parts)
        changes = [{"a": a, "b": b, "to": to, "off": False, "why": ""} for a, b, to in language._changes(old, new)]
        assert language._applied(old, changes) == new, (old, new)
