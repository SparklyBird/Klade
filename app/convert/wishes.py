"""Wishes from the chat for a workbook or a PDF: "make the header dark blue", "mark overdue in red". The model only picks
actions from a fixed list. It never sees or writes a number of the document, so nothing in it can change."""
import re
from dataclasses import replace
from typing import Callable, Optional

from ..chat import Outcome, Refused, _color, _font_size, _list, _object
from ..llm import LLM
from ..render.colors import contrast
from . import looks
from .suit import Read, Suit, look_of, own_copy
from .tables import sheet_name

COLORS = {"header color": "header_fill", "header text color": "header_ink", "stripe color": "band", "background color": "paper", "text color": "ink", "title color": "title_ink",
          "line color": "line_color", "total color": "total_fill", "total text color": "total_ink"}
SIZES = {"text size": "size", "header size": "header_size", "title size": "title_size"}
SWITCHES = {"bold header": "header_bold", "stripes": "band", "filter": "filter", "freeze header": "freeze", "gridlines": "gridlines", "title above table": "title",
            "bold first column": "first_bold", "bold totals": "total_bold", "status colors": "chips", "live formulas": "live"}
NAMES = {"header_fill": "Header color", "header_ink": "Header text", "band": "Stripes", "paper": "Background", "ink": "Text color", "title_ink": "Title color", "line_color": "Line color",
         "total_fill": "Total row", "total_ink": "Total text", "size": "Text size", "header_size": "Header size", "title_size": "Title size"}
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

REQUEST = """RESULT: {kind}
LOOK: {look}

TABLES
{tables}
{files}
REQUEST: {request}

Reply with ONE JSON object only: {{"actions":[...]}}"""


def _schema(tables: list, files: list) -> dict:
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
    return _object(actions=_list({"oneOf": [_object(do={"const": name}, **fields) for name, fields in kinds.items()]}))


class Tailor:
    """Carries out one request on a suit."""

    def __init__(self, read: Read, suit: Suit, llm: LLM, files: Optional[dict] = None, progress: Callable[[str], None] = lambda m: None, workdir=None):
        self.read, self.suit, self.llm, self.progress, self.workdir = read, suit, llm, progress, workdir
        self.files = {k: f for k, f in (files or {}).items() if f.path.suffix.lower() in (".xlsx", ".xlsm")}
        self.tables = read.tables[:MOST_TABLES]
        self.out, self.before, self.request = Outcome(), suit, ""

    def run(self, request: str) -> Outcome:
        self.request = request
        self.progress("Reading your request")
        shown = "\n".join(f"t{i + 1} \"{self.name(t)}\": " + ", ".join(f"c{c + 1} {(h or 'without name')[:28]}{' (numbers)' if t.columns[c].kind == 'number' else ''}" for c, h in enumerate(t.heads[:MOST_COLUMNS]))
                          for i, t in enumerate(self.tables)) or "none"
        look = look_of(self.suit, self.read)
        state = f"{'own example' if self.suit.example else self.suit.look.split('#')[0]}, header {'#' + look.header_fill if look.header_fill else 'without color'}, font {look.font} {look.size:g}, lines {look.lines}"
        files = "\nFILES\n" + "\n".join(f"{k} \"{f.name}\"" for k, f in self.files.items()) + "\n" if self.files else ""
        reply = self.llm.complete_json(SYSTEM + (EXAMPLE if self.files else ""), REQUEST.format(kind="Excel workbook" if self.suit.kind == "xlsx" else "PDF", look=state, tables=shown, files=files, request=request[:2000]),
                                       700, _schema(self.tables, list(self.files)))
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
        elif self.out.done and not self.out.undo:
            self.out.done, self.out.failed = [], [*self.out.failed, "It looks like this already."]
        elif not self.out.undo and not self.out.failed:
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

    def do_new(self, a):
        self.out.elsewhere = "write"
        raise Refused("This chat changes only the look. A new file from the same document can have that.")

    def do_cannot(self, a):
        if _NEW.search(self.request):                           # a small model says no where the other job could do it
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
