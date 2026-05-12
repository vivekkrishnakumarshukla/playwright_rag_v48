# V41 Page File Contract Guard

This build adds deterministic guards around page class ownership and generated spec contracts.

## Problems fixed

1. **Missing called method**
   - Example failure: `TypeError: loginPage.open is not a function`.
   - The generated spec called `loginPage.open(...)`, but the page file no longer contained `open()`.

2. **Multiple page classes in one file**
   - Example bad output: `LoginPage.js` containing both `class LoginPage` and `class DashboardPage` with `module.exports = { LoginPage, DashboardPage }`.
   - This breaks page ownership, SOLID separation, indexing, and reuse resolution.

3. **Composite method misuse**
   - Example bad mapping: simple step `Click Login button` reused `login(username, password)`.
   - The resolver now prefers one-step methods like `clickLoginButton()` and creates them when needed.

## New deterministic guards

### 1. Page File Integrity Guard

For every `pages/<PageName>.js|ts` file, the guard enforces:

- only `class <PageName>` is present in that file
- no alien page classes are left in the file
- CommonJS export is exactly `module.exports = { <PageName> };`
- unused alien pageObject imports are removed

Example:

```js
// pages/LoginPage.js
class LoginPage {
  // LoginPage methods only
}

module.exports = { LoginPage };
```

### 2. Spec Contract Guard

For every generated spec line like:

```js
await loginPage.open(process.env.BASE_URL || '/');
```

The guard verifies that:

- `loginPage` is instantiated from `LoginPage`
- `LoginPage` contains `open()`
- if the method is missing, a deterministic method is created in `pages/LoginPage.js`
- if a locator is required, it is created or reused in `pageObjects/LoginPage.js`

### 3. Stricter one-to-one reuse

A simple click/fill/assert step is no longer allowed to reuse an incompatible composite method.

Example:

```md
Click Login button
```

will now map to:

```js
await loginPage.clickLoginButton();
```

and not to:

```js
await loginPage.login();
```

## Validation reports

`output/generated/playwright_validation_report.json` now includes:

- `page_file_integrity_guard_changes`
- `spec_contract_guard_changes`
- `spec_contract_guard_remaining_issues`

A healthy run should have:

```json
{
  "page_method_owner_guard_remaining_issues": [],
  "spec_contract_guard_remaining_issues": []
}
```
