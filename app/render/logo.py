"""A small picture in the same corner of every slide."""
import io
from collections import Counter

from PIL import Image
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.oxml.ns import qn

from . import colors as C
from . import measure
from .look import IN, Reader, area_of, kind_of, overlap, own_box, ph_of, shapes_in

PT = 12700
HEIGHT, WIDTH, MARGIN = 0.078, 0.17, 0.028           # of the slide


def _ink(sp, box):
    """The part of a text box that has text in it."""
    paragraphs = [p for p in sp.iter(qn("a:p")) if "".join(t.text or "" for t in p.iter(qn("a:t"))).strip()]
    if not paragraphs:
        return None
    x, y, w, h = box
    body = sp.find(f"{qn('p:txBody')}/{qn('a:bodyPr')}")
    wide = high = 0
    for p in paragraphs:
        runs = [r for r in p.iter(qn("a:rPr"))]
        size = max((int(r.get("sz")) / 100 for r in runs if r.get("sz")), default=None)
        if size is None or w <= 0:
            return box                                    # its size comes from the layout, so the whole box counts
        text = "".join(t.text or "" for t in p.iter(qn("a:t")))
        font = next((e.get("typeface") for r in runs for e in r.findall(qn("a:latin"))), "Calibri")
        bold = any(r.get("b") == "1" for r in runs)
        one = measure.width(text, font, size, bold) * PT * 1.06
        wide = max(wide, min(one, w))
        high += measure.lines(text, font, size, w / PT, bold) * size * 1.3 * PT
    align = next((p.find(qn("a:pPr")).get("algn", "l") for p in paragraphs if p.find(qn("a:pPr")) is not None), "l")
    left = x if align in ("l", "just") else x + (w - wide) / (2 if align == "ctr" else 1)
    anchor = body.get("anchor", "t") if body is not None else "t"
    high = min(high, h)
    return left, y if anchor == "t" else y + (h - high) / (2 if anchor == "ctr" else 1), wide, high


def _things(slide, reader, W, H):
    """(what must not be covered, colored shapes of the slide, boxes of all decoration)"""
    solid, back, decor = [], [], []
    layout = slide.slide_layout
    for sp in shapes_in(slide._element.cSld.spTree):
        box = own_box(sp) or reader.box(sp, layout)
        if not box:
            continue
        if sp.tag == qn("p:sp"):
            ink = _ink(sp, box)
            if ink is not None:
                solid.append(ink)
            if ph_of(sp) is None and (ink is None or area_of(box) > 0.02 * W * H):
                back.append((sp, slide.part))
                pr = sp.find(qn("p:spPr"))
                if pr is not None and any(pr.find(qn(f"a:{fill}")) is not None for fill in ("solidFill", "gradFill", "blipFill", "pattFill")):
                    decor.append(box)
        elif area_of(box) > 0.6 * W * H and sp.tag == qn("p:pic"):
            back.append((sp, slide.part))                 # a picture that fills the slide is a background
        else:
            solid.append(box)
    trees = [layout] + ([layout.slide_master] if layout._element.get("showMasterSp") != "0" else [])
    for owner in trees:                                   # another logo, or a line of text that is on every slide
        for sp in shapes_in(owner._element.cSld.spTree):
            box = own_box(sp)
            if box and ph_of(sp) is None:
                decor.append(box)
            if not box or ph_of(sp) is not None and kind_of(sp) != "sldNum" or area_of(box) > 0.2 * W * H:
                continue
            if sp.tag == qn("p:pic") or any((t.text or "").strip() for t in sp.iter(qn("a:t"))):
                solid.append(box)
    return solid, back, decor


def _dark_or_light(im):
    """(average color of what can be seen, whether it has a see-through background)"""
    rgba = im.convert("RGBA")
    rgba.thumbnail((80, 80))
    raw = rgba.tobytes()
    seen = [raw[i:i + 4] for i in range(0, len(raw), 4) if raw[i + 3] > 128]
    clear = len(seen) < 0.97 * rgba.width * rgba.height
    return C.to_hex(*(sum(p[i] for p in seen) // max(1, len(seen)) for i in range(3))), clear


def add_logo(prs, data: bytes) -> list:
    """Puts it where the fewest slides have something else. Returns the numbers of slides without room for it."""
    W, H = prs.slide_width, prs.slide_height
    with Image.open(io.BytesIO(data)) as im:
        iw, ih = im.size
        color, clear = _dark_or_light(im)
    scale = min(WIDTH * W / iw, HEIGHT * H / ih)
    w, h, m, air = int(iw * scale), int(ih * scale), int(MARGIN * W), int(0.06 * IN)
    reader = Reader(prs)
    slides = [(s, *_things(s, reader, W, H)) for s in prs.slides]
    edges = Counter(round(min(b[0] for b in solid) / W, 3) for _, solid, _, _ in slides if solid)
    edge = next((e for e, _ in edges.most_common(1) if 0.02 <= e <= 0.09), 0)       # the line all texts begin at looks best
    corners = [c for x in dict.fromkeys([int(edge * W) or m, m]) for c in ((W - x - w, m), (W - x - w, H - m - h), (x, H - m - h), (x, m))]

    def free(corner, solid):
        box = (corner[0] - air, corner[1] - air, w + 2 * air, h + 2 * air)
        return all(overlap(box, b) <= 0 for b in solid)
    hits = [sum(not free(c, solid) for _, solid, _, _ in slides) for c in corners]
    best = corners[hits.index(min(hits))]
    left_out = []
    for n, (slide, solid, back, decor) in enumerate(slides, 1):
        if not free(best, solid):
            left_out.append(n)
            continue
        box = (*best, w, h)
        paper, _ = reader.paper(back, slide.slide_layout, box, reader.background(slide._element, slide.slide_layout, slide.part))
        busy = any(0.02 < overlap(box, b) / area_of(box) < 0.98 for b in decor)
        if clear and (busy or C.contrast(color, paper) < 3):      # a dark logo on a dark slide or a pattern gets a light card, and the other way round
            card = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, best[0] - air, best[1] - air, w + 2 * air, h + 2 * air)
            card.adjustments[0] = 0.12
            card.fill.solid()
            card.fill.fore_color.rgb = RGBColor.from_string("FFFFFF" if C.luminance(color) < 0.4 else "1E1E1E")
            card.line.fill.background()
            card.shadow.inherit = False
            card.name = "Logo card"
        slide.shapes.add_picture(io.BytesIO(data), *best, w, h).name = "Logo"
    return left_out

