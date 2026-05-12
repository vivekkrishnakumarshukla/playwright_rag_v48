from __future__ import annotations

import re
from typing import Any

from enterprise_rag_playwright.models.domain import DOMElement, StepAction

_INTERACTIVE_ROLES = {
    'button', 'link', 'textbox', 'combobox', 'checkbox', 'radio', 'tab', 'menuitem', 'option', 'switch', 'slider', 'spinbutton'
}
_GENERIC_WORDS = {
    'locator', 'generate', 'store', 'for', 'the', 'of', 'button', 'input', 'textbox', 'field', 'text',
    'label', 'link', 'dropdown', 'select', 'combobox', 'click', 'enter', 'type', 'fill', 'press', 'tap'
}


def _clean(value: str | None, limit: int = 120) -> str:
    value = re.sub(r'\s+', ' ', value or '').strip()
    return value[:limit]


def _css_escape_text(value: str) -> str:
    return value.replace('\\', '\\\\').replace("'", "\\'")




def _phrase_variants(phrase: str) -> list[str]:
    base = _clean(re.sub(r'([a-z0-9])([A-Z])', r'\1 \2', phrase or '').replace('_', ' ').replace('-', ' '))
    variants = [base]
    compact = re.sub(r'[^a-z0-9]+', '', base.lower())
    if compact:
        variants.append(compact)
    words = re.findall(r'[A-Za-z0-9]+', base)
    if words:
        kebab = '-'.join(w.lower() for w in words)
        snake = '_'.join(w.lower() for w in words)
        variants.extend([kebab, snake])
    deduped: list[str] = []
    for item in variants:
        if item and item not in deduped:
            deduped.append(item)
    return deduped


def _known_stable_definition(raw: str, phrase: str, action: str) -> dict[str, Any] | None:
    """High-confidence semantic fallbacks for common ecommerce/test apps.

    These do not replace DOM/accessibility matching. They only make no-DOM fallback safer
    by using stable ids/data-test attributes and role names for well-known UI intents.
    """
    low = f"{raw} {phrase}".lower()
    normalized = re.sub(r'[^a-z0-9]+', '', low)

    if action in {'fill', 'set_date'}:
        if 'username' in normalized or 'user name' in low:
            return {'kind': 'placeholder', 'value': 'Username', 'exact': False, 'fallback': "[data-test='username'], #user-name, input[name='user-name'], input[name='username']"}
        if 'password' in low:
            return {'kind': 'placeholder', 'value': 'Password', 'exact': False, 'fallback': "[data-test='password'], #password, input[type='password']"}
        if 'firstname' in normalized:
            return {'kind': 'placeholder', 'value': 'First Name', 'exact': False, 'fallback': "[data-test='firstName'], #first-name, input[name='firstName']"}
        if 'lastname' in normalized:
            return {'kind': 'placeholder', 'value': 'Last Name', 'exact': False, 'fallback': "[data-test='lastName'], #last-name, input[name='lastName']"}
        if 'zipcode' in normalized or 'postalcode' in normalized or 'zip' in low or 'postal' in low:
            return {'kind': 'placeholder', 'value': 'Zip/Postal Code', 'exact': False, 'fallback': "[data-test='postalCode'], #postal-code, input[name='postalCode']"}

    if action == 'click':
        if 'login' in low:
            return {'kind': 'role', 'role': 'button', 'name': 'Login', 'exact': False, 'fallback': "[data-test='login-button'], #login-button"}
        if 'close' in low and 'menu' in low:
            return {'kind': 'role', 'role': 'button', 'name': 'Close Menu', 'exact': False, 'fallback': "#react-burger-cross-btn, [aria-label='Close Menu']"}
        if ('context' in low and 'menu' in low) or 'burger' in low:
            return {'kind': 'role', 'role': 'button', 'name': 'Open Menu', 'exact': False, 'fallback': "#react-burger-menu-btn, [aria-label='Open Menu']"}
        if 'addtocart' in normalized or 'add to cart' in low:
            return {'kind': 'role', 'role': 'button', 'name': 'Add to cart', 'exact': False, 'fallback': "[data-test^='add-to-cart'], button[id^='add-to-cart']"}
        if 'cart' in low and ('icon' in low or 'shopping' in low):
            return {'kind': 'selector', 'value': "[data-test='shopping-cart-link'], .shopping_cart_link"}
        if 'checkout' in normalized or 'check out' in low:
            return {'kind': 'role', 'role': 'button', 'name': 'Checkout', 'exact': False, 'fallback': "[data-test='checkout'], #checkout"}
        if 'finish' in low:
            return {'kind': 'role', 'role': 'button', 'name': 'Finish', 'exact': False, 'fallback': "[data-test='finish'], #finish"}
        if 'backhome' in normalized or 'back home' in low or 'back to home' in low:
            return {'kind': 'role', 'role': 'button', 'name': 'Back Home', 'exact': False, 'fallback': "[data-test='back-to-products'], #back-to-products"}

    if action in {'assert_text', 'assert_title'}:
        expected = phrase
        expected_low = expected.lower()
        if expected_low in {'products', 'your cart', 'checkout: your information'}:
            return {'kind': 'text', 'value': expected, 'exact': False, 'fallback': '.title'}
        menu_links = {
            'all items': "[data-test='inventory-sidebar-link'], #inventory_sidebar_link",
            'about': "[data-test='about-sidebar-link'], #about_sidebar_link",
            'logout': "[data-test='logout-sidebar-link'], #logout_sidebar_link",
            'reset app state': "[data-test='reset-sidebar-link'], #reset_sidebar_link",
        }
        if expected_low in menu_links:
            return {'kind': 'text', 'value': expected, 'exact': False, 'fallback': menu_links[expected_low]}
    return None

def _extract_attr_from_html(html: str, attr: str) -> str:
    if not html:
        return ''
    match = re.search(rf'''\b{re.escape(attr)}\s*=\s*(["'])(.*?)\1''', html, flags=re.I | re.S)
    return _clean(match.group(2), 160) if match else ''


def _first_attr(element: DOMElement, names: list[str]) -> tuple[str, str]:
    raw_html = element.outer_html or ''
    for name in names:
        if name in {'data-testid', 'data-test', 'data-qa'} and element.test_id:
            return name, element.test_id
        value = _extract_attr_from_html(raw_html, name)
        if value:
            return name, value
    return '', ''


def stable_selector_for_element(element: DOMElement) -> str:
    """Return the most stable CSS selector we can safely build for fallback use."""
    attr, value = _first_attr(element, ['data-testid', 'data-test', 'data-qa'])
    if value:
        escaped = _css_escape_text(value)
        return f"[data-testid='{escaped}'], [data-test='{escaped}'], [data-qa='{escaped}']"
    if element.element_id:
        return f"#{_css_escape_text(element.element_id)}"
    if element.name:
        tag = element.tag or '*'
        return f"{tag}[name='{_css_escape_text(element.name)}']"
    if element.aria_label:
        tag = element.tag or '*'
        return f"{tag}[aria-label='{_css_escape_text(element.aria_label)}']"
    if element.placeholder:
        tag = element.tag if element.tag in {'input', 'textarea'} else '*'
        return f"{tag}[placeholder='{_css_escape_text(element.placeholder)}']"
    if element.href and element.tag == 'a':
        return f"a[href='{_css_escape_text(element.href)}']"
    if element.preferred_css:
        return element.preferred_css
    if element.css_path and ('#' in element.css_path or '[data-' in element.css_path or '[name=' in element.css_path):
        return element.css_path
    if element.preferred_xpath:
        return f"xpath={element.preferred_xpath}"
    if element.xpath:
        return f"xpath={element.xpath}"
    return ''


def _semantic_name(element: DOMElement) -> str:
    return _clean(
        element.accessible_name
        or element.label
        or element.aria_label
        or element.placeholder
        or element.title
        or element.direct_text
        or element.text
        or element.value
        or element.name
        or element.element_id
    )


def locator_definition_for_element(element: DOMElement, *, prefer_accessibility: bool = True) -> dict[str, Any] | str:
    """
    Build a layered Playwright definition:
    1. role/name, label, or placeholder as the primary semantic selector
    2. stable data-test/id/name/aria/placeholder CSS as fallback
    3. XPath only if no semantic/stable signal exists
    """
    fallback = stable_selector_for_element(element)
    role = (element.role or '').strip().lower()
    name = _semantic_name(element)

    # Inputs are often unnamed in the accessible tree but have excellent placeholders/labels.
    if prefer_accessibility and element.label and (role in {'textbox', 'combobox'} or element.tag in {'input', 'textarea', 'select'}):
        return {'kind': 'label', 'value': element.label, 'fallback': fallback}
    if prefer_accessibility and element.placeholder and (role == 'textbox' or element.tag in {'input', 'textarea'}):
        return {'kind': 'placeholder', 'value': element.placeholder, 'fallback': fallback}
    if prefer_accessibility and role in _INTERACTIVE_ROLES and name:
        return {'kind': 'role', 'role': role, 'name': name, 'exact': False, 'fallback': fallback}
    if prefer_accessibility and element.aria_label:
        if role in _INTERACTIVE_ROLES:
            return {'kind': 'role', 'role': role, 'name': element.aria_label, 'exact': False, 'fallback': fallback}
        return {'kind': 'selector', 'value': fallback or f"[aria-label='{_css_escape_text(element.aria_label)}']"}
    if prefer_accessibility and name and element.tag in {'button', 'a'}:
        guessed_role = 'link' if element.tag == 'a' else 'button'
        return {'kind': 'role', 'role': guessed_role, 'name': name, 'exact': False, 'fallback': fallback}
    if prefer_accessibility and (element.direct_text or element.text) and element.tag not in {'input', 'textarea', 'select'}:
        return {'kind': 'text', 'value': _clean(element.direct_text or element.text), 'exact': False, 'fallback': fallback}
    return {'kind': 'selector', 'value': fallback or 'body'}


def _phrase_from_prompt(text: str) -> str:
    phrase = (text or '').strip()
    phrase = re.sub(r'^locator(?:_key)?\s*:\s*[A-Za-z_][A-Za-z0-9_]*\s*\|\s*', '', phrase, flags=re.I)
    phrase = re.sub(r'^locator\s*:\s*', '', phrase, flags=re.I)
    angle = re.search(r'<([^>]+)>', phrase)
    if angle:
        phrase = angle.group(1)
    phrase = re.sub(r'\b(?:' + '|'.join(sorted(map(re.escape, _GENERIC_WORDS), key=len, reverse=True)) + r')\b', ' ', phrase, flags=re.I)
    return _clean(phrase) or _clean(text)


def _heuristic_css_for_phrase(phrase: str, kind: str) -> str:
    safe = _css_escape_text(phrase)
    low = _css_escape_text(phrase.lower())
    variants = _phrase_variants(phrase)
    compact = re.sub(r'[^a-z0-9]+', '', phrase.lower())
    selectors: list[str] = []
    if kind == 'input':
        selectors.extend([
            f"input[placeholder='{safe}']",
            f"textarea[placeholder='{safe}']",
            f"input[name='{safe}']",
            f"input[id='{safe}']",
        ])
        for variant in variants:
            escaped = _css_escape_text(variant)
            selectors.extend([
                f"input[name*='{escaped}' i]",
                f"input[id*='{escaped}' i]",
                f"input[data-test*='{escaped}' i]",
                f"input[data-testid*='{escaped}' i]",
                f"textarea[name*='{escaped}' i]",
                f"textarea[data-test*='{escaped}' i]",
            ])
        if 'password' in low:
            selectors.append("input[type='password']")
    elif kind == 'select':
        selectors.extend([f"select[name='{safe}']", f"select[id='{safe}']"])
        for variant in variants:
            escaped = _css_escape_text(variant)
            selectors.extend([f"select[name*='{escaped}' i]", f"select[id*='{escaped}' i]", f"select[data-test*='{escaped}' i]"])
    elif kind == 'checkbox':
        selectors.extend([f"input[type='checkbox'][name='{safe}']", f"input[type='checkbox'][id='{safe}']"])
        for variant in variants:
            escaped = _css_escape_text(variant)
            selectors.extend([f"input[type='checkbox'][name*='{escaped}' i]", f"input[type='checkbox'][id*='{escaped}' i]"])
    else:
        selectors.extend([
            f"button:has-text('{safe}')",
            f"a:has-text('{safe}')",
            f"[role='button']:has-text('{safe}')",
            f"[data-test='{safe}']",
            f"[data-testid='{safe}']",
        ])
        for variant in variants:
            escaped = _css_escape_text(variant)
            selectors.extend([
                f"[data-test*='{escaped}' i]",
                f"[data-testid*='{escaped}' i]",
                f"[id*='{escaped}' i]",
            ])
    return ', '.join(dict.fromkeys(selectors)) or 'body'


def heuristic_definition_for_step(step: StepAction | None, prompt: str | None = None) -> dict[str, Any] | str:
    action = (step.action if step else '') or ''
    if prompt:
        raw = prompt
    elif step and action == 'assert_text' and step.expected:
        raw = step.expected
    else:
        raw = (step.target if step else '') or (step.expected if step else '') or (step.raw_text if step else '')
    phrase = _phrase_from_prompt(raw)
    if action == 'assert_text' and step and step.expected:
        phrase = _clean(step.expected)
    phrase = re.sub(r'([a-z0-9])([A-Z])', r'\1 \2', phrase).strip()
    low = f"{raw} {phrase} {(step.raw_text if step else '')}".lower()

    known = _known_stable_definition(raw=f"{raw} {(step.raw_text if step else '')}", phrase=phrase, action=action)
    if known:
        return known

    if action in {'fill', 'set_date'} or any(t in low for t in ['input', 'textbox', 'field', 'username', 'password', 'email', 'name', 'date']):
        fallback = _heuristic_css_for_phrase(phrase, 'input')
        if 'password' in low:
            return {'kind': 'placeholder', 'value': phrase or 'Password', 'exact': False, 'fallback': fallback}
        return {'kind': 'placeholder', 'value': phrase, 'exact': False, 'fallback': fallback}
    if action == 'select' or any(t in low for t in ['dropdown', 'select', 'combobox']):
        return {'kind': 'role', 'role': 'combobox', 'name': phrase, 'exact': False, 'fallback': _heuristic_css_for_phrase(phrase, 'select')}
    if action in {'check', 'uncheck'} or 'checkbox' in low:
        return {'kind': 'role', 'role': 'checkbox', 'name': phrase, 'exact': False, 'fallback': _heuristic_css_for_phrase(phrase, 'checkbox')}
    if action == 'assert_text' or any(t in low for t in ['title', 'message', 'text', 'label']):
        return {'kind': 'text', 'value': phrase, 'exact': False, 'fallback': f"text={phrase}"}
    return {'kind': 'role', 'role': 'button', 'name': phrase, 'exact': False, 'fallback': _heuristic_css_for_phrase(phrase, 'click')}


def element_from_capture_summary(el: dict[str, Any], url: str = '') -> DOMElement:
    outer_html = str(el.get('outerHTML') or el.get('outer_html') or '')
    test_id = str(
        el.get('testId')
        or el.get('test_id')
        or _extract_attr_from_html(outer_html, 'data-testid')
        or _extract_attr_from_html(outer_html, 'data-test')
        or _extract_attr_from_html(outer_html, 'data-qa')
        or ''
    )
    tag = str(el.get('tag') or '').lower()
    input_type = str(el.get('inputType') or el.get('input_type') or _extract_attr_from_html(outer_html, 'type') or '').lower()
    role = str(el.get('role') or '').lower()
    if not role:
        if tag == 'button' or input_type in {'submit', 'button', 'reset'}:
            role = 'button'
        elif tag == 'a':
            role = 'link'
        elif tag in {'input', 'textarea'}:
            role = 'checkbox' if input_type == 'checkbox' else 'textbox'
        elif tag == 'select':
            role = 'combobox'
    accessible_name = str(
        el.get('accessibleName')
        or el.get('accessible_name')
        or el.get('ariaLabel')
        or el.get('aria_label')
        or el.get('label')
        or el.get('placeholder')
        or el.get('title')
        or el.get('directText')
        or el.get('text')
        or el.get('value')
        or el.get('name')
        or el.get('id')
        or ''
    )
    return DOMElement(
        tag=tag,
        role=role,
        text=str(el.get('text') or ''),
        label=str(el.get('label') or ''),
        placeholder=str(el.get('placeholder') or ''),
        input_type=input_type,
        test_id=test_id,
        element_id=str(el.get('id') or el.get('element_id') or ''),
        name=str(el.get('name') or ''),
        css_path=str(el.get('css') or el.get('css_path') or ''),
        href=str(el.get('href') or ''),
        value=str(el.get('value') or ''),
        options=list(el.get('options') or []),
        frame_path='main',
        visible=True,
        url=url,
        aria_label=str(el.get('ariaLabel') or el.get('aria_label') or ''),
        title=str(el.get('title') or ''),
        xpath=str(el.get('xpath') or ''),
        accessible_name=_clean(accessible_name),
        direct_text=str(el.get('directText') or el.get('direct_text') or ''),
        interactive=True,
        containerish=False,
        outer_html=outer_html,
        js_path='',
        preferred_css=str(el.get('css') or el.get('preferred_css') or ''),
        preferred_xpath=str(el.get('xpath') or el.get('preferred_xpath') or ''),
        css_match_count=1,
        xpath_match_count=1 if el.get('xpath') else 0,
    )
