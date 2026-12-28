"""A contract in plain words. The contracts are invented."""
import io

import pytest
from docx import Document as Docx
from test_helpers import act, client, got, run, send, wait, with_model, word  # noqa: F401 - client is a fixture

from app.helpers import contract

LATVIAN = ["# Telpu nomas līgums", "SIA “Zilā laiva”, turpmāk Iznomātājs, un SIA “Bāka”, turpmāk Nomnieks, noslēdz šo līgumu.", "# 1. Priekšmets", "1.1. Iznomātājs nodod nomā telpas Ostas ielā 5, 40 kvadrātmetrus.",
           "# 2. Samaksa", "2.1. Nomas maksa ir 450,00 EUR mēnesī, un to maksā līdz katra mēneša 10. datumam.", "2.2. Par kavējumu Nomnieks maksā līgumsodu 0,5 % no parāda par katru nokavēto dienu.", "2.3. Iznomātājs ir tiesīgs vienpusēji palielināt nomas maksu reizi gadā.",
           "2.4. Drošības nauda ir 900,00 EUR, un to neatmaksā, ja līgumu izbeidz pirms termiņa.", "# 3. Termiņš", "3.1. Līgums ir spēkā līdz 31.12.2027. Ja neviena puse neiebilst, tas tiek pagarināts uz gadu.", "3.2. Nomnieks var uzteikt līgumu, brīdinot sešus (6) mēnešus iepriekš.",
           "# 4. Citi noteikumi", "4.1. Strīdus izšķir Latvijas Republikas tiesā.", "4.2. Telpās drīkst ienest ne vairāk kā 3 krēslus."]


def test_what_each_sentence_is_about():
    want = {"The tenant pays a penalty of 0.1% per day.": "penalty", "The contract is renewed automatically for one year.": "renewal", "Either party may terminate it with 30 days' notice.": "notice", "Rent is payable by the 5th.": "price", "Договор автоматически продлевается на год.": "renewal",
            "Пеня составляет 0,1% за каждый день просрочки.": "penalty", "The weather was fine.": "", "Līgumsods ir 100 EUR.": "penalty", "The supplier may change the price at any time.": "change"}
    assert {k: contract.topic_of(k) for k in want} == want
    assert contract.flags("penalty", "0,5 % no parāda par katru nokavēto dienu") == [["daily", "182"]] and contract.flags("penalty", "0.05% per day") == []
    assert contract._days("brīdinot sešus (6) mēnešus iepriekš") == 180 and contract._days("30 (trīsdesmit) kalendārās dienas") == 30 and contract._days("three months") == 90 and contract._days("за два месяца") == 60 and contract._days("no time") == 0


def test_the_clauses(client):
    s = run(client, "contract", [("Noma.docx", word(*LATVIAN))], window="lv")
    h = s["helper"]
    by = {r["topic"]: r for r in h["rows"]}
    assert set(by) >= {"parties", "subject", "price", "penalty", "change", "deposit", "term", "renewal", "notice", "dispute"} and h["missing"] == ["liability"]
    assert by["penalty"]["whys"] == ["Tas ir 182\u00a0% gadā"] and by["notice"]["whys"] == ["Garš uzteikuma termiņš"] and "Šo naudu neatdod" in by["deposit"]["whys"] and h["look"] == 5
    assert h["order"][0] == "parties" and not any("krēslus" in r["quote"] for r in h["rows"])
    text = "\n".join(p.text for p in Docx(io.BytesIO(got(client, s))).paragraphs)
    assert "Līgumsodi: Tas ir 182\u00a0% gadā" in text and "nav juridiska konsultācija" in text and "Atbildība un garantijas" in text
    s = act(client, s, do="fine", n=by["penalty"]["n"])
    assert s["helper"]["look"] == 4
    s = act(client, s, do="off", n=by["notice"]["n"])
    assert "sešus (6)" not in "\n".join(p.text for p in Docx(io.BytesIO(got(client, s))).paragraphs)


def test_the_model_may_only_say_what_is_there(client, monkeypatch):
    def reply(system, user):
        if system.startswith("You look through a part"):
            return {"items": [{"topic": "liability", "quote": "Telpās drīkst ienest ne vairāk kā 3 krēslus."}, {"topic": "price", "quote": "Nomnieks maksā 5000 EUR par katru logu un vēl vairāk."}]}
        rows = [x.split(". ", 1) for x in user.split("CLAUSES\n")[1].split("\n\n")[0].split("\n")]
        return {"items": [{"n": int(n), "plain": "Jāmaksā 999 EUR." if "450" in t else "Vienkārši.", "unusual": "yes" if "krēsl" in t else "no", "why": "Dīvains ierobežojums"} for n, t in rows]}
    with_model(monkeypatch, reply)
    h = run(client, "contract", [("Noma.docx", word(*LATVIAN))], window="lv")["helper"]
    price, chairs = next(r for r in h["rows"] if "450" in r["quote"]), next(r for r in h["rows"] if "krēslus" in r["quote"])
    assert price["plain"] == "" and chairs["plain"] == "Vienkārši." and chairs["whys"] == ["Dīvains ierobežojums"] and not any("5000" in r["quote"] for r in h["rows"]) and h["missing"] == []


def test_something_else(client):
    r = send(client, "contract", [("a.docx", word("The weather was fine.", "Boats went out."))])
    s = wait(client, r.json()["id"])
    assert s["status"] == "error" and "does not look like a contract" in s["error"]


def test_a_report_is_no_contract(client):
    text = ["# SIA Zilā Laiva", "2025. gada pārskats", "# Bilance", "# Peļņas vai zaudējumu aprēķins", "Neto apgrozījums pieauga. Pašu kapitāls ir 5 000 EUR. Pamatlīdzekļi ir uzskaitīti iegādes vērtībā.", "Aizņēmums saņemts bez ķīlas. Līgums ir spēkā līdz 31.12.2026."]
    s = wait(client, send(client, "contract", [("Pārskats.docx", word(*text))]).json()["id"])
    assert s["status"] == "error"
    assert s["error"].startswith("This looks like an annual report, not like a contract.")
