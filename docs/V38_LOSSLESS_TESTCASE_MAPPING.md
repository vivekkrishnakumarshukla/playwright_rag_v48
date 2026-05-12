# v38 Lossless Functional-Testcase Mapping Fix

## Problem fixed

Older generation could miss or wrongly map functional testcase steps when converting a numbered manual testcase into a Playwright script. Common examples were:

- username entry skipped
- menu item verifications skipped
- close menu skipped
- first product Add To Cart skipped
- cart icon mapped to Add To Cart
- zip/postal code mapped to First Name
- existing generic methods reused for unrelated steps

## Strategy

The generator now follows this order for each numbered functional step:

1. Parse the numbered step deterministically.
2. Preserve quoted test data exactly, such as `standard_user`, `secret_sauce`, and `10001`.
3. Resolve the owning page from step intent and current flow.
4. Reuse an existing complete page method only when the target or expected text strongly matches.
5. Ignore private helper methods and `BasePage` infrastructure during mapping.
6. If no safe reusable method exists, append a new page method to `pages/<Page>.js`.
7. Add or reuse the matching locator in `pageObjects/<Page>.js`.
8. Write a traceability entry for every functional step.

## Expected result for `examples/functional_testcases/login_and_new_button.md`

The bundled 23-step testcase should produce 23 mapped decisions and 0 unmapped steps.

Important calls that must appear in the generated spec:

```js
await loginPage.enterUsername('standard_user');
await dashboardPage.verifyListFirstItem('All Items');
await dashboardPage.verifyListSecondItem('About');
await dashboardPage.verifyListThirdItem('Logout');
await dashboardPage.verifyListFourthItem('Reset App state');
await dashboardPage.clickCloseMenuIcon();
await dashboardPage.clickAddToCartFirstProduct();
await dashboardPage.clickCartIcon();
await checkoutPage.enterZipPostalCode('10001');
```

## Reports to verify

```bash
cat output/generated/reports/coverage_summary.json
cat output/generated/reports/unmapped_steps.json
cat output/generated/reports/traceability.json
```

Expected:

```json
{
  "total_steps": 23,
  "unmapped_steps": 0,
  "coverage_percent": 100.0
}
```
