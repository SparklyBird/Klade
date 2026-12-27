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
            for word, action in (("green", {"do": "main", "value": "darkgreen"}), ("above", {"do": "mark", "table": "all", "column": "all", "test": "above", "value": "1000", "color": "red"}), ("lines", {"do": "lines", "as": "grid"}), ("arial", {"do": "font", "value": "Arial"})):
                if word in said:
                    return {"actions": [action]}
            return {"actions": [{"do": "cannot", "why": "I only change the look."}]}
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
        if system.startswith("You write a file") or system.startswith("You plan a longer file"):
            if "parts" in (schema or {}).get("properties", {}):
                return {"title": "Apple pie", "subtitle": "", "parts": [{"heading": h, "about": "What matters."} for h in ("Dough", "Apples", "Baking", "Serving")]}
            blocks = [{"kind": "heading", "text": "Ingredients"}, {"kind": "table", "rows": [["Ingredient", "Amount"], ["Flour", "250 g"], ["Apples", "1.2 kg"], ["Flurbiton", "1 g"]]}, {"kind": "steps", "items": ["Make the dough.", "Chill it for 30 minutes.", "Bake for 45 minutes."]}, {"kind": "text", "text": "Serve it warm."}]
            return {"title": "Apple pie", "subtitle": "For 8 people", "blocks": blocks}
        return {}
