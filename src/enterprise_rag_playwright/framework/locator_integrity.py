from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Dict, List, Tuple

from enterprise_rag_playwright.framework.parser import parse_locator_definitions
from enterprise_rag_playwright.utils.files import read_text, write_text

GENERATED_COMMENT_PREFIXES = (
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

RECURSIVE_GENERATED_PREFIXES = (
    'generated from vibe prompt: generated for step:',
    'generated from vibe prompt: prompt owned by file:',
    'generated from vibe prompt: generated from vibe prompt:',
    'generated from vibe prompt: guided capture prompt:',
)


def is_generated_locator_comment(comment: str) -> bool:
    cleaned = _clean_comment(comment)
    return cleaned.lower().startswith(GENERATED_COMMENT_PREFIXES)


def _is_recursive_generated_comment(comment: str) -> bool:
    cleaned = _clean_comment(comment)
    return cleaned.lower().startswith(RECURSIVE_GENERATED_PREFIXES)


def _clean_comment(comment: str) -> str:
    return (comment or '').strip().lstrip('/').strip()


def _strip_known_prefixes(text: str) -> str:
    value = _clean_comment(text)
    changed = True
    while changed:
        changed = False
        lower = value.lower()
        for prefix in GENERATED_COMMENT_PREFIXES:
            if lower.startswith(prefix):
                value = value[len(prefix):].strip()
                changed = True
                break
    return value


def _tokens(value: str) -> set[str]:
    stop = {
        'the', 'a', 'an', 'as', 'to', 'of', 'on', 'in', 'for', 'from', 'with', 'by',
        'locator', 'generated', 'step', 'prompt', 'owned', 'file', 'verify', 'click',
        'enter', 'type', 'fill', 'input', 'box', 'field', 'button', 'label', 'page',
        'available', 'left', 'right', 'corner', 'first', 'second', 'third', 'fourth',
    }
    words = re.findall(r"[A-Za-z0-9]+", value.lower())
    return {word for word in words if len(word) > 1 and word not in stop}


def _important_terms_from_comment(comment: str) -> set[str]:
    stripped = _strip_known_prefixes(comment)
    quoted = re.findall(r"['\"]([^'\"]+)['\"]", stripped)
    terms: set[str] = set()
    for item in quoted:
        terms.update(_tokens(item))
    if terms:
        return terms
    return _tokens(stripped)


def _canonical_locator_value(value: str) -> str:
    raw = (value or '').strip().rstrip(',')
    # Normalize JSON-ish object literals written by Python json.dumps.
    try:
        parsed = json.loads(raw)
        return json.dumps(parsed, sort_keys=True, ensure_ascii=False)
    except Exception:
        pass
    # Normalize simple JS/TS string literals.
    if (raw.startswith("'") and raw.endswith("'")) or (raw.startswith('"') and raw.endswith('"')):
        raw = raw[1:-1]
    raw = raw.replace('\\"', '"').replace("\\'", "'")
    raw = re.sub(r"\s+", " ", raw).strip()
    return raw.lower()


def _locator_search_text(locator) -> str:
    return ' '.join([
        locator.key,
        _strip_known_prefixes(locator.comment),
        locator.value,
    ])


def _find_semantic_keeper(duplicate, previous_locators) -> str | None:
    important = _important_terms_from_comment(duplicate.comment)
    if not important:
        return None
    best_key = None
    best_score = 0
    for candidate in previous_locators:
        if candidate.key == duplicate.key:
            continue
        hay = _locator_search_text(candidate).lower()
        hay_terms = _tokens(hay)
        overlap = len(important & hay_terms)
        # Give a strong bonus when quoted/user-facing text appears directly in the candidate value.
        joined = ' '.join(sorted(important))
        direct_bonus = 2 if joined and joined in hay else 0
        score = overlap + direct_bonus
        if score > best_score:
            best_score = score
            best_key = candidate.key
    return best_key if best_score >= 1 else None



def _locator_key_hint_from_comment(comment: str) -> str:
    cleaned = _clean_comment(comment)
    patterns = [
        re.compile(r'^LOCATOR(?:_KEY)?\s*:\s*(?P<key>[A-Za-z_][A-Za-z0-9_]*)\s*\|\s*(?P<prompt>.+)$', re.IGNORECASE),
        re.compile(r'^\[(?P<key>[A-Za-z_][A-Za-z0-9_]*)\]\s*(?P<prompt>.+)$'),
        re.compile(r'^(?P<key>[A-Za-z_][A-Za-z0-9_]*)\s*::\s*(?P<prompt>.+)$'),
    ]
    for pattern in patterns:
        match = pattern.match(cleaned)
        if match:
            return (match.groupdict().get('key') or '').strip()
    return ''


def _property_key_from_line(line: str) -> str:
    match = re.match(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*:\s*", line or '')
    return match.group(1) if match else ''


def _cleanup_materialized_prompt_comments(locator_file: Path) -> List[str]:
    """Remove prompt-generation comments after their locator key is materialized.

    User-owned comments such as `// LOCATOR: userNameInput | <Username> input box`
    are useful as prompts before materialization. Once `userNameInput:` exists,
    keeping the prompt comment causes later passes to treat documentation as work.
    """
    definitions = parse_locator_definitions(locator_file)
    keys = {item.key for item in definitions}
    if not keys:
        return []
    lines = read_text(locator_file).splitlines()
    to_remove: set[int] = set()
    removed: List[str] = []
    for idx, line in enumerate(lines):
        stripped = line.strip()
        if not stripped.startswith('//'):
            continue
        cleaned = _clean_comment(stripped)
        next_key = _property_key_from_line(lines[idx + 1]) if idx + 1 < len(lines) else ''
        hint_key = _locator_key_hint_from_comment(cleaned)
        is_attached_to_materialized_locator = next_key in keys
        is_prompt_for_materialized_key = bool(hint_key and hint_key in keys)
        if is_generated_locator_comment(cleaned) and is_attached_to_materialized_locator:
            to_remove.add(idx)
            removed.append(cleaned)
        elif is_prompt_for_materialized_key:
            to_remove.add(idx)
            removed.append(cleaned)
    if not to_remove:
        return []
    updated = '\n'.join(line for idx, line in enumerate(lines) if idx not in to_remove).rstrip() + '\n'
    write_text(locator_file, updated)
    return removed


def _replace_locator_references(framework_dir: Path, key_map: Dict[str, str]) -> List[Dict[str, object]]:
    if not key_map:
        return []
    changes: List[Dict[str, object]] = []
    pages_dir = framework_dir / 'pages'
    if not pages_dir.exists():
        return changes
    for page_file in sorted(list(pages_dir.glob('*.js')) + list(pages_dir.glob('*.ts'))):
        text = read_text(page_file)
        original = text
        for old_key, new_key in sorted(key_map.items(), key=lambda item: len(item[0]), reverse=True):
            text = re.sub(rf"(_resolveByKey\(\s*['\"])({re.escape(old_key)})(['\"]\s*\))", rf"\1{new_key}\3", text)
            text = re.sub(rf"(_selectorByKey\(\s*['\"])({re.escape(old_key)})(['\"]\s*\))", rf"\1{new_key}\3", text)
        if text != original:
            write_text(page_file, text if text.endswith('\n') else text + '\n')
            changes.append({'file_path': str(page_file), 'action': 'rewrote_duplicate_locator_references', 'key_map': dict(key_map)})
    return changes


def _remove_locator_lines(locator_file: Path, remove_keys: set[str]) -> List[str]:
    if not remove_keys:
        return []
    text = read_text(locator_file)
    lines = text.splitlines()
    to_remove: set[int] = set()
    removed: List[str] = []
    definitions = parse_locator_definitions(locator_file)
    for locator in definitions:
        if locator.key not in remove_keys:
            continue
        prop_idx = locator.line_number - 1
        if 0 <= prop_idx < len(lines):
            to_remove.add(prop_idx)
            removed.append(locator.key)
            prev_idx = prop_idx - 1
            if 0 <= prev_idx < len(lines) and lines[prev_idx].strip().startswith('//'):
                # Remove only the comment attached to this generated/duplicate property.
                to_remove.add(prev_idx)
    if not to_remove:
        return []
    new_lines = [line for idx, line in enumerate(lines) if idx not in to_remove]
    updated = '\n'.join(new_lines).rstrip() + '\n'
    write_text(locator_file, updated)
    return removed


def enforce_locator_file_integrity(framework_dir: Path) -> List[Dict[str, object]]:
    """Clean pageObjects so one logical element owns one locator key/address.

    Earlier builds allowed generated comments to be re-read as new vibe prompts. That produced
    duplicate entries such as:
      // Prompt owned by file: Username input box
      userNameInput: ...
      // Generated from vibe prompt: Prompt owned by file: Username input box
      promptOwnedByFileUsernameInputBoxInput: ...

    This guard removes recursive generated locators and rewrites page methods to the original key.
    """
    page_objects_dir = framework_dir / 'pageObjects'
    if not page_objects_dir.exists():
        return []
    all_changes: List[Dict[str, object]] = []
    global_key_map: Dict[str, str] = {}
    for locator_file in sorted(list(page_objects_dir.glob('*.js')) + list(page_objects_dir.glob('*.ts'))):
        definitions = parse_locator_definitions(locator_file)
        if not definitions:
            continue
        key_map: Dict[str, str] = {}
        keep_by_value: Dict[str, object] = {}
        previous: List[object] = []
        for locator in definitions:
            canonical = _canonical_locator_value(locator.value)
            existing = keep_by_value.get(canonical)
            if existing and locator.key != existing.key:
                # Keep the first key, but prefer a non-machine-generated comment when possible.
                if is_generated_locator_comment(existing.comment) and not is_generated_locator_comment(locator.comment):
                    key_map[existing.key] = locator.key
                    keep_by_value[canonical] = locator
                else:
                    key_map[locator.key] = existing.key
            elif _is_recursive_generated_comment(locator.comment):
                keeper = _find_semantic_keeper(locator, previous)
                if keeper:
                    key_map[locator.key] = keeper
                else:
                    keep_by_value.setdefault(canonical, locator)
            else:
                keep_by_value.setdefault(canonical, locator)
            previous.append(locator)
        removed = _remove_locator_lines(locator_file, set(key_map))
        cleaned_comments = _cleanup_materialized_prompt_comments(locator_file)
        if removed:
            all_changes.append({
                'file_path': str(locator_file),
                'action': 'removed_duplicate_locator_entries',
                'removed_keys': removed,
                'key_map': key_map,
            })
            global_key_map.update(key_map)
        if cleaned_comments:
            all_changes.append({
                'file_path': str(locator_file),
                'action': 'removed_materialized_prompt_comments',
                'removed_comment_count': len(cleaned_comments),
            })
    all_changes.extend(_replace_locator_references(framework_dir, global_key_map))
    return all_changes
