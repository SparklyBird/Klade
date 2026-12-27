"""Own main color, versions of a slide, swapping pictures and charts, sharp pictures for the whole screen."""
import io
import json
import time

import pytest
from PIL import Image
from pptx import Presentation

from app import jobs
from app.chat import Editor, Refused, Version
from app.models import Formats, JobOptions
from app.render import designs
from app.render.colors import _to_lch, contrast
from app.render.plan import FORMS, Item, Plan, Section
from app.render.pptx_builder import build_pptx
from test_api import Editing, wait
from test_changes import client, made, png      # noqa: F401 - fixtures


def section(n=4, beside=None, form=""):
    lines = ["Sales grew by 12% to 48 million euros", "Three shops opened in Riga", "Costs fell by 4%", "Staff grew to 210 people", "Orders doubled", "Returns stayed at 3%"]
    return Section("How the year went", 1, [Item("bullet", t) for t in lines[:n]], picture=beside, form=form)


def chart():
    return Item("chart", "Sales", chart={"type": "bar", "title": "Sales", "categories": ["2023", "2024", "2025"], "series": [{"name": "Sales", "values": [30.0, 41.0, 48.0]}]})


# ── main color ──────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("name", list(designs.DESIGNS))
def test_every_design_takes_every_color(name):
    for color in ("1F5FBF", "F2B705", "FFFF00", "FFFFFF", "000000", "808080", "C62828", "E8D5F0"):
        for variant in range(len(designs.DESIGNS[name][2])):
            deep, paper, first, *others = designs.palette(name, variant, color)
            assert contrast(first, paper) >= (4.5 if name in ("signal", "blocks") else 3.55), (name, color)
            assert all(len(c) == 6 for c in (deep, paper, *others))
    same = designs.palette(name, 0, "1F5FBF")[2]
    assert abs(_to_lch(same)[2] - _to_lch("1F5FBF")[2]) < 0.1                       # still that blue
    assert list(designs.palette(name)) == list(designs.DESIGNS[name][2][0])


def test_design_with_a_color_in_its_name():
    assert designs.split("tide#1f4e79") == ("tide", "1F4E79") and designs.split("#1F4E79") == ("", "1F4E79") and designs.split("nope#12") == ("", "")
    assert designs.choose("#1F4E79", "calm", "seed")[:2] == designs.choose("", "calm", "seed")[:2]
    assert JobOptions(design="tide#1F4E79").design == "tide#1F4E79"
    for wrong in ("tide#12", "tide#GGGGGG", "tide'#123456", "#"):
        with pytest.raises(ValueError):
            JobOptions(design=wrong)


def test_color_through_the_server_and_the_chat(client, made):      # noqa: F811
    jid = made["id"]
    r = client.post(f"/api/jobs/{jid}/look", data={"design": "ledger#C2185B"})
    assert r.status_code == 200 and r.json()["look"]["design"] == "ledger#C2185B"
    prs = Presentation(io.BytesIO(client.get(f"/api/jobs/{jid}/download").content))
    theme = next(rel.target_part.blob for rel in prs.slide_master.part.rels.values() if rel.reltype.endswith("/theme"))
    assert b"C2185B" in theme.upper()
    assert client.post(f"/api/jobs/{jid}/look", data={"design": "ledger#zzz"}).status_code == 422
    plain, own = client.get("/api/designs").json(), client.get("/api/designs?color=C2185B").json()
    assert [d["id"] for d in plain] == [d["id"] for d in own] and plain[0]["colors"] != own[0]["colors"]
    assert client.get("/api/designs?color=red").status_code == 422

    def ask(*actions):
        Editing.actions = list(actions)
        assert client.post(f"/api/jobs/{jid}/chat", json={"text": "please"}).status_code == 200
        end = time.time() + 20
        while (j := client.get(f"/api/jobs/{jid}").json())["chatting"] and time.time() < end:
            time.sleep(0.02)
        return j
    assert ask({"do": "color", "value": "dark green"})["look"]["design"].startswith("ledger#")
    assert ask({"do": "design", "name": "ember"})["look"]["design"].startswith("ember#")            # the color stays with another design
    assert ask({"do": "color", "value": "default"})["look"]["design"] == "ember"


# ── arrangements ────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("style", [None, "example"])
def test_every_arrangement_can_be_built_and_read_back(style, template_pptx, tmp_path):
    prints = {}
    for beside in (None, chart()):
        for form in ("", *FORMS):
            plan = Plan("Year", sections=[section(beside=beside, form=form)])
            info = build_pptx(plan, template_pptx if style else None, tmp_path / "a.pptx", "" if style else "tide", "", Formats())
            slide = Presentation(str(tmp_path / "a.pptx")).slides[1]
            text = " ".join(s.text_frame.text for s in slide.shapes if s.has_text_frame).replace("\n", " ")
            for word in ("Riga", "210", "Costs"):
                assert word in text, (form, beside is not None)
            assert (info["parts"][1].get("visual") is not None) == (beside is not None)
            prints[beside is not None, form] = info["prints"][1]
    assert len({p for (b, _), p in prints.items() if not b}) >= 4 and len({p for (b, _), p in prints.items() if b}) >= 3


def test_the_window_learns_where_the_chart_stands(tmp_path):
    info = build_pptx(Plan("Year", sections=[section(beside=chart()), section(beside=chart(), form="left")]), None, tmp_path / "a.pptx", "tide", "", Formats())
    right, left = (p["visual"] for p in info["parts"][1:3])
    assert right["kind"] == "chart" and right["type"] == "bar" and right["at"] == 0 and right["box"][0] > 40 > left["box"][0]
    assert all(0 <= v <= 100 for v in right["box"])


def test_swapping_resets_an_arrangement_that_no_longer_fits():
    v = Version(Plan("Year", sections=[section(form="cards")]), "tide")
    layout = [{"key": "cover", "parts": []}, {"key": "0", "parts": []}]
    editor = Editor(None, v, layout, None, by_hand=True)
    with pytest.raises(Refused):
        editor.carry_out([{"do": "arrange", "slide": 2, "as": "left"}])
    v.plan.sections[0] = section(beside=chart(), form="left")
    out = Editor(None, v, layout, None, by_hand=True).carry_out([{"do": "show", "slide": 2, "what": "pie"}])
    assert out.version.plan.sections[0].form == "left" and out.version.plan.sections[0].picture.chart["type"] == "pie"
    out = Editor(None, out.version, layout, None, by_hand=True).carry_out([{"do": "show", "slide": 2, "what": "none"}])
    assert out.version.plan.sections[0].form == "" and out.version.plan.sections[0].picture is None
    assert v.plan.sections[0].picture is not None                                                    # the old version is untouched


# ── versions, visuals and sharp pictures in the window ──────────────────────────────────────────
def draws(monkeypatch):
    """Every slide gets a small picture."""
    def draw(deck, out, only=None, wide=0):
        out.mkdir(parents=True, exist_ok=True)
        numbers = only or range(1, len(Presentation(str(deck)).slides) + 1)
        for n in numbers:
            (out / f"slide{n}.png").write_bytes(png(size=(max(4, wide // 100), 9)))
        return [out / f"slide{n}.png" for n in numbers]
    monkeypatch.setattr(jobs, "draw_slides", draw)
    monkeypatch.setattr(jobs, "draw_each", lambda wanted, out: [])


def until(client, url, done):      # noqa: F811
    end = time.time() + 30
    while not done(r := client.get(url).json()) and time.time() < end:
        time.sleep(0.03)
    return r


def test_versions_of_a_slide(client, monkeypatch, made):      # noqa: F811
    draws(monkeypatch)
    jid, url = made["id"], f"/api/jobs/{made['id']}/versions"
    assert client.get(url).json()["status"] == "none"
    assert client.post(url, json={"slide": 1, "kind": "layout"}).status_code == 400                   # the cover
    assert client.post(url, json={"slide": 99, "kind": "layout"}).status_code == 404
    first = client.post(url, json={"slide": 2, "kind": "layout"}).json()
    assert first["slide"] == 2 and first["id"]
    r = until(client, url, lambda r: r["status"] == "ready")
    assert len(r["items"]) >= 2 and {i["kind"] for i in r["items"]} == {"layout"} and len({i["print"] for i in r["items"]}) == len(r["items"]) and r["error"] == ""
    assert client.get(f"{url}/0/picture").headers["content-type"] == "image/png" and client.get(f"{url}/50/picture").status_code == 404
    # the model writes others, the arrangements stay in the list
    monkeypatch.setattr(jobs, "build_llm", lambda cfg: Rewording())
    client.post(url, json={"slide": 2, "kind": "words"})
    more = until(client, url, lambda r: r["status"] == "ready")
    assert len(more["items"]) > len(r["items"]) and more["items"][-1]["kind"] == "words" and more["kinds"] == ["layout", "words"]
    before = client.get(f"/api/jobs/{jid}").json()
    taken = client.post(f"{url}/{len(more['items']) - 1}").json()
    assert taken["undo"] == before["undo"] + 1 and taken["words"][1]["lines"] != before["words"][1]["lines"]
    assert client.get(url).json()["status"] == "none" and client.post(f"{url}/0").status_code == 400  # they belong to the old slides
    assert client.post(f"/api/jobs/{jid}/undo").json()["words"] == before["words"]


class Rewording(Editing):
    def complete_json(self, system, user, max_tokens=4096, schema=None, images=()):
        if not system.startswith("You change the wording"):
            return super().complete_json(system, user, max_tokens, schema)
        lines = [t.split(". ", 1)[1] for t in user.splitlines() if t[:1].isdigit() and ". " in t]
        return {"title": "Results", "lines": [f"In short: {t}" for t in lines][:schema["properties"]["lines"]["maxItems"]]}


def test_versions_stop_when_the_slide_changes(client, monkeypatch, made):      # noqa: F811
    draws(monkeypatch)
    jid, url = made["id"], f"/api/jobs/{made['id']}/versions"
    client.post(url, json={"slide": 2, "kind": "layout"})
    client.post(f"/api/jobs/{jid}/edit", json={"do": "text", "slide": 2, "line": "title", "text": "Changed"})
    assert client.get(url).json()["items"] == []
    jobs.manager.painter.submit(lambda: None).result()
    assert client.get(url).json()["status"] == "none"


def test_visuals_to_choose_from(client, monkeypatch, made):      # noqa: F811
    draws(monkeypatch)
    jid = made["id"]
    found = client.get(f"/api/jobs/{jid}/visuals").json()
    assert found and {"id", "kind", "name", "on"} <= set(found[0]) and all(v["kind"] in ("image", "chart", "table") for v in found)
    n = next(i for i, w in enumerate(made["words"], 1) if w["key"] != "cover" and not any(i in v["on"] for v in found))
    r = client.post(f"/api/jobs/{jid}/edit", json={"do": "show", "slide": n, "what": found[0]["id"]})
    assert r.status_code == 200, r.text
    assert n in client.get(f"/api/jobs/{jid}/visuals").json()[0]["on"]
    assert client.post(f"/api/jobs/{jid}/edit", json={"do": "show", "slide": n, "what": "none"}).status_code == 200
    assert client.post(f"/api/jobs/{jid}/edit", json={"do": "show", "slide": n, "what": "none"}).status_code == 400
    assert client.post(f"/api/jobs/{jid}/edit", json={"do": "show", "slide": n, "what": "t99"}).status_code == 400
    assert client.get(f"/api/jobs/{jid}/visuals/{found[0]['id']}/picture").status_code == (200 if found[0]["kind"] == "image" else 404)
    assert client.post(f"/api/jobs/{jid}/edit", json={"do": "arrange", "slide": n, "as": "rows"}).status_code == 200


def test_sharp_pictures_for_the_whole_screen(client, monkeypatch, made):      # noqa: F811
    draws(monkeypatch)
    jid = made["id"]
    client.post(f"/api/jobs/{jid}/look", data={"design": "tide"})
    until(client, f"/api/jobs/{jid}", lambda j: j["preview"] == "ready")

    def width(full):
        return Image.open(io.BytesIO(client.get(f"/api/jobs/{jid}/slides/2{full}").content)).width
    assert width("?full=true") == width("")                                                          # nothing better there yet
    client.post(f"/api/jobs/{jid}/present")
    jobs.manager.painter.submit(lambda: None).result()
    assert client.post(f"/api/jobs/{jid}/present").json() == {"ready": True} and width("?full=true") == 25 > width("")
    client.post(f"/api/jobs/{jid}/look", data={"design": "ember"})
    assert client.post(f"/api/jobs/{jid}/present").json() == {"ready": False}                        # other slides, other pictures
