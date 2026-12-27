"""Files attached to the chat: read where they are, never invented, never lost."""
import io
import json
import os
import time

import openpyxl
import pytest
from PIL import Image, ImageDraw
from pptx import Presentation

from app import attach
from app.attach import Shelf, main_colors, named_in, paths_in
from app.chat import Editor, Material, Version
from app.llm import LLMError
from app.readers import read_document
from app.render import build_pptx
from app.render.logo import add_logo
from app.util import UserError
from test_chat import REPORT, Script, do, plan, titles


class Seeing(Script):
    """Script that also remembers the pictures it got."""

    def __init__(self, *replies, blind=""):
        super().__init__(*replies)
        self.blind, self.images = blind, []

    def complete(self, system, user, max_tokens, schema=None, images=()):
        self.images.append(len(images))
        if images and self.replies and isinstance(self.replies[0], Exception):
            raise self.replies.pop(0)
        return super().complete(system, user, max_tokens, schema)


@pytest.fixture
def shelf():
    s = Shelf()
    yield s
    s.close()


@pytest.fixture
def logo(tmp_path):
    im = Image.new("RGBA", (400, 200), (0, 0, 0, 0))
    ImageDraw.Draw(im).ellipse((20, 20, 380, 180), fill=(31, 78, 121, 255))
    ImageDraw.Draw(im).rectangle((150, 80, 250, 120), fill=(242, 169, 0, 255))
    im.save(tmp_path / "logo.png")
    return tmp_path / "logo.png"


@pytest.fixture
def book(tmp_path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Costs"
    for row in (["Costs of the ferry line"], ["Item", "Share"], ["Fuel", 0.42], ["Wages", 0.38], ["Repairs", 0.2]):
        ws.append(row)
    for cell in ws["B"][2:]:
        cell.number_format = "0%"
    more = wb.create_sheet("Notes")
    more.append(["The harbour fee rises to 310 euros in 2027 for every ship."])
    wb.create_sheet("Secret").sheet_state = "hidden"
    wb.save(tmp_path / "costs.xlsx")
    return tmp_path / "costs.xlsx"


@pytest.fixture
def talk(tmp_path):
    def run(request, files, *actions, more=(), version=None, blind="", llm=None, new=None):
        version = version or Version(plan(), "tide")
        layout = build_pptx(version.plan, version.style, tmp_path / "a.pptx", version.design, version.follow, version.formats)["parts"]
        llm = llm or Seeing({"actions": list(actions)}, *more, blind=blind)
        out = Editor(Material.of(REPORT), version, layout, llm, files=files, new=tuple(files) if new is None else new).run(request)
        if out.version:
            out.info = build_pptx(out.version.plan, out.version.style, tmp_path / "b.pptx", out.version.design, out.version.follow, out.version.formats)
        out.llm = llm
        return out
    return run


def test_excel_and_csv(book, tmp_path):
    doc = read_document(book, ".xlsx", tmp_path)
    assert [(b.kind, b.text) for b in doc.blocks if b.kind != "table" and b.role != "calculated"] == [
        ("heading", "Costs"), ("heading", "Costs of the ferry line"), ("paragraph", "Table 1. Costs of the ferry line"), ("heading", "Notes"),
        ("paragraph", "The harbour fee rises to 310 euros in 2027 for every ship.")]
    assert next(b for b in doc.blocks if b.kind == "table").rows == [["Item", "Share"], ["Fuel", "42%"], ["Wages", "38%"], ["Repairs", "20%"]]
    (tmp_path / "a.csv").write_text("Year;Passengers\n2023;11,2\n2024;11,9\n2025;12,4\n", "utf-8")
    assert read_document(tmp_path / "a.csv", ".csv", tmp_path).blocks[-1].rows[1] == ["2023", "11,2"]
    (tmp_path / "cells.csv").write_text("Port\tShips\nRiga\t12\nTallinn\t9\n", "utf-8")          # cells copied in Excel
    assert read_document(tmp_path / "cells.csv", ".csv", tmp_path).blocks[-1].rows == [["Port", "Ships"], ["Riga", "12"], ["Tallinn", "9"]]
    (tmp_path / "b.xlsx").write_bytes(b"PK\x03\x04 broken")
    with pytest.raises(UserError):
        read_document(tmp_path / "b.xlsx", ".xlsx", tmp_path)


def test_shelf_reads_files_where_they_are(shelf, logo, book, tmp_path):
    a = shelf.add(logo)
    assert a.path == logo.resolve() and a.kind == "image" and not a.copied and a.public()["path"] == str(logo.resolve()) and shelf.add(logo) is a
    w, h, colors = a.facts()
    assert (w, h) == (400, 200) and colors[0] == "#1F4E79" and "#F2A900" in colors
    b = shelf.add(book)
    first = b.read()
    assert b.read() is first
    wb = openpyxl.load_workbook(book)
    wb["Costs"]["A3"] = "Diesel"
    wb.save(book)
    os.utime(book, (time.time() + 5, time.time() + 5))
    assert "Diesel" in b.read().doc.plain_text()                            # a file that was changed is read again
    book.unlink()
    with pytest.raises(UserError, match="not at its place"):
        b.read()
    for name, why in (("old.xls", "Save it as .xlsx"), ("run.exe", "cannot read"), ("no.png", "cannot be read")):
        (tmp_path / name).write_bytes(b"x")
        with pytest.raises(UserError, match=why):
            shelf.add(tmp_path / name)
    with pytest.raises(UserError, match="folder"):
        shelf.add(tmp_path)


def test_things_without_a_path_get_a_temporary_copy(shelf, logo):
    a = shelf.keep("..\\..\\evil/../image.png", logo.read_bytes())
    assert a.copied and a.public()["path"] == "" and a.name == "image.png" and a.path.is_relative_to(shelf.folder.resolve())
    folder = shelf.folder
    shelf.close()
    assert not folder.exists() and logo.exists()


def test_paths_in_text(logo, tmp_path, monkeypatch):
    assert paths_in(f'"{logo}"\n{tmp_path / "gone.png"}\nsome words') == [logo] and paths_in(logo.as_uri()) == [logo] and paths_in("make it /blue/") == []
    if os.name != "nt":                                         # the same with the paths of this system
        monkeypatch.setattr(attach, "_INLINE", __import__("re").compile(attach._INLINE.pattern.replace(r"(?:[A-Za-z]:[\\/]|\\\\)", "/"), attach._INLINE.flags))
    text, files = named_in(f'Put "{logo}" on slide 3 and {logo} on 4, not {tmp_path}/none.png')
    assert text == f"Put logo.png on slide 3 and logo.png on 4, not {tmp_path}/none.png" and {f.name for f in files} == {"logo.png"}


def test_model_hears_about_the_files(talk, shelf, logo, book):
    out = talk("x", {"f1": shelf.add(logo), "f2": shelf.add(book)}, do("cannot", why="no"), blind="no eyes", new=("f2",))
    asked, schema = out.llm.asked[0]
    assert "f1 logo.png: picture, 400 x 200, colors #1F4E79" in asked and "f2 costs.xlsx (attached with this request): spreadsheet" in asked and "f2.t1 table: Costs" in asked
    kinds = {k["properties"]["do"]["const"]: k["properties"] for k in schema["properties"]["actions"]["items"]["oneOf"]}
    assert {"f1", "f2.t1", "t1"} <= set(kinds["show"]["what"]["enum"]) and kinds["add"]["from"]["enum"] == ["report", "f1", "f2"] and kinds["logo"]["file"]["enum"] == ["none", "f1"]
    assert "style" not in kinds and out.llm.images == [0]
    plain = talk("x", {}, do("cannot", why="no")).llm.asked[0]
    assert "ATTACHED" not in plain[0] and "from" not in json.dumps(plain[1])


def test_pictures_and_tables_from_files_on_slides(talk, shelf, logo, book):
    files = {"f1": shelf.add(logo), "f2": shelf.add(book)}
    out = talk("put it on 3", files, do("show", slide="3", what="f1"), do("new", title="Costs", lines=[], after="3", show="f2.t1"))
    secs = out.version.plan.sections
    assert secs[1].picture.kind == "image" and secs[1].picture.image == logo.read_bytes() and secs[1].sources[0]["file"] == "logo.png"
    assert [s.title for s in secs] == ["More passengers", "Electric ferries", "Costs", "Staff"] and secs[2].picture.chart["type"] == "pie" and secs[2].picture.chart["categories"] == ["Fuel", "Wages", "Repairs"]
    assert out.done == ['Slide 3 shows "logo.png"', "New slide: Costs"] and not out.failed


def test_facts_from_a_file_need_a_quote_from_that_file(talk, shelf, book):
    good = {"text": "The harbour fee rises to 310 euros in 2027", "quote": "The harbour fee rises to 310 euros in 2027 for every ship."}
    wrong = {"text": "The company employs 312 people", "quote": "The company employs 312 people."}                       # true, but in the report
    out = talk("add", {"f1": shelf.add(book)}, do("add", about="fees", slide="new", after="4", lines="3", **{"from": "f1"}), more=[{"points": [good, wrong], "title": "Fees rise"}])
    sec = out.version.plan.sections[-1]
    assert [i.text for i in sec.items] == ["The harbour fee rises to 310 euros in 2027"] and sec.sources[0]["file"] == "costs.xlsx" and "costs.xlsx did not support it" in out.failed[0]
    out = talk("what is the fee?", {"f1": shelf.add(book)}, do("answer", question="fee", **{"from": "f1"}), more=[{"found": "yes", "answer": "310 euros", "quote": good["quote"]}])
    assert out.answer == "310 euros" and out.file == "costs.xlsx" and out.version is None


def test_model_with_eyes(talk, shelf, logo):
    f = {"f1": shelf.add(logo)}
    out = talk("what is this?", f, do("answer", question="x", **{"from": "f1"}), more=[{"found": "yes", "answer": "A blue oval with a yellow box"}])
    assert out.answer.startswith("A blue oval") and out.llm.images == [1, 1]
    out = talk("make a slide of it", f, do("add", about="logo", slide="new", after="2", lines="2", **{"from": "f1"}), more=[{"found": "yes", "points": ["Sales grew to 77 million."], "title": "Sales"}])
    assert out.version.plan.sections[1].items[0].text == "Sales grew to 77 million" and "Compare them with it" in out.failed[0]
    out = talk("title from the picture", f, do("text", slide="2", line="title", text="Growth of 77%"))
    assert titles(out)[0] == "Growth of 77%" and "Compare" in out.failed[0]                    # the model saw it, so the number may be there
    out = talk("title from the picture", f, do("text", slide="2", line="title", text="Growth of 77%"), blind="x")
    assert out.version is None and "not in the report" in out.failed[0]


def test_model_without_eyes_still_does_the_rest(talk, shelf, logo):
    f = {"f1": shelf.add(logo)}
    out = talk("what is this?", f, do("answer", question="x", **{"from": "f1"}), blind="Run let-ai-see-pictures.bat once.")
    assert out.failed == ["Run let-ai-see-pictures.bat once."] and out.llm.images == [0]
    llm = Seeing(LLMError("This model takes no images"), {"actions": [do("show", slide="3", what="f1")]})
    out = talk("put it on 3", f, llm=llm)
    assert out.done and llm.images == [1, 0] and llm.blind == "This model takes no images"


def test_look_of_an_attached_deck(talk, shelf, tmp_path):
    build_pptx(plan(), None, tmp_path / "example.pptx", "ember")
    a = shelf.add(tmp_path / "example.pptx")
    out = talk("same look", {"f1": a}, do("style", file="f1"))
    assert out.version.style == a.path and out.version.style_key == a.key and out.done == ["Look of example.pptx"]


def test_logo_finds_a_free_corner(talk, shelf, logo, tmp_path):
    f = {"f1": shelf.add(logo)}
    for design in ("tide", "ember", "ledger", "signal", "blocks"):
        out = talk("logo", f, do("logo", file="f1"), version=Version(plan(), design))
        slides = Presentation(tmp_path / "b.pptx").slides
        places = {(p.left, p.top) for s in slides for p in s.shapes if p.name == "Logo"}
        assert len(places) == 1 and sum(p.name == "Logo" for s in slides for p in s.shapes) == len(slides) - sum(w.count(",") + 1 for w in out.info["warnings"] if "corner" in w)
    out = talk("away", {}, do("logo", file="none"), version=out.version)
    assert out.version.plan.logo is None and not any(p.name == "Logo" for s in Presentation(tmp_path / "b.pptx").slides for p in s.shapes)


def test_no_logo_over_something_else(logo, tmp_path):
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[6])
    for x, y in ((0, 0), (0.75, 0), (0, 0.8), (0.75, 0.8)):
        s.shapes.add_picture(str(logo), int(x * prs.slide_width), int(y * prs.slide_height), int(0.25 * prs.slide_width), int(0.2 * prs.slide_height))
    prs.slides.add_slide(prs.slide_layouts[6])
    assert add_logo(prs, logo.read_bytes()) == [1] and len(s.shapes) == 4 and len(prs.slides[1].shapes) == 1


def test_main_colors_of_a_photo_like_picture():
    im = Image.new("RGB", (100, 100), "white")
    im.paste((200, 30, 40), (0, 0, 30, 30))
    assert main_colors(im)[0] == "#C81E28" and main_colors(Image.new("RGB", (9, 9), "white")) == ["#FFFFFF"]
    out = io.BytesIO()
    im.save(out, "PNG")


def test_file_that_disappears_is_reported(talk, shelf, book):
    a = shelf.add(book)
    book.unlink()
    out = talk("make titles red", {"f1": a}, do("format", slides=["all"], part="title", set="color", value="dark red"))
    assert "not at its place" in out.failed[0] and out.version.formats["all"]["title"].color == "8B0000"
