"""Offline provider detection from the shape of an API key."""
import re
from typing import Optional

PROVIDER_LABELS = {
    "anthropic": "Claude (Anthropic)",
    "openai": "OpenAI",
    "gemini": "Google Gemini",
    "openrouter": "OpenRouter",
    "xai": "xAI Grok",
    "groq": "Groq",
    "custom": "Custom OpenAI-compatible endpoint",
}

BASE_URLS = {
    "anthropic": "https://api.anthropic.com",
    "openai": "https://api.openai.com/v1",
    "gemini": "https://generativelanguage.googleapis.com",
    "openrouter": "https://openrouter.ai/api/v1",
    "xai": "https://api.x.ai/v1",
    "groq": "https://api.groq.com/openai/v1",
}

# Order matters: the most specific prefixes first.
_RULES = [
    ("anthropic", re.compile(r"^sk-ant-[A-Za-z0-9_\-]{20,}$")),
    ("openrouter", re.compile(r"^sk-or-[A-Za-z0-9_\-]{20,}$")),
    ("openai", re.compile(r"^sk-[A-Za-z0-9_\-]{20,}$")),
    ("gemini", re.compile(r"^AIza[A-Za-z0-9_\-]{35}$")),
    ("xai", re.compile(r"^xai-[A-Za-z0-9]{20,}$")),
    ("groq", re.compile(r"^gsk_[A-Za-z0-9]{20,}$")),
]


def detect_provider(key: str) -> Optional[str]:
    key = (key or "").strip()
    for name, rx in _RULES:
        if rx.match(key):
            return name
    return None
