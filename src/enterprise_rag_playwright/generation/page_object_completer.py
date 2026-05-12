from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, List

from enterprise_rag_playwright.framework.parser import PageMethod, parse_locator_definitions
from enterprise_rag_playwright.framework.patcher import append_method, ensure_expect_import, ensure_locator_import, ensure_page_file, replace_method_body, upsert_locator
from enterprise_rag_playwright.models.domain import LocatorCandidate, StepAction
from enterprise_rag_playwright.providers.base import LLMProvider
from enterprise_rag_playwright.utils.files import read_text
from enterprise_rag_playwright.dom.semantic_locator import heuristic_definition_for_step, locator_definition_for_element


def _keywords(text: str) -> set[str]:
    expanded = re.sub(r'([a-z0-9])([A-Z])', r'\1 \2', text or '')
    return {token.lower() for token in re.findall(r'[A-Za-z0-9]+', expanded) if len(token) > 2}


_LOCATOR_GENERIC_TERMS = {
    'button', 'input', 'field', 'textbox', 'text', 'page', 'title', 'label', 'list', 'item',
    'first', 'second', 'third', 'fourth', 'available', 'corner', 'right', 'left', 'name',
    'locator', 'generated', 'step', 'verify', 'click', 'enter', 'type', 'fill', 'select'
}


def _strong_locator_terms(step: StepAction) -> set[str]:
    if step.action == 'assert_text' and step.expected:
        terms = _keywords(step.expected)
    elif step.action == 'assert_title' and step.expected:
        terms = _keywords(step.expected)
    else:
        terms = _keywords(' '.join([step.target or '', step.expected or '']))
    strong = {term for term in terms if term not in _LOCATOR_GENERIC_TERMS}
    return strong or terms


def _locator_reuse_allowed(step: StepAction, locator_text: str, score: float) -> bool:
    strong_terms = _strong_locator_terms(step)
    if not strong_terms:
        return False
    hay_terms = _keywords(locator_text)
    overlap = len(strong_terms & hay_terms)
    required = min(2, len(strong_terms))
    phrase = (step.expected if step.action == 'assert_text' and step.expected else step.target or step.expected or '').strip().lower()
    hay = locator_text.lower()
    if phrase and phrase in hay:
        return True
    if overlap >= required:
        return True
    return False


def _default_method_name(step: StepAction) -> str:
    target = step.target or step.expected or step.raw_text
    tokens = re.findall(r'[A-Za-z0-9]+', target)
    if step.action == 'navigate':
        return 'open'
    if step.action == 'assert_title':
        page_hint = (step.page_hint or '').lower()
        if 'dashboard' in page_hint:
            return 'verifyDashboardPageTitle'
        return 'verifyPageTitle'
    if not tokens:
        return 'performStep'
    prefix_map = {
        'click': 'click',
        'fill': 'enter',
        'select': 'select',
        'assert_title': 'verify',
        'assert_text': 'verify',
        'wait': 'waitFor',
        'check': 'check',
        'uncheck': 'uncheck',
    }
    prefix = prefix_map.get(step.action, 'perform')
    normalized: list[str] = []
    for token in tokens[:6]:
        lower = token.lower()
        if lower in {'button', 'field', 'input', 'text', 'textbox', 'page', 'the', 'a', 'an', 'on', 'in', 'as', 'of', 'at', 'corner', 'available'}:
            continue
        normalized.append(token[:1].upper() + token[1:])
    if step.action == 'click' and 'button' in f'{target} {step.raw_text}'.lower() and normalized and normalized[-1].lower() != 'button':
        normalized.append('Button')
    if not normalized:
        normalized = [tokens[0][:1].upper() + tokens[0][1:]]
    return prefix + ''.join(normalized)


def _locator_suffix_from_text(text: str, step: StepAction) -> str:
    lower = (text or '').lower()
    if step.action in {'click'} or 'button' in lower or 'submit' in lower or 'review' in lower:
        return 'Button'
    if step.action in {'fill', 'set_date'} or any(token in lower for token in ['input', 'textbox', 'field', 'username', 'password', 'name', 'date', 'calendar']):
        return 'Input'
    if step.action == 'select' or 'dropdown' in lower or 'select' in lower:
        return 'Select'
    if 'checkbox' in lower:
        return 'Checkbox'
    if 'link' in lower:
        return 'Link'
    return 'Locator'


def _locator_key_for_step(step: StepAction, method_name: str) -> str:
    if step.action == 'navigate':
        return 'pageRootLocator'
    basis = (step.expected if step.action == 'assert_text' and step.expected else '') or step.target or step.expected or step.raw_text or method_name
    tokens = re.findall(r'[A-Za-z0-9]+', basis)
    if not tokens:
        tokens = re.findall(r'[A-Za-z0-9]+', method_name) or ['generated']
    lowered = [token.lower() for token in tokens[:6] if token.lower() not in {'the', 'a', 'an', 'to', 'on', 'of'}]
    if not lowered:
        lowered = ['generated']
    head = lowered[0]
    tail = ''.join(token[:1].upper() + token[1:] for token in lowered[1:])
    return head + tail + _locator_suffix_from_text(basis, step)


def _selector_from_summary(summary: dict, step: StepAction) -> Any:
    try:
        from enterprise_rag_playwright.models.domain import DOMElement

        element = DOMElement(**summary)
        return locator_definition_for_element(element)
    except Exception:
        preferred_css = summary.get('preferred_css') or ''
        preferred_xpath = summary.get('preferred_xpath') or ''
        if preferred_css:
            return {'kind': 'selector', 'value': preferred_css}
        if preferred_xpath:
            return {'kind': 'selector', 'value': f'xpath={preferred_xpath}'}
        return heuristic_definition_for_step(step)


def _descriptor_from_candidate(candidate: LocatorCandidate, step: StepAction) -> Any:
    summary = candidate.element_summary or {}
    return _selector_from_summary(summary, step)


def _sanitize_phrase(value: str) -> str:
    phrase = re.sub(r'^(click|tap|press|enter|type|fill|select|choose|verify|assert|check|uncheck|wait for)\s+', '', value or '', flags=re.IGNORECASE).strip()
    phrase = re.sub(r'\s+', ' ', phrase)
    angle = re.search(r'<([^>]+)>', phrase)
    if angle:
        phrase = angle.group(1).strip()
    return phrase


def _heuristic_locator_definition(step: StepAction) -> Any:
    return heuristic_definition_for_step(step)


def _locator_repr(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    try:
        return json.dumps(value, sort_keys=True, ensure_ascii=False)
    except Exception:
        return repr(value)


def _best_existing_locator_key(step: StepAction, locator_file: Path, existing_method: PageMethod | None = None, locator_candidates: List[LocatorCandidate] | None = None) -> str | None:
    locators = parse_locator_definitions(locator_file)
    if not locators:
        return None
    candidate_selectors = {_locator_repr(item.locator) for item in (locator_candidates or []) if item.locator}
    strong_terms = _strong_locator_terms(step)
    step_terms = _keywords(' '.join([step.target or '', step.expected or '', step.raw_text or '', _sanitize_phrase(step.raw_text)])) | strong_terms
    if existing_method:
        step_terms |= _keywords(existing_method.method_name)
    best_score = 0.0
    best_key = None
    for locator in locators:
        value = locator.value.strip()
        locator_text = ' '.join([locator.key, locator.comment, value])
        # Concrete DOM candidate exact match is safe to reuse.
        if value in candidate_selectors or _locator_repr(value) in candidate_selectors:
            return locator.key
        key_terms = _keywords(locator_text)
        score = float(len(step_terms & key_terms))
        if locator.key.lower() in (step.target or '').lower():
            score += 2.0
        sanitized = _sanitize_phrase(step.expected if step.action == 'assert_text' and step.expected else step.target or step.raw_text)
        if sanitized and sanitized.lower() in locator_text.lower():
            score += 2.0
        if score > best_score and _locator_reuse_allowed(step, locator_text, score):
            best_score = score
            best_key = locator.key
    return best_key

def _build_method_body(step: StepAction, locator_key: str) -> str:
    if step.action == 'navigate':
        return "\n".join(['{', "    await this.page.goto(url);", "    await this.page.waitForLoadState('domcontentloaded');", '  }'])
    if step.action == 'assert_title':
        expected = step.expected or step.raw_text
        return "\n".join([
            '{',
            f"    const titlePattern = expectedTitle ? new RegExp(this._escapeRegex(expectedTitle), 'i') : new RegExp({json.dumps(expected)}, 'i');",
            "    await expect(this.page).toHaveTitle(titlePattern);",
            '  }'
        ])
    if step.action == 'assert_text':
        expected = step.expected or step.raw_text
        return "\n".join(['{', f"    const locator = this._resolveByKey('{locator_key}');", f"    if (expectedText) await expect(locator).toContainText(expectedText);", f"    else await expect(locator).toContainText({json.dumps(expected)});", '  }'])
    if step.action == 'fill':
        return "\n".join(['{', f"    await this._resolveByKey('{locator_key}').fill(value);", '  }'])
    if step.action == 'set_date':
        return "\n".join(['{', f"    await this._resolveByKey('{locator_key}').fill(value);", '  }'])
    if step.action == 'select':
        return "\n".join([
            '{',
            f"    const locator = this._resolveByKey('{locator_key}');",
            "    if (value && typeof value === 'object') {",
            "      await locator.selectOption(value);",
            "      return;",
            "    }",
            "    const raw = String(value ?? '').trim();",
            "    const modeMatch = raw.match(/^(value|label|index)\\s*:\\s*(.+)$/i);",
            "    if (modeMatch) {",
            "      const mode = modeMatch[1].toLowerCase();",
            "      const payload = modeMatch[2];",
            "      if (mode === 'value') { await locator.selectOption(payload); return; }",
            "      if (mode === 'label') { await locator.selectOption({ label: payload }); return; }",
            "      if (mode === 'index') { await locator.selectOption({ index: Number(payload) }); return; }",
            "    }",
            "    if (/^\\d+$/.test(raw)) {",
            "      await locator.selectOption({ index: Number(raw) });",
            "      return;",
            "    }",
            "    try {",
            "      await locator.selectOption({ label: raw });",
            "    } catch (error) {",
            "      await locator.selectOption(raw);",
            "    }",
            '  }'
        ])
    if step.action == 'wait':
        return "\n".join(['{', f"    await this._resolveByKey('{locator_key}').waitFor();", '  }'])
    if step.action == 'check':
        return "\n".join(['{', f"    await this._resolveByKey('{locator_key}').check();", '  }'])
    if step.action == 'uncheck':
        return "\n".join(['{', f"    await this._resolveByKey('{locator_key}').uncheck();", '  }'])
    return "\n".join(['{', f"    await this._resolveByKey('{locator_key}').click();", '  }'])


def complete_or_create_method(
    provider: LLMProvider,
    step: StepAction,
    class_name: str,
    page_file: Path,
    locator_file: Path,
    existing_method: PageMethod | None,
    locator_candidates: List[LocatorCandidate],
    allow_create_method: bool = True,
    forced_method_name: str | None = None,
) -> dict:
    ensure_page_file(page_file, locator_file)
    locator_export_name = ensure_locator_import(page_file, locator_file)
    method_name = forced_method_name or (existing_method.method_name if existing_method else _default_method_name(step))
    locator_text = read_text(locator_file) if locator_file.exists() else ''
    needs_locator = step.action not in {'navigate', 'assert_title'}
    existing_locator_key = _best_existing_locator_key(step, locator_file, existing_method=existing_method, locator_candidates=locator_candidates) if needs_locator else None
    locator_key = (existing_locator_key or _locator_key_for_step(step, method_name)) if needs_locator else ''
    locator_definition = (_descriptor_from_candidate(locator_candidates[0], step) if locator_candidates else _heuristic_locator_definition(step)) if needs_locator else ''
    method_body = _build_method_body(step, locator_key)
    explanation = 'Deterministic page method generated or completed with strict locator reuse from pageObjects.'

    if needs_locator and not existing_locator_key:
        upsert_locator(locator_file, locator_key, locator_definition, comment=f'Generated for step: {step.raw_text}')
    if 'expect(' in method_body:
        ensure_expect_import(page_file)
    method_created = False
    if existing_method:
        replace_method_body(page_file, existing_method.method_name, method_body)
        method_name = existing_method.method_name
        method_created = True
    elif allow_create_method:
        if step.action in {'fill', 'select', 'set_date'}:
            params = ['value']
        elif step.action == 'assert_text':
            params = ['expectedText']
        elif step.action == 'assert_title':
            params = ['expectedTitle']
        elif step.action == 'navigate':
            params = ['url']
        else:
            params = []
        append_method(page_file, method_name, params, method_body)
        method_created = True
    return {
        'locator_key': existing_locator_key or locator_key,
        'locator_definition': locator_definition,
        'method_name': method_name,
        'method_body': method_body,
        'explanation': explanation,
        'locator_export_name': locator_export_name,
        'method_created': method_created,
    }
