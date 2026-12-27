from ..models import ProviderConfig
from ..util import UserError
from . import gguf, runtime
from .base import LLM, LLMError
from .detect import BASE_URLS, PROVIDER_LABELS, detect_provider
from .local import LocalLLM
from .remote import AnthropicLLM, GeminiLLM, OpenAICompatLLM, list_models, pick_default_model


def build_llm(cfg: ProviderConfig) -> LLM:
    """Single place that turns Settings into a working model client."""
    if cfg.mode == "local":
        if not cfg.model_path.strip():
            raise UserError("Set the path to your .gguf model in Settings.")
        return LocalLLM(cfg.model_path, cfg.n_ctx, cfg.n_gpu_layers)

    key = (cfg.api_key or "").strip()
    provider = cfg.provider or detect_provider(key)
    if cfg.base_url and not cfg.provider:
        provider = "custom"
    if not provider:
        raise UserError("Enter an API key in Settings (or choose the provider manually under Advanced).")
    if provider not in PROVIDER_LABELS:
        raise UserError(f"Unknown provider: {provider}")
    if not key and provider != "custom":
        raise UserError("Enter an API key in Settings.")

    model = (cfg.model or "").strip() or None
    if not model:
        try:
            model = pick_default_model(provider, list_models(provider, key, cfg.base_url))
        except LLMError:
            raise
    if not model:
        raise UserError("Choose a model in Settings (Advanced).")

    if provider == "anthropic":
        return AnthropicLLM(key, model, cfg.base_url)
    if provider == "gemini":
        return GeminiLLM(key, model, cfg.base_url)
    base = cfg.base_url or BASE_URLS.get(provider)
    if not base:
        raise UserError("Base URL is required for a custom endpoint.")
    return OpenAICompatLLM(key, model, base, provider)


__all__ = ["build_llm", "list_models", "pick_default_model", "detect_provider", "PROVIDER_LABELS",
           "LLM", "LLMError", "LocalLLM", "gguf", "runtime"]
