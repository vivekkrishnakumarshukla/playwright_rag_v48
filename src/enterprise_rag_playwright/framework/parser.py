from __future__ import annotations

import re
from pathlib import Path
from typing import List, Dict, Any

from enterprise_rag_playwright.models.domain import LocatorDefinition, PageMethod
from enterprise_rag_playwright.utils.files import read_text

CLASS_PATTERN = re.compile(r"class\s+([A-Za-z0-9_]+)")
CLASS_DECL_PATTERN = re.compile(r"(?:export\s+)?class\s+([A-Za-z0-9_]+)(?:\s+extends\s+[A-Za-z0-9_]+)?\s*\{")
CONTROL_KEYWORDS = {'if', 'for', 'while', 'switch', 'catch', 'function'}
METHOD_PATTERN = re.compile(
    r"(?P<indent>^\s*)(?P<async>async\s+)?(?P<name>[A-Za-z_][A-Za-z0-9_]*)\s*\((?P<params>[^)]*)\)\s*(?::\s*[^\{]+)?\s*\{",
    flags=re.MULTILINE,
)
EXPORT_START_PATTERN = re.compile(r"(?:exports\.([A-Za-z_][A-Za-z0-9_]*)\s*=|export\s+const\s+([A-Za-z_][A-Za-z0-9_]*)\s*=)\s*\{")
LOCATOR_LINE_PATTERN = re.compile(r"^\s*(?P<key>[A-Za-z_][A-Za-z0-9_]*)\s*:\s*(?P<value>.+?)\s*,?\s*$", flags=re.MULTILINE)


def _previous_significant_char(text: str, idx: int) -> str:
    cursor = idx - 1
    while cursor >= 0 and text[cursor].isspace():
        cursor -= 1
    return text[cursor] if cursor >= 0 else ''


def _is_probable_regex_start(text: str, idx: int) -> bool:
    """Best-effort JavaScript regex-literal detector.

    The parser is intentionally lightweight, but it must not treat quotes inside
    regex literals like /^['"]+|['"]+$/g as JavaScript strings. That bug caused
    method bodies to swallow following methods during framework analysis.
    """
    nxt = text[idx + 1] if idx + 1 < len(text) else ''
    if nxt in {'/', '*'}:
        return False
    prev = _previous_significant_char(text, idx)
    if not prev:
        return True
    return prev in {'(', '=', ':', ',', '[', '{', '!', '?', ';', '\n', '\r'}


def _find_block_end(text: str, start_index: int) -> int:
    depth = 0
    in_string = False
    quote = ""
    escape = False
    in_line_comment = False
    in_block_comment = False
    in_regex = False
    regex_char_class = False
    idx = start_index
    while idx < len(text):
        char = text[idx]
        nxt = text[idx + 1] if idx + 1 < len(text) else ""
        if in_line_comment:
            if char == "\n":
                in_line_comment = False
            idx += 1
            continue
        if in_block_comment:
            if char == "*" and nxt == "/":
                in_block_comment = False
                idx += 2
                continue
            idx += 1
            continue
        if in_string:
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == quote:
                in_string = False
            idx += 1
            continue
        if in_regex:
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == "[":
                regex_char_class = True
            elif char == "]":
                regex_char_class = False
            elif char == "/" and not regex_char_class:
                in_regex = False
            idx += 1
            continue
        if char == "/" and nxt == "/":
            in_line_comment = True
            idx += 2
            continue
        if char == "/" and nxt == "*":
            in_block_comment = True
            idx += 2
            continue
        if char == "/" and _is_probable_regex_start(text, idx):
            in_regex = True
            idx += 1
            continue
        if char in ("'", '"', '`'):
            in_string = True
            quote = char
            idx += 1
            continue
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return idx
        idx += 1
    return len(text) - 1


def _comment_prompt_payload(raw: str) -> Dict[str, str] | None:
    text = (raw or '').strip().lstrip('/').strip()
    if not text:
        return None
    generated_prefixes = (
        'generated from vibe prompt:',
        'guided capture prompt:',
        'autofixed from runtime failure:',
        'prompt owned by file:',
        'generated for step:',
        'generated from step:',
        'deterministic generated locator:',
        'materialized from guided capture:',
        'materialized from accessibility tree:',
    )
    if text.lower().startswith(generated_prefixes):
        return None

    explicit_patterns = [
        re.compile(r'^LOCATOR(?:_KEY)?\s*:\s*(?P<key>[A-Za-z_][A-Za-z0-9_]*)\s*\|\s*(?P<prompt>.+)$', re.IGNORECASE),
        re.compile(r'^\[(?P<key>[A-Za-z_][A-Za-z0-9_]*)\]\s*(?P<prompt>.+)$'),
        re.compile(r'^(?P<key>[A-Za-z_][A-Za-z0-9_]*)\s*::\s*(?P<prompt>.+)$'),
        re.compile(r'^LOCATOR\s*:\s*(?P<prompt>.+)$', re.IGNORECASE),
    ]
    for pattern in explicit_patterns:
        match = pattern.match(text)
        if match:
            key = (match.groupdict().get('key') or '').strip()
            prompt = (match.groupdict().get('prompt') or '').strip()
            if prompt:
                return {'key_hint': key, 'prompt': prompt, 'raw_comment': text}
    return {'key_hint': '', 'prompt': text, 'raw_comment': text}


def parse_locator_prompts(file_path: Path) -> List[Dict[str, Any]]:
    prompts: List[Dict[str, Any]] = []
    for line_no, raw_line in enumerate(read_text(file_path).splitlines(), start=1):
        stripped = raw_line.strip()
        if not stripped.startswith('//'):
            continue
        payload = _comment_prompt_payload(stripped)
        if not payload:
            continue
        prompts.append({**payload, 'line_number': line_no, 'file_path': str(file_path)})
    return prompts


def _brace_depth_before(text: str, end_index: int) -> int:
    depth = 0
    in_string = False
    quote = ""
    escape = False
    in_line_comment = False
    in_block_comment = False
    in_regex = False
    regex_char_class = False
    idx = 0
    while idx < end_index:
        char = text[idx]
        nxt = text[idx + 1] if idx + 1 < len(text) else ""
        if in_line_comment:
            if char == "\n":
                in_line_comment = False
            idx += 1
            continue
        if in_block_comment:
            if char == "*" and nxt == "/":
                in_block_comment = False
                idx += 2
                continue
            idx += 1
            continue
        if in_string:
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == quote:
                in_string = False
            idx += 1
            continue
        if in_regex:
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == "[":
                regex_char_class = True
            elif char == "]":
                regex_char_class = False
            elif char == "/" and not regex_char_class:
                in_regex = False
            idx += 1
            continue
        if char == "/" and nxt == "/":
            in_line_comment = True
            idx += 2
            continue
        if char == "/" and nxt == "*":
            in_block_comment = True
            idx += 2
            continue
        if char == "/" and _is_probable_regex_start(text, idx):
            in_regex = True
            idx += 1
            continue
        if char in ("'", '"', '`'):
            in_string = True
            quote = char
            idx += 1
            continue
        if char == "{":
            depth += 1
        elif char == "}":
            depth = max(0, depth - 1)
        idx += 1
    return depth


def _class_blocks(text: str) -> List[tuple[str, int, int, int]]:
    blocks: List[tuple[str, int, int, int]] = []
    for match in CLASS_DECL_PATTERN.finditer(text):
        open_index = match.end() - 1
        close_index = _find_block_end(text, open_index)
        blocks.append((match.group(1), match.start(), open_index, close_index))
    return blocks


def parse_page_methods(file_path: Path) -> List[PageMethod]:
    text = read_text(file_path)
    classes = _class_blocks(text)
    if not classes:
        class_match = CLASS_PATTERN.search(text)
        classes = [(class_match.group(1) if class_match else file_path.stem, 0, 0, len(text) - 1)]
    methods: List[PageMethod] = []
    for class_name, _class_start, open_index, close_index in classes:
        class_body_start = open_index + 1
        class_body = text[class_body_start:close_index]
        for match in METHOD_PATTERN.finditer(class_body):
            name = match.group("name")
            if name == "constructor" or name.startswith("_") or name in CONTROL_KEYWORDS:
                continue
            # Only parse direct class methods, not if/for/catch blocks inside method bodies.
            if _brace_depth_before(class_body, match.start()) != 0:
                continue
            params = [p.strip() for p in match.group("params").split(",") if p.strip()]
            body_start = class_body_start + match.end() - 1
            body_end = _find_block_end(text, body_start)
            body = text[body_start : body_end + 1]
            line_start = text[: class_body_start + match.start()].count("\n") + 1
            line_end = text[: body_end].count("\n") + 1
            lines_before = text[: class_body_start + match.start()].splitlines()
            comment_lines = []
            for raw_line in reversed(lines_before):
                stripped = raw_line.strip()
                if not stripped and not comment_lines:
                    continue
                if stripped.startswith("//"):
                    comment_lines.append(stripped.lstrip("/").strip())
                    continue
                break
            comments = list(reversed(comment_lines))
            inline_comments = [line.strip().lstrip("/").strip() for line in body.splitlines() if line.strip().startswith("//")]
            for comment in inline_comments:
                if comment and comment not in comments:
                    comments.append(comment)
            body_lines = [line.strip() for line in body.splitlines() if line.strip() and line.strip() not in {"{", "}"}]
            is_incomplete = False
            if not body_lines:
                is_incomplete = True
            elif all(line.startswith("//") for line in body_lines):
                is_incomplete = True
            elif re.search(r"TODO|write the locator|add locator|pass the url|verify|click <\+new>|vibe", body, flags=re.IGNORECASE):
                is_incomplete = True
            methods.append(
                PageMethod(
                    class_name=class_name,
                    method_name=name,
                    file_path=str(file_path),
                    body=body,
                    comments=comments,
                    parameters=params,
                    line_start=line_start,
                    line_end=line_end,
                    is_incomplete=is_incomplete,
                )
            )
    return methods

def parse_locator_definitions(file_path: Path) -> List[LocatorDefinition]:
    text = read_text(file_path)
    lines = text.splitlines()
    found: List[LocatorDefinition] = []
    export_match = EXPORT_START_PATTERN.search(text)
    if not export_match:
        return found
    body_start = export_match.end() - 1
    body_end = _find_block_end(text, body_start)
    body = text[body_start + 1 : body_end]
    body_offset = body_start + 1
    for match in LOCATOR_LINE_PATTERN.finditer(body):
        line_no = text[: body_offset + match.start()].count("\n") + 1
        prev_line = lines[line_no - 2].strip() if line_no - 2 >= 0 else ""
        comment = prev_line if prev_line.startswith("//") else ""
        found.append(
            LocatorDefinition(
                key=match.group("key"),
                value=match.group("value").strip(),
                file_path=str(file_path),
                line_number=line_no,
                comment=comment,
            )
        )
    return found
