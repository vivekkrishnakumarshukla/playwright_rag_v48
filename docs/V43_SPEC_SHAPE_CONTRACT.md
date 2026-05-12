# V43 Spec Shape Contract

## Problem fixed

A runtime/autofix pass could previously ask the LLM to repair the generated spec file itself. In some failures, the LLM converted the spec into a page-object-like file containing `class DashboardPage`, inline locator maps, and `_resolveByKey()` methods. That violates the project architecture and breaks reuse.

## Enforced architecture

```text
functional testcase step
  -> generated spec call
  -> pages/<PageName>.js method
  -> pageObjects/<PageName>.js locator
```

Generated specs may contain only:

- fixture import
- page class imports
- page object instantiation
- `await pageObject.method(...)` calls

Generated specs must not contain:

- `class LoginPage` / `class DashboardPage` / any page class definition
- inline locator maps such as `const locators = { ... }`
- `_resolveByKey()` / `_resolveDefinition()` helpers
- direct `page.locator()` / `page.getByRole()` / `page.getByText()` calls
- `module.exports` or pageObject exports

## What changed

1. `spec_shape_guard.py` validates and restores spec shape.
2. `test_generator.py` renders specs deterministically from the testcase plan.
3. Runtime autofix no longer LLM-rewrites spec files. It can still repair page and pageObject files.
4. Reports now include `spec_shape_guard_remaining_issues`.
5. Generated JavaScript page files export both default and named class forms, so both of these work:

```js
const LoginPage = require('../pages/LoginPage');
const { LoginPage } = require('../pages/LoginPage');
```

## Multiple testcase workflow

Run indexing and DOM capture once, then run `generate-tests` for every Markdown testcase file. Existing page methods and locators are reused first; only missing methods/locators are appended.

PowerShell:

```powershell
Get-ChildItem examples\functional_testcases\*.md | ForEach-Object {
  python -m enterprise_rag_playwright.cli generate-tests `
    --framework-dir examples/sample_framework `
    --testcase-file $_.FullName `
    --workspace workspace `
    --output-dir output/generated
}
```

## Validation

A clean run should report:

```json
{
  "spec_shape_guard_remaining_issues": [],
  "spec_contract_guard_remaining_issues": [],
  "page_method_owner_guard_remaining_issues": []
}
```
