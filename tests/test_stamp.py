"""Stamps, signatures, page numbers and watermarks. They have to stand where they should, upright, and the page below has to stay as it was."""
import io
import zipfile

import pytest
from PIL import Image
from reportlab.pdfgen import canvas
from samples import signature as ink
from test_helpers import act, client, got, run, send, wait, word  # noqa: F401 - client is a fixture

from app import pdf
from app.helpers import stamp
from app.helpers.base import Desk
from app.models import HelperOptions


def paper(pages=1, turn=0, full=False, size=(595, 842), foot="") -> bytes:
    out = io.BytesIO()
    c = canvas.Canvas(out, pagesize=size)
    for n in range(pages):
        c.setFont("Helvetica", 12)
        for y in range(size[1] - 60, 40 if full else size[1] - 200, -16):
            c.drawString(40, y, f"Page {n + 1}, a line of words that goes from the left side to the right side of it all" + " and further on until the end" * full)
        if foot:
            c.drawRightString(size[0] - 30, 60, foot)
        if turn:
            c.setPageRotation(turn)
        c.showPage()
    c.save()
    return out.getvalue()


def see(client, job, **b):
    return act(client, job, **b)["helper"]


def test_a_true_copy(client):
    job = run(client, "stamp", [("Līgums.pdf", paper(3))], window="lv")
    v = job["helper"]
    assert v["text"].splitlines()[0] == "KOPIJA PAREIZA" and v["stamp"]["pages"] == "last"
    assert [len(p) for p in v["places"]] == [0, 0, 1] and v["count"] == 1 and v["covers"] == []
    see(client, job, do="who", field="name", text="Jānis Bērziņš")
    see(client, job, do="who", field="job", text="valdes loceklis")
    see(client, job, do="who", field="city", text="Rīgā")
    see(client, job, do="firm", field="name", text="SIA Vējrādis")
    v = see(client, job, do="day", text="2027-01-04")
    assert v["text"] == "KOPIJA PAREIZA\nSIA Vējrādis\nvaldes loceklis\n________________ Jānis Bērziņš\nRīgā, 2027. gada 4. janvārī"
    with pdf.open(got(client, job)) as doc:
        assert len(doc) == 3 and "KOPIJA" not in doc[0].text()
        text = doc[2].text()
        assert all(x in text for x in ("KOPIJA PAREIZA", "SIA Vējrādis", "Jānis Bērziņš", "Rīgā, 2027. gada 4. janvārī", "Page 3, a line"))
    assert client.get(f"/api/jobs/{job['id']}").json()["result"]["filename"] == "Līgums - ar zīmogu.pdf"
    # the next file starts with the same words, in the language of the window
    assert run(client, "stamp", [("Cits.pdf", paper())], window="en")["helper"]["text"].startswith("TRUE COPY")
    job = run(client, "stamp", [("Cits.pdf", paper())], window="lv")
    assert "Jānis Bērziņš" in job["helper"]["text"] and "Vējrādis" in job["helper"]["text"]


@pytest.mark.parametrize("turn", [0, 90, 180, 270])
def test_upright_and_in_its_place_on_turned_pages(client, turn):
    size = (595, 842)
    job = run(client, "stamp", [("a.pdf", paper(1, turn, size=size))])
    v = see(client, job, do="move", field="stamp", text="0.25;0.75")
    [_, x0, y0, x1, y1, _] = v["places"][0][0]
    assert abs((x0 + x1) / 2 - 0.25) < 0.01 and abs((y0 + y1) / 2 - 0.75) < 0.01
    with pdf.open(got(client, job)) as doc:
        page = doc[0]
        [title] = [ln for block in page.blocks() for ln in block if "TRUE COPY" in ln.text]
        x, y = (title.box[0] + title.box[2]) / 2 / page.rect.width, title.box[1] / page.rect.height
        assert abs(x - 0.25) < 0.01 and y0 < y < y1 and title.letters[0].font[3] == 0


def test_the_page_stays_as_it_was(client):
    source = paper(2)
    job = run(client, "stamp", [("a.pdf", source)])
    with pdf.open(source) as a, pdf.open(got(client, job)) as b:
        assert a[0].draw(dpi=50).tobytes() == b[0].draw(dpi=50).tobytes()
        box = job["helper"]["places"][1][0]
        one, two = a[1].draw(dpi=50), b[1].draw(dpi=50)
        area = tuple(round(v * s) for v, s in zip(box[1:5], (*one.size, *one.size)))
        for im in (one, two):
            im.paste("white", (area[0] - 2, area[1] - 2, area[2] + 2, area[3] + 2))
        assert one.tobytes() == two.tobytes()


def test_a_free_place_is_found(client):
    job = run(client, "stamp", [("a.pdf", paper(foot="signed below, do not cover"))])
    place = job["helper"]["places"][0][0]
    assert not place[5] and place[3] < 0.6                       # right at the bottom are words, so it stands on the left
    job = run(client, "stamp", [("full.pdf", paper(full=True))])
    assert job["helper"]["covers"] == [1]                       # no place at all: the user is told


def test_a_photo_of_a_signature_becomes_ink(client):
    for data in (ink(), ink(paper_color=(255, 255, 255), pen=(0, 0, 0), shade=False), ink(pen=(25, 25, 25))):
        r = client.post("/api/signature", files={"file": ("me.jpg", data)})
        assert r.status_code == 200, r.text
        with Image.open(io.BytesIO(client.get("/api/signature").content)) as im:
            assert im.mode == "RGBA" and im.width > 2 * im.height
            clear = im.getchannel("A").histogram()
            assert sum(clear[:10]) > 0.75 * im.width * im.height and sum(clear[200:]) > 0.02 * im.width * im.height
            assert im.getchannel("A").getpixel((im.width - 3, 3)) < 30 and im.getchannel("A").getpixel((3, im.height - 3)) < 30
    assert client.delete("/api/signature").json() == {"gone": True}
    assert client.get("/api/signature").status_code == 404


def test_no_signature_in_the_picture(client):
    Image.new("RGB", (400, 200), "white").save(out := io.BytesIO(), "PNG")
    for data in (out.getvalue(), b"no picture", b""):
        assert client.post("/api/signature", files={"file": ("me.png", data)}).status_code == 400
    job = run(client, "stamp", [("a.pdf", paper())])
    assert client.post(f"/api/jobs/{job['id']}/helper", json={"do": "on", "field": "sign"}).status_code == 400


def test_the_signature_stands_on_the_line_of_the_stamp(client):
    client.post("/api/signature", files={"file": ("me.jpg", ink())})
    job = run(client, "stamp", [("a.pdf", paper())])
    v = see(client, job, do="on", field="sign")
    s, g = v["places"][0]
    assert (s[0], g[0]) == ("stamp", "sign") and s[1] < g[1] + 0.05 and s[2] - 0.05 < g[2] and g[3] < s[3] + 0.05
    s, g = see(client, job, do="kind", field="stamp", text="paid")["places"][0]
    assert g[3] <= s[1] or g[1] >= s[3] or g[4] <= s[2] or g[2] >= s[4]                  # no line to sign on, so it stands beside the stamp
    v = see(client, job, do="on", field="stamp")
    assert [p[0] for p in v["places"][0]] == ["sign"]
    v = see(client, job, do="size", field="sign", text="2")
    v = see(client, job, do="move", field="sign", text="1;1")
    assert v["places"][0][0][3] <= 1 and v["places"][0][0][4] <= 1                       # never outside of the page
    with pdf.open(got(client, job)) as doc:
        assert doc[0].pictures()
    client.delete("/api/signature")


def test_numbers_and_watermark(client):
    job = run(client, "stamp", [("a.pdf", paper(3))], window="en")
    see(client, job, do="on", field="stamp")
    see(client, job, do="on", field="numbers")
    see(client, job, do="style", field="numbers", text="1/5")
    see(client, job, do="on", field="water")
    v = see(client, job, do="text", field="water", text="Only a draft")
    assert v["water"]["text"] == "Only a draft" and [p[0][0] for p in v["places"]] == ["water"] * 3
    data = got(client, job)
    with pdf.open(data) as doc:
        assert [f"{n} / 3" in doc[n - 1].text() for n in (1, 2, 3)] == [True] * 3
    see(client, job, do="first", field="numbers", text="7")
    see(client, job, do="style", field="numbers", text="-1-")
    see(client, job, do="place", field="numbers", text="top")
    with pdf.open(got(client, job)) as doc:
        assert "- 9 -" in doc[2].text()
    assert client.get(f"/api/jobs/{job['id']}").json()["result"]["filename"] == "a - copy.pdf"


def test_a_long_file_stays_small(client):
    client.post("/api/signature", files={"file": ("me.jpg", ink())})
    source = paper(60)
    job = run(client, "stamp", [("a.pdf", source)])
    see(client, job, do="on", field="sign")
    see(client, job, do="on", field="water")
    see(client, job, do="pages", field="sign", text="all")
    v = see(client, job, do="pages", field="stamp", text="all")
    assert v["count"] == 60 and len(got(client, job)) < len(source) + 400_000                # the picture is in it once, not 60 times
    client.delete("/api/signature")


def test_several_files_and_pages(client):
    job = run(client, "stamp", [("a.pdf", paper(2)), ("a.pdf", paper(3)), ("foto.jpg", ink())], window="lv")
    v = job["helper"]
    assert [f["pages"] for f in v["files"]] == [2, 3, 1] and v["owners"] == [0, 0, 1, 1, 1, 2]
    assert [bool(p) for p in v["places"]] == [False, True, False, False, True, True]
    v = see(client, job, do="pages", field="stamp", text="1-2")
    assert [bool(p) for p in v["places"]] == [True, True, True, True, False, True] or [bool(p) for p in v["places"]] == [True, True, True, True, False, False]
    with zipfile.ZipFile(io.BytesIO(got(client, job))) as z:
        assert z.namelist() == ["a - ar zīmogu.pdf", "a - ar zīmogu 2.pdf", "foto - ar zīmogu.pdf"]
        with pdf.open(z.read(z.namelist()[1])) as doc:
            assert len(doc) == 3 and "KOPIJA PAREIZA" in doc[0].text() and "KOPIJA PAREIZA" not in doc[2].text()
    with pdf.open(got(client, job, "pdf")) as doc:
        assert len(doc) == 6


@pytest.mark.parametrize("lang", ["en", "lv", "ru"])
@pytest.mark.parametrize("kind", stamp.KINDS)
def test_every_stamp(client, lang, kind):
    job = run(client, "stamp", [("a.pdf", paper())], window=lang)
    v = see(client, job, do="kind", field="stamp", text=kind)
    if kind == "own":
        assert v["text"] == "" and v["count"] == 0
        v = see(client, job, do="text", field="stamp", text="My own\n  words ")
        assert v["text"] == "My own\nwords" and v["count"] == 1
        v = see(client, job, do="kind", field="stamp", text="paid")
        assert see(client, job, do="kind", field="stamp", text="own")["text"] == "My own\nwords"
    else:
        with pdf.open(got(client, job)) as doc:
            assert stamp.STAMP[lang]["kinds"][kind] in doc[0].text()
        v = see(client, job, do="text", field="stamp", text="Other")
        assert v["typed"] and v["text"] == "Other"
        assert not see(client, job, do="text", field="stamp", text="")["typed"]


def test_look_of_the_stamp(client):
    job = run(client, "stamp", [("a.pdf", paper())])
    size = lambda v: (v["places"][0][0][3] - v["places"][0][0][1], v["places"][0][0][4] - v["places"][0][0][2])
    one = size(job["helper"])
    two = size(see(client, job, do="size", field="stamp", text="2"))
    assert abs(two[0] / one[0] - 2) < 0.1
    turned = size(see(client, job, do="turn", field="stamp", text="90"))
    assert turned[1] * 842 > turned[0] * 595
    see(client, job, do="turn", field="stamp", text="0")
    for color in stamp.COLORS:
        see(client, job, do="color", field="stamp", text=color)
    see(client, job, do="frame", field="stamp")
    for bad in ({"do": "size", "field": "stamp", "text": "9"}, {"do": "size", "field": "stamp", "text": "x"}, {"do": "move", "field": "stamp", "text": "2;0"}, {"do": "move", "field": "water", "text": "0;0"}, {"do": "color", "field": "stamp", "text": "pink"}, {"do": "pages", "field": "stamp", "text": "some"},
                {"do": "on", "field": "x"}, {"do": "turn", "field": "stamp", "text": "1e9"}, {"do": "day", "text": "2027-02-31"}, {"do": "first", "field": "numbers", "text": "-1"}):
        assert client.post(f"/api/jobs/{job['id']}/helper", json=bad).status_code == 400, bad


def test_pages_that_are_not_there(client):
    job = run(client, "stamp", [("a.pdf", paper(2))])
    v = see(client, job, do="pages", field="stamp", text="7-9")
    assert v["count"] == 0
    v = see(client, job, do="pages", field="stamp", text="2")
    assert [bool(p) for p in v["places"]] == [False, True]


def test_a_broken_file(client):
    for data, says in ((b"%PDF-1.4 nothing", "cannot be opened"),):
        r = send(client, "stamp", [("a.pdf", data)])
        assert says in wait(client, r.json()["id"])["error"]


def test_a_file_with_an_electronic_signature(client, monkeypatch):
    monkeypatch.setattr(pdf.Pdf, "signed", lambda self: True)
    job = run(client, "stamp", [("a.pdf", paper())])
    assert "electronic signature" in job["warnings"][0]


def test_what_is_remembered_survives_a_broken_file(client):
    stamp._store().parent.mkdir(parents=True, exist_ok=True)
    for text in ("", "[]", '{"name": 5, "kind": [], "color": {}, "lang": 7, "own": 3}', "null"):
        stamp._store().write_text(text, "utf-8")
        assert stamp._kept()["kind"] == "copy"


@pytest.mark.parametrize("wish, on", [("add page numbers", ["numbers"]), ("watermark and page numbers", ["water", "numbers"]), ("pieliec zīmogu apmaksāts", ["stamp"]), ("", ["stamp"])])
def test_what_somebody_wants(client, wish, on):
    job = run(client, "stamp", [("a.pdf", paper())], request=wish)
    v = job["helper"]
    assert [k for k in stamp.PARTS if v[k]["on"]] == on
    if "apmaksāts" in wish:
        assert v["stamp"]["kind"] == "paid"


def test_the_chat(tmp_path):
    (tmp_path / "a.pdf").write_bytes(paper(2))
    desk = Desk(tmp_path, [(tmp_path / "a.pdf", ".pdf", "a.pdf")], HelperOptions(window="en"))
    state = stamp.read(desk)
    dos = {d.name: d.run for d in stamp.talk(desk, state).dos}
    state, _ = dos["kind"](state, {"text": "paid"})
    state, _ = dos["color"](state, {"text": "red"})
    state, _ = dos["pages"](state, {"pages": "all"})
    state, _ = dos["place"](state, {"what": "stamp", "side": "left", "height": "top"})
    state, _ = dos["water"](state, {"text": "DRAFT"})
    state, _ = dos["numbers"](state, {})
    v = stamp.build(desk, state).view
    assert v["count"] == 2 and v["text"].startswith("PAID") and v["places"][0][1][1] < 0.2 and v["numbers"]["on"]
    state, _ = dos["off"](state, {"what": "stamp"})
    assert not state["stamp"]["on"]
