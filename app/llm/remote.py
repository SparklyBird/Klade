"""Hosted providers over plain HTTPS (no vendor SDKs needed)."""
import base64
import re
import time
from typing import Optional

import httpx

from .. import config
from ..util import redact
from . import own
from .base import LLM, LLMError
from .detect import BASE_URLS, PROVIDER_LABELS

_RETRY = (429, 500, 502, 503, 504, 529)


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _request(method, url, headers, body, secrets, timeout=300.0):
    delay = 2.0
    for attempt in range(4):
        try:
            with httpx.Client(timeout=timeout) as c:
                r = c.request(method, url, headers=headers, json=body)
        except httpx.TransportError as e:
            if attempt == 3:
                raise LLMError("Network error: " + redact(str(e), secrets)) from None
            time.sleep(delay); delay *= 2
            continue
        if r.status_code in _RETRY and attempt < 3:
            ra = r.headers.get("retry-after", "")
            time.sleep(min(float(ra) if re.fullmatch(r"\d+(\.\d+)?", ra) else delay, 30)); delay *= 2
            continue
        return r
    raise LLMError("Provider unavailable.")


def _fail(r: httpx.Response, provider: str, model: str, secrets) -> LLMError:
    label = PROVIDER_LABELS.get(provider, provider)
    if r.status_code in (401, 403):
        return LLMError(f"{label} rejected the API key (HTTP {r.status_code}).")
    if r.status_code == 404:
        return LLMError(f"{label}: model '{model}' not found. Pick another model in Settings.")
    if r.status_code == 429:
        return LLMError(f"{label}: rate limit or quota exceeded.")
    try:
        detail = r.json()
        detail = detail.get("error", detail)
        detail = detail.get("message", detail) if isinstance(detail, dict) else detail
    except ValueError:
        detail = r.text
    return LLMError(f"{label} error {r.status_code}: " + redact(str(detail)[:400], secrets))


class AnthropicLLM(LLM):
    name = "anthropic"
    context_tokens = 200_000
    max_output_tokens = 16_000

    def __init__(self, key, model, base_url=None):
        self.key, self.model = key, model
        self.base = (base_url or BASE_URLS["anthropic"]).rstrip("/")

    def complete(self, system, user, max_tokens, schema=None, images=()):
        content = [*({"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": _b64(i)}} for i in images), {"type": "text", "text": user}]
        body = {"model": self.model, "max_tokens": max(max_tokens, 4096), "system": system,
                "messages": [{"role": "user", "content": content if images else user}]}
        h = {"x-api-key": self.key, "anthropic-version": "2023-06-01", "content-type": "application/json"}
        r = _request("POST", self.base + "/v1/messages", h, body, [self.key])
        if r.status_code != 200:
            raise _fail(r, "anthropic", self.model, [self.key])
        d = r.json()
        text = "".join(b.get("text", "") for b in d.get("content", []) if b.get("type") == "text")
        if not text.strip():
            raise LLMError("Claude returned an empty reply (stop reason: %s)." % d.get("stop_reason"))
        return text


class OpenAICompatLLM(LLM):
    context_tokens = 128_000
    max_output_tokens = 16_000

    def __init__(self, key, model, base_url, provider="openai"):
        self.key, self.model, self.provider = key, model, provider
        self.name = provider
        self.base = base_url.rstrip("/")

    def complete(self, system, user, max_tokens, schema=None, images=()):
        content = [{"type": "text", "text": user}, *({"type": "image_url", "image_url": {"url": "data:image/png;base64," + _b64(i)}} for i in images)]
        tok = "max_completion_tokens" if self.provider == "openai" else "max_tokens"
        body = {"model": self.model,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": content if images else user}],
                tok: max_tokens, "response_format": {"type": "json_object"}}
        h = {"content-type": "application/json"}
        if self.key:
            h["authorization"] = "Bearer " + self.key
        for _ in range(3):
            r = _request("POST", self.base + "/chat/completions", h, body, [self.key])
            if r.status_code == 400:  # adapt to provider quirks once or twice
                msg = r.text.lower()
                if "response_format" in msg and "response_format" in body:
                    body.pop("response_format"); continue
                if "max_completion_tokens" in msg and "max_tokens" in body:
                    body["max_completion_tokens"] = body.pop("max_tokens"); continue
                if "max_tokens" in msg and "max_completion_tokens" in body:
                    body["max_tokens"] = body.pop("max_completion_tokens"); continue
            break
        if r.status_code != 200:
            raise _fail(r, self.provider, self.model, [self.key])
        try:
            text = r.json()["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, ValueError):
            raise LLMError("Unexpected reply format from the provider.")
        if not text.strip():
            raise LLMError("The model returned an empty reply.")
        return text


class GeminiLLM(LLM):
    name = "gemini"
    context_tokens = 1_000_000
    max_output_tokens = 16_000

    def __init__(self, key, model, base_url=None):
        self.key, self.model = key, model.removeprefix("models/")
        self.base = (base_url or BASE_URLS["gemini"]).rstrip("/")

    def complete(self, system, user, max_tokens, schema=None, images=()):
        body = {"systemInstruction": {"parts": [{"text": system}]},
                "contents": [{"role": "user", "parts": [*({"inlineData": {"mimeType": "image/png", "data": _b64(i)}} for i in images), {"text": user}]}],
                "generationConfig": {"maxOutputTokens": max(max_tokens, 4096),
                                     "responseMimeType": "application/json"}}
        h = {"x-goog-api-key": self.key, "content-type": "application/json"}
        r = _request("POST", f"{self.base}/v1beta/models/{self.model}:generateContent", h, body, [self.key])
        if r.status_code != 200:
            raise _fail(r, "gemini", self.model, [self.key])
        try:
            parts = r.json()["candidates"][0]["content"]["parts"]
            text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        except (KeyError, IndexError, ValueError):
            raise LLMError("Gemini returned no content (the request may have been blocked).")
        if not text.strip():
            raise LLMError("Gemini returned an empty reply.")
        return text


def list_models(provider: str, key: str, base_url: Optional[str] = None) -> list:
    """Also serves as a live key check."""
    if provider == "custom":
        return [m["id"] for m in own.look(own.address(base_url or ""), key) if m["talks"]]
    base = (base_url or BASE_URLS.get(provider, "")).rstrip("/")
    if provider == "anthropic":
        h = {"x-api-key": key, "anthropic-version": "2023-06-01"}
        url = base + "/v1/models?limit=1000"
    elif provider == "gemini":
        h = {"x-goog-api-key": key}
        url = base + "/v1beta/models?pageSize=1000"
    else:
        h = {"authorization": "Bearer " + key} if key else {}
        url = base + "/models"
    r = _request("GET", url, h, None, [key], timeout=30.0)
    if r.status_code != 200:
        raise _fail(r, provider, "", [key])
    d = r.json()
    if provider == "gemini":
        return [m["name"].removeprefix("models/") for m in d.get("models", [])
                if "generateContent" in m.get("supportedGenerationMethods", [])]
    return [m["id"] for m in d.get("data", []) if "id" in m]


_EXCLUDE = re.compile(r"embed|tts|whisper|audio|image|realtime|moderation|transcribe|dall|imagen|veo|"
                      r"live|vision|guard|rerank|search|computer|codex|robotics|instruct-0", re.I)


def _vkey(s: str):
    """The version first. Long numbers are dates, and those of an older version say nothing: "x-4-20250514" is older than "x-4-5"."""
    numbers = [int(x) for x in re.findall(r"\d+", s)[:4]]
    return tuple(n for n in numbers if n < 100) or (0,), tuple(n for n in numbers if n >= 100)


def pick_default_model(provider: str, ids: list) -> Optional[str]:
    if provider == "custom" or len(ids) == 1:
        return ids[0] if ids else None                          # the one that runs stands first
    ids = [i for i in ids if not _EXCLUDE.search(i)]
    pref = config.DEFAULT_MODELS.get(provider)
    if pref and pref in ids:
        return pref
    if provider == "anthropic":
        c = [i for i in ids if "sonnet" in i] or ids
    elif provider == "openai":
        c = [i for i in ids if i.startswith("gpt-") and not re.search(r"mini|nano", i)] or ids
    elif provider == "gemini":
        c = [i for i in ids if "flash" in i and "lite" not in i] or ids
    elif provider == "openrouter":
        return "openrouter/auto" if "openrouter/auto" in ids else pref
    elif provider == "groq":                                    # open models of many companies: the largest one
        return max(ids, key=lambda i: max((int(n) for n in re.findall(r"(\d+)b\b", i.lower())), default=0), default=pref)
    elif provider == "xai":
        c = [i for i in ids if i.startswith("grok") and not re.search(r"mini|build|imagine", i)] or ids
    else:
        return pref
    return max(c, key=_vkey) if c else pref
