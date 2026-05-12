from __future__ import annotations

import json
import logging
from typing import Any, Iterable, List

from enterprise_rag_playwright.config import Settings
from enterprise_rag_playwright.providers.base import LLMProvider
from enterprise_rag_playwright.utils.json_utils import robust_json_loads
from enterprise_rag_playwright.utils.tokens import truncate_text_to_token_budget

logger = logging.getLogger(__name__)


class BedrockProvider(LLMProvider):
    """AWS Bedrock provider for Anthropic Claude text generation and Cohere embeddings.

    This class is intentionally optional. It is only constructed when the user
    selects LLM_PROVIDER=bedrock / bedrock_anthropic or
    EMBEDDING_PROVIDER=bedrock_cohere. OpenAI and Azure OpenAI paths remain
    unchanged.
    """

    def __init__(self, settings: Settings):
        self.settings = settings
        self.region = self._normalize_region(settings.aws_region)
        self.client = self._build_client()
        self.llm_model_id = settings.bedrock_llm_model_id
        self.embedding_model_id = settings.bedrock_embedding_model_id

    @staticmethod
    def _normalize_region(region: str) -> str:
        normalized = (region or "us-east-1").strip()
        # Common typo seen in configuration notes. Correcting it here prevents
        # a confusing botocore endpoint error while keeping the .env explicit.
        if normalized == "us-est-1":
            logger.warning("AWS region 'us-est-1' looks like a typo; using 'us-east-1'.")
            return "us-east-1"
        return normalized

    def _build_client(self):
        try:
            import boto3
        except Exception as exc:  # pragma: no cover - dependency guard
            raise ImportError(
                "The 'boto3' package is required for AWS Bedrock mode. "
                "Install dependencies with: pip install -r requirements.txt"
            ) from exc

        kwargs: dict[str, Any] = {
            "service_name": "bedrock-runtime",
            "region_name": self.region,
        }
        if self.settings.aws_access_key_id and self.settings.aws_secret_access_key:
            kwargs["aws_access_key_id"] = self.settings.aws_access_key_id
            kwargs["aws_secret_access_key"] = self.settings.aws_secret_access_key
            if self.settings.aws_session_token:
                kwargs["aws_session_token"] = self.settings.aws_session_token
        # If explicit keys are absent, boto3 falls back to the normal AWS
        # credential chain: env vars, shared credentials file, SSO, role, etc.
        return boto3.client(**kwargs)

    def complete_text(self, system_prompt: str, user_prompt: str, temperature: float = 0.0) -> str:
        body = {
            "anthropic_version": self.settings.bedrock_anthropic_version,
            "max_tokens": self.settings.bedrock_max_tokens,
            "temperature": temperature,
            "top_p": self.settings.bedrock_top_p,
            "system": system_prompt or "",
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": user_prompt or ""},
                    ],
                }
            ],
        }
        response = self.client.invoke_model(
            modelId=self.llm_model_id,
            body=json.dumps(body),
            accept="application/json",
            contentType="application/json",
        )
        payload = json.loads(response.get("body").read())
        return self._extract_anthropic_text(payload).strip()

    @staticmethod
    def _extract_anthropic_text(payload: dict[str, Any]) -> str:
        parts: list[str] = []
        for block in payload.get("content", []) or []:
            if isinstance(block, dict):
                text = block.get("text")
                if isinstance(text, str):
                    parts.append(text)
        if parts:
            return "\n".join(parts)
        # Defensive fallback for unexpected Bedrock response shapes.
        if isinstance(payload.get("completion"), str):
            return payload["completion"]
        return json.dumps(payload, indent=2)

    def complete_json(self, system_prompt: str, user_prompt: str, temperature: float = 0.0) -> Any:
        strict_system = (
            system_prompt.strip()
            + "\n\nReturn valid JSON only. Do not add markdown fences, commentary, or prose outside the JSON."
        )
        text = self.complete_text(strict_system, user_prompt, temperature=temperature)
        return robust_json_loads(text)

    def _safe_texts_for_cohere(self, texts: Iterable[str]) -> list[str]:
        max_chars = max(1, int(self.settings.bedrock_cohere_max_chars_per_text or 2048))
        safe: list[str] = []
        for text in texts:
            value = text or ""
            if len(value) > max_chars:
                if self.settings.bedrock_cohere_truncate.upper() == "START":
                    value = value[-max_chars:]
                else:
                    value = value[:max_chars]
            safe.append(value)
        return safe

    def _invoke_cohere_embeddings(self, texts: Iterable[str], input_type: str) -> List[List[float]]:
        payload = self._safe_texts_for_cohere(texts)
        if not payload:
            return []
        body = {
            "texts": payload,
            "input_type": input_type,
            "truncate": self.settings.bedrock_cohere_truncate or "END",
        }
        response = self.client.invoke_model(
            modelId=self.embedding_model_id,
            body=json.dumps(body),
            accept="*/*",
            contentType="application/json",
        )
        result = json.loads(response.get("body").read())
        embeddings = result.get("embeddings")
        if isinstance(embeddings, dict):
            # If a future configuration asks for embedding_types=["float"],
            # Cohere may return a typed payload. Prefer float vectors.
            embeddings = embeddings.get("float") or embeddings.get("floats")
        if not isinstance(embeddings, list):
            raise ValueError(f"Unexpected Cohere embedding response shape: {result!r}")
        return embeddings

    def embed_texts(self, texts: Iterable[str]) -> List[List[float]]:
        payload = list(texts)
        try:
            return self._invoke_cohere_embeddings(payload, self.settings.bedrock_cohere_document_input_type)
        except Exception as exc:
            text = str(exc).lower()
            if "too many" not in text and "maximum" not in text and "validation" not in text:
                raise
            logger.warning("Cohere embedding request exceeded provider limits; retrying item-by-item with truncation.")
            vectors: List[List[float]] = []
            for item in payload:
                safe_item = truncate_text_to_token_budget(item or "", 480)
                vectors.extend(self._invoke_cohere_embeddings([safe_item], self.settings.bedrock_cohere_document_input_type))
            return vectors

    def embed_query(self, query: str) -> List[float]:
        return self._invoke_cohere_embeddings([query or ""], self.settings.bedrock_cohere_query_input_type)[0]
