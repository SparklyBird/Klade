"""The timesheet: hours of the month as the law asks for them. The normal hours of 2026 and 2027 are those published for Latvia."""
import datetime
import io

import openpyxl
import pytest
from test_helpers import act, client, got, run, send, wait, with_model  # noqa: F401 - client is a fixture
from test_swap import data

from app.helpers import hours
from app.helpers.base import Desk
from app.models import HelperOptions
from app.pdf import Pdf

NORM = {2026: (1994, 250), 2027: (2009, 252)}
MONTHS_2027 = [160, 160, 167, 175, 159, 159, 176, 176, 176, 168, 167, 166]


def month(m, *people, **more):
    return {"month": m, "moved": {}, "firm": dict.fromkeys(("name", "reg", "iban", "bic", "city", "street"), ""), "people": [hours._person(*(p if isinstance(p, tuple) else (p,))) for p in people], "left": [], **more}


def norm(m, each=8.0, moved=None):
    s = month(m, ("A", "", each), moved=moved or {})
    return hours.sums(s["people"][0], hours.days(s))["norm"]


def test_normal_hours_of_a_year():
    assert [norm(f"2027-{m:02d}") for m in range(1, 13)] == MONTHS_2027
    assert sum(MONTHS_2027) == NORM[2027][0]
    assert sum(k in ("work", "short") for m in range(1, 13) for _, k in hours.days(month(f"2027-{m:02d}"))) == NORM[2027][1]
    assert norm("2027-12", 4) == 84           # part time: no shorter day


def test_a_day_that_was_moved():
    s = month("2026-01", "Anna")
    assert dict((d.day, k) for d, k in hours.days(s))[2] == "work"
    s = {**s, "moved": {"2": "rest", "17": "work"}}
    kinds = {d.day: k for d, k in hours.days(s)}
    assert (kinds[1], kinds[2], kinds[17]) == ("holiday", "rest", "work")


@pytest.mark.parametrize("text, days", [("12.-16.01.", [12, 13, 14, 15, 16]), ("no 12. līdz 16. janvārim", [12, 13, 14, 15, 16]), ("12-14", [12, 13, 14]), ("12.01.2027", [12]), ("from 28.12. to 4.01.", [1, 2, 3, 4]), ("28.01.-3.02.", [28, 29, 30, 31]), ("on the 5th and 7th", [5, 7]),
                                        ("15.01. 10 h", [15]), ("5, 6, 8", [5, 6, 8]), ("с 12 по 14 января", [12, 13, 14]), ("12.02.", []), ("nothing", []), ("28. - 5.01.", [1, 2, 3, 4, 5]), ("10 hours on 15.01.", [15]), ("12.01.-14.01.2027", [12, 13, 14]), ("30.12.2026-02.01.2027", [1, 2])])
def test_days_in_a_sentence(text, days):
    assert hours._when(text, "2027-01") == days


def test_notes_are_understood():
    s = month("2027-01", "Anna Bērziņa", "Pēteris Ozols", "Jānis Kalniņš", "Anna Liepa")
    new, left = hours.hear(s, "Annai Bērziņai atvaļinājums 12.-14.01.; Pēteris 15.01. strādāja 10 stundas\nJānis slimo no 20. līdz 22. janvārim. Anna 5.01. slima\nVisi 29.01. 4 h\nKaut kas cits")
    marks = [p["marks"] for p in new["people"]]
    assert marks[0] == {"12": "vacation", "13": "vacation", "14": "vacation", "29": 4.0}
    assert marks[1] == {"15": 10.0, "29": 4.0} and marks[2] == {"20": "sick", "21": "sick", "22": "sick", "29": 4.0}
    assert marks[3] == {"29": 4.0}                              # two people are called Anna, so nobody is ill
    assert left == ["Anna 5.01. slima", "Kaut kas cits"]
    assert s["people"][0]["marks"] == {}


@pytest.mark.parametrize("text, code", [("Anna bezalgas atvaļinājumā 4.01.", "unpaid"), ("Anna komandējumā 4.01.", "trip"), ("Anna on a business trip 4.01.", "trip"), ("Анна в отпуске 4.01.", None), ("Anna was sick on 4.01.", "sick"), ("Anna unpaid leave 4.01.", "unpaid")])
def test_words_for_an_absence(text, code):
    new, left = hours.hear(month("2027-01", "Anna"), text)
    assert new["people"][0]["marks"] == ({"4": code} if code else {}) and bool(left) == (not code)


def test_the_sums_the_law_asks_for():
    s = month("2027-04", "Anna")                                # Good Friday 26 March and Easter Monday 29 March lie in March
    p = {**s["people"][0], "marks": {"5": 10.0, "10": 5.0, "12": "vacation", "13": "vacation", "14": "vacation", "15": "vacation", "16": "vacation", "17": "vacation", "18": "vacation", "20": "sick", "21": "trip", "22": 0.0}, "night": 3}
    t = hours.sums(p, hours.days(s))
    assert t["norm"] == 175                                     # 30 April is an hour shorter
    assert t["overtime"] == 2 and t["rest"] == 5 and t["holiday"] == 0
    assert t["vacation"] == [5, 7] and t["sick"] == [1, 1] and t["trip"] == [1, 1]
    assert t["hours"] == 175 + 2 + 5 - 5 * 8 - 8 - 8 and t["days"] == 22 - 5 - 1 - 1 + 1
    may = month("2027-05", "Anna")
    may["people"][0]["marks"] = {"4": 8.0}
    assert hours.sums(may["people"][0], hours.days(may))["holiday"] == 8


@pytest.mark.parametrize("typed, value", [("7,5", 7.5), ("7:30", 7.5), ("8", 8), ("0", 0), ("25", None), ("x", None), ("-1", None), ("nan", None), ("inf", None), ("1e1", 10)])
def test_hours_as_people_type_them(typed, value):
    assert hours._number(typed) == value


def book(*rows) -> bytes:
    wb = openpyxl.Workbook()
    for r in rows:
        wb.active.append(r)
    return data(wb)


STAFF = book(["Nr.", "Vārds", "Uzvārds", "Amats", "Slodze"], [1, "Anna", "Bērziņa", "Grāmatvede", 1], [2, "Pēteris", "Ozols", "Noliktava", "0,5"], [3, "Laura", "Kalniņa", "Birojs", "75%"])


def start(client, *files, **options):
    job = run(client, "hours", files, **options)
    return job, job["helper"]


def do(client, job, **body):
    return act(client, job, **body)["helper"]


def test_from_a_list_of_employees(client):
    job, v = start(client, ("Darbinieki 2027-03.xlsx", STAFF), window="lv")
    assert v["month"] == "2027-03" and v["norm"] == 167
    assert [(p["name"], p["job"], p["day"]) for p in v["people"]] == [("Anna Bērziņa", "Grāmatvede", 8), ("Pēteris Ozols", "Noliktava", 4), ("Laura Kalniņa", "Birojs", 6)]
    v = do(client, job, do="notes", text="Laura atvaļinājumā 1.-5.03.\nPēteris 6.03. strādāja 5 stundas")
    assert v["people"][2]["vacation"] == [5, 5] and v["people"][1]["rest"] == 5 and v["left"] == []
    v = do(client, job, do="set", n=1, field="night", text="6")
    wb = openpyxl.load_workbook(io.BytesIO(got(client, job)))
    ws, flat = wb.worksheets
    assert ws["A1"].value == "Darba laika uzskaite, 2027. gada marts" and flat.title == "Kopsavilkums"
    assert ws["A6"].value == "Anna Bērziņa" and ws["B6"].value == 8 and ws["B8"].value == "A" and str(ws["AH6"].value).startswith("=SUM(")
    head = [c.value for c in flat[1]]
    peter = dict(zip(head, [c.value for c in flat[3]]))
    assert (peter["Darbinieks"], peter["Nakts stundas"], peter["Stundas brīvdienās"]) == ("Pēteris Ozols", 6, 5)
    with Pdf(got(client, job, "pdf")) as pdf:
        text = pdf[0].text()
        assert "Anna Bērziņa" in text and "Darba laika uzskaite" in text and len(pdf) == 1
    # the next one starts with the same people, and with nobody ill
    job, v = start(client, window="lv")
    assert [p["name"] for p in v["people"]] == ["Anna Bērziņa", "Pēteris Ozols", "Laura Kalniņa"] and v["people"][2]["vacation"] == [0, 0]


def test_from_nothing(client):
    job, v = start(client, window="en")
    assert v["people"] == [] and not job["result"]
    before = datetime.date.today()
    assert v["month"] in (before.strftime("%Y-%m"), (before.replace(day=1) - datetime.timedelta(days=1)).strftime("%Y-%m"))
    v = do(client, job, do="month", text="2027-01")
    v = do(client, job, do="add", text="Anna Miller\nPeter Brown; Tom Green")
    assert [p["hours"] for p in v["people"]] == [160, 160, 160] and v["workdays"] == 20
    v = do(client, job, do="cell", n=0, row=4, text="v")
    assert v["people"][0]["cells"][3] == {"v": "V", "code": "vacation", "own": True} and v["people"][0]["hours"] == 152
    v = do(client, job, do="cell", n=0, row=4, text="")
    assert v["people"][0]["hours"] == 160
    v = do(client, job, do="cell", n=1, row=9, text="6")       # a Saturday
    assert v["people"][1]["rest"] == 6 and v["people"][1]["hours"] == 166
    v = do(client, job, do="away", n=2, kind="sick", field="2027-01-11", text="2027-01-13")
    assert v["people"][2]["sick"] == [3, 3]
    v = do(client, job, do="away", n=2, kind="plan", field="2027-01-12", text="2027-01-12")
    assert v["people"][2]["sick"] == [2, 2]
    v = do(client, job, do="moved", n=4)
    assert v["workdays"] == 19 and v["days"][3] == {"d": 4, "week": "Mo", "kind": "rest", "moved": True}
    v = do(client, job, do="moved", n=4)
    assert v["workdays"] == 20 and not v["days"][3]["moved"]
    v = do(client, job, do="set", n=0, field="day", text="4")
    assert v["people"][0]["norm"] == 80
    v = do(client, job, do="drop", n=0)
    assert [p["name"] for p in v["people"]] == ["Peter Brown", "Tom Green"]
    v = do(client, job, do="month", text="2027-02")
    assert v["people"][1]["sick"] == [0, 0] and v["people"][0]["rest"] == 0
    for bad in ({"do": "cell", "n": 0, "row": 1, "text": "?"}, {"do": "cell", "n": 9, "row": 1, "text": "8"}, {"do": "away", "n": 0, "kind": "sick", "field": "2027-03-01"}, {"do": "away", "n": 0, "kind": "ill", "field": "2027-02-01"}, {"do": "set", "n": 0, "field": "day", "text": "0"}, {"do": "set", "n": 0, "field": "marks", "text": "0"}, {"do": "nothing"}):
        assert client.post(f"/api/jobs/{job['id']}/helper", json=bad).status_code == 400, bad


@pytest.mark.parametrize("lang", ["en", "lv", "ru"])
def test_every_language_and_many_people(client, lang):
    names = "\n".join(f"Vārds{i} Uzvārds{i}".translate(str.maketrans("0123456789", "abcdefghij")) for i in range(60))
    job, v = start(client, window=lang)
    v = do(client, job, do="month", text="2027-05")
    v = do(client, job, do="add", text=names)
    assert len(v["people"]) == 60
    v = do(client, job, do="away", kind="trip", field="2027-05-10", text="2027-05-12")
    assert all(p["trip"] == [3, 3] and p["hours"] == 159 for p in v["people"])
    with Pdf(got(client, job, "pdf")) as pdf:
        assert len(pdf) > 1
    codes = v["codes"]
    assert len(set(codes.values())) == 5


def test_the_letters_mean_one_thing_in_every_language():
    for lang, w in hours.HOURS.items():
        for k, letter in w["codes"].items():
            assert hours._code(letter, lang) == k and hours._code(w["named"][k], lang) == k, (lang, letter)


def test_a_file_without_names(client):
    job = send(client, "hours", [("x.xlsx", book(["Summa", "Datums"], [1, "2027-01-01"]))])
    assert "no names" in wait(client, job.json()["id"])["error"]


def test_kept_people_survive_a_broken_file():
    hours._store().parent.mkdir(parents=True, exist_ok=True)
    for text in ("", "[]", "{}", '[{"name": 5}]', '[{"name": "Anna", "day": "x"}]', '[5]', "null"):
        hours._store().write_text(text, "utf-8")
        assert [p["name"] for p in hours.kept()] == (["Anna"] if "Anna" in text else [])
    hours._store().unlink()


def test_the_chat(tmp_path):
    desk = Desk(tmp_path, [], HelperOptions(window="en"))
    told = hours.talk(desk, month("2027-01", "Anna Miller", "Peter Brown"))
    does = {d.name: d.run for d in told.dos}
    state = month("2027-01", "Anna Miller", "Peter Brown")
    state, said = does["away"](state, {"rows": "Anna", "why": "sick", "from": "2027-01-12", "to": "2027-01-14"})
    assert state["people"][0]["marks"] == {"12": "sick", "13": "sick", "14": "sick"} and "Anna" in said
