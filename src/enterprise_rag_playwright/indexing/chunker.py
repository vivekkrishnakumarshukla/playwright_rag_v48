from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Iterable, List

from enterprise_rag_playwright.models.domain import CodeChunk
from enterprise_rag_playwright.utils.files import read_text
from enterprise_rag_playwright.utils.tokens import estimate_tokens, split_text_by_token_budget

TOP_LEVEL_BOUNDARY = re.compile(
    r"(^\s*(?:export\s+)?(?:async\s+)?function\s+\w+.*?$"
    r"|^\s*class\s+\w+.*?$"
    r"|^\s*(?:export\s+)?const\s+\w+\s*=\s*.*?$"
    r"|^\s*(?:async\s+)?\w+\s*\([^)]*\)\s*\{.*?$)",
    flags=re.MULTILINE,
)


def _chunk_id(file_path: Path, start_line: int, end_line: int, part_index: int = 0) -> str:
    return hashlib.sha1(f"{file_path}:{start_line}:{end_line}:{part_index}".encode("utf-8")).hexdigest()[:16]


def _guess_symbol(text: str) -> str:
    for pattern in [
        r"class\s+([A-Za-z0-9_]+)",
        r"function\s+([A-Za-z0-9_]+)",
        r"const\s+([A-Za-z0-9_]+)\s*=",
        r"async\s+([A-Za-z0-9_]+)\s*\(",
        r"([A-Za-z0-9_]+)\s*\([^)]*\)\s*\{",
    ]:
        match = re.search(pattern, text)
        if match:
            return match.group(1)
    return "anonymous"


def _make_chunk(
    file_path: Path,
    category: str,
    text: str,
    start_line: int,
    end_line: int,
    metadata: dict | None = None,
    part_index: int = 0,
) -> CodeChunk:
    chunk_text = text.strip("\n")
    return CodeChunk(
        chunk_id=_chunk_id(file_path, start_line, end_line, part_index),
        file_path=str(file_path),
        category=category,
        symbol=_guess_symbol(chunk_text),
        text=chunk_text,
        start_line=start_line,
        end_line=end_line,
        token_count=estimate_tokens(chunk_text),
        metadata=metadata or {},
    )


def _split_oversized_text(
    file_path: Path,
    category: str,
    text: str,
    start_line: int,
    end_line: int,
    max_tokens: int,
    overlap_tokens: int,
    metadata: dict | None = None,
) -> List[CodeChunk]:
    pieces = split_text_by_token_budget(text, max_tokens=max_tokens, overlap_tokens=overlap_tokens)
    chunks: List[CodeChunk] = []
    total_parts = len(pieces)
    for part_index, piece in enumerate(pieces):
        part_metadata = dict(metadata or {})
        part_metadata.update({
            "token_safe_split": True,
            "part_index": part_index,
            "part_count": total_parts,
        })
        chunks.append(_make_chunk(file_path, category, piece, start_line, end_line, part_metadata, part_index=part_index))
    return chunks


def _fallback_window_chunks(
    file_path: Path,
    category: str,
    text: str,
    max_tokens: int,
    overlap_tokens: int,
    start_line_offset: int = 1,
) -> List[CodeChunk]:
    lines = text.splitlines()
    chunks: List[CodeChunk] = []
    window: List[str] = []
    start_line = 1
    running_tokens = 0

    for idx, line in enumerate(lines, start=1):
        line_with_newline = line + "\n"
        line_tokens = estimate_tokens(line_with_newline)

        # Critical fix: split single long/minified lines instead of creating one
        # oversized chunk that the embedding API will reject.
        if line_tokens > max_tokens:
            if window:
                chunk_text = "\n".join(window)
                chunks.append(_make_chunk(
                    file_path,
                    category,
                    chunk_text,
                    start_line_offset + start_line - 1,
                    start_line_offset + idx - 2,
                    {"fallback_window": True},
                ))
                window = []
                running_tokens = 0
            chunks.extend(_split_oversized_text(
                file_path,
                category,
                line_with_newline,
                start_line_offset + idx - 1,
                start_line_offset + idx - 1,
                max_tokens,
                overlap_tokens,
                {"fallback_window": True, "long_line_split": True},
            ))
            start_line = idx + 1
            continue

        if window and running_tokens + line_tokens > max_tokens:
            chunk_text = "\n".join(window)
            chunks.append(_make_chunk(
                file_path,
                category,
                chunk_text,
                start_line_offset + start_line - 1,
                start_line_offset + idx - 2,
                {"fallback_window": True},
            ))
            overlap_lines: List[str] = []
            overlap_running = 0
            for existing in reversed(window):
                overlap_running += estimate_tokens(existing + "\n")
                overlap_lines.insert(0, existing)
                if overlap_running >= overlap_tokens:
                    break
            window = overlap_lines + [line]
            running_tokens = sum(estimate_tokens(item + "\n") for item in window)
            start_line = idx - len(overlap_lines)
        else:
            window.append(line)
            running_tokens += line_tokens

    if window:
        chunk_text = "\n".join(window)
        chunks.append(_make_chunk(
            file_path,
            category,
            chunk_text,
            start_line_offset + start_line - 1,
            start_line_offset + len(lines) - 1,
            {"fallback_window": True},
        ))
    return [chunk for chunk in chunks if chunk.text]


def _chunk_text_semantically(file_path: Path, category: str, text: str, max_tokens: int, overlap_tokens: int) -> List[CodeChunk]:
    lines = text.splitlines()
    boundaries = [0]
    for match in TOP_LEVEL_BOUNDARY.finditer(text):
        line_number = text[: match.start()].count("\n")
        if line_number not in boundaries:
            boundaries.append(line_number)

    if len(boundaries) == 1:
        return _fallback_window_chunks(file_path, category, text, max_tokens, overlap_tokens)

    boundaries = sorted(set(boundaries + [len(lines)]))
    chunks: List[CodeChunk] = []
    for idx in range(len(boundaries) - 1):
        start = boundaries[idx]
        end = boundaries[idx + 1]
        chunk_lines = lines[start:end]
        chunk_text = "\n".join(chunk_lines).strip()
        if not chunk_text:
            continue
        token_count = estimate_tokens(chunk_text)
        if token_count > max_tokens:
            chunks.extend(_fallback_window_chunks(file_path, category, chunk_text, max_tokens, overlap_tokens, start_line_offset=start + 1))
            continue
        chunks.append(_make_chunk(file_path, category, chunk_text, start + 1, end, {}))
    return [chunk for chunk in chunks if chunk.text]


def build_chunks(framework_dir: Path, scanned_files: Iterable[dict], max_tokens: int, overlap_tokens: int) -> List[CodeChunk]:
    chunks: List[CodeChunk] = []
    safe_max_tokens = max(1, int(max_tokens))
    safe_overlap = max(0, min(int(overlap_tokens), safe_max_tokens // 2))
    for item in scanned_files:
        file_path = Path(item["file_path"])
        text = read_text(file_path)
        chunks.extend(_chunk_text_semantically(file_path, item["category"], text, safe_max_tokens, safe_overlap))
    return chunks
