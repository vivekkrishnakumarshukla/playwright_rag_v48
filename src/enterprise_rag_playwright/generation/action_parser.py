from __future__ import annotations

import re
from typing import List

from enterprise_rag_playwright.models.domain import StepAction
from enterprise_rag_playwright.providers.base import LLMProvider

_SECTION_HEADERS = {
    'test case', 'testcase', 'scenario', 'precondition', 'preconditions',
    'steps', 'step', 'expected result', 'expected results', 'expected',
}
_VALUE_MARKERS = (" as ", " with ", " to ")
_FILL_PREFIX_RE = re.compile(r"^(?:enter|type|fill|set)\s+", re.IGNORECASE)
_CLICK_PREFIX_RE = re.compile(r"^(?:click|tap|press)\s+(?:on\s+)?", re.IGNORECASE)
_ASSERT_PREFIX_RE = re.compile(r"^(?:verify|assert|validate|check that|ensure)\s+", re.IGNORECASE)


def _strip_quotes(value: str) -> str:
    text = (value or '').strip().strip(' .;:')
    if len(text) >= 2 and text[0] == text[-1] and text[0] in {'\'', '"'}:
        text = text[1:-1]
    return text.strip()


def _split_camel_and_symbols(value: str) -> str:
    text = re.sub(r'([a-z0-9])([A-Z])', r'\1 \2', value or '')
    text = text.replace('_', ' ').replace('-', ' ')
    text = re.sub(r'\s+', ' ', text).strip()
    return text


def _clean_target(value: str) -> str:
    text = _strip_quotes(_split_camel_and_symbols(value))
    # Preserve common UI compound names so method/locator reuse matches existing names
    # such as clickCheckoutButton(), clickBackHome(), and verifyLogout().
    text = re.sub(r"\bcheck\s+out\b", "Checkout", text, flags=re.IGNORECASE)
    text = re.sub(r"\bback\s+home\b", "BackHome", text, flags=re.IGNORECASE)
    text = re.sub(r"\blog\s+in\b", "Login", text, flags=re.IGNORECASE)
    text = re.sub(r"\blog\s+out\b", "Logout", text, flags=re.IGNORECASE)
    text = re.sub(r"\b(?:the|a|an)\b", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"\b(?:on the page|in the page|at right corner|at left corner|right corner|left corner)\b", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _clean_expected(value: str) -> str:
    text = _strip_quotes(_split_camel_and_symbols(value))
    text = re.sub(r"\b(?:label|text|message|page title|title)\b\s*$", "", text, flags=re.IGNORECASE).strip()
    return text


def _clean_value(value: str) -> str:
    # Test data values must not be normalized like UI labels; preserve underscores, casing, and symbols.
    return _strip_quotes(value).strip()


def _first_quoted(value: str) -> str:
    match = re.search(r"['\"]([^'\"]+)['\"]", value or '')
    return match.group(1).strip() if match else ''


def _last_quoted(value: str) -> str:
    matches = re.findall(r"['\"]([^'\"]+)['\"]", value or '')
    return matches[-1].strip() if matches else ''


def _is_section_header(line: str) -> str:
    cleaned = line.strip().rstrip(':').lower()
    return cleaned if cleaned in _SECTION_HEADERS else ''


def _rule_based_steps(text: str) -> list[str]:
    """Return source testcase steps without precondition bullets.

    Numbered lines are always preserved because they represent explicit test coverage.
    Bullet lines are included only while inside a Steps/Expected section, which prevents
    preconditions from being converted into generated automation statements.
    """
    steps: list[str] = []
    section = ''
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        header = _is_section_header(line)
        if header:
            section = header
            continue
        if re.match(r"^(test case|testcase|scenario)\s*:", line, flags=re.IGNORECASE):
            continue
        numbered = re.match(r"^(\d+)[\.)]\s*(.+)$", line)
        if numbered:
            cleaned = numbered.group(2).strip()
        elif line.startswith(('- ', '* ')) and section in {'steps', 'step', 'expected result', 'expected results', 'expected'}:
            cleaned = line[2:].strip()
        else:
            # Do not convert preconditions or prose into executable test steps.
            continue
        cleaned = re.sub(r"^(given|when|then|and)\s+", "", cleaned, flags=re.IGNORECASE).strip()
        if cleaned:
            steps.append(cleaned)
    return steps


def _strip_wrappers(value: str) -> str:
    text = (value or '').strip()
    if text.startswith('<') and text.endswith('>'):
        return text[1:-1].strip()
    return _strip_quotes(text)


def _infer_page_hint(step: str, action: str, target: str, expected: str) -> str:
    lowered = ' '.join([step, target, expected]).lower()

    if action == 'navigate':
        return 'LoginPage'
    if action == 'assert_title' and 'swag labs' in lowered:
        return 'DashboardPage'
    if action == 'fill' and any(token in lowered for token in ['username', 'user name', 'password']):
        return 'LoginPage'
    if action == 'click' and 'login' in lowered:
        return 'LoginPage'

    if any(token in lowered for token in ['first name', 'last name', 'zip', 'postal', 'checkout: your information', 'finish', 'back home', 'backhome']):
        return 'CheckOutPage'
    if 'checkout' in lowered and action == 'click':
        return 'CartPage'
    if any(token in lowered for token in ['your cart', 'cart label']):
        return 'CartPage'

    # A cart icon/button is clicked from inventory/dashboard; the resulting page is CartPage,
    # but the action itself belongs to the current dashboard page object.
    if action == 'click' and 'cart' in lowered and 'icon' in lowered:
        return 'DashboardPage'

    if any(token in lowered for token in [
        'dashboard', 'products', 'context menu', 'menu list', 'menulist', 'all items',
        'about', 'logout', 'reset app', 'add to cart', 'available product', 'inventory'
    ]):
        return 'DashboardPage'

    return ''


def _target_from_click(step: str) -> str:
    lowered = step.lower()
    quoted = _first_quoted(step)
    angle = re.search(r"<([^>]+)>", step)
    if 'close' in lowered and ('context' in lowered or 'menu' in lowered):
        return 'Close Menu icon'
    if angle:
        return _clean_target(angle.group(1))
    if quoted:
        qualifier = ''
        if 'first available product' in lowered:
            qualifier = ' first available product'
        elif 'icon' in lowered:
            qualifier = ' icon'
        return _clean_target(quoted + qualifier)
    target = _CLICK_PREFIX_RE.sub('', step).strip()
    target = re.sub(r"\b(?:button|link|tab)\b", "", target, flags=re.IGNORECASE).strip()
    return _strip_wrappers(_clean_target(target))


def _split_value_clause(step: str) -> tuple[str, str]:
    """Split an input/select sentence into left target text and right value text."""
    text = step.strip()
    # Prefer the last marker so targets like "Zip/Postal code" remain intact.
    lowered = f" {text.lower()} "
    best_index = -1
    best_marker = ''
    for marker in _VALUE_MARKERS:
        idx = lowered.rfind(marker)
        if idx > best_index:
            best_index = idx
            best_marker = marker
    if best_index >= 0:
        # best_index is offset against the artificially prefixed string.
        real_index = best_index - 1
        left = text[:real_index].strip()
        right = text[real_index + len(best_marker.strip()) + 1:].strip()
        return left, right
    return text, ''


def _parse_fill(step: str) -> tuple[str, str]:
    left, right = _split_value_clause(step)
    value = _clean_value(_last_quoted(right) or right)
    left = _FILL_PREFIX_RE.sub('', left).strip()
    quoted_target = _first_quoted(left)
    if quoted_target:
        target = quoted_target
    elif re.search(r"\bin\b", left, flags=re.IGNORECASE):
        target = re.split(r"\bin\b", left, maxsplit=1, flags=re.IGNORECASE)[-1]
    else:
        target = left
    return _clean_target(target), value


def _parse_select(step: str) -> tuple[str, str]:
    left, right = _split_value_clause(step)
    target = re.sub(r"^(?:select|choose|pick)\s+", "", left, flags=re.IGNORECASE).strip()
    value = _clean_value(_last_quoted(right) or right)
    return _clean_target(target), value


def _parse_assert(step: str) -> tuple[str, str, str]:
    body = _ASSERT_PREFIX_RE.sub('', step).strip()
    lowered = body.lower()

    # Page title assertions are special; they should call title-focused methods and not text locators.
    title_match = re.search(r"(?:dashboard\s+)?page\s+title\s*(?:is|as|should be|equals|=)?\s*(.+)$", body, flags=re.IGNORECASE)
    if title_match:
        return 'assert_title', 'page title', _clean_expected(_last_quoted(title_match.group(1)) or title_match.group(1))

    # Verify X as 'Y' / Verify X is 'Y'
    as_match = re.search(r"(.+?)\s+(?:as|is|should be|equals|=)\s+(.+)$", body, flags=re.IGNORECASE)
    if as_match:
        target = _clean_target(as_match.group(1))
        expected = _clean_expected(_last_quoted(as_match.group(2)) or as_match.group(2))
        return 'assert_text', target or expected, expected

    quoted = _first_quoted(body)
    if quoted:
        expected = _clean_expected(quoted)
        target_body = re.sub(r"['\"]" + re.escape(_first_quoted(body)) + r"['\"]", expected, body, count=1)
        target = _clean_target(target_body)
        return 'assert_text', target or expected, expected

    # For assertions without an explicit quoted value, use the cleaned body as both target and expected.
    expected = _clean_expected(body)
    return 'assert_text', _clean_target(body), expected


def _simple_action_guess(step: str) -> tuple[str, str, str, str]:
    lowered = step.lower()
    action = 'unknown'
    target = ''
    value = ''
    expected = ''

    if any(term in lowered for term in ['open ', 'navigate', 'go to', 'launch ', 'access the application', 'access application']):
        action = 'navigate'
        url_match = re.search(r'https?://\S+', step, flags=re.IGNORECASE)
        if url_match:
            value = url_match.group(0).rstrip('.,);')
            target = 'application URL'
        else:
            target = 'application URL'
            value = ''
    elif re.match(r"^\s*(?:enter|type|fill|set)\b", step, flags=re.IGNORECASE):
        action = 'fill'
        target, value = _parse_fill(step)
    elif any(term in lowered for term in ['click ', 'tap ', 'press button', 'press ', 'clicking on']):
        action = 'click'
        target = _target_from_click(step)
    elif any(term in lowered for term in ['select ', 'choose ', 'pick ']):
        action = 'select'
        target, value = _parse_select(step)
    elif any(term in lowered for term in ['verify', 'assert', 'should see', 'should display', 'validate', 'ensure']):
        action, target, expected = _parse_assert(step)
    elif any(term in lowered for term in ['check ', 'tick ']):
        action = 'check'
        target = _clean_target(re.sub(r"^(?:check|tick)\s+", "", step, flags=re.IGNORECASE))
    elif any(term in lowered for term in ['uncheck ', 'untick ']):
        action = 'uncheck'
        target = _clean_target(re.sub(r"^(?:uncheck|untick)\s+", "", step, flags=re.IGNORECASE))

    if action == 'fill' and any(term in lowered for term in ['date', 'datepicker', 'calendar', 'dob', 'birth date']):
        action = 'set_date'
    if action == 'navigate' and not value:
        value = ''
    if not target and action in {'fill', 'click', 'select', 'check', 'uncheck'}:
        target = _clean_target(step)
    if action.startswith('assert') and not expected:
        expected = _clean_expected(step)
    return action, target, value, expected


def parse_functional_testcases(provider: LLMProvider, testcase_text: str) -> List[StepAction]:
    steps = _rule_based_steps(testcase_text)
    if not steps:
        return []
    parsed: list[StepAction] = []
    for idx, step in enumerate(steps, start=1):
        action, target, value, expected = _simple_action_guess(step)
        parsed.append(
            StepAction(
                index=idx,
                raw_text=step,
                action=action,
                target=target,
                value=value,
                expected=expected,
                page_hint=_infer_page_hint(step, action, target, expected),
                data_key='',
            )
        )
    return parsed
