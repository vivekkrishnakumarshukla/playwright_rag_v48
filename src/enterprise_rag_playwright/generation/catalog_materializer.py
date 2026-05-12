from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import orjson

from enterprise_rag_playwright.dom.capture_catalog import load_capture_catalog
from enterprise_rag_playwright.dom.crawler import load_dom_inventory
from enterprise_rag_playwright.dom.resolver import resolve_locator_candidates
from enterprise_rag_playwright.dom.semantic_locator import element_from_capture_summary, heuristic_definition_for_step, locator_definition_for_element
from enterprise_rag_playwright.framework.patcher import ensure_locator_file, upsert_locator
from enterprise_rag_playwright.framework.parser import parse_locator_definitions, parse_locator_prompts
from enterprise_rag_playwright.framework.locator_integrity import enforce_locator_file_integrity
from enterprise_rag_playwright.generation.page_object_completer import _descriptor_from_candidate
from enterprise_rag_playwright.models.domain import StepAction


def _normalize(text: str) -> str:
    value = (text or '').strip()
    value = re.sub(r'^locator\s*:\s*', '', value, flags=re.IGNORECASE)
    value = re.sub(r'<([^>]+)>', r'\1', value)
    value = re.sub(r'\b(locator|generate|store|for|the|of|button|input|textbox|field|text|label|link|dropdown|select|combobox)\b', ' ', value, flags=re.IGNORECASE)
    value = re.sub(r'\s+', ' ', value).strip().lower()
    return value


def _prompt_key(prompt: str) -> str:
    prompt = re.sub(r'^locator\s*:\s*', '', prompt, flags=re.IGNORECASE)
    tokens = re.findall(r'[A-Za-z0-9]+', prompt)
    if not tokens:
        return 'generatedLocator'
    # If prompt is "LOCATOR: key | description", parser normally passes key_hint. This is a safe fallback.
    head, *tail = [t for t in tokens[:6] if t.lower() not in {'locator', 'input', 'button', 'field', 'textbox'}]
    if not head:
        head, *tail = tokens[:6]
    base = head[:1].lower() + head[1:] + ''.join(t[:1].upper() + t[1:] for t in tail)
    low = prompt.lower()
    if 'button' in low or 'new' in low or 'login' in low:
        return base + 'Button'
    if 'dropdown' in low or 'select' in low or 'combobox' in low:
        return base + 'Select'
    if 'checkbox' in low:
        return base + 'Checkbox'
    if 'text' in low or 'label' in low:
        return base + 'Text'
    return base + 'Input'


def _page_hints(locator_file: Path) -> set[str]:
    stem = locator_file.stem.lower().replace('page', '')
    tokens = {token for token in re.findall(r'[a-z0-9]+', stem) if token}
    if stem:
        tokens.add(stem)
    return tokens


def _prompt_kind(prompt: str) -> str:
    low = prompt.lower()
    if any(word in low for word in ['input', 'textbox', 'field', 'username', 'user name', 'password', 'email', 'city', 'address', 'date']):
        return 'input'
    if any(word in low for word in ['dropdown', 'select', 'combobox']):
        return 'select'
    if 'checkbox' in low:
        return 'checkbox'
    if any(word in low for word in ['button', 'link', 'review', 'submit', 'new', 'login', 'sign in']):
        return 'click'
    return 'any'


def _step_for_prompt(prompt: str, page_hint: str = '') -> StepAction:
    kind = _prompt_kind(prompt)
    action = {
        'input': 'fill',
        'select': 'select',
        'checkbox': 'check',
        'click': 'click',
    }.get(kind, 'click')
    target = re.sub(r'^locator(?:_key)?\s*:\s*[A-Za-z_][A-Za-z0-9_]*\s*\|\s*', '', prompt, flags=re.I)
    target = re.sub(r'^locator\s*:\s*', '', target, flags=re.I).strip()
    return StepAction(index=0, raw_text=prompt, action=action, target=target, page_hint=page_hint)


def _event_kind(event: dict[str, Any]) -> str:
    el = event.get('element', {}) or {}
    tag = str(el.get('tag', '')).lower()
    kind = str(event.get('kind', '')).lower()
    input_type = str(el.get('inputType') or el.get('input_type') or '').lower()
    role = str(el.get('role') or '').lower()
    if input_type in {'submit', 'button', 'reset'} or role == 'button':
        return 'click'
    if kind in {'input', 'change'}:
        if tag == 'select' or role == 'combobox':
            return 'select'
        if input_type == 'checkbox' or role == 'checkbox':
            return 'checkbox'
        return 'input'
    if tag in {'input', 'textarea'}:
        return 'checkbox' if input_type == 'checkbox' or role == 'checkbox' else 'input'
    if tag == 'select' or role == 'combobox':
        return 'select'
    if role == 'checkbox':
        return 'checkbox'
    if tag in {'button', 'a'} or role in {'button', 'link'} or kind == 'click':
        return 'click'
    return 'any'


def _event_haystack(event: dict[str, Any]) -> str:
    el = event.get('element', {}) or {}
    return ' '.join([
        str(event.get('summary_text', '')),
        str(el.get('text', '')),
        str(el.get('directText', '')),
        str(el.get('accessibleName', '')),
        str(el.get('ariaLabel', '')),
        str(el.get('title', '')),
        str(el.get('placeholder', '')),
        str(el.get('id', '')),
        str(el.get('name', '')),
        str(el.get('testId', '')),
        str(el.get('href', '')),
        str(event.get('url', '')),
        str(event.get('route_template', '')),
        str(event.get('title', '')),
    ]).lower()


def _token_set(text: str) -> set[str]:
    return {token for token in re.findall(r'[a-z0-9]+', (text or '').lower()) if len(token) > 1}


def _event_matches_page(event: dict[str, Any], page_hints: set[str]) -> bool:
    hay = _event_haystack(event)
    return any(hint and hint in hay for hint in page_hints)


def _score_event_for_prompt(prompt: str, event: dict[str, Any], page_hints: set[str]) -> float:
    wanted = _normalize(prompt)
    wanted_tokens = _token_set(wanted)
    hay = _event_haystack(event)
    hay_tokens = _token_set(hay)
    score = float(len(wanted_tokens & hay_tokens))
    if wanted and wanted in hay:
        score += 5.0
    kind = _prompt_kind(prompt)
    event_kind = _event_kind(event)
    if kind == event_kind:
        score += 4.0
    elif kind != 'any' and event_kind != kind:
        score -= 6.0
    if _event_matches_page(event, page_hints):
        score += 3.0
    return score


def _definition_from_event(event: dict[str, Any]) -> dict[str, Any] | str:
    el = event.get('element', {}) or {}
    element = element_from_capture_summary(el, url=str(event.get('url', '')))
    return locator_definition_for_element(element)


def _pick_event_for_prompt(prompt: str, remaining_events: list[dict[str, Any]], page_hints: set[str]) -> dict[str, Any] | None:
    if not remaining_events:
        return None
    kind = _prompt_kind(prompt)
    # Never map a typed input prompt to a click/button event. This was the root cause of duplicate login-button locators.
    compatible = [event for event in remaining_events if kind == 'any' or _event_kind(event) == kind]
    if not compatible:
        return None
    scored = [(_score_event_for_prompt(prompt, event, page_hints), event) for event in compatible]
    scored.sort(key=lambda item: (-item[0], int(item[1].get('sequence', 0))))
    if not scored:
        return None
    # Require at least kind match + one meaningful semantic clue, or a strong page clue.
    if scored[0][0] >= 4.0:
        return scored[0][1]
    return None


def _snapshots_for_locator_file(locator_file: Path, workspace_dir: Path | None) -> list:
    if not workspace_dir:
        return []
    snapshots = load_dom_inventory(workspace_dir)
    hints = _page_hints(locator_file)
    page_specific = []
    for snap in snapshots:
        hay = f"{snap.title} {snap.url} {snap.route_template or ''}".lower()
        if any(hint and hint in hay for hint in hints):
            page_specific.append(snap)
    return page_specific or snapshots


def materialize_pageobjects_from_catalog(
    framework_dir: Path,
    catalog_path: Path,
    report_dir: Path | None = None,
    workspace_dir: Path | None = None,
) -> tuple[Path, list[dict[str, Any]]]:
    catalog = load_capture_catalog(catalog_path)
    events = list(catalog.get('events', []))
    decisions: list[dict[str, Any]] = []
    locator_files = sorted(list((framework_dir / 'pageObjects').glob('*.js')) + list((framework_dir / 'pageObjects').glob('*.ts')))

    for locator_file in locator_files:
        ensure_locator_file(locator_file)
        prompts = parse_locator_prompts(locator_file)
        if not prompts:
            decisions.append({'locator_file': str(locator_file), 'status': 'no_locator_prompts_found'})
            continue

        existing_defs = {item.key: item for item in parse_locator_definitions(locator_file)}
        page_hints = _page_hints(locator_file)
        page_events = [event for event in events if _event_matches_page(event, page_hints)]
        global_events = list(events) if not page_events else []
        used_sequences: set[int] = set()
        snapshots = _snapshots_for_locator_file(locator_file, workspace_dir)

        for prompt_spec in prompts:
            prompt = str(prompt_spec.get('prompt', '')).strip()
            key = str(prompt_spec.get('key_hint', '')).strip() or _prompt_key(prompt)
            if key in existing_defs:
                decisions.append({
                    'locator_file': str(locator_file),
                    'locator_key': key,
                    'prompt': prompt,
                    'status': 'reused_existing_locator',
                })
                continue

            step = _step_for_prompt(prompt, page_hint=locator_file.stem.replace('Page', ''))
            candidates = resolve_locator_candidates(step, snapshots, top_k=8) if snapshots else []
            if candidates:
                definition = _descriptor_from_candidate(candidates[0], step)
                upsert_locator(locator_file, key, definition, comment=f"Prompt owned by file: {prompt}")
                existing_defs = {item.key: item for item in parse_locator_definitions(locator_file)}
                decisions.append({
                    'locator_file': str(locator_file),
                    'locator_key': key,
                    'prompt': prompt,
                    'selector': definition,
                    'source': 'accessibility_tree',
                    'candidate_count': len(candidates),
                    'status': 'materialized_from_accessibility_tree',
                })
                continue

            remaining_page = [event for event in page_events if int(event.get('sequence', 0)) not in used_sequences]
            remaining_global = [event for event in global_events if int(event.get('sequence', 0)) not in used_sequences]
            event = _pick_event_for_prompt(prompt, remaining_page, page_hints) or _pick_event_for_prompt(prompt, remaining_global, page_hints)
            if event:
                definition = _definition_from_event(event)
                used_sequences.add(int(event.get('sequence', 0)))
                status = 'materialized_from_guided_capture'
            else:
                # Last-resort is prompt-specific semantic fallback, never another prompt's captured selector.
                definition = heuristic_definition_for_step(step, prompt)
                status = 'materialized_from_prompt_heuristic'

            upsert_locator(locator_file, key, definition, comment=f"Prompt owned by file: {prompt}")
            existing_defs = {item.key: item for item in parse_locator_definitions(locator_file)}
            decisions.append({
                'locator_file': str(locator_file),
                'locator_key': key,
                'prompt': prompt,
                'selector': definition,
                'source_sequence': int(event.get('sequence', 0)) if event else 0,
                'status': status,
            })

    integrity_changes = enforce_locator_file_integrity(framework_dir)
    decisions.extend([{**item, 'decision_type': 'locator_integrity_guard'} for item in integrity_changes])

    report_path = (report_dir or framework_dir).resolve() / 'guided_catalog_materialization_report.json'
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_bytes(orjson.dumps(decisions, option=orjson.OPT_INDENT_2))
    return report_path, decisions
