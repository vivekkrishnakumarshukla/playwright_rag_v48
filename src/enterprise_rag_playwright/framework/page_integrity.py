from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Dict, Iterable, List, Tuple

from enterprise_rag_playwright.utils.files import read_text, write_text


CLASS_DECL_RE = re.compile(r"(?:export\s+)?class\s+([A-Za-z_$][\w$]*)\s*(?:extends\s+[A-Za-z_$][\w$]*)?\s*\{")
JS_IMPORT_RE = re.compile(r"^\s*const\s+\{\s*([^}]+?)\s*\}\s*=\s*require\(['\"]([^'\"]+)['\"]\);\s*$")
TS_IMPORT_RE = re.compile(r"^\s*import\s+\{\s*([^}]+?)\s*\}\s+from\s+['\"]([^'\"]+)['\"];\s*$")


def _find_block_end(text: str, open_index: int) -> int:
    depth = 0
    in_string = False
    quote = ''
    escape = False
    in_line_comment = False
    in_block_comment = False
    idx = open_index
    while idx < len(text):
        char = text[idx]
        nxt = text[idx + 1] if idx + 1 < len(text) else ''
        if in_line_comment:
            if char == '\n':
                in_line_comment = False
            idx += 1
            continue
        if in_block_comment:
            if char == '*' and nxt == '/':
                in_block_comment = False
                idx += 2
                continue
            idx += 1
            continue
        if in_string:
            if escape:
                escape = False
            elif char == '\\':
                escape = True
            elif char == quote:
                in_string = False
            idx += 1
            continue
        if char == '/' and nxt == '/':
            in_line_comment = True
            idx += 2
            continue
        if char == '/' and nxt == '*':
            in_block_comment = True
            idx += 2
            continue
        if char in ("'", '"', '`'):
            in_string = True
            quote = char
            idx += 1
            continue
        if char == '{':
            depth += 1
        elif char == '}':
            depth -= 1
            if depth == 0:
                return idx
        idx += 1
    return len(text) - 1


def _class_blocks(text: str) -> List[Tuple[str, int, int]]:
    blocks: List[Tuple[str, int, int]] = []
    for match in CLASS_DECL_RE.finditer(text):
        open_index = match.end() - 1
        close_index = _find_block_end(text, open_index)
        blocks.append((match.group(1), match.start(), close_index + 1))
    return blocks


def _remove_ranges(text: str, ranges: Iterable[Tuple[int, int]]) -> str:
    for start, end in sorted(ranges, key=lambda item: item[0], reverse=True):
        # Remove leading whitespace/newlines around an alien class block without eating imports.
        while start > 0 and text[start - 1] in ' \t':
            start -= 1
        while end < len(text) and text[end] in ' \t\r\n':
            end += 1
        text = text[:start].rstrip() + '\n\n' + text[end:].lstrip()
    return text


def _symbols_from_import(symbol_blob: str) -> List[str]:
    symbols: List[str] = []
    for part in symbol_blob.split(','):
        name = part.strip().split(' as ')[0].strip()
        name = re.sub(r'^type\s+', '', name).strip()
        if name:
            symbols.append(name)
    return symbols


def _remove_unused_imports(text: str) -> str:
    lines = text.splitlines()
    kept: List[str] = []
    for idx, line in enumerate(lines):
        match = JS_IMPORT_RE.match(line) or TS_IMPORT_RE.match(line)
        if not match:
            kept.append(line.rstrip())
            continue
        symbols = _symbols_from_import(match.group(1))
        tail = '\n'.join(lines[idx + 1:])
        if any(re.search(rf"\b{re.escape(symbol)}\b", tail) for symbol in symbols):
            kept.append(line.rstrip())
    normalized = '\n'.join(kept).strip() + '\n'
    normalized = re.sub(r'\n{3,}', '\n\n', normalized)
    return normalized


def _normalize_js_exports(text: str, target_class: str) -> str:
    # Remove any old default/named export block at the end, including polluted multi-class exports.
    text = re.sub(r"\n*module\.exports\s*=\s*[^;\n]+;?\s*(?:\n*module\.exports\.[A-Za-z_$][\w$]*\s*=\s*[A-Za-z_$][\w$]*;?\s*)*$", "\n", text, flags=re.DOTALL)
    text = text.rstrip() + f"\n\nmodule.exports = {target_class};\nmodule.exports.{target_class} = {target_class};\n"
    return text


def _normalize_ts_export(text: str, target_class: str) -> str:
    text = re.sub(rf"\bclass\s+{re.escape(target_class)}\b", f"export class {target_class}", text, count=1)
    # Remove optional named export blocks that may mention alien classes.
    text = re.sub(r"\n*export\s*\{[^}]*\}\s*;?\s*$", "\n", text, flags=re.DOTALL)
    return text


def enforce_single_page_class(page_file: Path) -> List[Dict[str, object]]:
    """Ensure pages/FooPage.js contains only class FooPage and exports only FooPage.

    LLM repair passes may accidentally paste a second page class into the current file.
    This guard makes page ownership deterministic again without changing the owned class body.
    """
    if not page_file.exists() or page_file.suffix.lower() not in {'.js', '.ts'}:
        return []
    target_class = page_file.stem
    text = read_text(page_file)
    original = text
    changes: List[Dict[str, object]] = []
    blocks = _class_blocks(text)
    if not blocks:
        return []

    alien_ranges = [(start, end) for class_name, start, end in blocks if class_name != target_class]
    alien_classes = [class_name for class_name, _, _ in blocks if class_name != target_class]
    if alien_ranges:
        text = _remove_ranges(text, alien_ranges)
        changes.append({
            'file_path': str(page_file),
            'action': 'removed_alien_page_classes',
            'expected_class': target_class,
            'removed_classes': alien_classes,
        })

    # If the file still does not contain the expected class, do not try to guess/rename here.
    # ensure_page_file() will recreate a valid shell when needed.
    if not any(class_name == target_class for class_name, _, _ in _class_blocks(text)):
        if text != original:
            write_text(page_file, text if text.endswith('\n') else text + '\n')
        return changes

    if page_file.suffix.lower() == '.js':
        text = _normalize_js_exports(text, target_class)
    else:
        text = _normalize_ts_export(text, target_class)
    text = _remove_unused_imports(text)

    if text != original:
        write_text(page_file, text if text.endswith('\n') else text + '\n')
    return changes


def enforce_page_files_integrity(framework_dir: Path) -> List[Dict[str, object]]:
    changes: List[Dict[str, object]] = []
    pages_dir = framework_dir / 'pages'
    if not pages_dir.exists():
        return changes
    for page_file in sorted(list(pages_dir.glob('*.js')) + list(pages_dir.glob('*.ts'))):
        if page_file.stem == 'BasePage':
            continue
        changes.extend(enforce_single_page_class(page_file))
    return changes


def _method_depth(text: str, start_index: int) -> int:
    # Return brace depth before start_index. Class body starts at depth 0 in callers.
    depth = 0
    in_string = False
    quote = ''
    escape = False
    in_line_comment = False
    in_block_comment = False
    idx = 0
    while idx < start_index:
        char = text[idx]
        nxt = text[idx + 1] if idx + 1 < len(text) else ''
        if in_line_comment:
            if char == '\n':
                in_line_comment = False
            idx += 1
            continue
        if in_block_comment:
            if char == '*' and nxt == '/':
                in_block_comment = False
                idx += 2
                continue
            idx += 1
            continue
        if in_string:
            if escape:
                escape = False
            elif char == '\\':
                escape = True
            elif char == quote:
                in_string = False
            idx += 1
            continue
        if char == '/' and nxt == '/':
            in_line_comment = True
            idx += 2
            continue
        if char == '/' and nxt == '*':
            in_block_comment = True
            idx += 2
            continue
        if char in ("'", '"', '`'):
            in_string = True
            quote = char
            idx += 1
            continue
        if char == '{':
            depth += 1
        elif char == '}':
            depth = max(0, depth - 1)
        idx += 1
    return depth
