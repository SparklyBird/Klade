import json
import re
from typing import Callable, Optional


class LLMError(Exception):
    """Provider / model failure. Message is safe to show to the user."""


def strip_thinking(text: str) -> str:
    """Drop a reasoning model's <think> part. An unclosed block is kept: the answer may be inside it."""
    t = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    return t.rsplit("</think>", 1)[-1] if "</think>" in t else t.replace("<think>", "")


def _salvage(t: str) -> Optional[dict]:
    """A reply cut off by the token limit: keep the complete list entries, drop the broken tail."""
    stack, in_str, esc, best = [], False, False, None
    for i, c in enumerate(t):
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
        elif c == '"':
            in_str = True
        elif c in "{[":
            stack.append(c)
        elif c in "}]" and stack:
            stack.pop()
            if stack == ["{", "["]:
                best = i + 1
    if best is None:
        return None
    try:
        return json.loads(t[:best] + "]}", strict=False)
    except ValueError:
        return None


def parse_json(text: str, allow_cut: bool = False) -> dict:
    """Pull the first JSON object out of a model reply (handles <think> blocks, ``` fences and chatter).
    allow_cut accepts a reply that hit the token limit, minus its incomplete last entry."""
    t = re.sub(r"^```(?:json)?\s*|\s*```\s*$", "", strip_thinking(text).strip(), flags=re.I)
    try:
        v = json.loads(t, strict=False)   # raw line breaks inside strings are fine
        if isinstance(v, dict):
            return v
    except ValueError:
        pass
    start = t.find("{")
    if start < 0:
        raise ValueError("no JSON object")
    depth, in_str, esc = 0, False, False
    for i in range(start, len(t)):
        c = t[i]
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
        elif c == '"':
            in_str = True
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return json.loads(t[start:i + 1], strict=False)
    kept = _salvage(t[start:]) if allow_cut else None
    if kept is not None:
        return kept
    raise ValueError("unterminated JSON")


_NOTHING = object()


def shaped(value, schema: Optional[dict]):
    """The reply in the shape that was asked for. Cloud models and broken grammars send null for an empty list or a number for a word,
    and every place that reads a reply would have to expect that. What cannot be used is left out."""
    if not schema:
        return value
    if "const" in schema or "enum" in schema:
        return value if isinstance(value, (str, int, float, bool)) else _NOTHING
    for k in ("oneOf", "anyOf"):
        if k in schema:
            fits = [s for s in schema[k] if s.get("type") != "object" or isinstance(value, dict) and all(value.get(p) == w["const"] for p, w in s.get("properties", {}).items() if "const" in w)]
            return shaped(value, fits[0]) if fits else _NOTHING
    kind = schema.get("type")
    if isinstance(kind, list):
        if value is None and "null" in kind:
            return None
        kind = next((k for k in kind if k != "null"), None)
    if kind == "object":
        if not isinstance(value, dict):
            return _NOTHING
        out = dict(value)
        for name, s in schema.get("properties", {}).items():
            if name not in value and s.get("type") != "array":
                continue                                        # who reads it knows what a missing one means
            got = shaped(value.get(name), s)
            if got is _NOTHING:
                out.pop(name, None)
            else:
                out[name] = got
        return out
    if kind == "array":
        return [x for v in value if (x := shaped(v, schema.get("items"))) is not _NOTHING] if isinstance(value, list) else []
    if kind == "string":
        return value if isinstance(value, str) else str(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else "" if value is None else _NOTHING
    if kind in ("integer", "number"):
        if isinstance(value, str) and re.fullmatch(r"\s*-?\d{1,15}(\.\d+)?\s*", value):
            value = float(value)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return _NOTHING
        return int(value) if kind == "integer" and abs(value) < 1e15 else value
    return value


class LLM:
    name = "llm"
    context_tokens = 100_000
    max_output_tokens = 8192
    is_local = False
    on_tokens: Optional[Callable[[int, float], None]] = None   # (tokens so far, tokens per second)
    cut_replies = 0                                            # replies shortened by the token limit
    circled = False                                            # the last reply was stopped, because the model wrote the same again and again
    heat = 0.1                                                 # how freely a local model chooses its words
    on_reply: Optional[Callable[[str, str], None]] = None      # (request, raw reply), for the test tool
    should_stop: Optional[Callable[[], bool]] = None           # polled while a local model writes
    blind: str = ""                                            # why the model cannot look at pictures, empty when it can

    def count_tokens(self, text: str) -> Optional[int]:
        """Exact token count, or None when the model runs elsewhere."""
        return None

    def complete(self, system: str, user: str, max_tokens: int, schema: Optional[dict] = None, images=()) -> str:
        """images: PNG files as bytes, for models that are not blind."""
        raise NotImplementedError

    @staticmethod
    def _fit(data: dict, schema: Optional[dict]) -> dict:
        got = shaped(data, schema)
        return got if isinstance(got, dict) else {}

    def complete_json(self, system: str, user: str, max_tokens: int = 4096,
                      schema: Optional[dict] = None, images=()) -> dict:
        max_tokens = min(max_tokens, self.max_output_tokens)
        self.circled, first = False, None
        for attempt in range(2):
            u = user if attempt == 0 else user + "\n\nYour previous reply repeated the same words again and again. Write every entry only once and stop when all is said." if self.circled else (
                user + "\n\nYour previous reply was not valid JSON (it may have been cut off). "
                       "Reply again with ONLY valid JSON and fewer items.")
            self.heat, self.circled = 0.5 if self.circled else 0.1, False
            try:
                raw = self.complete(system, u, max_tokens, schema, images=images) if images else self.complete(system, u, max_tokens, schema)
            finally:
                self.heat = 0.1
            if self.on_reply:
                self.on_reply(u, raw)
            if self.circled and attempt == 0:                   # the only case where asking a local model again is worth the time
                first = raw
                continue
            if self.circled and first is not None and len(first) > len(raw):
                raw = first                                     # both went in circles: the one that got further
            try:
                return self._fit(parse_json(raw), schema)
            except ValueError:
                if not self.is_local and attempt == 0:
                    continue
            try:   # asking again costs minutes on a local model, so keep what is complete
                data = parse_json(raw, allow_cut=True)
                self.cut_replies += 1
                return self._fit(data, schema)
            except ValueError:
                continue
        raise LLMError("The model did not return valid JSON. Try a stronger model or a smaller chunk size.")
