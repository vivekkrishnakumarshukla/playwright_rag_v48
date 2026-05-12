from __future__ import annotations

import json
import logging
from typing import Any, Iterable, List

from enterprise_rag_playwright.config import Settings
from enterprise_rag_playwright.providers.base import LLMProvider
from enterprise_rag_playwright.utils.json_utils import robust_json_loads
from enterprise_rag_playwright.utils.tokens import truncate_text_to_token_budget

logger = logging.getLogger(__name__)


class ResponsesProvider(LLMProvider):
    """
    Single provider implementation for:
    - OpenAI API
    - Azure OpenAI via Azure base_url + deployment names
    """

    def __init__(self, settings: Settings, provider_mode: str | None = None):
        self.settings = settings
        self.provider_mode = (provider_mode or settings.llm_provider or "openai").strip().lower()
        self.client = self._build_client()
        self.model = self._resolve_model()
        self.embedding_model = self._resolve_embedding_model()

    def _build_client(self):
        try:
            from openai import OpenAI
        except Exception as exc:
            raise ImportError(
                "The 'openai' package with the modern OpenAI client is required. "
                "Install dependencies with: pip install -r requirements.txt"
            ) from exc

        if self.provider_mode == "azure_openai":
            if not self.settings.azure_openai_api_key:
                raise ValueError("AZURE_OPENAI_API_KEY is required for azure_openai mode")
            if not self.settings.azure_openai_base_url:
                raise ValueError("AZURE_OPENAI_BASE_URL is required for azure_openai mode")
            return OpenAI(
                api_key=self.settings.azure_openai_api_key,
                base_url=self.settings.azure_openai_base_url,
            )

        if not self.settings.openai_api_key:
            raise ValueError("OPENAI_API_KEY is required for openai mode")
        return OpenAI(api_key=self.settings.openai_api_key)

    def _resolve_model(self) -> str:
        if self.provider_mode == "azure_openai":
            if not self.settings.azure_openai_model:
                raise ValueError("AZURE_OPENAI_MODEL is required for azure_openai mode")
            return self.settings.azure_openai_model
        return self.settings.openai_model

    def _resolve_embedding_model(self) -> str:
        if self.provider_mode == "azure_openai":
            if not self.settings.azure_openai_embedding_model:
                raise ValueError("AZURE_OPENAI_EMBEDDING_MODEL is required for azure_openai mode")
            return self.settings.azure_openai_embedding_model
        return self.settings.openai_embedding_model

    def complete_text(self, system_prompt: str, user_prompt: str, temperature: float = 0.0) -> str:
        response = self.client.responses.create(
            model=self.model,
            input=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=temperature,
        )
        text = getattr(response, "output_text", "")
        if text:
            return text.strip()

        try:
            raw = response.model_dump()
            return json.dumps(raw, indent=2)
        except Exception:
            return str(response)

    def complete_json(self, system_prompt: str, user_prompt: str, temperature: float = 0.0) -> Any:
        strict_system = (
            system_prompt.strip()
            + "\n\nReturn valid JSON only. Do not add markdown fences, commentary, or prose outside the JSON."
        )
        text = self.complete_text(strict_system, user_prompt, temperature=temperature)
        return robust_json_loads(text)

    @staticmethod
    def _looks_like_embedding_input_too_large(exc: Exception) -> bool:
        text = str(exc).lower()
        return (
            "maximum input length" in text
            or "invalid 'input" in text
            or "too many tokens" in text
            or "context_length_exceeded" in text
        )

    def _embed_payload(self, payload: List[str]) -> List[List[float]]:
        response = self.client.embeddings.create(
            model=self.embedding_model,
            input=payload,
        )
        ordered = sorted(response.data, key=lambda item: item.index)
        return [item.embedding for item in ordered]

    def embed_texts(self, texts: Iterable[str]) -> List[List[float]]:
        payload = [text or "" for text in texts]
        if not payload:
            return []

        try:
            return self._embed_payload(payload)
        except Exception as exc:
            if not self._looks_like_embedding_input_too_large(exc):
                raise

            # Defensive fallback: isolate the offending item instead of failing
            # the entire index-framework command. The normal path should already
            # split chunks before this point.
            logger.warning("Embedding payload contained an oversized input; retrying with smaller isolated calls.")
            if len(payload) > 1:
                vectors: List[List[float]] = []
                for item in payload:
                    vectors.extend(self.embed_texts([item]))
                return vectors

            safe_item = truncate_text_to_token_budget(payload[0], 6000)
            logger.warning("Truncated one oversized embedding input to 6000 tokens for API compatibility.")
            return self._embed_payload([safe_item])
