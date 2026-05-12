# V39 Page Method Ownership Guard

## Problem fixed

Generated specs could drift from the actual page class that owns a reusable method. For example, the framework could contain:

```js
// pages/DashboardPage.js
async clickCheckoutButton() {
  // click checkout button
}
```

but the generated or repaired spec could call:

```js
await checkoutPage.clickCheckoutButton();
```

This fails at runtime with:

```text
TypeError: checkoutPage.clickCheckoutButton is not a function
```

## Strategy

V39 adds a deterministic guard that scans the framework after page methods are generated or repaired:

1. Parse all public page methods from `pages/*.js|ts`.
2. Build a method ownership map such as `clickCheckoutButton -> DashboardPage`.
3. Parse generated specs for calls such as `await somePage.someMethod(...)`.
4. If `somePage` is not an instance of the class that owns `someMethod`, rewrite the call to the correct page object variable.
5. Add any missing import or page instance when the owner class was not already instantiated.
6. Run this guard after initial generation, self-heal, and runtime/autofix repairs.

## Example

Before:

```js
await checkoutPage.clickCheckoutButton();
```

After:

```js
await dashboardPage.clickCheckoutButton();
```

## Safety rules

- The guard only auto-rewrites when exactly one page class owns the method.
- If multiple page classes expose the same method name, the guard leaves the call unchanged.
- Private helpers and `BasePage` methods are excluded from the ownership map.
- Existing reusability, locator generation, accessibility-first locator ranking, and lossless step mapping remain intact.

## Report output

Corrections are written into:

```text
output/generated/playwright_validation_report.json
```

Fields:

```json
{
  "page_method_owner_guard_changes": [],
  "page_method_owner_guard_remaining_issues": []
}
```
