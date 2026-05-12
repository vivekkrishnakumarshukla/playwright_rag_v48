from __future__ import annotations

from enterprise_rag_playwright.dom.semantic_locator import locator_definition_for_element, stable_selector_for_element
from enterprise_rag_playwright.models.domain import DOMElement, LocatorCandidate


def _is_stable_css(selector: str) -> bool:
    if not selector:
        return False
    return selector.startswith('#') or '[data-' in selector or '[name=' in selector or '[href=' in selector or '[aria-label=' in selector or '[placeholder=' in selector


def rank_element_to_locators(element: DOMElement) -> list[LocatorCandidate]:
    candidates: list[LocatorCandidate] = []
    summary = element.to_dict()

    semantic_definition = locator_definition_for_element(element, prefer_accessibility=True)
    candidates.append(
        LocatorCandidate(
            locator=semantic_definition,
            strategy='accessibility',
            score=2.25,
            reason='Accessibility-first Playwright locator with stable fallback for the concrete element',
            element_text=element.text,
            page_url=element.url,
            element_summary=summary,
        )
    )

    stable_css = stable_selector_for_element(element)
    if stable_css and not stable_css.startswith('xpath='):
        candidates.append(
            LocatorCandidate(
                locator={'kind': 'selector', 'value': stable_css},
                strategy='stable_css',
                score=1.65 if _is_stable_css(stable_css) else 1.2,
                reason='Stable attribute CSS fallback extracted from live DOM',
                element_text=element.text,
                page_url=element.url,
                element_summary=summary,
            )
        )

    if element.preferred_xpath:
        xpath_score = 0.72 if element.xpath_match_count == 1 else 0.48
        candidates.append(
            LocatorCandidate(
                locator={'kind': 'selector', 'value': f"xpath={element.preferred_xpath}"},
                strategy='xpath_last_resort',
                score=xpath_score,
                reason='XPath kept only as last-resort fallback for the same concrete element',
                element_text=element.text,
                page_url=element.url,
                element_summary=summary,
            )
        )
    elif element.xpath:
        candidates.append(
            LocatorCandidate(
                locator={'kind': 'selector', 'value': f"xpath={element.xpath}"},
                strategy='xpath_last_resort',
                score=0.4,
                reason='Absolute XPath last-resort fallback for the same concrete element',
                element_text=element.text,
                page_url=element.url,
                element_summary=summary,
            )
        )

    # Deduplicate while preserving priority order.
    deduped: list[LocatorCandidate] = []
    seen: set[str] = set()
    for item in sorted(candidates, key=lambda cand: cand.score, reverse=True):
        key = repr(item.locator)
        if key in seen:
            continue
        seen.add(key)
        deduped.append(item)
    return deduped
