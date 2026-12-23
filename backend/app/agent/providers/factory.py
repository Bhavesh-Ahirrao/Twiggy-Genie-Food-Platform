"""Factory selecting the configured LLMProvider from environment variables."""

from app.agent.providers.base import LLMProvider, LLMProviderError
from app.agent.providers.gemini import GeminiProvider
from app.agent.providers.openai_compat import OpenAICompatibleProvider
from app.core.config import get_settings


def get_llm_provider() -> LLMProvider:
    """Instantiate the configured tool-calling LLM provider."""
    settings = get_settings()
    name = settings.llm_provider.strip().lower()
    if name == "gemini":
        return GeminiProvider(
            api_key=settings.gemini_api_key,
            model=settings.gemini_model,
        )
    if name in ("openai_compatible", "groq", "openrouter"):
        return OpenAICompatibleProvider(
            api_key=settings.openai_compat_api_key,
            base_url=settings.openai_compat_base_url,
            model=settings.openai_compat_model,
            timeout_seconds=settings.llm_request_timeout_seconds,
        )
    raise LLMProviderError(
        f"Unsupported LLM_PROVIDER '{settings.llm_provider}'. "
        "Use 'gemini', 'openai_compatible', 'groq', or 'openrouter'."
    )
