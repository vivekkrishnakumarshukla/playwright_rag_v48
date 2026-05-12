from __future__ import annotations

from typing import Iterable, List

try:
    import tiktoken
except Exception:  # pragma: no cover - optional dependency
    tiktoken = None


def _encoding():
    if tiktoken is None:
        return None
    try:
        return tiktoken.get_encoding("cl100k_base")
    except Exception:  # pragma: no cover - defensive fallback
        return None


def estimate_tokens(text: str) -> int:
    """Return a conservative token estimate used for chunking and API safety.

    OpenAI embedding models currently reject a single input item above the model
    token limit. We use tiktoken when available and a deliberately conservative
    character fallback when it is not installed.
    """
    if not text:
        return 0
    enc = _encoding()
    if enc is not None:
        try:
            return len(enc.encode(text))
        except Exception:
            pass
    # Conservative fallback: code can tokenize denser than prose, so avoid len/4.
    return max(1, len(text) // 3)


def split_text_by_token_budget(text: str, max_tokens: int, overlap_tokens: int = 0) -> List[str]:
    """Split arbitrary text into pieces that are each <= max_tokens.

    This handles the important edge case that broke index-framework: a single
    very long/minified line can be larger than the embedding model input limit.
    Line-window chunkers cannot split that case unless they can split inside the
    line. When tiktoken is available we split by exact token ids; otherwise we
    split by a conservative character budget.
    """
    cleaned = text or ""
    if not cleaned:
        return []
    budget = max(1, int(max_tokens))
    overlap = max(0, min(int(overlap_tokens or 0), budget // 2))

    enc = _encoding()
    if enc is not None:
        try:
            token_ids = enc.encode(cleaned)
            if len(token_ids) <= budget:
                return [cleaned]
            parts: List[str] = []
            start = 0
            while start < len(token_ids):
                end = min(len(token_ids), start + budget)
                part = enc.decode(token_ids[start:end])
                if part:
                    parts.append(part)
                if end >= len(token_ids):
                    break
                start = max(end - overlap, start + 1)
            return parts
        except Exception:
            pass

    # Character fallback. Use len//3 estimate, therefore char budget is 3*tokens.
    char_budget = max(1, budget * 3)
    char_overlap = max(0, overlap * 3)
    if len(cleaned) <= char_budget:
        return [cleaned]
    parts = []
    start = 0
    while start < len(cleaned):
        end = min(len(cleaned), start + char_budget)
        parts.append(cleaned[start:end])
        if end >= len(cleaned):
            break
        start = max(end - char_overlap, start + 1)
    return [part for part in parts if part]


def truncate_text_to_token_budget(text: str, max_tokens: int) -> str:
    """Return text truncated to a safe token budget."""
    parts = split_text_by_token_budget(text, max_tokens=max_tokens, overlap_tokens=0)
    return parts[0] if parts else ""


def truncate_to_token_budget(lines: Iterable[str], max_tokens: int) -> list[str]:
    kept: list[str] = []
    running = 0
    for line in lines:
        tokens = estimate_tokens(line)
        if running + tokens > max_tokens:
            break
        kept.append(line)
        running += tokens
    return kept
