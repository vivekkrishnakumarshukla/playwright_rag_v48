from __future__ import annotations

import hashlib
import os
from typing import Iterable, List

from enterprise_rag_playwright.models.domain import CodeChunk
from enterprise_rag_playwright.providers.base import LLMProvider
from enterprise_rag_playwright.utils.tokens import estimate_tokens, split_text_by_token_budget

# Keep a safety margin below the 8192-token error seen from the embedding API.
DEFAULT_EMBEDDING_INPUT_TOKEN_BUDGET = 7600


def _embedding_budget() -> int:
    # Cohere Embed v3 on Bedrock has a much smaller per-text limit than
    # OpenAI/Azure embeddings. Keep OpenAI's previous default unchanged, but
    # choose a safer default for Bedrock Cohere unless explicitly overridden.
    provider = (os.getenv("EMBEDDING_PROVIDER") or os.getenv("LLM_PROVIDER") or "").strip().lower()
    default_budget = 480 if "cohere" in provider or "bedrock" in provider else DEFAULT_EMBEDDING_INPUT_TOKEN_BUDGET
    raw = os.getenv("EMBEDDING_INPUT_TOKEN_BUDGET", str(default_budget)).strip()
    try:
        return max(128, int(raw))
    except ValueError:
        return default_budget


def ensure_embedding_safe_chunks(
    chunks: Iterable[CodeChunk],
    max_input_tokens: int | None = None,
    overlap_tokens: int = 80,
) -> List[CodeChunk]:
    """Return chunks guaranteed to fit into one embedding input item.

    `index-framework` used to trust the semantic chunker. That fails when the
    framework contains a minified/generated file, a huge JSON blob, or a user-set
    MAX_CHUNK_TOKENS larger than the embedding model limit. This function is the
    final guard before the API call and preserves vector-store alignment by
    returning the exact chunk list that should be saved alongside embeddings.
    """
    budget = int(max_input_tokens or _embedding_budget())
    safe_chunks: List[CodeChunk] = []

    for chunk in chunks:
        if estimate_tokens(chunk.text) <= budget:
            safe_chunks.append(chunk)
            continue

        parts = split_text_by_token_budget(chunk.text, max_tokens=budget, overlap_tokens=overlap_tokens)
        part_count = len(parts)
        for part_index, part in enumerate(parts):
            digest = hashlib.sha1(f"{chunk.chunk_id}:{part_index}".encode("utf-8")).hexdigest()[:16]
            metadata = dict(chunk.metadata or {})
            metadata.update({
                "embedding_safe_split": True,
                "source_chunk_id": chunk.chunk_id,
                "part_index": part_index,
                "part_count": part_count,
                "original_token_count": chunk.token_count,
            })
            safe_chunks.append(CodeChunk(
                chunk_id=digest,
                file_path=chunk.file_path,
                category=chunk.category,
                symbol=f"{chunk.symbol}#part{part_index + 1}" if part_count > 1 else chunk.symbol,
                text=part,
                start_line=chunk.start_line,
                end_line=chunk.end_line,
                token_count=estimate_tokens(part),
                metadata=metadata,
            ))
    return safe_chunks


def embed_chunks(provider: LLMProvider, chunks: Iterable[CodeChunk], batch_size: int = 16) -> List[List[float]]:
    items = ensure_embedding_safe_chunks(chunks)
    vectors: List[List[float]] = []
    for start in range(0, len(items), batch_size):
        batch = items[start : start + batch_size]
        vectors.extend(provider.embed_texts(chunk.text for chunk in batch))
    return vectors
