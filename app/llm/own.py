"""A model on a server of one's own: llama.cpp, LM Studio, Ollama, vLLM and whatever else speaks like OpenAI.
They all differ a little, so everything here is asked or tried first: which model runs, how much it can hold, what it may be told."""
import ipaddress
import json
import queue
import re
import threading
import time
from typing import Optional
from urllib.parse import urlsplit, urlunsplit

import httpx

from ..util import redact
from .base import LLM, LLMError
from .local import circles

_NO_TALK = re.compile(r"embed|rerank|whisper|(^|[-_/])tts([-_:]|$)", re.I)
_PATIENCE = httpx.Timeout(1800, connect=10)     # a big model on a slow PC reads for minutes before its first word
_LOADING = 300                                  # seconds to wait for a server that is still loading its model
_KNOWN: dict = {}                               # (address, model) -> what earlier answers taught about it
# What helps but is not understood everywhere, with the words of a server that complains about it. The first goes first.
_EXTRAS = (("reasoning_effort", ("reasoning",)), ("chat_template_kwargs", ("chat_template", "enable_thinking")),
           ("response_format", ("response_format", "schema", "grammar", "structured", "guided", "json_object")), ("temperature", ("temperature",)))


def address(url: str) -> str:
    """People paste what the server prints: without http, without /v1, or with the name of one function at the end."""
    url = (url or "").strip().strip("\"'").strip().rstrip("/")
    if not url:
        return ""
    if "://" not in url:
        url = "http://" + url
    try:
        p = urlsplit(url)
        host = re.sub(r"^0\.0\.0\.0(?=:|$)", "127.0.0.1", p.netloc)     # "listens everywhere" is no place to connect to
        return urlunsplit((p.scheme, host, re.sub(r"/(chat/completions|completions|models)$", "", p.path) or "/v1", "", ""))
    except ValueError:
        raise LLMError("This is not an address of a server.") from None


def near(base: str) -> bool:
    """On this PC or in the own network."""
    host = urlsplit(base).hostname or ""
    try:
        return ipaddress.ip_address(host).is_private
    except ValueError:
        return "." not in host or host.endswith((".local", ".lan", ".home", ".localhost"))


def _client(base: str, timeout) -> httpx.Client:
    return httpx.Client(timeout=timeout, trust_env=not near(base))      # a proxy for the internet does not know the own PC


def _head(key: str) -> dict:
    return {"authorization": "Bearer " + key} if key else {}


def _get(base: str, path: str, key: str, timeout=4.0, **params) -> dict:
    """An answer that only some servers have, or {}."""
    try:
        with _client(base, timeout) as c:
            r = c.get(base.removesuffix("/v1") + path, headers=_head(key), params=params or None)
        d = r.json() if r.status_code == 200 else {}
        return d if isinstance(d, dict) else {}
    except (httpx.HTTPError, httpx.InvalidURL, ValueError):
        return {}


def _size(*values) -> Optional[int]:
    return next((int(v) for v in values if isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 256), None)


def _rows(d, *names) -> list:
    got = next((d[n] for n in names if isinstance(d.get(n), list)), []) if isinstance(d, dict) else d if isinstance(d, list) else []
    return [x for x in got if isinstance(x, dict)]


def _part(d: dict, name: str) -> dict:
    return d[name] if isinstance(d.get(name), dict) else {}


def _entry(m: dict) -> dict:
    kinds, state = _part(m, "architecture"), _part(m, "status").get("value")
    takes, gives = kinds.get("input_modalities"), kinds.get("output_modalities")
    name = str(m.get("id") or m.get("name") or m.get("model") or "")
    return {"id": name, "context": _size(m.get("context_length"), m.get("max_model_len"), _part(m, "meta").get("n_ctx")),
            "loaded": state in ("loaded", "sleeping", "loading") if isinstance(state, str) else None,
            "sees": "image" in takes if isinstance(takes, list) else None,
            "talks": not _NO_TALK.search(name) and (not isinstance(gives, list) or "text" in gives)}


def look(base: str, key: str = "") -> list:
    """The models of a server, those that run first: {"id", "context", "loaded", "sees", "talks"}. None is what it does not tell."""
    if not base:
        raise LLMError("Base URL is required for a custom endpoint.")
    end = time.monotonic() + 20
    while True:
        try:
            with _client(base, 20.0) as c:
                r = c.get(base + "/models", headers=_head(key))
        except (httpx.HTTPError, httpx.InvalidURL):
            raise LLMError(f"No server answers at {base}. Is it running, and is the address right?") from None
        if r.status_code != 503 or time.monotonic() > end:
            break
        time.sleep(1)
    if r.status_code in (401, 403):
        raise LLMError("The server wants an API key." if not key else "The server rejected the API key.")
    if r.status_code == 503:
        raise LLMError("The server is still loading its model. Try again in a moment.")
    try:
        d = r.json()
    except ValueError:
        d = None
    if r.status_code != 200 or not (isinstance(d, list) or isinstance(d, dict) and any(isinstance(d.get(k), list) for k in ("data", "models"))):
        raise LLMError(f"Something answers at {base}, but it has no list of models. Is the address right? Most end with /v1.")
    found = [e for e in map(_entry, _rows(d, "data", "models")) if e["id"]]
    if any(e["context"] is None or e["loaded"] is None for e in found):
        _more(base, key, found)
    return sorted(found, key=lambda e: (not e["talks"], not e["loaded"]))


def _more(base: str, key: str, found: list) -> None:
    """What llama.cpp, LM Studio and Ollama tell only at places of their own."""
    if len(found) == 1 and found[0]["loaded"] is not False:
        d = _get(base, "/props", key)
        n = _size(_part(d, "default_generation_settings").get("n_ctx"))
        if n:
            sees = _part(d, "modalities").get("vision")
            found[0].update(loaded=True, context=n, sees=sees if isinstance(sees, bool) else found[0]["sees"])
            return
    studio = {str(m.get("id")): m for m in _rows(_get(base, "/api/v0/models", key), "data") if "state" in m}
    if studio:
        for e in found:
            m = studio.get(e["id"], {})
            e.update(loaded=m.get("state") == "loaded", context=_size(m.get("loaded_context_length")), sees=m.get("type") == "vlm" if m else None,
                     talks=e["talks"] and m.get("type") != "embeddings")
        return
    d = _get(base, "/api/ps", key)
    if isinstance(d.get("models"), list):
        running = {str(m.get("model") or m.get("name")): m for m in _rows(d, "models")}
        for e in found:
            m = running.get(e["id"]) or running.get(e["id"] + ":latest") or {}
            e.update(loaded=bool(m), context=_size(m.get("context_length")) or e["context"])


def choose(found: list) -> Optional[str]:
    return next((e["id"] for e in found if e["talks"]), found[0]["id"] if len(found) == 1 else None)


def connect(key: str, model: Optional[str], url: str) -> "OwnServerLLM":
    """Ready to write, with the model that runs there when none was chosen."""
    base = address(url)
    try:
        found = look(base, key)
    except LLMError as e:
        if not model or "no list of models" not in str(e):
            raise
        found = []                                              # it may still answer when it is asked by name
    model = model or choose(found)
    if not model:
        raise LLMError("The server has no model yet. Load one there and try again.")

    def about():
        return next((e for e in found if e["id"] in (model, f"{model}:latest")), {})
    llm = OwnServerLLM(key, model, base)
    if about().get("loaded") is False and near(base):           # how much it can hold is known once it is there
        llm.wake()
        found = look(base, key)
    m, known = about(), llm.known
    llm.sized(min((n for n in (m.get("context") or (8192 if near(base) else 32_000), known.get("context")) if n)))
    if m.get("sees") is False:
        llm.blind = "The model on your server cannot see pictures."
    return llm


class OwnServerLLM(LLM):
    name = "custom"
    is_local = True

    def __init__(self, key: str, model: str, base: str):
        self.key, self.model, self.base = key, model, base
        self.known = _KNOWN.setdefault((base, model), {"without": set()})
        self._counts = near(base)
        self.sized(8192)

    def sized(self, context: int):
        self.context_tokens = context
        self.max_output_tokens = max(400, min(8000, context // 3))

    def count_tokens(self, text: str) -> Optional[int]:
        """llama.cpp counts. The others do not, and are asked only once."""
        if self._counts:
            try:
                with _client(self.base, 20.0) as c:
                    r = c.post(self.base.removesuffix("/v1") + "/tokenize", headers=_head(self.key), json={"model": self.model, "content": text})
                got = r.json().get("tokens") if r.status_code == 200 else None
                if isinstance(got, list):
                    return len(got)
            except (httpx.HTTPError, ValueError, AttributeError):
                pass
            self._counts = False
        return None

    def wake(self):
        """One word, so that the server loads the model."""
        self._ask({"model": self.model, "messages": [{"role": "user", "content": "Hi"}], "max_tokens": 1, "stream": True}, quiet=True)

    def complete(self, system, user, max_tokens, schema=None, images=()):
        if images and self.blind:
            raise LLMError(self.blind)
        import base64
        text = system + "\n\n" + user                           # some templates (Gemma, ...) reject the system role
        content = [*({"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(i).decode("ascii")}} for i in images),
                   {"type": "text", "text": text}] if images else text
        room = max(400, self.context_tokens - len(text) // 3 - 300 * len(images))
        limit = min(max_tokens, self.max_output_tokens, room)
        if self.known.get("thinks"):
            limit = min(4 * limit + 2000, room)
        body = {"model": self.model, "messages": [{"role": "user", "content": content}], "max_tokens": limit, "temperature": self.heat, "stream": True,
                "reasoning_effort": "none", "chat_template_kwargs": {"enable_thinking": False},     # thinking costs minutes, and every statement is checked anyway
                "response_format": {"type": "json_schema", "json_schema": {"name": "reply", "strict": True, "schema": schema or {"type": "object"}}}}
        out, thought, cut = self._ask(body, bool(images))
        if not out.strip() or out.lstrip().startswith("<think>") and "</think>" not in out:
            if thought or out.strip():                          # it thinks although it was told not to, and never came to the answer
                self.known["thinks"] = True
                if cut and room > limit:
                    out, thought, cut = self._ask({**body, "max_tokens": min(4 * limit + 2000, room)}, bool(images))
                if not out.strip() or "</think>" not in out and out.lstrip().startswith("<think>"):
                    raise LLMError("The model on your server only thought and gave no answer. Switch thinking off there, or take another model.")
            else:
                raise LLMError("The model returned an empty reply.")
        return out

    # ── one request ──────────────────────────────────────────────────────────────────────────────
    def _stopped(self) -> bool:
        return bool(self.should_stop and self.should_stop())

    def _pause(self, seconds: float):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if self._stopped():
                raise LLMError("Cancelled")
            time.sleep(0.1)

    def _ask(self, body: dict, images: bool = False, quiet: bool = False) -> tuple:
        """(answer, whether it thought, whether the limit cut it). Leaves out what this server does not understand."""
        body, busy, end = dict(body), 0, time.monotonic() + _LOADING
        for name in list(self.known["without"]):
            self._drop(body, name)
        while True:
            status, message = 0, ""
            out, thought, cut, n, start = [], False, False, 0, None
            for kind, value in self._pieces(body):
                if kind == "failed":
                    status, message = value
                    break
                n, start = n + 1, start or time.monotonic()
                if kind == "cut":
                    cut = True
                elif kind == "thought":
                    thought = True
                else:
                    out.append(value)
                if self.on_tokens and not quiet and n % 10 == 0:
                    self.on_tokens(n, (n - 1) / max(time.monotonic() - start, 1e-6))
                if kind == "said" and n % 16 == 0 and (again := circles("".join(out[-400:]).encode("utf-8")[-1500:])):
                    self.circled = True
                    return "".join(out).encode("utf-8")[:-again].decode("utf-8", "ignore"), thought, False
            if not status:
                return "".join(out), thought, cut
            if status == 503 and time.monotonic() < end:        # still loading
                self._pause(2)
            elif status == 429 and busy < 4:
                busy += 1
                self._pause(2 ** busy)
            elif status not in (400, 422, 500) or not self._without(body, message, images):
                raise self._why(status, message)

    @staticmethod
    def _drop(body: dict, name: str):
        if name == "json_schema":                               # first without the exact shape, then without any
            if body.get("response_format", {}).get("type") == "json_schema":
                body["response_format"] = {"type": "json_object"}
        elif name == "max_tokens":                              # the same with a new name
            if name in body:
                body["max_completion_tokens"] = body.pop(name)
        else:
            body.pop(name, None)

    def _without(self, body: dict, message: str, images: bool) -> bool:
        """Takes away what the server complained about. False when there is nothing left to try, or that was not the reason."""
        said = message.lower()
        if self._too_long(said) or images and re.search(r"image|vision|multimodal|mmproj|picture", said):
            return False
        if "max_completion_tokens" in said and "max_tokens" in body:
            self._drop(body, "max_tokens")
            self.known["without"].add("max_tokens")
            return True
        left = [(name, words) for name, words in _EXTRAS if name in body]
        if not left:
            return False
        name = next((name for name, words in left if any(w in said for w in words)), left[0][0])
        if name == "response_format" and body[name]["type"] == "json_schema":
            name = "json_schema"
        self._drop(body, name)
        self.known["without"].add(name)
        return True

    @staticmethod
    def _too_long(said: str) -> bool:
        return bool(re.search(r"context", said) and re.search(r"exceed|maximum|larger|longer|too long|too many|overflow|not fit|greater", said))

    def _why(self, status: int, message: str) -> LLMError:
        said = message.lower()
        if status == -1:
            return LLMError(f"No server answers at {self.base}. Is it running, and is the address right?")
        if status == -2:
            return LLMError("The server stopped in the middle of the answer. Look at its window, it may have run out of memory.")
        if status == -3:
            return LLMError("Unexpected reply format from the provider.")
        if status in (401, 403):
            return LLMError("The server rejected the API key." if self.key else "The server wants an API key.")
        if self._too_long(said):
            sizes = [int(x) for x in re.findall(r"\b\d{3,7}\b", said)]
            told = re.search(r"(?:maximum context length is|context size|n_ctx\W+|context length of)\D{0,12}(\d{3,7})", said)
            n = int(told[1]) if told else min(sizes, default=0)
            if n >= 256:
                self.known["context"] = n                       # the next try cuts the text into smaller parts
            return LLMError("This part of the text does not fit the model's context. Start the server with a larger one, 8192 or more.")
        if status == 404 or re.search(r"model\b.{0,200}\bnot (found|loaded|exist)|no models? loaded", said):
            return LLMError(f"The server does not know the model '{self.model}'. Leave the model empty in Settings, then Klade takes the one that runs.")
        if status == 503:
            return LLMError("The server is still loading its model. Try again in a moment.")
        return LLMError(f"Your server reports error {status}: " + redact(message[:400], [self.key]))

    def _pieces(self, body: dict):
        """("said", text), ("thought", text), ("cut", ""), ("failed", (status, message)) as they come. The server is read by a
        thread, because it can be silent for minutes and Stop has to work meanwhile."""
        got, gone = queue.Queue(), threading.Event()

        def read():
            try:
                with _client(self.base, _PATIENCE) as c, c.stream("POST", self.base + "/chat/completions", json=body, headers=_head(self.key)) as r:
                    if r.status_code != 200 or "event-stream" not in r.headers.get("content-type", ""):
                        r.read()
                        got.put((r.status_code, r.content))
                        return
                    rest = b""
                    for block in r.iter_bytes():
                        *lines, rest = (rest + block).split(b"\n")      # not iter_lines: it also breaks at rare signs inside the text
                        for line in lines:
                            got.put((0, line))
                        if gone.is_set():
                            return
                    got.put((0, rest))
            except httpx.ConnectError:
                got.put((-1, b""))
            except (httpx.HTTPError, httpx.InvalidURL):
                got.put((-2, b""))
            finally:
                got.put(None)
        threading.Thread(target=read, daemon=True, name="own server").start()
        try:
            while True:
                if self._stopped():
                    raise LLMError("Cancelled")
                try:
                    one = got.get(timeout=0.2)
                except queue.Empty:
                    continue
                if one is None:
                    return
                status, data = one
                if status < 0 or status >= 300:
                    yield "failed", (status, _message(data))
                    return
                line = data.strip()
                if status == 0:
                    if line.startswith(b"error:"):
                        line = line[6:].strip()
                    elif line.startswith(b"data:"):
                        line = line[5:].strip()
                    else:
                        continue
                    if line == b"[DONE]":
                        return
                try:
                    d = json.loads(line)
                except ValueError:
                    if status:
                        yield "failed", (-3, "")
                        return
                    continue
                if not isinstance(d, dict):
                    continue
                if d.get("error") or status == 0 and "choices" not in d and d.get("message"):
                    code = _part(d, "error").get("code", d.get("code"))
                    yield "failed", (code if isinstance(code, int) and 300 <= code < 600 else 500, _message(line))
                    return
                for c in _rows(d, "choices")[:1]:
                    m = _part(c, "delta") or _part(c, "message")
                    for name, kind in (("reasoning_content", "thought"), ("reasoning", "thought"), ("content", "said")):
                        if isinstance(m.get(name), str) and m[name]:
                            yield kind, m[name]
                    if c.get("finish_reason") == "length":
                        yield "cut", ""
        finally:
            gone.set()


def _message(data: bytes) -> str:
    text = data.decode("utf-8", "replace").strip()
    try:
        d = json.loads(text)
        d = d.get("error") or d.get("message") or d.get("detail") or d if isinstance(d, dict) else d
        d = d.get("message") or d if isinstance(d, dict) else d
        return d if isinstance(d, str) else json.dumps(d, ensure_ascii=False)
    except ValueError:
        return re.sub(r"<[^>]+>", " ", text)
