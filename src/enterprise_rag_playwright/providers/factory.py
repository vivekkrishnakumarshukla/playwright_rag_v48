from __future__ import annotations

from typing import Iterable, List, Any

from enterprise_rag_playwright.config import Settings
from enterprise_rag_playwright.providers.base import LLMProvider
from enterprise_rag_playwright.providers.responses_provider import ResponsesProvider
from enterprise_rag_playwright.providers.bedrock_provider import BedrockProvider


def _normalize(value: str | None) -> str:
    return (value or "").strip().lower().replace("-", "_")


BEDROCK_CHAT_PROVIDERS = {"bedrock", "bedrock_anthropic", "anthropic_bedrock", "aws_bedrock"}
BEDROCK_EMBED_PROVIDERS = {"bedrock", "bedrock_cohere", "cohere_bedrock", "aws_bedrock_cohere"}
OPENAI_PROVIDERS = {"openai", "azure_openai"}


class CompositeProvider(LLMProvider):
    """Delegate chat/completion to one provider and embeddings to another."""

    def __init__(self, chat_provider: LLMProvider, embedding_provider: LLMProvider):
        self.chat_provider = chat_provider
        self.embedding_provider = embedding_provider

    def complete_text(self, system_prompt: str, user_prompt: str, temperature: float = 0.0) -> str:
        return self.chat_provider.complete_text(system_prompt, user_prompt, temperature=temperature)

    def complete_json(self, system_prompt: str, user_prompt: str, temperature: float = 0.0) -> Any:
        return self.chat_provider.complete_json(system_prompt, user_prompt, temperature=temperature)

    def embed_texts(self, texts: Iterable[str]) -> List[List[float]]:
        return self.embedding_provider.embed_texts(texts)

    def embed_query(self, query: str) -> List[float]:
        embed_query = getattr(self.embedding_provider, "embed_query", None)
        if callable(embed_query):
            return embed_query(query)
        return self.embedding_provider.embed_texts([query])[0]


def _build_chat_provider(settings: Settings) -> LLMProvider:
    provider = _normalize(settings.llm_provider) or "openai"
    if provider in BEDROCK_CHAT_PROVIDERS:
        return BedrockProvider(settings)
    if provider in OPENAI_PROVIDERS:
        return ResponsesProvider(settings, provider_mode=provider)
    raise ValueError(
        f"Unsupported LLM_PROVIDER={settings.llm_provider!r}. "
        "Use one of: openai, azure_openai, bedrock."
    )


def _build_embedding_provider(settings: Settings, chat_provider: LLMProvider) -> LLMProvider:
    provider = _normalize(settings.embedding_provider) or _normalize(settings.llm_provider) or "openai"
    llm_provider = _normalize(settings.llm_provider) or "openai"

    if provider in BEDROCK_EMBED_PROVIDERS:
        # Reuse the same Bedrock runtime client when the chat provider is already Bedrock.
        if isinstance(chat_provider, BedrockProvider):
            return chat_provider
        return BedrockProvider(settings)

    if provider in OPENAI_PROVIDERS:
        # Reuse the existing OpenAI/Azure client when possible.
        if isinstance(chat_provider, ResponsesProvider) and provider == llm_provider:
            return chat_provider
        return ResponsesProvider(settings, provider_mode=provider)

    raise ValueError(
        f"Unsupported EMBEDDING_PROVIDER={settings.embedding_provider!r}. "
        "Use one of: openai, azure_openai, bedrock_cohere."
    )


def build_provider(settings: Settings) -> LLMProvider:
    chat_provider = _build_chat_provider(settings)
    embedding_provider = _build_embedding_provider(settings, chat_provider)
    if chat_provider is embedding_provider:
        return chat_provider
    return CompositeProvider(chat_provider=chat_provider, embedding_provider=embedding_provider)
