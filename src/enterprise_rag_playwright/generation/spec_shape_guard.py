from __future__ import annotations

import re
from pathlib import Path
from typing import List

from enterprise_rag_playwright.utils.files import read_text, write_text


DISALLOWED_PATTERNS = [
    (re.compile(r"^\s*(?:export\s+)?class\s+[A-Za-z_$][\w$]*Page\b", re.MULTILINE), 'spec_contains_page_class_definition'),
    (re.compile(r"\b_resolveByKey\s*\("), 'spec_contains_page_object_helper'),
    (re.compile(r"\b_resolveDefinition\s*\("), 'spec_contains_locator_resolution_helper'),
    (re.compile(r"\bpage\.(?:locator|getByRole|getByText|getByLabel|getByPlaceholder|getByTestId)\s*\("), 'spec_contains_direct_locator_usage'),
    (re.compile(r"\bconst\s+locators\s*=\s*\{"), 'spec_contains_inline_locator_map'),
    (re.compile(r"\b(?:exports\.|module\.exports\s*=|export\s+const\s+\w+Locators\s*=)"), 'spec_contains_page_object_export'),
]


def validate_spec_shape(spec_path: Path) -> List[dict]:
    """Validate that a Playwright spec remains a thin orchestration layer.

    Project contract:
    tests/*.spec.* -> calls pages.<PageName> methods only
    pages/<PageName>.* -> calls pageObjects/<PageName> locators
    pageObjects/<PageName>.* -> owns locator definitions
    """
    if not spec_path.exists():
        return []
    text = read_text(spec_path)
    problems: List[dict] = []
    for pattern, issue in DISALLOWED_PATTERNS:
        for match in pattern.finditer(text):
            line_no = text[: match.start()].count('\n') + 1
            snippet = text[match.start(): match.end()].strip()
            problems.append({'line': line_no, 'issue': issue, 'snippet': snippet})
    return problems


def enforce_spec_shape(spec_path: Path, expected_text: str | None = None) -> List[dict]:
    """Repair a polluted spec by restoring deterministic spec text when provided.

    We intentionally do not ask the LLM to fix spec-shape issues. If a spec contains page
    classes, inline locators, or direct Playwright locators, the safest repair is to restore
    the deterministic orchestration-only spec generated from the functional testcase plan.
    """
    problems = validate_spec_shape(spec_path)
    if problems and expected_text is not None:
        write_text(spec_path, expected_text if expected_text.endswith('\n') else expected_text + '\n')
        repaired = [{**item, 'action': 'restored_deterministic_orchestration_spec'} for item in problems]
        return repaired
    return problems
