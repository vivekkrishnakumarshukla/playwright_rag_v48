# Accessibility-first locator strategy

This version fixes the duplicate/wrong locator issue by removing the unsafe behavior where an input prompt could be mapped to an unrelated captured click event.

## New locator priority

For every locator prompt, the framework now resolves the target in this order:

1. Accessibility/semantic evidence from `workspace/dom/dom_inventory.json`
   - role
   - accessible name
   - label
   - placeholder
   - visible text
2. Stable attributes as fallback
   - `data-testid`
   - `data-test`
   - `data-qa`
   - `aria-label`
   - `id`
   - `name`
3. Guided capture event evidence
   - only if the event type matches the prompt type
   - input prompt can only use input/change/textbox events
   - button prompt can only use click/button/link events
4. Prompt-specific semantic fallback
   - placeholder fallback for input prompts
   - role/button fallback for button prompts
   - combobox fallback for select prompts
5. XPath
   - last resort only

## Why this fixes the LoginPage problem

Given this prompt block:

```js
exports.loginPageLocators = {
  // LOCATOR: userNameInput | <Username> input box
  // LOCATOR: passwordInput | <Password> input box
  // LOCATOR: LoginButton | <Login> button
};
```

The materializer now generates different locator definitions:

```js
exports.loginPageLocators = {
  // Prompt owned by file: <Username> input box
  userNameInput: { kind: 'placeholder', value: 'Username', fallback: "[data-test='username']" },

  // Prompt owned by file: <Password> input box
  passwordInput: { kind: 'placeholder', value: 'Password', fallback: "[data-test='password']" },

  // Prompt owned by file: <Login> button
  LoginButton: { kind: 'role', role: 'button', name: 'Login', exact: false, fallback: "[data-test='login-button']" },
};
```

The username and password prompts can no longer reuse the login button just because the login button was the only captured event.

## Page method resolver

`pages/<Page>.js|ts` now supports locator objects, not only plain selector strings:

```js
{ kind: 'role', role: 'button', name: 'Login', fallback: "[data-test='login-button']" }
{ kind: 'placeholder', value: 'Username', fallback: "[data-test='username']" }
{ kind: 'label', value: 'Email', fallback: "input[name='email']" }
{ kind: 'text', value: 'Products', fallback: '.title' }
{ kind: 'selector', value: "[data-test='login-button']" }
```

The generated page method calls `_resolveByKey()` directly, so semantic locators are preserved instead of being reduced back to XPath/CSS strings.

## Recommended flow

Run `scan-dom` before `materialize-pageobjects` so the materializer has accessibility-rich evidence:

```bash
python -m enterprise_rag_playwright.cli index-framework --framework-dir examples/sample_framework --workspace workspace
python -m enterprise_rag_playwright.cli scan-dom --base-url https://www.saucedemo.com/ --workspace workspace
python -m enterprise_rag_playwright.cli materialize-pageobjects --framework-dir examples/sample_framework --workspace workspace --output-dir output/generated
python -m enterprise_rag_playwright.cli prepare-framework --framework-dir examples/sample_framework --workspace workspace --output-dir output/generated
```

Guided capture can still be used, but it is no longer allowed to cross-map incompatible events to prompts.
