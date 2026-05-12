from __future__ import annotations

from pathlib import Path
from typing import Iterable, List

import numpy as np
import orjson

from enterprise_rag_playwright.models.domain import CodeChunk, SearchHit
from enterprise_rag_playwright.providers.base import LLMProvider


class LocalVectorStore:
    def __init__(self, index_dir: Path):
        self.index_dir = index_dir
        self.index_dir.mkdir(parents=True, exist_ok=True)
        self.chunk_file = self.index_dir / "chunks.json"
        self.embedding_file = self.index_dir / "embeddings.npy"

    def save(self, chunks: Iterable[CodeChunk], embeddings: List[List[float]]) -> None:
        chunk_list = list(chunks)
        if len(chunk_list) != len(embeddings):
            raise ValueError(
                f"Vector-store alignment error: {len(chunk_list)} chunks but {len(embeddings)} embeddings. "
                "Run index-framework again with embedding-safe chunking enabled."
            )
        self.chunk_file.write_bytes(orjson.dumps([chunk.to_dict() for chunk in chunk_list], option=orjson.OPT_INDENT_2))
        np.save(self.embedding_file, np.array(embeddings, dtype=float))

    def load(self) -> tuple[List[CodeChunk], np.ndarray]:
        chunk_dicts = orjson.loads(self.chunk_file.read_bytes())
        chunks = [CodeChunk(**item) for item in chunk_dicts]
        embeddings = np.load(self.embedding_file)
        if len(chunks) != len(embeddings):
            raise ValueError(
                f"Corrupt local index: {len(chunks)} chunks but {len(embeddings)} embeddings. "
                "Delete workspace/index and rerun index-framework."
            )
        return chunks, embeddings

    def exists(self) -> bool:
        return self.chunk_file.exists() and self.embedding_file.exists()

    def search(self, provider: LLMProvider, query: str, top_k: int = 8) -> List[SearchHit]:
        chunks, embeddings = self.load()
        embed_query = getattr(provider, "embed_query", None)
        if callable(embed_query):
            query_embedding = embed_query(query)
        else:
            query_embedding = provider.embed_texts([query])[0]
        query_vector = np.array(query_embedding, dtype=float)
        if embeddings.ndim == 2 and embeddings.shape[1] != query_vector.shape[0]:
            raise ValueError(
                f"Embedding dimension mismatch: index has {embeddings.shape[1]} dimensions but query has {query_vector.shape[0]}. "
                "Delete workspace/index and rerun index-framework after changing EMBEDDING_PROVIDER or embedding model."
            )
        query_norm = np.linalg.norm(query_vector) or 1.0
        chunk_norms = np.linalg.norm(embeddings, axis=1)
        chunk_norms[chunk_norms == 0] = 1.0
        scores = (embeddings @ query_vector) / (chunk_norms * query_norm)
        top_indices = np.argsort(scores)[::-1][:top_k]
        return [SearchHit(chunk=chunks[int(idx)], score=float(scores[int(idx)])) for idx in top_indices]
