"""Stamps, a signature, page numbers and a watermark on the pages of PDFs, scans and photos. They lie on top, nothing on a page is changed.
Klade looks for a free place on the page, and the user can pull everything somewhere else. The picture of the signature stays on this computer."""
import datetime
import io
import json
import math
import re
import zipfile
from pathlib import Path

from PIL import Image, ImageChops, ImageFilter, ImageOps

from .. import config, pdf
from ..calc import rates
from ..convert import paper
from ..ocr import PICTURES
from ..util import UserError, file_name, swap
from . import firm
from .base import WORD, Desk, Made, line
from .pages import _paper
from .talk import Do, Talk, numbered
from .words import STAMP

PRINTS = {".docx", ".pptx", ".xlsx", ".xlsm"}
EXTS = {".pdf"} | PRINTS | PICTURES
MOST, WIDE = 1000, 1200
KINDS = ("copy", "paid", "received", "approved", "booked", "own")
COLORS = {"blue": "1F3FA8", "red": "B3261E", "green": "1F7A3D", "black": "1A1A1A"}
PLACES = ("bottom", "right", "top")
WHO = ("name", "job", "city")
PARTS = ("stamp", "sign", "water", "numbers")
_SEEN = 40                                          # dots per inch are enough to see where nothing stands


# ── what is remembered on this computer ──────────────────────────────────────────────────────────
def _store() -> Path:
    return config.HOME / "stamp.json"


def signature() -> Path:
    return config.HOME / "signature.png"


def _kept() -> dict:
    try:
        d = json.loads(_store().read_text("utf-8"))
    except (OSError, ValueError):
        d = None
    d = d if isinstance(d, dict) else {}
    if d.get("kind") == "own" and not str(d.get("own") or "").strip():                      # nothing was written, so there is nothing to begin with
        d["kind"] = "copy"
    return {**{k: line(d[k], 80) if isinstance(d.get(k), str) else "" for k in WHO}, **{k: d[k] if isinstance(d.get(k), str) and d[k] in known else usual for k, known, usual in (("kind", KINDS, "copy"), ("color", COLORS, "blue"), ("lang", STAMP, ""))},
             "own": d["own"][:400] if isinstance(d.get("own"), str) else ""}


def _keep(state: dict, window: str):
    new = {**state["who"], "kind": state["stamp"]["kind"], "color": state["stamp"]["color"], "lang": "" if state["lang"] == window else state["lang"], "own": state["stamp"]["text"] if state["stamp"]["kind"] == "own" else _kept()["own"]}
    if new != _kept():
        config.HOME.mkdir(parents=True, exist_ok=True)
        (file := _store().with_suffix(".new")).write_text(json.dumps(new, ensure_ascii=False, indent=1), "utf-8")
        swap(file, _store())


def keep_signature(data: bytes) -> tuple:
    """A photo or scan of a signature on paper becomes the ink alone, without the paper. Returns its size."""
    try:
        with Image.open(io.BytesIO(data)) as file:
            im = ImageOps.exif_transpose(file).convert("RGBA")
    except Exception as e:  # noqa: BLE001 - damaged pictures raise many different things
        raise UserError("This picture cannot be opened.") from e
    im.thumbnail((2400, 2400))
    clear = im.getchannel("A")
    if clear.getextrema()[0] > 200:                             # paper behind it: what is darker than the paper around is ink
        flat = Image.alpha_composite(Image.new("RGBA", im.size, "white"), im).convert("RGB")
        dark = min(flat.split(), key=lambda b: sum(i * n for i, n in enumerate(b.histogram())))         # blue ink is darkest in red
        size = max(15, min(im.size) // 12 | 1)
        small = dark.resize((max(1, im.width // 4), max(1, im.height // 4)))
        ground = small.filter(ImageFilter.MaxFilter(max(3, size // 4 | 1))).filter(ImageFilter.GaussianBlur(size / 4)).resize(im.size)
        ink = ImageChops.subtract(ground, dark)
        top = max(40, _share(ink, 0.998))
        clear = ink.point(lambda v: 0 if v < 0.22 * top else min(255, round((v - 0.22 * top) / (0.45 * top) * 255)))
        im = flat.convert("RGBA")
        im.putalpha(clear)
    box = clear.point(lambda v: 255 if v > 90 else 0).filter(ImageFilter.MedianFilter(3)).getbbox()
    if not box or box[2] - box[0] < 12 or box[3] - box[1] < 6:
        raise UserError("There is no signature in this picture. Write it on white paper with a dark pen and take the photo from close by.")
    im = im.crop((max(0, box[0] - 6), max(0, box[1] - 6), min(im.width, box[2] + 6), min(im.height, box[3] + 6)))
    im.thumbnail((WIDE, WIDE))
    config.HOME.mkdir(parents=True, exist_ok=True)
    im.save(new := signature().with_suffix(".new"), "PNG")
    swap(new, signature())
    return im.size


def _share(im, share: float) -> int:
    """The value that this share of all dots does not reach"""
    counts, left = im.histogram(), share * im.width * im.height
    for v, n in enumerate(counts):
        left -= n
        if left <= 0:
            return v
    return 255


# ── the pages ────────────────────────────────────────────────────────────────────────────────────
def _sources(desk: Desk) -> list:
    """[path of a PDF] for each file"""
    if "sources" in desk.cache:
        return desk.cache["sources"]
    out = []
    for i, (path, ext, name) in enumerate(desk.files):
        desk.say(0.8 * i / len(desk.files), f"Reading {name}")
        if ext in PICTURES:
            with pdf.Pdf() as whole:
                for data in _paper(path):
                    with pdf.open(data) as one:
                        whole.add(one)
                whole.save(own := desk.folder / f"plain{i}.pdf")
        elif ext in PRINTS:
            own = desk.printed(path, ext)
            if own is None:
                raise UserError(f"Klade needs Word or LibreOffice to turn {name} into pages. Save it as a PDF first.")
        else:
            own = path
        try:
            with pdf.open(own) as doc:
                if not len(doc):
                    raise ValueError("no pages")
        except pdf.Locked:
            raise UserError(f"{name} is locked with a password. Open it, save a copy without one, and use that.") from None
        except Exception as e:  # noqa: BLE001 - damaged files raise many different things
            raise UserError(f"{name} cannot be opened as a PDF.") from e
        out.append(own)
    desk.cache["sources"] = out
    return out


def _which(pages: str, count: int) -> list:
    """all | first | last | "1-3, 5" -> numbers from 0"""
    return list(range(count)) if pages == "all" else [0] if pages == "first" else [count - 1] if pages == "last" else numbered(pages, count)


def read(desk: Desk) -> dict:
    files = []
    for path in _sources(desk):
        with pdf.open(path) as doc:
            files.append({"pages": len(doc), "signed": doc.signed()})
    if sum(f["pages"] for f in files) > MOST:
        raise UserError(f"These files have more than {MOST} pages together.")
    old = _kept()
    state = {"files": files, "lang": old["lang"] or desk.lang, "who": {k: old[k] for k in WHO}, "firm": firm.kept(), "day": rates.today().isoformat(),
             "stamp": {"on": True, "kind": old["kind"], "text": old["own"] if old["kind"] == "own" else "", "color": old["color"], "frame": True, "size": 1.0, "turn": 0, "pages": "last", "at": None},
             "sign": {"on": False, "size": 1.0, "pages": "last", "at": None}, "water": {"on": False, "text": "", "pages": "all"}, "numbers": {"on": False, "place": "bottom", "style": "1", "first": 1}}
    wish = desk.options.request.lower()
    for part, look in (("water", r"watermark|ūdenszīm|водян"), ("numbers", r"page numbers?|numur[eē]|лапу numur|нумер|номера страниц"), ("sign", r"\bsign|parakst|подпи")):
        if re.search(look, wish):
            state[part]["on"] = part != "sign" or signature().is_file()
    for kind in KINDS[:-1]:
        if any(re.search(rf"(?<!\w){re.escape(STAMP[x]['kinds'][kind].lower()[:6])}", wish) for x in STAMP):
            state["stamp"] = {**state["stamp"], "kind": kind, "text": ""}
            break
    else:
        if wish.strip() and any(state[p]["on"] for p in PARTS[1:]) and not re.search(r"stamp|zīmog|штамп|печат", wish):
            state["stamp"]["on"] = False
    return state


# ── what is put on them ──────────────────────────────────────────────────────────────────────────
def words(state: dict) -> str:
    """The text of the stamp, as the user wrote it or as such stamps are written"""
    s, w = state["stamp"], STAMP[state["lang"]]
    if s["text"].strip() or s["kind"] == "own":
        return s["text"].strip()
    who, y = state["who"], datetime.date.fromisoformat(state["day"])
    day, rule = w["day"].format(d=y.day, m=w["months"][y.month - 1], y=y.year), "_" * 16
    head, own = w["kinds"][s["kind"]], state["firm"]["name"]
    if s["kind"] in ("copy", "approved"):                       # what the rules for documents ask for: who, as what, signature, name, place and day
        return "\n".join(x for x in (head, own, who["job"], f"{rule} {who['name']}".strip(), w["at"].format(x=who["city"], day=day) if who["city"] else day) if x)
    if s["kind"] == "booked":
        return "\n".join((head, day, w["booked"]))
    return "\n".join(x for x in (head, own, day, w["number"] if s["kind"] == "received" else "") if x)


def _stamp(text: str, color: str, frame: bool, size: float, turn: int, signed: bool = True) -> tuple:
    """(PDF of one page that is the stamp alone, where the line for the signature is, counted from its middle)"""
    from reportlab.lib.colors import HexColor
    from reportlab.pdfbase.pdfmetrics import stringWidth
    from reportlab.pdfgen import canvas
    rows = [" ".join(x.split()) for x in text.splitlines()][:12]
    plain, bold = paper._font("Arial", False), paper._font("Arial", True)
    fonts = [(bold, 13 * size) if i == 0 else (plain, 8.5 * size) for i in range(len(rows))]
    pad = 8 * size
    wide = max([stringWidth(r, f, s) for r, (f, s) in zip(rows, fonts)] + [40 * size]) + 2 * pad
    rule = next((i for i, r in enumerate(rows) if signed and i and re.search(r"_{6,}", r)), -1)        # here somebody signs, that needs room
    high = sum(s * 1.32 for _, s in fonts) + 2 * pad - 2 * size + 13 * size * (rule > 0)
    a = math.radians(turn)
    whole = abs(wide * math.cos(a)) + abs(high * math.sin(a)) + 3, abs(wide * math.sin(a)) + abs(high * math.cos(a)) + 3
    out = io.BytesIO()
    c = canvas.Canvas(out, pagesize=whole)
    c.translate(whole[0] / 2, whole[1] / 2)
    c.rotate(turn)
    c.setFillColor(HexColor(f"#{COLORS[color]}"))
    c.setStrokeColor(HexColor(f"#{COLORS[color]}"))
    if frame:
        c.setLineWidth(1.4 * size)
        c.roundRect(-wide / 2, -high / 2, wide, high, 4 * size)
    y, spot = high / 2 - pad, None
    for i, (row, (f, s)) in enumerate(zip(rows, fonts)):
        y -= (s * 1.02 if i == 0 else s) + 13 * size * (i == rule)
        c.setFont(f, s)
        x = -stringWidth(row, f, s) / 2
        c.drawString(x, y, row)
        if i == rule:
            m = re.search(r"_{6,}", row)
            u, v = x + stringWidth(row[:m.start()], f, s) + stringWidth(m[0], f, s) / 2, y + 11 * size
            spot = u * math.cos(a) - v * math.sin(a), -(u * math.sin(a) + v * math.cos(a))
        y -= s * 0.32
    c.showPage()
    c.save()
    return out.getvalue(), spot


def _ink(size: float) -> bytes:
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas
    with Image.open(signature()) as file:
        im = file.convert("RGBA")
    k = min(100 * size / im.width, 40 * size / im.height)
    out = io.BytesIO()
    c = canvas.Canvas(out, pagesize=(im.width * k, im.height * k))
    c.drawImage(ImageReader(im), 0, 0, im.width * k, im.height * k, mask="auto")
    c.showPage()
    c.save()
    return out.getvalue()


def _water(text: str) -> bytes:
    """Large pale words from corner to corner of a square, 600 points wide"""
    from reportlab.pdfbase.pdfmetrics import stringWidth
    from reportlab.pdfgen import canvas
    font = paper._font("Arial", True)
    size = min(150, 680 / max(1, stringWidth(text, font, 1)))
    out = io.BytesIO()
    c = canvas.Canvas(out, pagesize=(600, 600))
    c.translate(300, 300)
    c.rotate(45)
    c.setFillColorRGB(0.35, 0.4, 0.47, alpha=0.2)
    c.setFont(font, size)
    c.drawCentredString(0, -size * 0.35, text)
    c.showPage()
    c.save()
    return out.getvalue()


def _dark(desk: Desk, file: int, page) -> Image.Image:
    """Where something stands on a page: white"""
    seen = desk.cache.setdefault("dark", {})
    if (file, page.number) not in seen:
        gray = page.draw(dpi=_SEEN).convert("L")
        paper_ = _share(gray, 0.6)                              # a scan is not white
        seen[file, page.number] = gray.point(lambda v: 255 if v < min(paper_, 250) - 28 else 0)
    return seen[file, page.number]


def _covers(dark: Image.Image, box: tuple) -> float:
    k = _SEEN / 72
    part = dark.crop(tuple(round(v * k) for v in box))
    return part.histogram()[255] / max(1, part.width * part.height)


def _free(desk: Desk, file: int, page, wide: float, high: float, taken=None) -> tuple:
    """The middle of a free place on a page, as shares of its width and height. From the bottom upwards, the right side first.
    taken: where something was put already, (x0, y0, x1, y1) as shares"""
    dark, r, best = _dark(desk, file, page), page.rect, (9.0, (0.5, 0.5))
    edge = 28
    if wide + 2 * edge > r.width or high + 2 * edge > r.height:
        return 0.5, 0.5
    for row in range(24):
        y = r.height - edge - high - row * (r.height - 2 * edge - high) / 23
        for side, x in enumerate((r.width - edge - wide, edge, (r.width - wide) / 2)):
            much = _covers(dark, (x - 4, y - 4, x + wide + 4, y + high + 4))
            if taken and x < taken[2] * r.width and x + wide > taken[0] * r.width and y < taken[3] * r.height and y + high > taken[1] * r.height:
                much += 1
            if much < 0.002:
                return (x + wide / 2) / r.width, (y + high / 2) / r.height
            best = min(best, (much + 0.0001 * row + 0.00001 * side, ((x + wide / 2) / r.width, (y + high / 2) / r.height)))
    return best[1]


def _number(state: dict, i: int, count: int) -> str:
    n = state["numbers"]
    at = i + n["first"]
    return {"1": f"{at}", "1/5": f"{at} / {count + n['first'] - 1}", "-1-": f"- {at} -"}[n["style"]]


def _put(desk: Desk, state: dict, file: int, path: Path, out: Path) -> list:
    """Writes one file. Returns the places of everything on each page: [[what, x0, y0, x1, y1, covers words]] as shares of the page"""
    places, s = [], state["stamp"]
    text = words(state) if s["on"] else ""
    with pdf.open(path) as source, pdf.Pdf() as new:
        new.add(source)
        count = len(new)
        piece = lambda data: new.piece(pdf.open(data))
        stamp, spot = (None, None) if not text else (lambda d: (piece(d[0]), d[1]))(_stamp(text, s["color"], s["frame"], s["size"], s["turn"], s["kind"] in ("copy", "approved", "own")))
        sign = piece(_ink(state["sign"]["size"])) if state["sign"]["on"] and signature().is_file() else None
        water = piece(_water(_mark(state))) if state["water"]["on"] else None
        on = {k: set(_which(state[k]["pages"], count)) for k in ("stamp", "sign", "water")}
        for i in range(count):
            page, here = new[i], []
            r = page.rect

            def lay(what, thing, at, k=1.0):
                if what != "water":                             # nothing may stand outside of the page, a receipt can be narrower than a stamp
                    k = min(1.0, r.width / thing.wide, r.height / thing.high)
                x, y = at[0] * r.width - k * thing.wide / 2, at[1] * r.height - k * thing.high / 2
                if what != "water":
                    x, y = max(0, min(x, r.width - k * thing.wide)), max(0, min(y, r.height - k * thing.high))
                page.put(thing, x, y, k)
                box = x, y, x + k * thing.wide, y + k * thing.high
                full = what == "stamp" and _covers(_dark(desk, file, source[i]), box) > 0.012
                here.append([what, *(round(v / w, 4) for v, w in zip(box, (r.width, r.height, r.width, r.height))), full])
            if water and i in on["water"]:
                lay("water", water, (0.5, 0.5), min(r.width, r.height) * 1.05 / 600)
            middle = None
            if stamp and i in on["stamp"]:
                middle = s["at"] or _free(desk, file, source[i], stamp.wide, stamp.high)
                lay("stamp", stamp, middle)
                got = here[-1]
                middle = (got[1] + got[3]) / 2, (got[2] + got[4]) / 2
            if sign and i in on["sign"]:
                at = state["sign"]["at"]
                if at is None and middle and spot:              # on the line of the stamp
                    at = middle[0] + spot[0] / r.width, middle[1] + spot[1] / r.height
                lay("sign", sign, at or _free(desk, file, source[i], sign.wide, sign.high, tuple(got[1:5]) if middle else None))
            if state["numbers"]["on"]:
                label, place = _number(state, i, count), state["numbers"]["place"]
                half = 2.6 * len(label)
                page.write(r.width - 34 - 2 * half if place in ("right", "top") else r.width / 2 - half, 30 if place == "top" else r.height - 22, label, 10)
            places.append(here)
        new.save(out)
    return places


def _mark(state: dict) -> str:
    return line(state["water"]["text"], 40) or STAMP[state["lang"]]["water"]


def build(desk: Desk, state: dict) -> Made:
    n, sources, places, made = desk.cache.get("n", 0), _sources(desk), [], []
    _keep(state, desk.lang)
    for i, path in enumerate(sources):
        out = desk.folder / f"stamp{n}-{i}.pdf"
        places += _put(desk, state, i, path, out)
        made.append(out)
    names, used, tail = [], set(), STAMP[state["lang"]]["file"]["stamp" if state["stamp"]["on"] else "sign" if state["sign"]["on"] else "other"]
    for _, _, name in desk.files:
        stem, k = file_name(Path(name).stem, "pages"), 1
        while (own := f"{stem} - {tail}{'' if k == 1 else f' {k}'}.pdf").lower() in used:
            k += 1
        used.add(own.lower())
        names.append(own)
    owners = [i for i, f in enumerate(state["files"]) for _ in range(f["pages"])]
    s = state["stamp"]
    view = {"files": [{"name": f[2], **own} for f, own in zip(desk.files, state["files"])], "owners": owners, "places": places, "text": words(state), "typed": bool(s["text"].strip()) or s["kind"] == "own", "who": state["who"], "firm": state["firm"], "day": state["day"], "lang": state["lang"],
            "stamp": s, "sign": state["sign"], "water": {**state["water"], "text": _mark(state)}, "numbers": state["numbers"], "signature": int(signature().stat().st_mtime) if signature().is_file() else 0,
            "count": sum(any(p[0] == "stamp" for p in x) for x in places), "covers": [i + 1 for i, x in enumerate(places) if any(p[0] == "stamp" and p[5] for p in x)], "nothing": not any(places) and not state["numbers"]["on"]}
    warnings = [f"{f[2]} has an electronic signature. The new copy does not have it any more, so keep the original." for f, own in zip(desk.files, state["files"]) if own["signed"]]
    if len(made) == 1:
        return Made(view, made[0], names[0], "pdf", pdf=made[0], warnings=warnings)
    with pdf.Pdf() as whole:
        for x in made:
            with pdf.open(x) as one:
                whole.add(one)
        whole.save(together := desk.folder / f"stamp{n}.pdf")
    with zipfile.ZipFile(box := desk.folder / f"stamp{n}.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for x, name in zip(made, names):
            z.write(x, name)
    stem = file_name(tail, "stamped")
    return Made(view, box, f"{stem}.zip", "zip", pdf=together, extra={"pdf": (together, f"{stem}.pdf")}, warnings=warnings)


def _pages(text: str) -> str:
    text = " ".join(str(text or "").split())[:80]
    if text in ("all", "first", "last"):
        return text
    if not re.fullmatch(r"[\d\s,–-]+", text) or not re.search(r"[1-9]", text):
        raise UserError("Write the pages like 1-3, 5.")
    return text


def act(desk: Desk, state: dict, a: dict) -> dict:
    do, part, text = a["do"], a.get("field", ""), str(a.get("text") or "")
    if do == "who" and part in WHO:
        return {**state, "who": {**state["who"], part: line(text, 80)}}
    if do == "firm" and part == "name":
        firm.keep(new := firm.changed(state["firm"], part, text))
        return {**state, "firm": new}
    if do == "lang" and text in STAMP:
        return {**state, "lang": text}
    if do == "day" and (m := re.fullmatch(r"(20\d\d)-(\d\d)-(\d\d)", text)):
        try:
            datetime.date(*map(int, m.groups()))
        except ValueError:
            raise UserError("This is not possible here.") from None
        return {**state, "day": text}
    if part not in PARTS:
        raise UserError("This is not possible here.")
    own, put = state[part], lambda **new: {**state, part: {**state[part], **new}}
    if do == "on":
        if part == "sign" and not own["on"] and not signature().is_file():
            raise UserError("Add a picture of the signature first.")
        return put(on=not own["on"])
    if do == "pages" and "pages" in own:
        return put(pages=_pages(text))
    if do == "move" and part in ("stamp", "sign"):
        if text == "free":
            return put(at=None)
        if m := re.fullmatch(r"([01](?:\.\d{1,6})?);([01](?:\.\d{1,6})?)", text):
            return put(at=[min(1.0, float(m[1])), min(1.0, float(m[2]))])
    if do == "size" and part in ("stamp", "sign") and re.fullmatch(r"[0-9](\.\d{1,3})?", text) and 0.4 <= float(text) <= 3:
        return put(size=float(text))
    if do == "turn" and part == "stamp" and re.fullmatch(r"-?\d{1,2}", text):
        return put(turn=int(text))
    if part == "stamp":
        if do == "kind" and text in KINDS:
            return put(kind=text, text=_kept()["own"] if text == "own" else "")
        if do == "text":
            clean = "\n".join(" ".join(x.split())[:90] for x in text.strip().splitlines()[:12])
            return put(text="" if own["kind"] != "own" and clean == words({**state, "stamp": {**own, "text": ""}}) else clean)
        if do == "color" and text in COLORS:
            return put(color=text)
        if do == "frame":
            return put(frame=not own["frame"])
    if part == "water" and do == "text":
        return put(text=line(text, 40))
    if part == "numbers":
        if do == "place" and text in PLACES:
            return put(place=text)
        if do == "style" and text in ("1", "1/5", "-1-"):
            return put(style=text)
        if do == "first" and re.fullmatch(r"\d{1,4}", text):
            return put(first=int(text))
    raise UserError("This is not possible here.")


# ── the chat ─────────────────────────────────────────────────────────────────────────────────────
def talk(desk: Desk, state: dict) -> Talk:
    pages = {"type": "string"}

    def one(do, part, says):
        def run(state, a):
            if not state[part]["on"]:
                state = act(desk, state, {"do": "on", "field": part})
            if do:
                state = act(desk, state, {"do": do, "field": part, "text": a.get("text")})
            if a.get("pages"):
                state = act(desk, state, {"do": "pages", "field": part, "text": a["pages"]})
            return state, f"{says}: {a.get('text') or a.get('pages') or 'on'}"
        return run

    def off(state, a):
        part = a.get("what")
        if part not in PARTS:
            raise UserError("This is not possible here.")
        return {**state, part: {**state[part], "on": False}}, f"Taken off: {part}"

    def place(state, a):
        x, y = {"left": 0.2, "middle": 0.5, "right": 0.8}.get(a.get("side"), 0.8), {"top": 0.1, "middle": 0.5, "bottom": 0.9}.get(a.get("height"), 0.9)
        part = a.get("what") if a.get("what") in ("stamp", "sign") else "stamp"
        return act(desk, state, {"do": "move", "field": part, "text": f"{x};{y}"}), f"Moved: {part}"
    on = [k for k in PARTS if state[k]["on"]]
    return Talk("A stamp, a signature, page numbers and a watermark that are put on the pages of a PDF.", [],
                [Do("text", "another text on the stamp, several lines divided by \\n", {"text": WORD}, one("text", "stamp", "Text of the stamp"), '"text":"PAID\\n31.12.2026"'),
                 Do("kind", "one of the usual stamps", {"text": {"enum": list(KINDS[:-1])}}, one("kind", "stamp", "Stamp"), '"text":"paid"'), Do("color", "color of the stamp", {"text": {"enum": list(COLORS)}}, one("color", "stamp", "Color"), '"text":"red"'),
                 Do("place", "moves the stamp or the signature", {"what": {"enum": ["stamp", "sign"]}, "side": {"enum": ["left", "middle", "right"]}, "height": {"enum": ["top", "middle", "bottom"]}}, place, '"what":"stamp","side":"left","height":"top"'),
                 Do("pages", "pages with the stamp: all, first, last, or 1-3", {"pages": pages}, one("", "stamp", "Pages"), '"pages":"all"'), Do("sign", "puts the signature on pages", {"pages": pages}, one("", "sign", "Signature"), '"pages":"last"'),
                 Do("water", "large pale words across the pages", {"text": WORD}, one("text", "water", "Watermark"), '"text":"DRAFT"'), Do("numbers", "page numbers", {}, one("", "numbers", "Page numbers"), ""), Do("off", "takes something off", {"what": {"enum": list(PARTS)}}, off, '"what":"stamp"')],
                f"ON THE PAGES NOW: {', '.join(on) or 'nothing'}\nTEXT OF THE STAMP: {words(state)}", file=False)
