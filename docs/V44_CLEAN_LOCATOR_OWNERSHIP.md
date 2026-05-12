# V44 Clean Locator Ownership

## Problem fixed

Earlier builds could generate duplicate locator entries for one element inside `pageObjects/<PageName>.js|ts`.

The root cause was recursive prompt parsing. A machine-generated comment such as:

```js
// Prompt owned by file: <Username> input box
```

or:

```js
// Generated for step: Verify the Products label on the page as 'Products'
```

was later parsed as a fresh vibe prompt. That created a second key/address for the same UI element, often with a key like `promptOwnedByFileUsernameInputBoxInput` or `generatedForStepVerifyTheProductsText`.

## V44 rule

A pageObject file must contain one logical locator entry per logical UI element.

Valid:

```js
exports.loginPageLocators = {
  userNameInput: { kind: 'placeholder', value: 'Username', fallback: "[data-test='username']" },
  passwordInput: { kind: 'placeholder', value: 'Password', fallback: "[data-test='password']" },
  loginButton: { kind: 'role', role: 'button', name: 'Login', exact: false, fallback: "[data-test='login-button']" },
};
```

Invalid:

```js
exports.loginPageLocators = {
  // Prompt owned by file: <Username> input box
  userNameInput: { kind: 'placeholder', value: 'Username' },
  // Generated from vibe prompt: Prompt owned by file: <Username> input box
  promptOwnedByFileUsernameInputBoxInput: { kind: 'placeholder', value: 'Username' },
};
```

## What the guard does

The new locator integrity guard:

1. Ignores machine-generated comments during prompt parsing.
2. Removes recursive duplicate locator entries.
3. Rewrites page method references from duplicate keys to canonical keys.
4. Removes materialized prompt comments after the locator exists.
5. Runs during indexing, catalog materialization, framework preparation, test generation, and runtime repair loops.

## Preserved behavior

This does not change the architecture:

```text
test script
  -> calls pages.<PageName>.js methods
      -> methods call pageObjects.<PageName>.js locators
```

It also keeps the previous features intact:

- accessibility-first locator strategy
- strict reuse of existing page methods and locators
- lossless functional-step mapping
- page method owner guard
- page file contract guard
- spec shape guard
- embedding-safe indexing
- guided capture shutdown fix
