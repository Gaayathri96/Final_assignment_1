"""The only place a chat model is constructed.

Chains take the model as an argument, so swapping the provider (or injecting a
stub in tests) never requires touching a chain.
"""

from __future__ import annotations

from langchain_core.language_models import BaseChatModel

from reviewlens.config import Settings


def get_llm(
    settings: Settings, *, effort: str | None = None, max_tokens: int = 4096
) -> BaseChatModel:
    """Build the chat model used by the chains.

    Args:
        settings: Loaded settings (API key, model name).
        effort: Claude effort level (low / medium / high). Lower is faster and cheaper.
        max_tokens: Output token cap for one call.

    Returns:
        A LangChain chat model.

    Notes:
        Do not pass temperature / top_p / top_k: Claude Opus 5.5 rejects them.
    """
    from langchain_anthropic import ChatAnthropic

    return ChatAnthropic(
        model=settings.model,
        api_key=settings.api_key,
        effort=effort,
        max_tokens=max_tokens,
        max_retries=4,  # SDK-level retries for 429 / 5xx with backoff
    )
