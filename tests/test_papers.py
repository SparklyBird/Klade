"""Papers with tables on a computer that has only a wide font: dates and amounts stay on one line."""
import re

import pytest
from test_convert import NB, read, report  # noqa: F401 - fixtures

from app import pdf
from app.convert import paper
from app.convert.pieces import Cell, Content, Dress, Grid, Piece
from app.convert.suit import Read, Suit, make
from app.helpers import bill, papers

ROWS = [["31.12.2026", "Rēķins R-2026-000117 par pakalpojumiem", "1\u00a0234\u00a0567,89", "", "", "100,00"], ["", "Perioda apgrozījums", "21\u00a0234\u00a0567,89", "300,00", "300,00", "100,00"]]
WIDE = [62, 0, 72, 72, 72, 72]


@pytest.fixture
def typewriter(monkeypatch):
    """Every sign as wide as an m."""
    paper._long.cache_clear()
    for part in (bill, papers, paper):
        monkeypatch.setattr(part, "_font", lambda family, strong: "Courier-Bold" if strong else "Courier")
    yield
    paper._long.cache_clear()


def lines(blob: bytes) -> list:
    with pdf.Pdf(blob) as doc:
        return [re.sub(r"[ \u00a0]+", " ", x) for page in doc for x in page.text().splitlines()]


def test_the_columns(typewriter):
    assert bill.fit([["1,00", "a"]], [60, 0], 500) == [60, 440]                                             # wide enough
    grown = bill.fit(ROWS, WIDE, 495)
    assert grown[0] == pytest.approx(71) and grown[2] == pytest.approx(89) and sum(grown) == pytest.approx(495) and all(a >= b for a, b in zip(grown, WIDE))
    assert bill.fit([["x" * 400, "b", "1"]], [60, 0, 60], 495)[0] == 150                                    # one endless word does not take the page
    assert bill.fit([["1" * 60, "b", *["1" * 60] * 3]], [60, 0, 60, 60, 60], 300) == [60, 60, 60, 60, 60]   # no room, so as it was


def test_dates_and_amounts_stay_whole(typewriter):
    head = ["Datums", "Dokuments", "Debets", "Kredīts"]
    some = [[a, b, c, d] for a, b, c, d, *_ in ROWS]
    text = lines(papers._pdf(papers.Sheet("Akts", grids=[papers.Grid(some, WIDE[:4], head, right=(2, 3), strong=(1,)), ("Kopā", "1\u00a0234,50\u00a0EUR")]), "{n}/{all}", ""))
    for whole in ("31.12.2026", "1 234 567,89", "21 234 567,89", "300,00", "1 234,50 EUR"):
        assert any(whole in x for x in text), (whole, text)


def test_an_invoice_with_large_amounts(typewriter, tmp_path):
    sheet = {"title": "Rēķins Nr. 7", "facts": [("Datums", "31.12.2026")], "seller": ("Pārdevējs", "SIA Rīts", []), "buyer": ("Pircējs", "SIA Vakars", []), "heads": ["Nosaukums", "Mērv.", "Daudzums", "Cena", "PVN", "Summa, EUR"],
             "rows": [["Iekārta", "gab.", "1", "1\u00a0234\u00a0567,89", "21\u00a0%", "1\u00a0234\u00a0567,89"]], "totals": [("PVN 21 %", "259\u00a0259,26")], "total": ("Kopā apmaksai", "1\u00a0493\u00a0827,15\u00a0EUR"), "words": "", "notes": [], "page": "{n}/{all}", "wide": [0, 48, 62, 66, 42, 78]}
    bill._pdf(sheet, tmp_path / "a.pdf")
    text = lines((tmp_path / "a.pdf").read_bytes())
    for whole in ("Daudzums", "1 234 567,89", "259 259,26", "1 493 827,15 EUR", "31.12.2026"):
        assert any(whole in x for x in text), (whole, text)


def test_tables_of_a_report(typewriter, read, tmp_path):  # noqa: F811
    make(read, Suit("pdf", "own"), None, out := tmp_path / "a.pdf")
    text, seen = lines(out.read_bytes()), 0
    for c in (c for t in read.tables for row in [*t.header, *t.body] for c in row if c is not None and c.cols == 1):
        for word in c.text.replace(NB, "_").split():
            if re.fullmatch(r"[^\W\d_]{3,}|\d\d\.\d\d\.\d{4}|\d{1,3}(_\d{3})+", word):
                seen += 1
                assert any(word.replace("_", " ") in x for x in text), c.text
    assert seen > 100


def test_larger_letters_in_a_narrow_column(tmp_path):
    rows = [[Cell("Konts", bold=True), Cell("Piezīmes numurs", look=Dress(size=17)), Cell("2026", bold=True)], *[[Cell(f"Rinda ar garāku nosaukumu, kas aizņem visu vietu un vēl vairāk {n}"), Cell(str(n)), Cell("1 200")] for n in range(5)]]
    make(Read.of(Content("Bilance", [Piece("table", grid=Grid(rows, 1))])), Suit("pdf", "own"), None, out := tmp_path / "a.pdf")
    assert any("Piezīmes" in x for x in lines(out.read_bytes()))
