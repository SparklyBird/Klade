"""Wishes from the chat for a workbook or a PDF: "make the header dark blue", "mark overdue in red", "a chart of the costs". The model
only picks actions from a fixed list, so nothing of the document can change. What it adds stands on sheets of its own: charts are made from
the tables, pins from the lines of a drawing, and every cell of a new table is looked up in the document."""
import logging
import re
from dataclasses import replace
from typing import Callable, Optional

from ..chat import Outcome, Refused, _color, _font_size, _list, _object
from ..llm import LLM
from ..render.colors import contrast
from ..readers import circuit
from ..util import UserError
from . import extra, gather, looks
from .suit import Read, Suit, look_of, own_copy
from .tables import sheet_name

COLORS = {"header color": "header_fill", "header text color": "header_ink", "stripe color": "band", "background color": "paper", "text color": "ink", "title color": "title_ink",
          "line color": "line_color", "total color": "total_fill", "total text color": "total_ink"}
SIZES = {"text size": "size", "header size": "header_size", "title size": "title_size"}
SWITCHES = {"bold header": "header_bold", "stripes": "band", "filter": "filter", "freeze header": "freeze", "gridlines": "gridlines", "title above table": "title",
            "bold first column": "first_bold", "bold totals": "total_bold", "status colors": "chips", "live formulas": "live"}
NAMES = {"header_fill": "Header color", "header_ink": "Header text", "band": "Stripes", "paper": "Background", "ink": "Text color", "title_ink": "Title color", "line_color": "Line color",
         "total_fill": "Total row", "total_ink": "Total text", "size": "Text size", "header_size": "Header size", "title_size": "Title size"}
log = logging.getLogger("klade.wishes")
_PINS = re.compile(r"\b(?:pins?|pinouts?|ics?|chips?|connections?|wiring|netlist)\b|mikroshēm|izvad|savienojum|микросхем|вывод|распиновк|соединени", re.I)
TESTS = ("above", "below", "negative", "equals", "contains", "empty")
MOST_TABLES, MOST_COLUMNS = 40, 14
_NEW = re.compile(r"\b(charts?|graphs?|diagrams?|summar\w+|new (?:table|sheet|column|list)\w*|(?:make|create|add|draw|build) (?:me )?(?:a|an|one|another) (?:\w+ )?(?:table|sheet|list|column)"
                  r"|diagramm\w*|grafik\w*|kopsavilkum\w*|jaun\w+ (?:tabul|lap|kolonn|sarakst)\w*|график\w*|диаграмм\w*|сводк\w*|нов\w+ (?:таблиц|лист|столб|спис)\w*)\b", re.I)

SYSTEM = f"""You change how an Excel workbook or a PDF looks. It was made from the user's document. Answer with the list of actions that does exactly what was asked, nothing more. The app carries them out.

ACTIONS
- main: one main color for everything: header, title, stripes, totals. value: a color as hex or English name. Use it for "make it blue".
- look: another ready look: {", ".join(f'"{k}"' for k in looks.LOOKS)}. word = as in the Word file, slate = dark header, ledger = classic with thin lines, forest = green with stripes, ocean = blue, amber = yellow, grid = gray header with all lines.
- color: the color of one thing. what: {", ".join(COLORS)}. value: hex or English name, "none" for no color.
- size: what: {", ".join(SIZES)}. value: points, "bigger" or "smaller".
- font: value: a font name.
- lines: "none", "rows" (under each row) or "grid" (around every cell).
- text: the lines of the text between the tables: "justify" (straight on both sides), "left", "center", "right" or "document" (as in the document). It never touches tables.
- headings: headings of the text "left", "center" or "right".
- table_header: the words in the top row of the tables "left", "center" or "column" (like the cells below).
- switch: turns something on or off. what: {", ".join(SWITCHES)}. on: "yes" or "no".
- negative: how negative numbers look: "minus", "red" or "brackets".
- totals: line at the total row: "none", "thin" or "double".
- column: numbers of one column. set: "decimals" or "unit" (like EUR or %). value: the number of decimals or the unit, "none" for no unit.
- mark: colors cells by a rule. table: t1, t2 or "all". column: c1, c2 or "all". test: {", ".join(TESTS)}. value: the number or word, empty for negative and empty. color.
- unmark: takes all these rules away.
- rename: a sheet. table: t1, t2. name: the new name.
- sheets: "tables" = one sheet for each table, "one" = everything on one sheet like in the document.
- undo: takes the last change back.
- new: it wants something that is not there yet: a new table, a chart, a summary, other columns, only a part of the document. The app makes a new file for that.
- cannot: it changes words or numbers of the document, nothing above fits, or the request is unclear. why: one short sentence.

RULES
- The words and numbers of the document stay as they are.
- Requests come in any language.
- Take an action only if it does what was asked. If none does, answer "cannot". Never take a similar one instead.

EXAMPLES
make it dark green -> {{"actions":[{{"do":"main","value":"darkgreen"}}]}}
header black with white text, no stripes -> {{"actions":[{{"do":"color","what":"header color","value":"black"}},{{"do":"color","what":"header text color","value":"white"}},{{"do":"switch","what":"stripes","on":"no"}}]}}
all amounts over 1000 red in the first table (c4 is Amount) -> {{"actions":[{{"do":"mark","table":"t1","column":"c4","test":"above","value":"1000","color":"red"}}]}}
justify all the text, but not the tables -> {{"actions":[{{"do":"text","as":"justify"}}]}}
two decimals for the price and lines around every cell (t2 c3 is Price) -> {{"actions":[{{"do":"column","table":"t2","column":"c3","set":"decimals","value":"2"}},{{"do":"lines","as":"grid"}}]}}
a table for every department with its people -> {{"actions":[{{"do":"new"}}]}}
change the total to 500 -> {{"actions":[{{"do":"cannot","why":"I only change the look. Correct the number in the Word file or in Excel."}}]}}"""

EXAMPLE = """

ATTACHED WORKBOOKS
- example: file: gives everything the look of an attached workbook.
make it look like this file -> {"actions":[{"do":"example","file":"f1"}]}"""

ADDING = """

NEW SHEETS (use these when the user wants something that is not there yet)
- chart: a real Excel chart from numbers of a table. table: t1, or "all" for one chart of each table. type: "column", "bar", "line" (over time) or "pie" (shares). labels: the column with the names. values: the columns with the numbers. rows: "all", or words that stand in the wanted rows: "turnover; profit". title: short.
- table: a new table from what the document says. about: what the rows and columns are, in the words of the user.
- calc: a new column that the app calculates from other columns: a difference, a percent, VAT, a share. table: t1. name: of the new column. formula: with c1, c2, + - * / ( ), ROUND, IF, MAX, MIN and TOTAL(c2) for the sum of a column. show: "amount" or "percent". Never calculate yourself.
- drop: takes the sheets away that were added here.{pins}
- new: a text, a letter, a summary or slides. Another part of the app makes them.
a chart of turnover and profit (t2, c1 names, c2 2025 and c3 2024 numbers) -> {{"actions":[{{"do":"chart","table":"t2","type":"column","labels":"c1","values":["c2","c3"],"rows":"turnover; profit","title":"Turnover and profit"}}]}}
how many percent more was it than the year before (t2, c2 2025, c3 2024) -> {{"actions":[{{"do":"calc","table":"t2","name":"Change","formula":"(c2 - c3) / c3","show":"percent"}}]}}
a table of all persons and what they do -> {{"actions":[{{"do":"table","about":"every person and what the person does"}}]}}"""

PINS = """
- pins: draws electronic parts as boxes with all their pins and what each pin is connected to, and lists them. For every wish about pins, connections, ICs or chips, also when it says "chart", "table" or "diagram". parts: "ICs", "connectors", "all", or names like "U1, U4". The document has: {parts}
a chart for each ic with its pin connections -> {{"actions":[{{"do":"pins","parts":"ICs"}}]}}"""

REQUEST = """RESULT: {kind}
LOOK: {look}

TABLES
{tables}
{files}
REQUEST: {request}

Reply with ONE JSON object only: {{"actions":[...]}}"""


def _schema(tables: list, files: list, adding: bool = False, pins: bool = False) -> dict:
    word = {"type": "string"}
    some = [f"t{i + 1}" for i in range(len(tables))]
    columns = [f"c{i + 1}" for i in range(max((min(len(t.columns), MOST_COLUMNS) for t in tables), default=1))]
    kinds = {
        "main": dict(value=word), "look": dict(name={"enum": list(looks.LOOKS)}), "color": dict(what={"enum": list(COLORS)}, value=word),
        "size": dict(what={"enum": list(SIZES)}, value=word), "font": dict(value=word), "lines": {"as": {"enum": ["none", "rows", "grid"]}},
        "text": {"as": {"enum": ["justify", "left", "center", "right", "document"]}}, "headings": {"as": {"enum": ["left", "center", "right"]}},
        "table_header": {"as": {"enum": ["left", "center", "column"]}}, "switch": dict(what={"enum": list(SWITCHES)}, on={"enum": ["yes", "no"]}),
        "negative": {"as": {"enum": ["minus", "red", "brackets"]}}, "totals": {"as": {"enum": ["none", "thin", "double"]}},
        "sheets": {"as": {"enum": ["tables", "one"]}}, "unmark": {}, "undo": {}, "new": {}, "cannot": dict(why=word)}
    if some:
        kinds["column"] = dict(table={"enum": some}, column={"enum": columns}, set={"enum": ["decimals", "unit"]}, value=word)
        kinds["mark"] = dict(table={"enum": ["all", *some]}, column={"enum": ["all", *columns]}, test={"enum": list(TESTS)}, value=word, color=word)
        kinds["rename"] = dict(table={"enum": some}, name=word)
    if files:
        kinds["example"] = dict(file={"enum": files})
    if adding:
        if some:
            kinds["chart"] = dict(table={"enum": ["all", *some]}, type={"enum": ["column", "bar", "line", "pie"]}, labels={"enum": columns}, values=_list({"enum": columns}), rows=word, title=word)
            kinds["calc"] = dict(table={"enum": some}, name=word, formula=word, show={"enum": ["amount", "percent"]})
        kinds["table"], kinds["drop"] = dict(about=word), {}
        if pins:
            kinds["pins"] = dict(parts=word)
    return _object(actions=_list({"oneOf": [_object(do={"const": name}, **fields) for name, fields in kinds.items()]}))


class Tailor:
    """Carries out one request on a suit."""

    def __init__(self, read: Read, suit: Suit, llm: LLM, files: Optional[dict] = None, progress: Callable[[str], None] = lambda m: None, workdir=None, source=None):
        self.source = source
        self.read, self.suit, self.llm, self.progress, self.workdir = read, suit, llm, progress, workdir
        self.files = {k: f for k, f in (files or {}).items() if f.path.suffix.lower() in (".xlsx", ".xlsm")}
        self.tables = read.tables[:MOST_TABLES]
        self.out, self.before, self.request, self.same = Outcome(), suit, "", False

    def run(self, request: str) -> Outcome:
        self.request = request
        self.progress("Reading your request")
        shown = "\n".join(f"t{i + 1} \"{self.name(t)}\": " + ", ".join(f"c{c + 1} {(h or 'without name')[:28]}{' (numbers)' if t.columns[c].kind == 'number' else ''}" for c, h in enumerate(t.heads[:MOST_COLUMNS]))
                          for i, t in enumerate(self.tables)) or "none"
        look = look_of(self.suit, self.read)
        state = f"{'own example' if self.suit.example else self.suit.look.split('#')[0]}, header {'#' + look.header_fill if look.header_fill else 'without color'}, font {look.font} {look.size:g}, lines {look.lines}"
        files = "\nFILES\n" + "\n".join(f"{k} \"{f.name}\"" for k, f in self.files.items()) + "\n" if self.files else ""
        adding, plan = self.suit.kind == "xlsx", self.circuit() if self.suit.kind == "xlsx" else None
        pins = adding and (plan is not None or self.has_pins())
        about = PINS.format(parts=", ".join(f"{p.ref} {p.kind}".strip() for p in plan.parts[:40]) if plan else "a description in words") if pins else ""
        system = SYSTEM + (EXAMPLE if self.files else "")
        if adding:                                              # there these wishes come true
            system = "\n".join(x for x in system.split("\n") if not x.startswith(("- new:", "a table for every department"))) + ADDING.format(pins=about)
        reply = self.llm.complete_json(system, REQUEST.format(kind="Excel workbook" if self.suit.kind == "xlsx" else "PDF", look=state, tables=shown, files=files, request=request[:2000]),
                                       700, _schema(self.tables, list(self.files), adding, pins))
        return self.carry_out(reply.get("actions") if isinstance(reply, dict) else None)

    def carry_out(self, actions) -> Outcome:
        for a in (actions if isinstance(actions, list) else [])[:12]:
            work = getattr(self, f"do_{a.get('do')}", None) if isinstance(a, dict) else None
            if work is None:
                continue
            try:
                done = work(a)
                if done and done not in self.out.done:
                    self.out.done.append(done)
            except Refused as e:
                if str(e) not in self.out.failed:
                    self.out.failed.append(str(e))
            except (KeyError, TypeError, ValueError, IndexError):
                self.out.failed.append("One part of the request was not clear.")
        if self.suit != self.before or (self.out.done and not self.suit.own):
            if not self.suit.own:                               # wishes for a look need one
                self.suit = replace(self.suit, paper="own")
                self.out.done.append("The PDF now has its own style instead of the one from Word")
            self.out.version = self.suit
        elif self.out.done and not self.out.undo and not self.same:
            self.out.done, self.out.failed = [], [*self.out.failed, "It looks like this already."]
        elif not self.out.undo and not self.out.failed and not self.out.done:
            self.out.failed.append("I did not find anything to change. Try it in other words.")
        return self.out

    def name(self, t) -> str:
        return self.suit.names.get(t.name, t.name)

    def _tables(self, ident: str) -> list:
        return self.read.tables if ident == "all" else [self.tables[int(ident[1:]) - 1]]

    def _column(self, t, ident: str) -> int:
        c = int(ident[1:]) - 1
        if not 0 <= c < len(t.columns):
            raise Refused(f"\"{self.name(t)}\" has no column {c + 1}.")
        return c

    def _put(self, **changes):
        self.suit = self.suit.with_changes(**changes)

    # ── the actions ──────────────────────────────────────────────────────────────────────────────
    def do_main(self, a):
        color = _color(str(a["value"]))
        gone = {"header_fill", "header_ink", "title_ink", "band", "total_fill", "total_ink", "line_color", "header_line"}         # older wishes for single parts would hide it
        self.suit = replace(self.suit, changes={**{k: v for k, v in self.suit.changes.items() if k not in gone or (k == "band" and not v)}, "main": color})
        return f"Main color #{color}"

    def do_look(self, a):
        name = a["name"]
        if name not in looks.LOOKS:
            raise Refused("I do not know this look.")
        self.suit = replace(self.suit, look=name, example=None, example_key="", example_name="", changes={})
        return f"Look: {looks.LOOKS[name][0]}"

    def do_example(self, a):
        file = self.files.get(a["file"])
        if file is None:
            raise Refused("Attach the example workbook again.")
        copy = own_copy(file.path, self.workdir, len(list(self.workdir.glob("example*"))) + 1)
        looks.from_example(copy)                                # says what is wrong with it
        self.suit = replace(self.suit, example=copy, example_key=f"chat|{file.id}", example_name=file.name, changes={})
        return f"Look of {file.name}"

    def do_color(self, a):
        key, value = COLORS[a["what"]], str(a["value"]).strip()
        if value.lower() in ("none", "no", "no color", "transparent", ""):
            if key not in ("header_fill", "band", "paper", "total_fill"):
                raise Refused(f"{NAMES[key]} needs a color.")
            self._put(**{key: ""})
            if key == "header_fill" and contrast(look_of(self.suit, self.read).header_ink, "FFFFFF") < 3:
                self._put(header_ink="1A1A1A")
            return f"{NAMES[key]}: none"
        color, look = _color(value), look_of(self.suit, self.read)
        if key in ("band", "paper", "total_fill"):              # words have to stay readable on it
            ink, asked = (look.total_ink or look.ink) if key == "total_fill" else look.ink, color
            away = "FFFFFF" if contrast(ink, "FFFFFF") > contrast(ink, "000000") else "000000"
            color = next((c for k in range(0, 100, 6) if contrast(ink, c := looks.mix(asked, away, k / 100)) >= 4.5), away)
        self._put(**{key: color})
        if key == "header_fill" and "header_ink" not in self.suit.changes or key == "header_fill" and contrast(look_of(self.suit, self.read).header_ink, color) < 3:
            self._put(header_ink=looks.on(color))
        if key == "line_color" and look.lines == "none":
            self._put(lines="rows")
        return f"{NAMES[key]} #{color}"

    def do_size(self, a):
        key, value = SIZES[a["what"]], str(a["value"]).strip().lower()
        now = getattr(look_of(self.suit, self.read), key)
        size = now * 1.15 if value == "bigger" else now / 1.15 if value == "smaller" else float(value.replace("pt", "").replace(",", ".").strip())
        size = min(max(round(size * 2) / 2, 6), 40)
        self._put(**{key: size})
        return f"{NAMES[key]} {size:g}"

    def do_font(self, a):
        font, size = _font_size(str(a["value"]))
        size = size and min(max(round(size * 2) / 2, 6), 40)
        self._put(font=font, **({"size": size} if size else {}))
        return f"Font {font}{f', text size {size:g}' if size else ''}"

    def do_lines(self, a):
        self._put(lines=a["as"])
        return {"none": "No lines", "rows": "Lines under the rows", "grid": "Lines around every cell"}[a["as"]]

    def do_text(self, a):
        done = {"justify": "Text justified, tables stay as they are", "left": "Text on the left", "center": "Text centered", "right": "Text on the right", "document": "Text as in the document"}[a["as"]]
        self.suit = replace(self.suit, text="" if a["as"] == "document" else a["as"])
        return done

    def do_headings(self, a):
        done = {"left": "Headings on the left", "center": "Headings centered", "right": "Headings on the right"}[a["as"]]
        self._put(heading_align=a["as"])
        return done

    def do_table_header(self, a):
        done = {"left": "Table header on the left", "center": "Table header centered", "column": "Table header like the cells below"}[a["as"]]
        self._put(header_align=a["as"])
        return done

    def do_negative(self, a):
        self._put(negative=a["as"])
        return {"minus": "Negative numbers with a minus", "red": "Negative numbers in red", "brackets": "Negative numbers in brackets"}[a["as"]]

    def do_totals(self, a):
        self._put(total_line=a["as"])
        return {"none": "No line at the totals", "thin": "Thin line at the totals", "double": "Double line at the totals"}[a["as"]]

    def do_switch(self, a):
        key, on = SWITCHES[a["what"]], a["on"] == "yes"
        if key == "live":
            self.suit = replace(self.suit, live=on)
        elif key == "band":
            look = look_of(self.suit, self.read)
            self._put(band=(look.band or looks.mix(look.header_fill or look.title_ink, "FFFFFF", 0.92)) if on else "")
        else:
            self._put(**{key: on})
        what = a["what"][:1].upper() + a["what"][1:]
        return f"{what}: {'on' if on else 'off'}"

    def do_column(self, a):
        t = self._tables(a["table"])[0]
        c, value = self._column(t, a["column"]), str(a["value"]).strip()
        if t.columns[c].kind != "number":
            raise Refused(f"The column \"{t.heads[c] or c + 1}\" holds words, not numbers.")
        if a["set"] == "decimals":
            new = {"digits": min(max(int(float(value)), 0), 6)}
            least = max((v.digits for r in t.values if (v := r[c]) is not None and v.number is not None), default=0)
            if new["digits"] < least:                          # the full number stays in the cell
                self.out.failed.append(f"\"{t.heads[c]}\" shows rounded numbers now. The cells keep the full ones.")
        else:
            unit = "" if value.lower() == "none" else value[:8]
            if unit == "%" and t.columns[c].unit != "%":
                raise Refused("Turning plain numbers into percent would change their value.")
            new = {"unit": unit}
        old = self.suit.columns.get((t.name, c), {})
        self.suit = replace(self.suit, columns={**self.suit.columns, (t.name, c): {**old, **new}})
        return f"{t.heads[c] or 'Column'}: " + (f"{new['digits']} decimals" if "digits" in new else f"unit {new['unit'] or 'none'}")

    def do_mark(self, a):
        test, value, color = a["test"], str(a.get("value", "")).strip(), _color(str(a["color"]))
        if test not in TESTS:
            raise Refused("I do not know this rule.")
        if test in ("above", "below"):
            value = _amount(value)
        elif test in ("equals", "contains") and not value:
            raise Refused("Which word should be marked?")
        new, where = [], []
        for t in self._tables(a["table"]):
            c = None if a["column"] == "all" else self._column(t, a["column"])
            if c is not None and test in ("above", "below", "negative") and t.columns[c].kind != "number":
                raise Refused(f"The column \"{t.heads[c] or c + 1}\" holds words, not numbers.")
            new.append({"sheet": t.name, "column": c, "test": test, "value": value, "color": color})
            where.append(t.heads[c] if c is not None and t.heads[c] else self.name(t))
        self.suit = replace(self.suit, marks=(*[m for m in self.suit.marks if {**m, "color": ""} not in [{**n, "color": ""} for n in new]], *new)[-200:])
        rule = {"negative": "negative numbers", "empty": "empty cells", "above": f"above {value}", "below": f"below {value}", "equals": f"\"{value}\"", "contains": f"with \"{value}\""}[test]
        return f"Marked in #{color}: {rule}" + (f" in {where[0]}" if len(where) == 1 else "")

    def do_unmark(self, a):
        if not self.suit.marks:
            raise Refused("There are no color rules.")
        self.suit = replace(self.suit, marks=())
        return "Color rules removed"

    def do_rename(self, a):
        if self.suit.layout == "one" and self.suit.kind == "xlsx":
            name = sheet_name(str(a["name"]), set())
            self.suit = replace(self.suit, names={**self.suit.names, "": name})
            return f"Sheet \"{name}\""
        t = self._tables(a["table"])[0]
        name = sheet_name(str(a["name"]), {self.name(x).lower() for x in self.tables if x is not t})
        self.suit = replace(self.suit, names={**self.suit.names, t.name: name})
        return f"Sheet \"{name}\""

    def do_sheets(self, a):
        self.suit = replace(self.suit, layout=a["as"])
        return "One sheet for each table" if a["as"] == "tables" else "Everything on one sheet"

    def do_undo(self, a):
        self.out.undo = True

    # ── new sheets ───────────────────────────────────────────────────────────────────────────────
    def circuit(self):
        """The parts and lines when the document is a circuit diagram. It is read only once."""
        if not hasattr(self.read, "plan"):
            self.read.plan = None
            if self.source is not None and self.source.suffix.lower() == ".pdf":
                self.progress("Reading the drawing")
                try:
                    self.read.plan = circuit.read(self.source)
                except Exception:  # noqa: BLE001 - drawings can be anything, and the rest of the chat works without them
                    log.exception("no circuit in %s", self.source.name)
                self.progress("Reading your request")
        return self.read.plan

    def has_pins(self) -> bool:
        text = " ".join(gather._lines(self.read.content))[:200_000]
        return bool(re.search(r"\bpins?\b|\bpinout\b|\bGPIO", text, re.I) and re.search(r"\bU\d{1,3}\b|\bIC\d{0,3}\b|\bSPI\b|\bI2C\b|\bUART\b", text))

    def _add(self, one: dict):
        if self.suit.kind != "xlsx":
            raise Refused("New sheets need an Excel workbook, and this is a PDF.")
        if len(self.suit.extras) >= 30:
            raise Refused("There are many new sheets already. Take some away first.")
        if one not in self.suit.extras:
            self.suit = replace(self.suit, extras=(*self.suit.extras, one))

    def do_pins(self, a):
        plan, wish = self.circuit(), f"{a.get('parts') or ''}"
        if plan is None:
            return self._pins_from_words()
        parts = extra.chosen(plan, wish)
        if parts == plan.chips or not wish.strip():             # the user may have named them, and the model not
            parts = extra.chosen(plan, self.request)
        before = [e for e in self.suit.extras if e["kind"] == "pins" and not e.get("words")]
        there = {p["ref"] for e in before for p in e["parts"]}
        parts = [p for p in plan.parts if p.ref in there or any(p is q for q in parts)]
        one = extra.pins(plan, parts)
        if before:                                              # it keeps its place
            self.suit = replace(self.suit, extras=tuple(one if e is before[0] else e for e in self.suit.extras if e is before[0] or e not in before))
        self._add(one)
        if self.suit == self.before:
            self.same = True
            return f"The sheet “{self.read.words.ic_pins if one['ics'] else self.read.words.pins}” shows this already"
        unclear = sum(not (x["net"] or x["to"] or x["open"]) for p in one["parts"] for x in p["left"] + p["right"])
        if unclear:
            self.out.failed.append(f"{unclear} pins are marked, because the drawing does not show clearly where they go." if unclear > 1 else "1 pin is marked, because the drawing does not show clearly where it goes.")
        return f"Pins of {', '.join(p['ref'] for p in one['parts'][:12])}{' …' if len(one['parts']) > 12 else ''}, read from the lines of the drawing"

    def _pins_from_words(self):
        """No drawing to follow, but a text that says which pin goes where"""
        got, empty = gather.table(self.read.content, self.llm, f"{self.request}. One row for every pin of every part.", self.progress, ["Part", "Type", "Pin", "Name of the pin", "Connected to"])
        parts = {}
        for ref, what, n, name, to in got["rows"]:
            if ref and (n or name):
                p = parts.setdefault(ref, {"ref": ref, "what": what, "page": 0, "all": []})
                p["what"] = p["what"] or what
                p["all"].append({"n": n, "name": name, "net": "", "to": [to] if to else [], "open": False, "hue": ""})
        if not parts:
            raise Refused("The document does not say which pins are connected to what.")
        for p in parts.values():
            some = sorted(p.pop("all"), key=lambda x: int(x["n"]) if x["n"].isdigit() else 999)
            half = (len(some) + 1) // 2
            p["left"], p["right"] = some[:half], some[half:][::-1]
        self._add({"kind": "pins", "parts": list(parts.values())[:extra.MOST_PARTS], "ics": False, "words": True})
        self._left_empty(empty)
        return f"Pins of {', '.join(list(parts)[:12])}, from the words of the document"

    def _left_empty(self, n: int):
        if n:
            self.out.failed.append(f"{n} cells stayed empty: the AI wanted to write something there that the document does not say." if n > 1 else "1 cell stayed empty: the AI wanted to write something there that the document does not say.")

    def do_calc(self, a):
        """A column from other columns: the model only says which, and Klade calculates it as a live formula"""
        from ..calc import formula, work
        from ..calc.table import by_numbers, data_of
        t = self._tables(a["table"])[0]
        n = next(i for i, x in enumerate(self.read.tables) if x is t)
        before = next((e for e in self.suit.extras if e["kind"] == "calc" and e["table"] == n), None)
        name = " ".join(str(a.get("name") or "").replace("[", "(").replace("]", ")").split())[:40]
        data = before["state"]["tables"][0] if before else data_of(t, self.name(t))
        if data is None or not name:
            raise Refused("One part of the request was not clear.")
        one = {"name": name, "formula": by_numbers(str(a.get("formula") or ""), data["heads"]), "kind": "percent" if a.get("show") == "percent" else "money"}
        own = [*(before["state"]["own"] if before else []), one]
        state = {"tables": [data], "table": 0, "calc": "own", "fields": {}, "day": "2026-01-01", "own": own, "by": None, "keep": "TOTAL" not in " ".join(o["formula"] for o in own).upper()}
        if not state["keep"]:                                   # the sum of a column must not have its totals in it
            from ..helpers.base import totals
            state["tables"] = [data_of(t, self.name(t), totals(t))]
        try:
            work.Result(work.Case(state, self.read.words.code))
        except (UserError, formula.FormulaError) as e:
            raise Refused(str(e)) from e
        new = {"kind": "calc", "table": n, "name": before["name"] if before else self.read.words.calculation, "state": state}
        if before:
            self.suit = replace(self.suit, extras=tuple(new if e is before else e for e in self.suit.extras))
        else:
            self._add(new)
        return f"New column “{name}” = {one['formula']}"

    def do_table(self, a):
        if self.circuit() is not None and _PINS.search(self.request):
            return self.do_pins({"parts": ""})
        if self.suit.kind != "xlsx":
            return self.do_new(a)
        about = str(a.get("about") or "").strip()
        got, empty = gather.table(self.read.content, self.llm, self.request if len(self.request) >= len(about) else f"{self.request} ({about})", self.progress)
        if not got["rows"]:
            raise Refused("The document does not say anything about that, so there is no new table.")
        self._add({"kind": "table", "name": got["title"] or "Table", **got})
        self._left_empty(empty)
        return f"New sheet “{got['title'] or 'Table'}” with {len(got['rows'])} rows from the document"

    def do_chart(self, a):
        if self.circuit() is not None and _PINS.search(self.request):
            return self.do_pins({"parts": ""})
        every, look, made = a.get("table") == "all", look_of(self.suit, self.read), []
        for t in self._tables(a["table"])[:12]:
            numbers = [c for c in range(len(t.columns)) if extra.counts(t, c)]
            names = [c for c, col in enumerate(t.columns) if col.kind != "number" and any(r[c] is not None and re.search(r"[^\W\d_]", r[c].text) for r in t.body)] or [c for c in range(len(t.columns)) if c not in numbers]
            labels = names[0] if names else 0
            values = [c for c in numbers if c != labels]
            if not every:                                       # what the model chose, where that makes sense
                asked = [c for v in a.get("values") or [] if 0 <= (c := self._column(t, v)) and c in numbers]
                values = list(dict.fromkeys(asked)) or values
                wish = self._column(t, a["labels"]) if a.get("labels") else labels
                labels = wish if wish not in values else labels
            rows = None
            if not every and (words := [w.strip().lower() for w in re.split(r"[;\n]", str(a.get("rows") or "")) if w.strip()]) and words != ["all"]:
                rows = [r for r in range(len(t.body)) if t.body[r][labels] is not None and any(w in t.body[r][labels].text.lower() for w in words)]
                if not rows:
                    raise Refused(f"No row of \"{self.name(t)}\" fits “{'; '.join(words)[:60]}”.")
            try:
                made.append(extra.chart(t, a.get("type") or "column", labels, values[:8], "" if every else " ".join(str(a.get("title") or "").split())[:90], look, rows, self.read.marks))
            except ValueError:
                if not every:
                    raise Refused(f"\"{self.name(t)}\" has no numbers for a chart.") from None
        if not made:
            raise Refused("The tables have no numbers for a chart.")
        for one in made:
            self._add(one)
        if a.get("type") == "pie" and any(one["type"] != "pie" for one in made):
            self.out.failed.append("A pie cannot show numbers below zero, so there are bars instead.")
        return f"{len(made)} new charts" if len(made) > 1 else f"New chart: {made[0]['title']}"

    def do_drop(self, a):
        if not self.suit.extras:
            raise Refused("There are no new sheets to take away.")
        self.suit = replace(self.suit, extras=())
        return "New sheets taken away"

    def do_new(self, a):
        if self.suit.kind == "xlsx" and self.circuit() is not None and _PINS.search(self.request):
            return self.do_pins({"parts": ""})
        self.out.elsewhere = "write"
        raise Refused("This chat cannot do that. A new file from the same document can have it.")

    def do_cannot(self, a):
        if _NEW.search(self.request) or self.suit.kind == "xlsx" and _PINS.search(self.request) and self.circuit() is not None:       # a small model says no where it could be done
            return self.do_new(a)
        raise Refused(str(a.get("why") or "I cannot do that.")[:300])


def _amount(text: str) -> str:
    """1 000,50 EUR -> 1000.5"""
    m = re.fullmatch(r"[^\d\-−]*([-−]?)(\d[\d .,\u00a0]*)\D*", text)
    if not m:
        raise Refused(f"\"{text[:30]}\" is not a number to compare with.")
    raw = re.sub(r"[ \u00a0]", "", m[2]).rstrip(".,")
    if "," in raw and "." in raw:
        raw = raw.replace(".", "").replace(",", ".") if raw.rfind(",") > raw.rfind(".") else raw.replace(",", "")
    elif re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", raw):
        raw = re.sub(r"[.,]", "", raw)
    try:
        return f"{float(raw.replace(',', '.')) * (-1 if m[1] else 1):.10g}"
    except ValueError:
        raise Refused(f"\"{text[:30]}\" is not a number to compare with.") from None
