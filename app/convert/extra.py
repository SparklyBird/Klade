"""What the user asked for in the chat and the document has not: charts, the parts of a circuit with their pins, tables out of sentences.
Each one is a plain dict with its facts, so it can be kept, and becomes a sheet of its own behind the others in whatever look is chosen."""
import re
from dataclasses import replace

from ..readers import circuit
from .looks import Look, dark, mix
from .pieces import Cell, Content, Grid, Piece
from .sheets import Box, Choices, Sheet, on_own_sheet, print_scale
from .tables import collect, sheet_name
from .words import Words

MOST_PARTS, MOST_BARS = 60, 40
SUPPLY, GROUND, SIGNAL, SOFT = "B3261E", "3C4043", "1F5FBF", "6B7280"
COLORS = ("2F6DB5", "E07B39", "3E9B6E", "B0559B", "C9A227", "5F6B7A", "4FA3B8", "A3483F", "7A6BB8", "8FA63A", "D98BA6", "2C4A6E")


# ── circuits ─────────────────────────────────────────────────────────────────────────────────────
def chosen(c: circuit.Circuit, wish: str) -> list:
    """The parts a wish means: "U1, U4", "connectors", "all". The ICs when it does not say."""
    wish = wish or ""
    refs = {p.ref.lower(): p for p in c.parts}
    named = [refs[w] for w in dict.fromkeys(re.findall(r"[a-z]+\d+[a-z]?", wish.lower())) if w in refs]
    if not named:
        named = [p for p in c.parts if len(p.ref) > 3 and p.ref.lower() in wish.lower()]
    if named:
        return named
    if re.search(r"\b(all|every|everything)\b(?! (?:the )?(?:ics?|chips?))|\bvis[aiu]\w*(?! mikrosh)|\bвс[еёя]\w*(?! микросх)", wish, re.I) and not re.search(r"\bics?\b|chip|mikroshēm|микросх", wish, re.I):
        return c.parts
    if re.search(r"connector|header|savienotāj|разъ[её]м", wish, re.I):
        return [p for p in c.parts if not circuit.CHIP.fullmatch(p.ref)] or c.parts
    return c.chips or c.parts


def pins(c: circuit.Circuit, parts: list) -> dict:
    out = []
    for p in parts[:MOST_PARTS]:
        sides = {"left": [], "right": [], "top": [], "bottom": []}
        for q in p.pins:
            names, others = c.goes_to(p, q, 8)
            hue = "ground" if any(circuit.GROUND.fullmatch(n) for n in names) else "supply" if any(circuit.POWER.fullmatch(n) for n in names) else ""
            sides[q.side].append({"n": q.number, "name": q.name if q.name != q.number else "", "net": " / ".join(names), "to": others, "open": q.open and not names and not others, "hue": hue, "at": q.at})
        for side, k in (("left", 1), ("right", 1), ("top", 0), ("bottom", 0)):
            sides[side].sort(key=lambda x: x["at"][k])
        left, right = sides["left"], sides["right"]
        for some, above in ((sides["top"], True), (sides["bottom"], False)):        # they get a place where there is room
            for x in some:
                side = left if len(left) < len(right) or len(left) == len(right) and x["at"][0] < (p.box[0] + p.box[2]) / 2 else right
                side.insert(sum(y.get("up", False) for y in side), {**x, "up": True}) if above else side.append(x)
        out.append({"ref": p.ref, "what": p.kind, "page": p.page, "left": [{k: v for k, v in x.items() if k not in ("at", "up")} for x in left], "right": [{k: v for k, v in x.items() if k not in ("at", "up")} for x in right]})
    return {"kind": "pins", "parts": out, "ics": all(circuit.CHIP.fullmatch(p.ref) for p in parts)}


def at_once(c) -> tuple:
    """What a circuit diagram gets without being asked: its parts, and the pins of its ICs"""
    if not c or not c.leaves:
        return ()
    return {"kind": "parts", "rows": [list(x) for x in c.everything()]}, pins(c, chosen(c, ""))


def _part_list(e: dict, words: Words) -> dict:
    return {"kind": "table", "name": words.parts, "title": "", "heads": [words.part, words.value, words.page], "rows": e["rows"], "words": True}


def on_paper(content: Content, extras: tuple, words: Words) -> Content:
    """The same for a PDF: parts, pins and tables stand behind the text. A chart needs Excel."""
    more = []
    for e in extras:
        t = _part_list(e, words) if e["kind"] == "parts" else _pin_list(e, words) if e["kind"] == "pins" else e
        if t["kind"] == "table":
            more += [Piece("heading", t["title"] or t["name"], 2), Piece("table", grid=Grid([[Cell(h, bold=True) for h in t["heads"]], *([Cell(str(c)) for c in r] for r in t["rows"])], header=1))]
    return replace(content, pieces=[*content.pieces, *more]) if more else content


def _pins_sheet(e: dict, look: Look, words: Words) -> Sheet:
    """Every part as a box with its pins on both sides. The names of the lines stand on them, like in the drawing."""
    name = words.ic_pins if e["ics"] else words.pins
    size, edge = look.size, dark(look.header_fill or "33475B", least=6)
    body, soft = mix(edge, "FFFFFF", 0.92), SOFT
    long = lambda texts, least, most: min(most, max([least, *(len(t) * 1.12 * size / 11 + 2 for t in texts)]))
    all_ = [(side, x) for p in e["parts"] for side in ("left", "right") for x in p[side]]

    def near(x):                                                # what stands on the line
        return words.not_connected if x["open"] else x["net"] or ", ".join(x["to"]) or words.unclear

    def far(x):
        return ", ".join(x["to"]) if x["net"] else ""
    widths = [long([far(x) for s, x in all_ if s == "left"], 6, 46), long([near(x) for s, x in all_ if s == "left"], 10, 36), 6, long([x["name"] for s, x in all_ if s == "left"], 9, 32),
              long([x["name"] for s, x in all_ if s == "right"], 9, 32), 6, long([near(x) for s, x in all_ if s == "right"], 10, 36), long([far(x) for s, x in all_ if s == "right"], 6, 46)]
    sheet = Sheet(name, name, look.font, widths=widths, gridlines=False)

    def line(x, left: bool) -> list:
        """The four cells of a pin, from the outside to the box"""
        if x is None:
            cells = [Box(), Box(), Box(), Box("", fill=body)]
        else:
            told = bool(x["net"] or x["to"])
            ink = SUPPLY if x["hue"] == "supply" else GROUND if x["hue"] == "ground" else SIGNAL if x["net"] else look.ink
            wire = ("thin", mix(ink, "FFFFFF", 0.25)) if told else ("dotted", "9AA3AE") if not x["open"] else ()
            out, text = "right" if left else "left", near(x)
            cells = [Box(far(x), far(x) or None, size=size - 1, ink=soft, align=out, indent=1, stands="bottom", wrap=len(far(x)) > 30),
                     Box(text, text, size=size if told else size - 1, ink=ink if told else soft, bold=bool(x["net"]), italic=not told, align=out, indent=1, stands="bottom", bottom=wire, wrap=len(text) > 34),
                     Box(x["n"], x["n"] or None, size=size - 1, ink=look.ink, align="center", stands="bottom", bottom=wire), Box(x["name"], x["name"] or None, size=size, ink=look.ink, fill=body, align="left" if left else "right", indent=1, stands="bottom")]
        cells[3].left, cells[3].right = (("medium", edge), ()) if left else ((), ("medium", edge))
        return cells if left else cells[::-1]
    starts = []
    for p in e["parts"]:
        if sheet.rows:
            sheet.rows += [[Box() for _ in widths], [Box() for _ in widths]]
            sheet.heights += [12, 12]
        starts.append(len(sheet.rows))
        title, high = f"{p['ref']}   {p['what']}".strip(), max(len(p["left"]), len(p["right"]))
        about = f"{words.page} {p['page']}, {words.pins}: {len(p['left']) + len(p['right'])}"
        sheet.rows.append([Box(title, title, size=max(look.title_size, size + 2), bold=True, ink=look.title_ink, cols=8, align="center")] + [None] * 7)
        sheet.rows.append([Box(about, about, size=size - 1, ink=soft, cols=8, align="center")] + [None] * 7)
        sheet.heights += [24, 18]
        for i in range(high):
            row = line(p["left"][i] if i < len(p["left"]) else None, True) + line(p["right"][i] if i < len(p["right"]) else None, False)
            for b in row[3:5]:
                b.top = ("medium", edge) if not i else ()
                b.bottom = ("medium", edge) if i == high - 1 else ()
            sheet.rows.append(row)
            lines = max(1, *(-(-len(b.text) * 1.12 * (b.size or size) / 11 // max(1, w)) if b.wrap else 1 for b, w in zip(row, widths)))
            sheet.heights.append(max(19, 1.75 * size) + (lines - 1) * 1.3 * size)
        sheet.rows.append([Box() for _ in widths])
        sheet.heights.append(8)
    return _paged(sheet, starts)


def _paged(sheet: Sheet, starts: list) -> Sheet:
    """No part and no chart is cut in two when it is printed."""
    scale, across = print_scale(sheet)
    room, used = (595 if across else 842) / scale * 100 * 0.8, 0.0
    for a, b in zip(starts, [*starts[1:], len(sheet.rows)]):
        tall = sum(sheet.heights[a:b])
        if used and used + tall > room:
            sheet.breaks.append(a)
            used = 0.0
        used += tall
    if sheet.breaks:
        sheet.scale = scale
    return sheet


def _pin_list(e: dict, words: Words) -> dict:
    """The same as a table that can be filtered and sorted."""
    rows = [[p["ref"], p["what"], x["n"], x["name"], x["net"], words.not_connected if x["open"] else ", ".join(x["to"]) or ("" if x["net"] else words.unclear)] for p in e["parts"] for x in sorted(p["left"] + p["right"], key=lambda x: [int(t) if t.isdigit() else 0 for t in re.findall(r"\d+", x["n"])] or [999])]
    return {"kind": "table", "name": words.pin_list, "title": "", "heads": [words.part, words.type, words.pin, words.name, words.line, words.connected], "rows": rows, "words": True}


# ── tables and charts ────────────────────────────────────────────────────────────────────────────
def _table_sheet(e: dict, look: Look, marks: str, choices: Choices) -> Sheet:
    grid = Grid([[Cell(h, bold=True) for h in e["heads"]], *([Cell(str(c)) for c in r] for r in e["rows"])], header=1)
    t = collect(Content("", [Piece("heading", e["title"] or e["name"]), Piece("table", grid=grid)]))[0][0]
    if e.get("words"):                                          # "1" is the name of a pin, nobody adds them
        t.sums, t.products, t.notes, t.totals = {}, {}, {}, {}
        for col in t.columns:
            col.choice, col.code = (), True
    t.name, t.title = e["name"], e["title"]
    return on_own_sheet(t, replace(look, title=bool(e["title"])), marks, replace(choices, names={}, columns={}))


def _chart_sheet(charts: list, look: Look, words: Words) -> Sheet:
    """Every chart, and right of it the numbers it is made of. Who changes a number there changes the chart."""
    wide = max(len(e["series"]) for e in charts)
    size = look.size
    widths = [min(40, max(14, *(len(str(x)) * 1.1 + 2 for e in charts for x in e["labels"]))), *[max(12, *(len(s["name"]) * 1.1 + 2 for e in charts for s in e["series"][i:i + 1])) for i in range(wide)]]
    widths = [74, 3, widths[0], *[min(22, w) for w in widths[1:]]]
    sheet = Sheet(words.charts, words.charts, look.font, widths=widths, gridlines=False)
    n = len(widths)
    line, starts = ("thin", look.line_color), []
    for e in charts:
        if sheet.rows:
            sheet.rows += [[Box() for _ in range(n)], [Box() for _ in range(n)]]
            sheet.heights += [15, 15]
        starts.append(len(sheet.rows))
        sheet.rows.append([Box(e["title"], e["title"], size=look.title_size, bold=True, ink=look.title_ink, cols=n)] + [None] * (n - 1))
        sheet.heights.append(26)
        first = len(sheet.rows)
        head = dict(fill=look.header_fill, ink=look.header_ink, bold=True, size=look.header_size, bottom=("medium", look.header_line) if look.header_line else line, wrap=True)
        rows = [[Box(e["head"], e["head"] or None, **head), *(Box(s["name"], s["name"], align="center", **head) for s in e["series"])]]
        for i, label in enumerate(e["labels"]):
            rows.append([Box(label, label, size=size, ink=look.ink, bottom=line, wrap=True), *(Box(s["texts"][i], s["values"][i], pattern=s["pattern"], size=size, ink=look.ink, align="right", bottom=line) for s in e["series"])])
        tall = max(len(rows), 19)
        for i in range(tall):
            row = rows[i] if i < len(rows) else []
            sheet.rows.append([Box(), Box(), *row, *[Box() for _ in range(n - 2 - len(row))]])
            sheet.heights.append((30 if any(len(s["name"]) > 18 for s in e["series"]) else 20) if not i else 17 if len(e["labels"]) > 19 or len(str(e["labels"][min(i, len(e["labels"])) - 1])) < 38 else 30)
        spot = sheet.rows[first][0]
        spot.rows = min(tall, 24)
        for i in range(1, spot.rows):
            sheet.rows[first + i][0] = None
        spot.chart = {"type": e["type"], "title": e["title"], "labels": e["labels"], "colors": COLORS, "series": [{"name": s["name"], "values": s["values"], "pattern": s["pattern"], "texts": s["texts"]} for s in e["series"]], "top": first, "left": 2, "rows": len(e["labels"])}
    return _paged(sheet, starts)


def chart(t, kind: str, labels: int, values: list, title: str, look: Look, only=None, marks=",.") -> dict:
    """The facts of a chart from a table of the document. ValueError when there is nothing to draw."""
    from .values import pattern, shown
    totals = set(t.totals)
    rows = [r for r in range(len(t.body)) if t.body[r][labels] is not None and t.body[r][labels].text.strip() and any(t.values[r][c] is not None and t.values[r][c].number is not None for c in values)]
    if only:
        rows = [r for r in rows if r in only]
    elif len([r for r in rows if r not in totals]) > 1:         # a total beside its parts makes them all small
        rows = [r for r in rows if r not in totals]
    if not rows:
        raise ValueError("no numbers")
    if len(rows) > MOST_BARS:
        rows = rows[:MOST_BARS]
    series = []
    for c in values:
        numbers = [t.values[r][c].number if t.values[r][c] is not None else None for r in rows]
        if all(v is None for v in numbers):
            continue
        col, unit = t.columns[c], next((t.values[r][c].unit for r in rows if t.values[r][c] is not None and t.values[r][c].unit), t.columns[c].unit)
        digits = max((t.values[r][c].digits for r in rows if t.values[r][c] is not None), default=0)
        series.append({"name": t.heads[c] or t.title or t.name, "values": [v / 100 if unit == "%" and v is not None else v for v in numbers], "texts": ["" if v is None else shown(v, digits, unit, col.grouped, marks) for v in numbers], "pattern": pattern(digits, unit, col.grouped)})
    if not series:
        raise ValueError("no numbers")
    if kind == "pie":
        series = series[:1]
        if any(v is not None and v < 0 for v in series[0]["values"]):
            kind = "bar"                                        # nobody can cut a negative slice
    return {"kind": "chart", "type": kind, "title": title or t.title or t.name, "head": t.heads[labels], "labels": [" ".join(t.body[r][labels].text.split()) for r in rows], "series": series}


def counts(t, c: int) -> bool:
    """Whether a column has numbers one would draw, and not the numbers of notes, pages or rows"""
    if t.columns[c].kind != "number" or t.columns[c].code or re.match(r"(?:note|nr|no|№|n|piez\w*|pielikum\w*|прим\w*|pages?|p|lpp|стр\w*)\b\.?$", t.heads[c].strip(), re.I):
        return False
    return any(r[c] is not None and r[c].number is not None for r in t.values)


# ── all together ─────────────────────────────────────────────────────────────────────────────────
def sheets_of(extras: tuple, look: Look, marks: str, choices: Choices, taken: set) -> list:
    words, out = choices.words, []
    taken = {n.lower() for n in taken}
    charts = [e for e in extras if e["kind"] == "chart"]
    for e in extras:
        if e["kind"] == "pins":
            out += [_pins_sheet(e, look, words), _table_sheet(_pin_list(e, words), look, marks, choices)]
        elif e["kind"] in ("table", "parts"):
            out.append(_table_sheet(_part_list(e, words) if e["kind"] == "parts" else e, look, marks, choices))
        elif e["kind"] == "calc":
            from ..calc import work
            out.append(work.on_sheet(e["state"], words.code, look, e["name"]))
        elif charts and e is charts[0]:
            out.append(_chart_sheet(charts[::-1], look, words))       # the newest one on top
    for s in out:
        s.name = choices.names.get(s.name) or sheet_name(s.name, taken)
        s.added, s.source = True, None
    return out
