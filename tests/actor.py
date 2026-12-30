"""A model that is played by rules, so everything that needs the AI can be tested without one. Moods:

    good     sensible answers, made from what Klade sent
    wild     answers in the right shape with nonsense inside, as a small model under a grammar gives them
    broken   words instead of JSON, half answers, errors
"""
import json
import random
import re
import time

from app.llm.base import LLM, LLMError

JUNK = ["", " ", "0", "-1", "999999999999", "null", "NaN", "…", "<1>", "</1>", "**bold**", "# x", "a" * 300, "Ā" * 50, "\\", "\"", "'; --", "<b>x</b>", "{x}", "[Person 1]", "\u2588" * 6, "\u202e", "🚢", "1.", "50%", "12.13.2025", "31.02.2025", "n", "\n\n", "\t"]
FITTING = {"color": ["dark green", "#1F4E79", "red", "white", "F2B705", "none", "greenish"], "value": ["dark blue", "#FFEEAA", "12", "0", "2", "1000", "1 000,50", "11.5", "Arial", "Calibri", "none", "EUR", "%", "tide", "Q1"], "column": ["1", "2", "3", "all"], "size": ["12", "40", "8.5"]}


class Actor(LLM):
    name, context_tokens, max_output_tokens, is_local = "actor", 8192, 2500, True

    def __init__(self, mood: str = "good", seed: int = 0, pause: float = 0.0):
        self.mood, self.rand, self.pause, self.asked = mood, random.Random(seed), pause, []

    def complete(self, system, user, max_tokens, schema=None, images=()):
        self.asked.append((system[:60], user))
        for _ in range(int(self.pause * 10)):
            time.sleep(0.1)
            if self.should_stop and self.should_stop():
                raise LLMError("Cancelled")
        if self.mood == "broken":
            kind = self.rand.randrange(6)
            if kind == 0:
                raise LLMError("The model stopped.")
            if kind == 1:
                return "I am sorry, I cannot do that."
            if kind == 2:
                return ""
            if kind == 3:
                return "[]"
            if kind == 4:
                return json.dumps(self.random(schema or {"type": "object"}, user))[:self.rand.randrange(3, 200)]
            return json.dumps({"something": "else", "items": None, "points": 5, "actions": "none", "slides": {}})
        if self.mood == "wild":
            return json.dumps(self.random(schema or {"type": "object", "properties": {}}, user), ensure_ascii=False)
        return json.dumps(self.good(system, user, schema), ensure_ascii=False)

    # ── anything that has the shape ──────────────────────────────────────────────────────────────
    def words(self, user: str) -> str:
        r = self.rand
        if r.random() < 0.3:
            return r.choice(JUNK)
        lines = [x for x in user.split("\n") if x.strip()] or ["x"]
        line = r.choice(lines).split()
        a = r.randrange(len(line))
        text = " ".join(line[a:a + r.randrange(1, 14)])
        return text if r.random() < 0.7 else re.sub(r"\d", lambda m: str(r.randrange(10)), text)

    def random(self, schema: dict, user: str, deep: int = 0):
        r = self.rand
        if "const" in schema:
            return schema["const"]
        if "enum" in schema:
            return r.choice(schema["enum"])
        for k in ("oneOf", "anyOf"):
            if k in schema:
                return self.random(r.choice(schema[k]), user, deep + 1)
        kind = schema.get("type", "string")
        kind = r.choice(kind) if isinstance(kind, list) else kind
        if kind == "object":
            return {k: r.choice(FITTING[k]) if k in FITTING and v.get("type") == "string" and "enum" not in v and r.random() < 0.8 else self.random(v, user, deep + 1) for k, v in schema.get("properties", {}).items()}
        if kind == "array":
            least, most = schema.get("minItems", 0), schema.get("maxItems", 12)
            return [self.random(schema.get("items", {}), user, deep + 1) for _ in range(r.randint(least, max(least, min(most, 12 if deep < 3 else 5))))]
        if kind == "integer":
            return r.choice([0, 1, 2, 3, 5, -1, 40, 10 ** 9])
        if kind == "number":
            return r.choice([0, 1.5, -2, 1e12])
        if kind == "boolean":
            return r.random() < 0.5
        if kind == "null":
            return None
        return self.words(user)

    # ── a careful model ──────────────────────────────────────────────────────────────────────────
    def good(self, system: str, user: str, schema) -> dict:
        numbered = lambda body: [(int(n), t) for n, t in re.findall(r"^(\d+)\. (.*)$", body, re.M)]
        part = lambda name: user.split(name + "\n", 1)[1].split("\n\n")[0] if name + "\n" in user else ""
        if system.startswith("You extract facts"):
            points, figures = [], []
            for line in user.split("EXCERPT:", 1)[-1].splitlines():
                line = line.lstrip("- ").strip()
                if m := re.fullmatch(r"(Q\d) \| ([\d.]+)", line):
                    figures.append({"label": "Revenue", "category": m[1], "value": m[2], "unit": "EUR m", "quote": line})
                elif not re.match(r"\[p\.\d+\]|#", line) and len(line.split()) > 6 and "|" not in line:
                    points.append({"text": line, "quote": line, "topic": "Results"})
            return {"points": points[:12], "figures": figures}
        if system.startswith("You design a slide deck"):
            points, figures = re.findall(r"^(p\d+) ", user, re.M), re.findall(r"^(f\d+) ", user, re.M)
            slides = [{"title": f"Findings {i // 2 + 1}", "type": "bullets", "point_ids": points[i:i + 2]} for i in range(0, len(points), 2)]
            return {"deck_title": "Annual Report 2025", "deck_subtitle": "Summary", "slides": slides + [{"title": "Revenue by quarter", "type": "chart", "chart_type": "bar", "figure_ids": figures}] * bool(figures)}
        if system.startswith("You write the titles"):
            n = schema["properties"]["titles"].get("minItems", 1) if schema and "titles" in schema.get("properties", {}) else 1
            return {"deck_title": "Harbour towns lead the year", "deck_subtitle": "2025", "mood": "fresh", "titles": [["Sales peak in summer", "One region stands out", "Costs follow the season"][i % 3] for i in range(n)]}
        if system.startswith("You are the editor inside Klade"):
            said = (re.search(r"REQUEST: (.*)", user) or [0, ""])[1].lower()
            here = (re.search(r"OPEN SLIDE: (\d+)", user) or [0, "2"])[1]
            n = re.findall(r"\d+", said)
            for word, action in (("red", {"do": "format", "slides": ["all"], "part": "title", "set": "color", "value": "dark red"}), ("shorten", {"do": "rework", "slides": [n[0] if n else here], "what": "lines", "how": "shorter"}),
                                 ("end", {"do": "move", "slide": n[0] if n else here, "after": "3"}), ("add", {"do": "add", "about": "boats and the pier", "slide": "new", "after": "2", "lines": "3"}), ("?", {"do": "answer", "question": said}),
                                 ("ember", {"do": "design", "name": "ember"}), ("delete", {"do": "delete", "slides": [n[0] if n else here]})):
                if word in said:
                    return {"actions": [action]}
            return {"actions": [{"do": "cannot", "why": "I am not sure which slide you mean."}]}
        if system.startswith("You change how an Excel"):
            said = (re.search(r"REQUEST: (.*)", user) or [0, ""])[1].lower()
            can = json.dumps(schema or {})
            if "pin" in said and '"pins"' in can:
                return {"actions": [{"do": "pins", "parts": "connectors" if "connector" in said else "ICs"}]}
            if "table of" in said and '"about"' in can:
                return {"actions": [{"do": "table", "about": said}]}
            if "chart" in said and '"chart"' in can:
                return {"actions": [{"do": "chart", "table": "all" if "each" in said else "t1", "type": next((k for k in ("pie", "line", "bar") if k in said), "column"), "labels": "c1", "values": ["c2", "c3"] if '"c3"' in can else ["c1"], "rows": "all", "title": ""}]}
            for word, action in (("green", {"do": "main", "value": "darkgreen"}), ("above", {"do": "mark", "table": "all", "column": "all", "test": "above", "value": "1000", "color": "red"}), ("lines", {"do": "lines", "as": "grid"}), ("arial", {"do": "font", "value": "Arial"})):
                if word in said:
                    return {"actions": [action]}
            return {"actions": [{"do": "cannot", "why": "I only change the look."}]}
        if system.startswith("You make one table"):
            lines = [x for x in user.split("TEXT\n", 1)[1].split("\n\nWISH:")[0].split("\n") if re.search(r"[A-Za-z]{3}", x)][:12]
            wide = user.split("COLUMNS: ", 1)[1].split("\n")[0].count("|") + 1 if "COLUMNS: " in user else 2
            return {"title": "People and numbers", "columns": ["Who or what", "In numbers"], "rows": [[" ".join(x.split()[:3]), (re.findall(r"\d[\d.,]*\d", x) or ["Atlantis 77"])[0], *[""] * (wide - 2)] for x in lines]}
        if system.startswith("You change the wording"):
            return {"title": "Shorter", "lines": [" ".join(t.split()[:9]) for _, t in numbered(user)]}
        if system.startswith("You write facts"):
            lines = [x.strip() for x in user.splitlines() if len(x.split()) > 6 and re.search(r"\d", x)]
            return {"points": [{"text": x, "quote": x} for x in lines[-2:]], "title": "Boats and the pier"}
        if system.startswith("You look at a picture"):
            return {"found": "yes", "answer": "A blue frame with three lines of text."}
        if system.startswith("You answer a question from passages"):
            lines = [x.strip() for x in part("PASSAGES").splitlines() if re.search(r"\d", x) and len(x.split()) > 4]
            return {"found": "yes" if lines else "no", "quote": lines[0] if lines else "", "answer": lines[0] if lines else ""}
        if system.startswith("You answer questions about documents"):
            lines = [x for x in part("PASSAGES").splitlines() if re.search(r"\d", x) and len(x.split()) > 5 and not x.startswith("#")]
            return {"found": "yes", "quotes": lines[:2], "answer": lines[0]} if lines and "president" not in user.lower() else {"found": "no", "quotes": [], "answer": ""}
        if system.startswith("A document has to be searched"):
            return {"words": ["boats", "contract"]}
        if system.startswith("You are a proofreader"):
            fix = {"teh": "the", "Teh": "The", "recieve": "receives", "evry": "every", "yaer": "year", "opend": "opened", "bevore": "before", "ofen": "often", "long-term": "short-term"}
            return {"items": [{"n": n, "text": new} for n, t in numbered(part("TEXTS")) if (new := re.sub("|".join(fix), lambda m: fix[m[0]], t)) != t]}
        if system.startswith("You are a strict proofreader"):
            return {"items": [{"n": n, "right": "B"} for n in sorted({int(x) for x in re.findall(r"^(\d+)\. [AB]:", user, re.M)})]}
        if system.startswith("Some words in these"):             # finds nothing better
            return {"items": [{"n": n, "text": t.split("   (")[0]} for n, t in numbered(part("TEXTS"))]}
        if system.startswith("You are a professional translator"):
            return {"items": [{"n": n, "text": re.sub(r"[a-zA-Z]{4,}", lambda m: m[0][::-1].lower(), t)} for n, t in numbered(part("TEXTS"))]}
        if system.startswith("You find private data"):
            return {"people": [x for x in ("Anna Miller", "Peter Smith") if x in user], "companies": [], "places": []}
        if system.startswith("You give short names"):
            return {"items": [{"n": n, "name": " ".join(t.split()[:4]), "matters": "yes"} for n, t in numbered(user)]}
        if system.startswith("You carry out what the user wants"):
            return {"actions": self.act(user)}
        if system.startswith("You plan which jobs"):
            return {"steps": [{"job": "hide", "wish": "leave the names of companies visible", "language": "", "kind": ""}, {"job": "translate", "wish": "", "language": "Latvian", "kind": ""}], "cannot": ""} if "hide" in user.split("REQUEST:")[1].split("\n")[0] else {"steps": [], "cannot": "I cannot do that."}
        if system.startswith("You read one receipt"):
            text = user.split("RECEIPT\n")[1]
            goods = [m.lower() for m in re.findall(r"^([^\W\d_][^\W\d_ ]+)(?: [^\W\d_]+)*(?: [\d,.]+ \S+)? {2,}.*\d", text, re.M) if not re.search(r"(?i)total|kop|summa|card|cash|change|nr|vat|pvn|atlaide|banka", m)]
            return {"shop": text.split("\n")[0], "date": "", "total": "", "vat": "", "what": ", ".join(goods[:3]) or ("diesel" if "diesel" in text.lower() else "ropes and paint"), "category": next((k for k, w in (("food", "bread"), ("transport", "diesel"), ("eating", "soup")) if w in text.lower()), "shopping")}
        if system.startswith("You help a bookkeeper"):
            return {"items": [{"n": n, "account": "7770" if "7770 " in user else "?"} for n, _ in numbered(part("ROWS"))]}
        if system.startswith("You explain to the owner"):
            name, number = re.search(r"^(.+?): \S+ ([\d\u00a0 ]+)", part("NUMBERS"), re.M).groups()
            if why := next((x for x in re.split(r"(?<=[a-z]\.) |\n", part("PASSAGES")) if " because " in x), ""):
                return {"text": why, "quotes": [why]}
            return {"text": f"{name}: {number.strip()}.", "quotes": [x for x in part("PASSAGES").splitlines() if len(x.split()) > 6 and "|" not in x][:1]}
        if system.startswith("You edit a part") or system.startswith("You change one text"):
            return {"text": " ".join(re.split(r"(?<=[.!?])\s+", part("TEXT"))[:2])}
        if system.startswith("You look for places of a document"):
            some = numbered(user)
            return {"pairs": [{"a": a, "b": b, "why": "They do not fit."} for i, (a, x) in enumerate(some) for b, y in some[i + 1:] if self.against(x, y) or "berth" in x and "berth" in y][:5]}
        if system.startswith("You compare a note on a circuit"):
            note = user.split("\nNOTE", 1)[1].split("\n")[1]
            wrong = "display" in note and "BUZZ" in user
            return {"note_says": note[:40], "drawing_says": "", "fits": "no" if wrong or "long cables" in note else "yes", "part": note.split()[0] if wrong or "long cables" in note else "", "why": "The line is called BUZZ." if wrong else ""}
        if system.startswith("Somebody says that a note"):
            return {"note_can_be_right": "no" if "BUZZ" in user.split("AGAINST IT", 1)[1] else "yes"}
        if system.startswith("You check whether two places"):    # the second look keeps only what is one for sure
            x, y = (re.search(rf"^PLACE {k}.*\n(.+)$", user, re.M)[1] for k in "AB")
            clash = self.against(x, y)
            return {"a_says": x[:40], "b_says": y[:40], "same_time": "yes", "both_true": "no" if clash else "yes", "why": self.why(user) if clash else ""}
        if system.startswith("Somebody compared two places"):
            return {"one_is_wrong": "no"}
        if system.startswith("You explain clauses"):
            return {"items": [{"n": n, "plain": "In short: " + " ".join(t.split()[:9]), "unusual": "yes" if n == 1 else "no", "why": "rarely seen"} for n, t in numbered(part("CLAUSES"))]}
        if system.startswith("You look through a part of a contract"):
            return {"items": [{"topic": "liability", "quote": x} for x in part("TEXT").splitlines() if len(x.split()) > 8][:1]}
        if system.startswith("You fill in a form"):
            rows = [x for x in part("DOCUMENTS").splitlines() if len(x.split()) > 5]
            return {"items": [{"n": n, "value": " ".join(rows[0].split()[:3]), "quote": rows[0]} for n, _ in numbered(part("PLACES OF THE FORM"))[:1]] if rows else []}
        if system.startswith("You give a file"):
            words = part("DOCUMENT").split()
            return {"who": " ".join(words[:2]), "what": "Letter about boats", "date": ""}
        if system.startswith("You read an e-mail"):
            lines = [x for x in user.split("\n") if len(x.split()) > 5 and ":" not in x[:12]]
            return {"points": lines[:2], "asks": [{"what": "Confirm the delivery", "quote": lines[1] if len(lines) > 1 else ""}]}
        if system.startswith("You write the draft"):
            return {"text": "Hello,\n\nthank you, we confirm it. We expect you on [day].\n\nKind regards\n[name]" if "DRAFT SO FAR" not in user else "Hello,\n\nall is fine.\n\n[name]"}
        if system.startswith("You sum up a document"):
            lines = [x.strip() for x in user.split(" OF ", 1)[1].split("\n", 1)[1].split("\n\nAt most")[0].splitlines() if len(x.split()) > 6 and x[0] != "#" and "|" not in x]
            return {"points": [{"text": " ".join(x.split()[:28]), "quote": x, "weight": 3 if re.search(r"\d", x) else 1} for x in lines[:int(re.search(r"At most (\d+)", user)[1])]] + [{"text": "The profit will be 99 million next year.", "quote": lines[0] if lines else "", "weight": 3}]}
        if system.startswith("You get the numbered points"):
            some = numbered(part("POINTS"))
            return {"short": " ".join(t.rstrip(".") + "." for _, t in some[:2]) + " It costs 77777 EUR.", "best": [n for n, _ in some]}
        if system.startswith("You turn rough notes") and "14 planks are rotten" in user:              # the example
            return {"title": "Meeting about the winter", "date": "12.01.2026", "time": "10:00", "place": "harbour office", "chair": "Anna Miller", "secretary": "", "people": ["Anna Miller", "Peter Smith", "Laura Brown"], "absent": ["Tom Green"],
                    "topics": [{"name": "Repairs on pier 2", "text": "14 planks of pier 2 are rotten. The carpenter asks for 2,400 EUR including the work. The pier also needs a new lamp."}, {"name": "Summer party", "text": "Last year there were 80 guests, and the tent was too small. The music will be discussed next time."},
                               {"name": "Members", "text": "6 members have not paid for 2025."}],
                    "decisions": ["The carpenter repairs pier 2 for 2,400 EUR.", "The summer party is on the second weekend of July, with a bigger tent."],
                    "tasks": [{"what": "Call the carpenter", "who": "Peter Smith", "due": "20.01."}, {"what": "Ask for prices of a lamp for pier 2", "who": "Laura Brown", "due": "end of the month"}, {"what": "Get three offers for a tent", "who": "Anna Miller", "due": "15.02."}, {"what": "Write to the members who have not paid", "who": "Laura Brown", "due": "this week"}],
                    "next": "26.01. at 10:00"}
        if system.startswith("You turn rough notes"):
            lines = [x.strip() for x in user.split("\n", 1)[1].split("\n\nWrite in")[0].splitlines() if x.strip()]
            said = lambda word: next((x.split(":", 1)[1].strip(" .") for x in lines if x.lower().startswith(word)), "")
            names = lambda text: [x.strip() for x in text.split(",") if x.strip()]
            tasks = [m for x in lines if (m := re.match(r"([A-Z]\w+) ((?:calls|sends|orders|checks) .*?)(?: until (.+?))?\.?$", x))]
            topics = [{"name": m[1], "text": lines[i + 1] if i + 1 < len(lines) else ""} for i, x in enumerate(lines) if (m := re.match(r"\d\. (.+)", x))]
            return {"title": lines[0].split(",")[0], "date": (re.findall(r"\d+\.\d+\.\d{4}", lines[0]) or [""])[0], "time": (re.findall(r"\d+:\d\d", lines[0]) or [""])[0], "place": said("place"), "chair": said("chair"), "secretary": "Nobody Known", "people": [*names(said("present")), "Charlie Invented"],
                    "absent": names(said("missing")), "topics": topics, "decisions": [x.split(":", 1)[1].strip() for x in lines if x.startswith("Decided")] + ["We buy 555 boats."], "tasks": [{"what": m[2], "who": m[1], "due": m[3] or ""} for m in tasks], "next": said("next meeting")}
        if system.startswith("You write a file") or system.startswith("You plan a longer file"):
            if "parts" in (schema or {}).get("properties", {}):
                return {"title": "Apple pie", "subtitle": "", "parts": [{"heading": h, "about": "What matters."} for h in ("Dough", "Apples", "Baking", "Serving")]}
            blocks = [{"kind": "heading", "text": "Ingredients"}, {"kind": "table", "rows": [["Ingredient", "Amount"], ["Flour", "250 g"], ["Apples", "1.2 kg"], ["Flurbiton", "1 g"]]}, {"kind": "steps", "items": ["Make the dough.", "Chill it for 30 minutes.", "Bake for 45 minutes."]}, {"kind": "text", "text": "Serve it warm."}]
            return {"title": "Apple pie", "subtitle": "For 8 people", "blocks": blocks}
        return {}

    @staticmethod
    def against(x: str, y: str) -> bool:
        x, y = x.lower(), y.lower()
        loans = ["no loans" in t for t in (x, y)]
        if any(loans) and not all(loans):
            return "loan" in (y if loans[0] else x)
        people = [re.findall(r"(\d+) (?:people|employees)", t) for t in (x, y)]
        return all(people) and people[0] != people[1] and "2024" not in x + y

    @staticmethod
    def why(user: str) -> str:
        return "Viens saka jā, otrs saka nē." if "in Latvian." in user else "Один говорит да, другой говорит нет." if "in Russian." in user else "One says yes, the other says no."

    # ── the chat beside a job ────────────────────────────────────────────────────────────────────
    def act(self, user: str) -> list:
        can, said = dict(re.findall(r'^- (\{"do":"(?:\w+)".*?\}) ()', user, re.M)), user.rsplit("\nREQUEST: ", 1)[1].split("\n")[0].lower()
        shapes = {json.loads(x)["do"]: json.loads(x) for x in can}
        columns = re.findall(r"FIRST LIST [^:]*: ([^|\n]+)", user)
        for words, name, more in ((("how much", "how many", "largest"), "count", {"rows": "all"}), (("leave out", "take out", "remove"), "drop", {"rows": "2"}), (("leave out", "leave"), "off", {"rows": "1"}), (("leave out",), "without", {"rows": "2"}), (("only",), "only", {"rows": "1"}),
                                  (("sort",), "order", {}), (("groceries", "food"), "category", {"rows": "rimi", "category": "food"}), (("weeks before",), "remind", {"days": 14}), (("visible",), "show", {"rows": "", "kind": "companies"}), (("bars",), "style", {"as": "bars"}),
                                  (("last page first",), "move", {"rows": "2", "after": 0}), (("confirm",), "right", {"rows": "all"}), (("right",), "right", {"rows": "1"}), (("fuel",), "account", {"rows": "1"}), (("hours",), "add", {"name": "Consulting", "count": "3", "unit": "st", "price": "50", "rate": ""}),
                                  (("30 days",), "set", {"field": "days", "value": "30"}), (("compare by",), "key", {"list": "first", "column": columns[0].strip() if columns else ""}), (("shorter",), "flow", {"rows": "2"}), (("shorter", "agree"), "reply", {}), (("today",), "today", {"rows": "4"}),
                                  (("month",), "folder", {"by": "month"}), (("everywhere",), "swap", {"old": "harbour", "new": "marina"}), (("everywhere",), "pair", {"old": "harbour", "new": "marina"}), (("shorter",), "size", {"size": "short"}), (("new task",), "task", {"what": "Paint the boats", "who": "Anna", "due": "15.02.2026"}), (("?",), "ask", {"question": said}), (("?",), "say", {"text": "It is all in the list."})):
            if name in shapes and any(w in said for w in words):
                return [{**shapes[name], **more}]
        return [{"do": "cannot", "why": "I am not sure what you mean."}]
