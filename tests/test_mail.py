"""E-mails: what they say, and the draft of an answer. All of them are invented."""
import datetime
import email
from email import policy
from email.message import EmailMessage

import outlook
import pytest
from test_helpers import act, client, got, run, send, wait, with_model  # noqa: F401 - client is a fixture

from app import kinds
from app.helpers import letter_box

BODY = "Labdien!\n\nLūdzu apstipriniet piegādi 12.03.2026. Rēķins HT-77 par 242,00 EUR ir pielikumā.\nVai varat samaksāt līdz 20.03.2026?\n\nAr cieņu\nAnna"
OLD = "\n\nOn Mon, 2 Mar 2026 at 10:00, Peter wrote:\n> Hello, can you deliver 3 boats?\n> Peter"


def mail(html=False, files=True) -> bytes:
    m = EmailMessage()
    m["From"], m["To"], m["Subject"], m["Date"], m["Message-ID"] = "Anna Kalniņa <anna@example.com>", "me@example.com", "Piegāde un rēķins", "Tue, 03 Mar 2026 09:15:00 +0200", "<abc@example.com>"
    if html:
        m.set_content("<html><head><style>p{color:red}</style></head><body><p>Labdien!</p><p>Summa ir <b>242,00 EUR</b>.<br>Gaidu.</p></body></html>", subtype="html")
    else:
        m.set_content(BODY + OLD)
    if files:
        m.add_attachment("Rēķins HT-77\nKopā 242,00 EUR. Preces: trīs airi un divas virves.".encode(), maintype="text", subtype="plain", filename="Rēķins.txt")
        m.add_attachment(b"\x89PNG", maintype="image", subtype="png", filename="logo.png")
    return m.as_bytes()


def reply(system, user):
    if system.startswith("You read an e-mail"):
        return {"points": ["Anna lūdz apstiprināt piegādi 12.03.2026.", "Jāmaksā 999 EUR."], "asks": [{"what": "Apstiprināt piegādi", "quote": "Lūdzu apstipriniet piegādi 12.03.2026."}, {"what": "Samaksāt", "quote": "This is nowhere."}]}
    if system.startswith("You write the draft"):
        return {"text": "Labdien!\\n\\nPiegādi 12.03.2026. apstiprinām. Samaksāsim [datums]. Tālr. 5551234.\\n\\nAr cieņu\\n[vārds]"} if "THE DRAFT SO FAR" not in user else {"text": "Labi, der."}
    return {"actions": [{"do": "reply", "wish": "īsāk", "tone": "short"}]}


def test_reading_mails(tmp_path):
    (p := tmp_path / "a.eml").write_bytes(mail())
    m = letter_box.opened(p, ".eml")
    assert (m["from"], m["address"], m["subject"], m["date"][:16]) == ("Anna Kalniņa", "anna@example.com", "Piegāde un rēķins", "2026-03-03T09:15") and [n for n, _ in m["files"]] == ["Rēķins.txt", "logo.png"]
    assert m["body"] == BODY and m["older"].startswith("On Mon") and kinds.recognise(p, ".eml")["kind"] == "mail"
    p.write_bytes(mail(html=True))
    assert letter_box.opened(p, ".eml")["body"] == "Labdien!\n\nSumma ir 242,00 EUR.\nGaidu."
    outlook.msg(q := tmp_path / "b.msg", "Piegāde", BODY + "\r\n\r\nNo: Peter <p@example.com>\r\nvecs", "Anna Kalniņa", "anna@example.com", datetime.datetime(2026, 3, 3, 7, 15), {"Rēķins.txt": b"Total 242"})
    m = letter_box.opened(q, ".msg")
    assert (m["from"], m["address"], m["subject"], m["date"][:16], m["files"]) == ("Anna Kalniņa", "anna@example.com", "Piegāde", "2026-03-03T07:15", [("Rēķins.txt", b"Total 242")]) and m["body"] == BODY and "vecs" in m["older"]
    m = letter_box.pasted("No: Anna <anna@example.com>\nTemats: Rēķins\n\nLabdien!\nLūdzu samaksājiet 10 EUR.")
    assert (m["from"], m["address"], m["subject"], m["body"]) == ("Anna", "anna@example.com", "Rēķins", "Labdien!\nLūdzu samaksājiet 10 EUR.")


@pytest.mark.parametrize("name", ["mail.eml", "mail.msg"])
def test_a_draft(client, monkeypatch, tmp_path, name):
    with_model(monkeypatch, reply)
    if name.endswith("msg"):
        outlook.msg(tmp_path / name, "Piegāde un rēķins", BODY + OLD, "Anna Kalniņa", "anna@example.com", datetime.datetime(2026, 3, 3, 7, 15))
        data = (tmp_path / name).read_bytes()
    else:
        data = mail()
    s = run(client, "mail", [(name, data)], window="lv")
    h = s["helper"]
    assert h["points"] == ["Anna lūdz apstiprināt piegādi 12.03.2026."] and [a["quote"] for a in h["asks"]] == ["Lūdzu apstipriniet piegādi 12.03.2026.", ""] and h["strange"] == ["5551234"] and h["gaps"] == ["[datums]", "[vārds]"]
    out = email.message_from_bytes(got(client, s), policy=policy.default)
    assert (out["To"], out["Subject"], out["X-Unsent"]) == ("anna@example.com", "Re: Piegāde un rēķins", "1") and out["In-Reply-To"] and "apstiprinām" in out.get_content() and "> Lūdzu apstipriniet" in out.get_content() and s["result"]["filename"] == "Re Piegāde un rēķins.eml"
    s = act(client, s, do="reply", text="īsāk", kind="short")
    assert s["helper"]["text"] == "Labi, der." and s["helper"]["tone"] == "short" and s["undo"] == 1
    s = act(client, s, do="text", text="Paldies!")
    assert got(client, s, "text").decode() == "Paldies!" and s["helper"]["by"] == "user"


def test_a_mail_from_the_browser(client, monkeypatch):
    script = with_model(monkeypatch, reply)
    s = run(client, "mail", text=BODY, request="yes, we confirm")
    assert "WISHES OF THE USER: yes, we confirm" in script.calls[1] and s["helper"]["address"] == "" and s["helper"]["title"] == ""


def test_what_is_no_mail(client, monkeypatch):
    with_model(monkeypatch, reply)
    for name, data in (("a.eml", b"just some words"), ("b.msg", b"\xd0\xcf\x11\xe0" + bytes(600)), ("c.eml", b"")):
        s = wait(client, send(client, "mail", [(name, data)]).json()["id"])
        assert s["status"] == "error" and ("not look like an e-mail" in s["error"] or "no text" in s["error"]), (name, s["error"])
    assert send(client, "mail", [("b.msg", b"hello world")]).status_code == 415
