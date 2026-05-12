# Accessibility locator fix changelog

## Fixed

- Prevented `materialize-pageobjects` from assigning the same captured button locator to unrelated input prompts.
- Added strict prompt/event type compatibility:
  - input prompt -> input/change/textbox only
  - select prompt -> select/combobox only
  - checkbox prompt -> checkbox only
  - button/link prompt -> click/button/link only
- Added accessibility-first locator definitions:
  - `kind: 'role'`
  - `kind: 'placeholder'`
  - `kind: 'label'`
  - `kind: 'text'`
  - `kind: 'selector'`
- Updated generated page methods to call `_resolveByKey()` directly so semantic locator objects are preserved.
- Added stable fallback selectors using `data-testid`, `data-test`, `data-qa`, `id`, `name`, `aria-label`, and `placeholder`.
- Downgraded XPath to last-resort fallback only.
- Updated guided capture to record role, input type, label, accessible name, and test id.
- Updated README and commands with accessibility-first process.

## Key files changed

- `src/enterprise_rag_playwright/dom/semantic_locator.py`
- `src/enterprise_rag_playwright/dom/locator_ranker.py`
- `src/enterprise_rag_playwright/dom/resolver.py`
- `src/enterprise_rag_playwright/dom/guided_capture.py`
- `src/enterprise_rag_playwright/dom/capture_catalog.py`
- `src/enterprise_rag_playwright/generation/catalog_materializer.py`
- `src/enterprise_rag_playwright/generation/page_object_completer.py`
- `src/enterprise_rag_playwright/framework/patcher.py`
- `src/enterprise_rag_playwright/framework/bootstrap.py`
- `docs/ACCESSIBILITY_LOCATOR_STRATEGY.md`
- `README.md`
