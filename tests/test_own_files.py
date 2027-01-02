"""The test with the files of the user must be right itself: what it calls invented, missing or changed has to be so."""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import openpyxl
import pytest
from docx import Document as Docx

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def own(tmp_path):
    """In a process of its own, because the module chooses other folders for everything."""
    code = ("import sys, json; sys.path.insert(0, 'tests'); import own_files as o; from pathlib import Path\n"
            "calls = json.load(sys.stdin); out = []\n"
            "for name, args in calls:\n"
            "    r = getattr(o, name)(*[Path(a[1:]) if isinstance(a, str) and a[:1] == '>' else a for a in args])\n"
            "    out.append(sorted(r) if isinstance(r, set) else [str(x) for x in r] if isinstance(r, tuple) else r)\n"
            "print('\\n@@' + json.dumps(out))")

    def call(*calls):
        got = subprocess.run([sys.executable, "-c", code], input=json.dumps(calls), capture_output=True, text=True, encoding="utf-8", cwd=ROOT, timeout=120, env={**os.environ, "KLADE_TEST_TEMP": str(tmp_path / "temp"), "PYTHONIOENCODING": "utf-8"})
        assert "@@" in got.stdout, got.stderr[-1500:]
        return json.loads(got.stdout.split("@@")[1])
    return call


def test_numbers_are_compared_as_values(own):
    a, b, c, d = own(("amounts", ["1 234,50 EUR, 1,234.50 or 17.5%, on 12.03.2025"]), ("invented", ["In 2025 sales were 48.2 million, costs 310 000 and profit 777 000", "sales 48 200 000, costs 310 000,00"]),
                     ("invented", ["The fee is 1 450 euro", "1,450.00"]), ("invented", ["Call 20000001", "+371 2000 0001"]))
    assert a == [17.5, 1234.5] and b == [777000] and c == [] and d == []


def test_a_wrong_total_is_made_on_purpose(own, tmp_path):
    d = Docx()
    t = d.add_table(5, 3)
    for r, row in enumerate([["", "2025", "2024"], ["Boats", "1 200", "900"], ["Ropes", "300", "250"], ["Oars", "45", "0"], ["Total", "1 545", "1 150"]]):
        for c, text in enumerate(row):
            t.cell(r, c).text = text
    d.save(tmp_path / "a.docx")
    made = own(("altered", [f">{tmp_path / 'a.docx'}", f">{tmp_path / 'b.docx'}"]))[0]
    assert made[1:] == ["1 545", "2 545"]
    assert Docx(tmp_path / "b.docx").tables[0].cell(4, 1).text == "2 545" and Docx(tmp_path / "a.docx").tables[0].cell(4, 1).text == "1 545"


def test_words_are_read_without_klade(own, tmp_path):
    book = openpyxl.Workbook()
    book.active.append(["Boats", 1200, None, "Ropes"])
    book.save(tmp_path / "a.xlsx")
    d = Docx()
    d.add_paragraph("Boats and boats")
    d.sections[0].header.paragraphs[0].text = "Harbour"
    d.save(tmp_path / "a.docx")
    sheet, word, n = own(("text_of", [f">{tmp_path / 'a.xlsx'}"]), ("text_of", [f">{tmp_path / 'a.docx'}"]), ("count", ["boats", "Boats and boats, no boatsman"]))
    assert sheet == "Boats\t1200\tRopes" and "Boats and boats" in word and "Harbour" in word and n == 2


def test_it_knows_all_jobs():
    """A new job needs a place in the test, or it is tried with every file it takes."""
    doors = set(re.findall(r"^\s+\{ id: '(\w+)', name:", (ROOT / "frontend/src/Start.jsx").read_text("utf-8"), re.M))
    text = (ROOT / "tests" / "own_files.py").read_text("utf-8")
    named = {x for block in re.findall(r"(?:SLOW|OWN|ALONE|AI) = [\[{](.*?)[\]}]", text) for x in re.findall(r'"(\w+)"', block)}
    assert named <= doors | {"translate"}, named - doors
