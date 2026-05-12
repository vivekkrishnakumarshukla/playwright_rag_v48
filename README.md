# Enterprise Playwright RAG Framework

## V48 enterprise model validation dashboard and current-manifest fix

This build extends v47 without removing existing behavior. It fixes the false validation failure where methods such as `LoginPage.enterUsername`, `LoginPage.enterPassword`, and `LoginPage.clickLoginButton` could be marked missing even when they existed in `pages/LoginPage.js`.

Root cause fixed:

- The JavaScript parser used by validation did not correctly handle regex literals inside method bodies, for example `/^['"]+|['"]+$/g`.
- That could make one method body swallow following methods during manifest analysis.
- Runtime validation now re-scans the current `pages/` and `pageObjects/` files and infers locator keys from actual page method bodies such as `_resolveByKey('passwordInput')`.
- Hugging Face precision/recall/F1 calls now gracefully handle versions that do not support `zero_division`.

New enterprise artifacts:

```text
output/generated/reports/model_validation_dashboard.html
output/generated/reports/model_validation_executive_report.md
output/generated/reports/model_validation_matrix.csv
output/generated/reports/model_validation_matrix.json
output/generated/reports/model_validation_summary.json
output/generated/reports/model_validation_gate.json
output/generated/reports/model_validation_report.json
output/generated/reports/model_validation_ragaai_export.jsonl
```

The HTML dashboard is self-contained and can be shared with enterprise management. It includes summary cards, gate status, searchable/filterable step matrix, sortable columns, metric bars, backend results, and gate failure details.

### Step-by-step execution to generate the interactive Model Validation Matrix

#### 1. Create and activate virtual environment

Windows PowerShell:

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
pip install -r requirements-eval.txt
```

Git Bash / Linux / macOS:

```bash
python -m venv venv
source venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip install -r requirements-eval.txt
python -m pip install -e .
playwright install
cd examples/sample_framework
npm install  # sample packages use @playwright/test ^1.56.0
npx playwright install
cd ../..
```

`requirements-eval.txt` is optional for Hugging Face, DeepEval, and RAGAS metrics. Deterministic validation and the HTML dashboard work without evaluator packages.

#### 2. Configure `.env`

Minimum local validation:

```env
MODEL_VALIDATION_ENABLED=true
MODEL_VALIDATION_BACKENDS=deterministic,huggingface
MODEL_VALIDATION_ENABLE_TEXT_METRICS=true
MODEL_VALIDATION_FAIL_ON_GATE=false
```

Release/demo validation with LLM evaluators:

```env
MODEL_VALIDATION_ENABLED=true
MODEL_VALIDATION_BACKENDS=deterministic,huggingface,deepeval,ragas,ragaai
MODEL_VALIDATION_ENABLE_TEXT_METRICS=true
MODEL_VALIDATION_FAIL_ON_GATE=false
MODEL_VALIDATION_MAX_LLM_EVAL_ROWS=20
MODEL_VALIDATION_DEEPEVAL_THRESHOLD=0.80
MODEL_VALIDATION_RAGAS_THRESHOLD=0.80
MODEL_VALIDATION_TEXT_SIMILARITY_THRESHOLD=0.80
MODEL_VALIDATION_ROUGE_L_THRESHOLD=0.75
MODEL_VALIDATION_BLEU_THRESHOLD=0.20
```

For DeepEval/RAGAS judge models, also configure the required model API key, for example `OPENAI_API_KEY`, or your approved enterprise judge model settings.

#### 3. Index the current framework

```bash
python -m enterprise_rag_playwright.cli index-framework --framework-dir examples/sample_framework --workspace workspace
```

Rerun this after manual framework changes or after generating a script that adds new reusable methods/locators.

#### 4. Optional guided capture and locator catalog

```bash
python -m enterprise_rag_playwright.cli start-guided-capture --base-url https://www.saucedemo.com --workspace workspace
python -m enterprise_rag_playwright.cli save-captured-locators --workspace workspace
```

#### 5. Generate one script with validation matrix

```bash
python -m enterprise_rag_playwright.cli generate-tests \
  --framework-dir examples/sample_framework \
  --testcase-file examples/functional_testcases/login_and_new_button.md \
  --workspace workspace \
  --output-dir output/generated \
  --model-validation \
  --validation-backends deterministic,huggingface
```

With golden expected calls for ROUGE/BLEU/token metrics:

```bash
python -m enterprise_rag_playwright.cli generate-tests \
  --framework-dir examples/sample_framework \
  --testcase-file examples/functional_testcases/login_and_new_button.md \
  --workspace workspace \
  --output-dir output/generated \
  --model-validation \
  --golden-file validation/golden_login_sample.json \
  --validation-backends deterministic,huggingface
```

#### 6. Generate from catalog-style flow with validation matrix

Use this when you prefer the catalog-assisted generation flow:

```bash
python -m enterprise_rag_playwright.cli generate-tests-from-catalog \
  --framework-dir examples/sample_framework \
  --testcase-file examples/functional_testcases/login_and_new_button.md \
  --workspace workspace \
  --output-dir output/generated \
  --model-validation \
  --golden-file validation/golden_login_sample.json \
  --validation-backends deterministic,huggingface,deepeval,ragas,ragaai
```

#### 7. Open the enterprise dashboard

Open this file in any browser:

```text
output/generated/reports/model_validation_dashboard.html
```

Also share this executive summary with management:

```text
output/generated/reports/model_validation_executive_report.md
```

#### 8. Recalculate validation for an existing generated spec

If you already have a spec and traceability file:

```bash
python -m enterprise_rag_playwright.cli calculate-model-validation \
  --framework-dir examples/sample_framework \
  --spec-file output/generated/tests/login_and_new_button.spec.js \
  --traceability-file output/generated/reports/traceability.json \
  --workspace workspace \
  --output-dir output/generated \
  --golden-file validation/golden_login_sample.json \
  --validation-backends deterministic,huggingface
```

### How to explain the dashboard to management

- **Step coverage** shows whether every functional step was mapped to automation.
- **Method accuracy** confirms each generated call exists in current `pages/<PageName>.js`.
- **Locator accuracy** confirms page methods point to current `pageObjects/<PageName>.js` locators.
- **Spec shape** confirms generated specs are thin orchestration scripts, not page classes.
- **Token F1 / ROUGE / BLEU** compare generated calls with golden expected calls when a golden file is supplied.
- **Gate status** gives a simple release decision: passed or failed.


## V45 AWS Bedrock provider gates

This build extends v44 with optional AWS Bedrock provider switching. Existing OpenAI and Azure OpenAI behavior is preserved. The provider is selected only through `.env` gates.

Supported gates:

```env
# Existing default
LLM_PROVIDER=openai
EMBEDDING_PROVIDER=openai

# Existing Azure OpenAI
LLM_PROVIDER=azure_openai
EMBEDDING_PROVIDER=azure_openai

# New AWS Bedrock extension
LLM_PROVIDER=bedrock
EMBEDDING_PROVIDER=bedrock_cohere
```

For AWS Bedrock Claude + Cohere embeddings, copy `.env.bedrock.example` to `.env` and fill credentials locally:

```env
LLM_PROVIDER=bedrock
EMBEDDING_PROVIDER=bedrock_cohere
BEDROCK_REGION=us-east-1
BEDROCK_LLM_MODEL_ID=anthropic.claude-sonnet-4-20250514-v1:0
BEDROCK_EMBEDDING_MODEL_ID=cohere.embed-multilingual-v3
EMBEDDING_INPUT_TOKEN_BUDGET=480
```

Do not commit real AWS keys. You can either use `BEDROCK_AWS_ACCESS_KEY_ID` / `BEDROCK_AWS_SECRET_ACCESS_KEY`, or rely on the normal boto3 credential chain such as `AWS_ACCESS_KEY_ID`, shared credentials, SSO, or IAM role.

Use `us-east-1`, not `us-est-1`. The provider includes a guard for that common typo.

### Bedrock command flow

The commands do not change after `.env` is switched:

```bash
# Delete the old vector index when switching embedding providers/models
rm -rf workspace/index
python -m enterprise_rag_playwright.cli index-framework --framework-dir examples/sample_framework --workspace workspace
python -m enterprise_rag_playwright.cli start-guided-capture --base-url https://www.saucedemo.com --workspace workspace
python -m enterprise_rag_playwright.cli save-captured-locators --workspace workspace
python -m enterprise_rag_playwright.cli generate-tests --framework-dir examples/sample_framework --testcase-file examples/functional_testcases/login_and_new_button.md --workspace workspace --output-dir output/generated
```

For multiple scripts generated one by one, keep using `generate-tests` per `.md` file and rerun `index-framework` after a generated script adds new reusable page methods or pageObject locators.

See `docs/V45_AWS_BEDROCK_PROVIDER_GATES.md` for details.


## V44 clean locator ownership fix

This build fixes duplicate locator generation in `pageObjects/<PageName>.js|ts`. Earlier builds could write one real locator from a file-owned prompt, then later re-read the generated comment as a new vibe prompt and create another locator for the same element. Typical duplicate patterns were:

```js
// Prompt owned by file: <Username> input box
userNameInput: ...
// Generated from vibe prompt: Prompt owned by file: <Username> input box
promptOwnedByFileUsernameInputBoxInput: ...
```

The v44 guard now enforces clean locator ownership:

- Generated comments such as `Prompt owned by file:`, `Generated for step:`, and `Generated from vibe prompt:` are never treated as new work prompts.
- Recursive duplicate locator entries are removed from pageObjects files.
- Page methods referencing a removed duplicate key are rewritten to the original canonical key.
- Materialized prompt comments are removed after the locator exists, so pageObjects remain clean locator maps.
- Existing v43/v42/v41/v40 behavior remains intact.

Correct clean output shape:

```js
exports.loginPageLocators = {
  userNameInput: { kind: 'placeholder', value: 'Username', fallback: "[data-test='username']" },
  passwordInput: { kind: 'placeholder', value: 'Password', fallback: "[data-test='password']" },
  loginButton: { kind: 'role', role: 'button', name: 'Login', exact: false, fallback: "[data-test='login-button']" },
};
```

See `docs/V44_CLEAN_LOCATOR_OWNERSHIP.md` for details.


## V43 spec-shape contract fix

This build fixes the severe spec-generation issue where a generated `.spec.js` could be rewritten like a page class and contain `class DashboardPage`, inline locators, or `_resolveByKey()` helpers.

The enforced contract is now:

```text
functional_testcases/*.md
        ↓
tests/*.spec.js|ts          -> imports page classes and calls page methods only
pages/<PageName>.js|ts     -> owns page actions/assertions and calls _resolveByKey()
pageObjects/<PageName>.js|ts -> owns locator definitions only
```

New v43 guards:

- **Spec Shape Guard** blocks page classes, inline locator maps, direct `page.locator()` / `page.getBy*()` calls, and `_resolveByKey()` helpers inside generated specs.
- **Deterministic spec renderer** rebuilds specs from the functional testcase plan instead of accepting LLM/autofix rewrites to spec files.
- **Runtime autofix no longer LLM-rewrites specs**. Runtime repair may update `pages/` and `pageObjects/`, but specs stay thin orchestration files.
- **Tests-root generation fix** writes generated candidates to the framework `tests/` root, not nested folders like `tests/auth/`, so imports stay clean.
- JavaScript page files now support both import styles: `const LoginPage = require('../pages/LoginPage')` and `const { LoginPage } = require('../pages/LoginPage')`.

A correct generated spec now looks like:

```js
const { test, expect } = require('../testFixtures/base.fixture');
const LoginPage = require('../pages/LoginPage');
const DashboardPage = require('../pages/DashboardPage');
const CheckOutPage = require('../pages/CheckOutPage');

test('login and new button', async ({ app }) => {
  const __page = app.page || app;
  const loginPage = new LoginPage(__page);
  const dashboardPage = new DashboardPage(__page);
  const checkOutPage = new CheckOutPage(__page);

  await loginPage.open(process.env.BASE_URL || '/');
  await loginPage.enterUsername('standard_user');
  await loginPage.enterPassword('secret_sauce');
  await loginPage.clickLoginButton();

  await dashboardPage.verifyDashboardPageTitle('Swag Labs');
  await dashboardPage.verifyProductsLabel('Products');

  await dashboardPage.clickContextMenu();
  await dashboardPage.verifyListFirstItem('All Items');
  await dashboardPage.verifyListSecondItem('About');
  await dashboardPage.verifyListThirdItem('Logout');
  await dashboardPage.verifyListFourthItem('Reset App State');
  await dashboardPage.clickCloseMenuIcon();
  await dashboardPage.clickAddToCartFirstProduct();
  await dashboardPage.clickCartIcon();
  await dashboardPage.verifyYourCartLabel('Your Cart');
  await dashboardPage.clickCheckoutButton();

  await checkOutPage.verifyCheckoutYourInformationLabel('Checkout: Your Information');
  await checkOutPage.enterFirstName('David');
  await checkOutPage.enterLastName('Bloom');
  await checkOutPage.enterZipPostalCode('10001');
  await checkOutPage.clickFinishButton();
});
```

The generated spec must never contain this kind of code:

```js
class DashboardPage { ... }
const locators = { ... }
this.page.locator(...)
_resolveByKey(...)
```

See `docs/V43_SPEC_SHAPE_CONTRACT.md` for details.


## V42 guided-capture Inspector shutdown fix

This build keeps all v41 page-contract safeguards and fixes the remaining `start-guided-capture --inspector` shutdown noise:

- Playwright Inspector `TargetClosedError` emitted after manually closing the browser is treated as expected shutdown.
- The guided-capture asyncio exception handler remains active until `asyncio.run` finishes loop teardown.
- A defensive asyncio log filter suppresses only the known `Task exception was never retrieved` + Playwright target-closed message.
- Capture JSON is still saved normally to `workspace/dom/guided_capture_session.json`.

See `docs/V42_GUIDED_CAPTURE_INSPECTOR_SHUTDOWN_FIX.md` for details.

## V41 page-file and spec-contract guard

This build adds deterministic protection for clean page-object design:

- `pages/LoginPage.js` can contain only `class LoginPage`.
- `pages/DashboardPage.js` can contain only `class DashboardPage`.
- Alien/duplicate page classes are removed before indexing, prepare, self-heal, runtime autofix, and test generation.
- Every generated spec call is validated against the real page class. If the spec calls `loginPage.open(...)`, `open()` must exist in `pages/LoginPage.js`; otherwise it is created deterministically.
- Simple one-step actions no longer reuse composite methods. For example, `Click Login button` maps to `clickLoginButton()`, not `login(username, password)`.

See `docs/V41_PAGE_FILE_CONTRACT_GUARD.md` for details.

This build is the latest **clean-locator-ownership + spec-shape-guarded + accessibility-first guided-capture + strict-reuse + page-method-owner-guard + embedding-safe-indexing + inspector-shutdown-safe** version of the framework.

It is designed to help you:
- reuse existing locators and page methods first
- keep `pageObjects/` for **locators only**
- keep `pages/` for **methods only**
- generate Playwright tests that call page methods only
- capture locators from real browser interaction through guided capture
- generate semantic Playwright locator objects from role/name/label/placeholder first
- use stable attributes as fallback and XPath only as last resort
- validate generated tests before treating them as usable output

---

## What changed in this build

The earlier materializer could accidentally map an input prompt to a captured button event. For example, if only the Login button was captured, `userNameInput`, `passwordInput`, and `LoginButton` could all receive the same `login-button` XPath.

This version fixes that by using a layered locator strategy and also includes a guided-capture shutdown fix for the `TargetClosedError` seen after closing the browser window.



This build also adds the **v40 embedding-safe indexing fix**. Earlier builds could fail during `index-framework` with `Invalid 'input[30]': maximum input length is 8192 tokens` when one file/chunk was too large for the embedding API. The new indexer now:

1. Splits oversized chunks again immediately before embeddings are requested.
2. Handles single-line minified/generated files safely.
3. Skips noisy generated artifacts such as `node_modules`, `playwright-report`, `test-results`, `coverage`, and lock files.
4. Retries oversized embedding batches item-by-item and truncates only as a final defensive fallback.
5. Validates vector-store chunk/embedding alignment before saving.

Use the same command after deleting any broken local index:

```bash
rm -rf workspace/index
python -m enterprise_rag_playwright.cli index-framework --framework-dir examples/sample_framework --workspace workspace
```

Windows PowerShell:

```powershell
Remove-Item -Recurse -Force workspace\index
python -m enterprise_rag_playwright.cli index-framework --framework-dir examples/sample_framework --workspace workspace
```

This build also adds the **v39 page-method ownership guard**. Earlier builds could allow runtime/autofix repair to drift from the real method owner, for example calling `checkoutPage.clickCheckoutButton()` even when `clickCheckoutButton()` exists on `DashboardPage`. The new guard now:

1. Builds an authoritative method-owner map from `pages/<Page>.js|ts`.
2. Reuses exact existing method names before inferred page hints, because page hints can describe the destination page while the click/fill method belongs to the source page.
3. Checks every generated spec line like `await somePage.someMethod()` and rewrites it to the page object that actually owns `someMethod()`.
4. Runs again after self-heal and runtime repair, so LLM/autofix passes cannot reintroduce wrong page-object calls.
5. Records corrections in `playwright_validation_report.json` under `page_method_owner_guard_changes`.

Example guarded correction:

```js
// Wrong: CheckoutPage does not define clickCheckoutButton()
await checkoutPage.clickCheckoutButton();

// Correct: DashboardPage owns the reusable method
await dashboardPage.clickCheckoutButton();
```

This build also adds the **v38 lossless testcase mapping fix**. Earlier builds could skip or mis-map functional steps because the planner refused to append new methods to existing page files and reused generic methods such as `verifyInventoryVisible()` or `enterFirstName()` for unrelated steps. The new planner now:

1. Parses numbered testcase steps only and ignores precondition bullets.
2. Preserves test data exactly, for example `standard_user` and `secret_sauce`.
3. Reuses existing finalized methods only when the target/expected text strongly matches.
4. Ignores private helper methods and `BasePage` infrastructure during testcase mapping.
5. Appends a new page method and pageObject locator when no safe reusable method exists.
6. Writes one traceability decision per source step, so missed mappings show up immediately in `reports/coverage_summary.json` and `reports/unmapped_steps.json`.

Locator strategy remains unchanged:

1. Accessibility/semantic evidence from `scan-dom` is used first: role, accessible name, label, placeholder, and visible text.
2. Stable attributes are used as fallback: `data-testid`, `data-test`, `data-qa`, `aria-label`, `id`, and `name`.
3. Guided capture events are type-checked before use. An input prompt can no longer consume a button click event.
4. Prompt-specific semantic fallbacks are generated when no safe live match exists.
5. XPath is kept only as a last resort.

Example output for SauceDemo-style login fields:

```js
exports.loginPageLocators = {
  userNameInput: { kind: 'placeholder', value: 'Username', fallback: "[data-test='username']" },
  passwordInput: { kind: 'placeholder', value: 'Password', fallback: "[data-test='password']" },
  LoginButton: { kind: 'role', role: 'button', name: 'Login', exact: false, fallback: "[data-test='login-button']" },
};
```

The page method resolver now understands these semantic locator objects and calls Playwright APIs such as `getByRole`, `getByPlaceholder`, `getByLabel`, and `getByText` before falling back to stable CSS.

---

## Core rules this repo follows

1. `pageObjects/<Page>.js|ts` contains **locators only**
2. `pages/<Page>.js|ts` contains **methods only**
3. tests call page methods only
4. existing finalized locators and methods should be reused
5. accessibility-tree/semantic evidence is the primary locator signal
6. guided capture is used only when the captured event type matches the prompt type
7. generated specs are validated before promotion into generated `tests/`
8. generated specs are page-method-owner checked before and after repair/autofix
9. generated specs are shape-checked and cannot contain page classes, locator maps, or direct Playwright locators

---

## Supported language modes

Set the language in `.env`:

```env
PROGRAMMING_LANGUAGE=javascript
```

or

```env
PROGRAMMING_LANGUAGE=typescript
```

### Important
- JavaScript is the intended default
- keep one framework language per project
- do not mix `.js` and `.ts` page/pageObject files inside the same framework unless you are intentionally migrating

---

## Project structure

Typical framework layout:

```text
examples/sample_framework/
├── pageObjects/
│   ├── DashboardPage.js
│   └── SubmissionWizardPage.js
├── pages/
│   ├── DashboardPage.js
│   └── SubmissionWizardPage.js
├── testFixtures/
│   └── base.fixture.js
├── tests/
│   └── generated or approved specs
├── playwright.config.js
└── package.json
```

Repo runtime folders:

```text
workspace/
├── index/
├── dom/
│   ├── dom_inventory.json
│   ├── guided_capture_session.json
│   ├── guided_capture_catalog.json
│   └── locator_report.*
└── manifest/

output/generated/
├── tests/
├── failed_tests/
├── playwright_validation_report.json
├── coverage_summary.json
└── traceability.json
```

---

## Setup

From the repo root:

```bash
python -m venv venv
venv\Scripts\activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip install -e .
playwright install  # uses Playwright >= 1.56 from requirements.txt
```

For the sample Playwright framework:

```bash
cd examples/sample_framework
npm install  # sample packages use @playwright/test ^1.56.0
npx playwright install
cd ../..
```

---

## Environment configuration

### A. No-auth local application

Example for a local app like `http://10.7.1.8/` that opens directly to the dashboard:

```env
AUTH_ENABLED=false
AUTH_BOOTSTRAP_ON_SCAN=false
AUTH_LOGIN_URL=
AUTH_POST_LOGIN_URL=
AUTH_USERNAME=
AUTH_PASSWORD=
AUTH_USERNAME_SELECTOR=
AUTH_PASSWORD_SELECTOR=
AUTH_SUBMIT_SELECTOR=
AUTH_SUCCESS_SELECTOR=
AUTH_SUCCESS_URL_CONTAINS=
```

### B. Login-based application

```env
AUTH_ENABLED=true
AUTH_BOOTSTRAP_ON_SCAN=true
AUTH_LOGIN_URL=https://your-app.example.com/login
AUTH_POST_LOGIN_URL=https://your-app.example.com/dashboard
AUTH_USERNAME=your_user
AUTH_PASSWORD=your_password
AUTH_USERNAME_SELECTOR=#user-name
AUTH_PASSWORD_SELECTOR=#password
AUTH_SUBMIT_SELECTOR=#login-button
AUTH_SUCCESS_SELECTOR=.title
AUTH_SUCCESS_URL_CONTAINS=/inventory
AUTH_STORAGE_STATE_PATH=playwright/.auth/user.json
```

### C. Useful crawler settings

```env
CRAWL_SEED_URLS=/submission,/submissions/new
CRAWL_DYNAMIC_ROUTE_HINTS=submission,new,review,cart,checkout
AGENT_AUTONOMOUS_EXPLORE=true
AGENT_MAX_DEPTH=3
AGENT_MAX_ACTIONS_PER_PAGE=12
AGENT_REVISIT_TEMPLATE_LIMIT=2
MAX_VALIDATION_REPAIR_ROUNDS=1
RUNTIME_AUTOFIX_BUDGET=1
```

---

## Recommended prompt style in framework files

### `pageObjects/<Page>.js`

Use explicit locator prompts like this:

```js
exports.dashboardLocators = {
  // LOCATOR: newButtonButton | <+New> button
  // LOCATOR: userNameInput | <UserName> input box
};
```

Why this helps:
- exact key name is known
- exact prompt text is known
- exact order is known
- exact ownership is known

### `pages/<Page>.js`

```js
class DashboardPage {
  constructor(page) {
    this.page = page;
  }

  async clickNewButton() {
    // click <+New> button
  }

  async enterUserName(value) {
    // enter the username value in username input box
  }
}
```

### Important expectation
For existing files, the framework should try to generate **exactly** the locators and methods you declared there.

---

## Main command flows

## 1. Index the existing framework

```bash
python -m enterprise_rag_playwright.cli index-framework --framework-dir examples/sample_framework --workspace workspace
```

What it does:
- scans framework files
- chunks them
- builds embeddings
- saves them into the local vector store
- writes the framework manifest

---

## 2. Scan the AUT automatically

```bash
python -m enterprise_rag_playwright.cli scan-dom --base-url https://www.saucedemo.com --workspace workspace
```

What it does:
- opens the application in Playwright
- handles auth automatically if enabled in `.env`
- crawls same-origin pages
- captures accessibility-style element evidence: role, accessible name, label, placeholder, and text
- can explore dynamic routes and navigation-like controls
- writes DOM inventory and locator reports under `workspace/dom/`

Use this when you want autonomous discovery.

---

## 3. Guided capture for manual exploration

```bash
python -m enterprise_rag_playwright.cli start-guided-capture --base-url https://www.saucedemo.com --workspace workspace
```

What it does:
- opens a headed browser for manual exploration
- records the elements and pages you interact with
- avoids `page.pause()` by default, so closing the browser does not produce Playwright `TargetClosedError` shutdown noise
- writes the capture session to `workspace/dom/guided_capture_session.json`

Optional inspector mode:

```bash
python -m enterprise_rag_playwright.cli start-guided-capture --base-url https://www.saucedemo.com --workspace workspace --inspector
```

Use `--inspector` only when you specifically want Playwright Inspector. Normal guided capture does not need it.

### How to finish guided capture
1. explore the AUT manually
2. touch/click the controls you want locators for
3. close the browser window when done
4. the command should then end cleanly without `Task exception was never retrieved` / `TargetClosedError` logs

Then save the catalog:

```bash
python -m enterprise_rag_playwright.cli save-captured-locators --workspace workspace
```

This writes `workspace/dom/guided_capture_catalog.json`.

---

## 4. Materialize pageObjects from the guided capture catalog

```bash
python -m enterprise_rag_playwright.cli materialize-pageobjects --framework-dir examples/sample_framework --workspace workspace --output-dir output/generated
```

What it does:
- reads `workspace/dom/dom_inventory.json` first when available
- uses accessibility/semantic matching before guided-capture matching
- matches captured elements back to `pageObjects/<Page>.js|ts` only when event type is compatible
- writes semantic locator objects into the correct pageObject files
- keeps ownership aligned with the file where the prompt was declared

---

## 5. Prepare the framework

```bash
python -m enterprise_rag_playwright.cli prepare-framework --framework-dir examples/sample_framework --workspace workspace --output-dir output/generated
```

What it does:
- normalizes page/pageObject files
- completes locator prompts where possible
- completes method bodies in `pages/`
- reuses existing methods and locators where possible

---

## 6. Generate tests from the catalog

```bash
python -m enterprise_rag_playwright.cli generate-tests-from-catalog --framework-dir examples/sample_framework --testcase-file examples/functional_testcases/login_and_new_button.md --workspace workspace --output-dir output/generated
```

What it does:
- materializes pageObjects from the guided capture catalog first
- prepares the framework
- parses the functional testcase
- generates Playwright specs in testcase order
- validates the spec
- only promotes passing specs to `output/generated/tests/`

Still failing specs go to:

```text
output/generated/failed_tests/
```

---

## 7. Generate tests without guided catalog

If you only want the normal flow:

```bash
python -m enterprise_rag_playwright.cli generate-tests --framework-dir examples/sample_framework --testcase-file examples/functional_testcases/login_and_new_button.md --workspace workspace --output-dir output/generated
```

After generation, check mapping coverage:

```bash
cat output/generated/reports/coverage_summary.json
cat output/generated/reports/unmapped_steps.json
cat output/generated/reports/traceability.json
```

### Generate multiple Playwright scripts from multiple `.md` files

Keep every manual/functional testcase as a separate Markdown file under `examples/functional_testcases/` or your own testcase folder. Run the generator once per file. The framework index and DOM inventory can be reused across all files.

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

CMD:

```bat
for %%F in (examples\functional_testcases\*.md) do python -m enterprise_rag_playwright.cli generate-tests --framework-dir examples/sample_framework --testcase-file "%%F" --workspace workspace --output-dir output/generated
```

Git Bash / Linux / macOS:

```bash
for file in examples/functional_testcases/*.md; do
  python -m enterprise_rag_playwright.cli generate-tests \
    --framework-dir examples/sample_framework \
    --testcase-file "$file" \
    --workspace workspace \
    --output-dir output/generated
done
```

Reuse behavior across multiple files:

- The first testcase may complete missing methods such as `open()`, `enterUsername()`, `enterPassword()`, `clickLoginButton()`, `verifyDashboardPageTitle()`, and `verifyProductsLabel()`.
- Later testcases reuse those same page methods and the same locator keys from `pageObjects/`.
- If a later testcase introduces a new action, only that new page method and locator are appended to the owning page/pageObject file.
- Generated specs remain orchestration-only: they import page classes and call methods; they do not create locators or page classes inside the spec.

After every run, check:

```bash
cat output/generated/reports/coverage_summary.json
cat output/generated/reports/unmapped_steps.json
cat output/generated/reports/traceability.json
cat output/generated/playwright_validation_report.json
```

In `playwright_validation_report.json`, these should be empty for a clean build:

```json
{
  "spec_shape_guard_remaining_issues": [],
  "spec_contract_guard_remaining_issues": [],
  "page_method_owner_guard_remaining_issues": []
}
```


For the bundled `login_and_new_button.md`, expected coverage is `23` total steps and `0` unmapped steps. The generated script should include calls for username, menu items, close-menu, first product add-to-cart, cart icon, checkout button, zip/postal code, finish, and back-home. Calls are also owner-checked, so a method that exists on `DashboardPage` will be called through `dashboardPage`, not through `checkoutPage` or another page object.

---

## 8. Self-heal

```bash
python -m enterprise_rag_playwright.cli self-heal --framework-dir examples/sample_framework --workspace workspace --output-dir output/generated
```

Use this when you want a repair pass on framework/test files.

---

## 9. Validate a generated spec again

```bash
python -m enterprise_rag_playwright.cli validate-generated --framework-dir examples/sample_framework --spec-file output/generated/failed_tests/login_and_new_button.spec.js --workspace workspace --output-dir output/generated
```

---

## Typical end-to-end flows

### A. No-auth local app with guided capture

```bash
python -m enterprise_rag_playwright.cli index-framework --framework-dir examples/sample_framework --workspace workspace
python -m enterprise_rag_playwright.cli start-guided-capture --base-url http://10.7.1.8 --workspace workspace
python -m enterprise_rag_playwright.cli save-captured-locators --workspace workspace
python -m enterprise_rag_playwright.cli materialize-pageobjects --framework-dir examples/sample_framework --workspace workspace --output-dir output/generated
python -m enterprise_rag_playwright.cli generate-tests-from-catalog --framework-dir examples/sample_framework --testcase-file examples/functional_testcases/login_and_new_button.md --workspace workspace --output-dir output/generated
```

### B. Login-based app with auto auth + autonomous crawl

```bash
python -m enterprise_rag_playwright.cli index-framework --framework-dir examples/sample_framework --workspace workspace
python -m enterprise_rag_playwright.cli bootstrap-auth --base-url https://your-app.example.com
python -m enterprise_rag_playwright.cli scan-dom --base-url https://your-app.example.com --workspace workspace
python -m enterprise_rag_playwright.cli prepare-framework --framework-dir examples/sample_framework --workspace workspace --output-dir output/generated
python -m enterprise_rag_playwright.cli generate-tests --framework-dir examples/sample_framework --testcase-file examples/functional_testcases/login_and_new_button.md --workspace workspace --output-dir output/generated
```

---

## Output files you should check

### Under `workspace/dom/`
- `dom_inventory.json`
- `locator_report.json`
- `guided_capture_session.json`
- `guided_capture_catalog.json`
- `agent_capture_report.json` if agent exploration ran

### Under `output/generated/`
- `tests/` → passing generated specs
- `failed_tests/` → generated specs that still failed validation
- `playwright_validation_report.json`
- `coverage_summary.json`
- `traceability.json`

### Under the framework itself
- `pageObjects/*.js|ts`
- `pages/*.js|ts`
- `tests/*.spec.js|ts`
- `test-results/`
- `playwright-report/`

---

## What happens internally when you run the system

### `index-framework`
The system reads your framework files, breaks them into smaller searchable chunks, creates embeddings, and stores them in a local vector store. This gives the RAG layer memory of your existing locators and methods.

### `scan-dom`
The system launches Playwright, explores the app, reads the DOM, captures locator evidence, and saves a DOM inventory.

### `start-guided-capture`
The system opens a real browser for you. While you interact with the application, it records the pages and controls you touch.

### `save-captured-locators`
The recorded interaction session is converted into a catalog of captured locators and page context.

### `materialize-pageobjects`
The catalog is written into the correct `pageObjects/<Page>.js|ts` files.

### `prepare-framework`
The system fills missing method bodies in `pages/` while trying to reuse the owned locators from `pageObjects/`.

### `generate-tests` / `generate-tests-from-catalog`
The functional testcase is parsed into ordered steps, page methods are mapped to those steps, a spec is generated, validated, and then either promoted or placed into `failed_tests/`.

---

## Important limitations

- guided capture is usually more accurate than pure autonomous crawl
- if you never touch an element during guided capture, the framework may have to fall back to a heuristic selector
- if your AUT has weak or unstable markup, locator quality will still suffer
- best results come when the AUT has stable attributes like:
  - `id`
  - `name`
  - `data-test`
  - `data-testid`

---

## Best practices for users

1. Write prompt comments clearly and specifically
2. Keep prompt ownership in the correct file
3. Touch the controls in guided capture in roughly the same order as the prompts
4. Reuse existing methods and locators instead of re-describing the same control in multiple files
5. Prefer stable AUT attributes whenever possible

---

## Documentation included in `docs/`

- `ARCHITECTURE.md`
- `COMMANDS.md`
- `AUTOFIX_LOOP.md`
- `V31_GUIDED_CAPTURE_ARCHITECTURE.md`
- `V32_CAPTURE_FORMAT.md`
- `V34_PROMPT_OWNERSHIP_AND_NAMING.md`
- `ACCESSIBILITY_LOCATOR_STRATEGY.md`

These go deeper if you want more technical detail.


### Optional Inspector mode

Use Inspector only when you need Playwright's interactive pause/debug UI:

```bash
python -m enterprise_rag_playwright.cli start-guided-capture --base-url https://www.saucedemo.com/ --workspace workspace --inspector
```

Close the browser/Inspector window when done. In v42, the expected Playwright `TargetClosedError` generated during manual close is suppressed and the capture session is still saved.

---

## V47 Runtime Model Validation Matrix with PRF / ROUGE / BLEU

This build extends the v46 runtime validation matrix with additional manager-friendly scoring columns:

- precision
- recall
- F1 score
- ROUGE-1
- ROUGE-2
- ROUGE-L
- BLEU

The existing generation behavior is unchanged unless you enable validation.

### What it validates

The validation matrix verifies that the generated output follows the required architecture:

```text
spec.js
  -> calls pages.<PageName>.js methods
      -> methods call pageObjects.<PageName>.js locators
```

It produces management-friendly scores for:

- step coverage
- method existence
- page ownership
- locator reference accuracy
- duplicate locator groups
- spec shape compliance
- spec contract compliance
- Playwright runtime status
- mapping precision / recall / F1
- method precision / recall / F1
- page precision / recall / F1
- locator precision / recall / F1
- token precision / recall / F1 for generated call vs golden expected call
- ROUGE/BLEU for generated call vs golden expected call
- optional Hugging Face / DeepEval / RAGAS / RagaAI-ready scoring

### Important note about ROUGE and BLEU

ROUGE and BLEU require a reference/golden output. In this framework, that means a `golden_file` row with `expected_call`.

If no golden expected call exists, the CSV keeps these fields blank instead of reporting fake perfect scores.

### Install optional evaluator dependencies

The deterministic backend is built in. Install this only if you want Hugging Face Evaluate, DeepEval, RAGAS, or Hugging Face ROUGE/BLEU scoring:

```bash
pip install -r requirements-eval.txt
```

### Generate one script and calculate validation matrix

```bash
python -m enterprise_rag_playwright.cli generate-tests --framework-dir examples/sample_framework --testcase-file examples/functional_testcases/login_and_new_button.md --workspace workspace --output-dir output/generated --model-validation --validation-backends deterministic,huggingface
```

### Generate catalog scripts and calculate validation matrix

Use this for manager/demo/release validation:

```bash
python -m enterprise_rag_playwright.cli generate-tests-from-catalog --framework-dir examples/sample_framework --catalog-file examples/functional_testcases/catalog.json --workspace workspace --output-dir output/generated --model-validation --validation-backends deterministic,huggingface,deepeval,ragas,ragaai
```

### Generate one script and fail CI/CD if gate fails

```bash
python -m enterprise_rag_playwright.cli generate-tests \
  --framework-dir examples/sample_framework \
  --testcase-file examples/functional_testcases/login_and_new_button.md \
  --workspace workspace \
  --output-dir output/generated \
  --model-validation \
  --validation-backends deterministic,huggingface \
  --fail-on-validation-gate
```

### Optional golden expected file

For strict model validation and ROUGE/BLEU scoring, provide a golden file:

```json
[
  {
    "step_id": "STEP_001",
    "input_step": "Open the application URL",
    "expected_page": "LoginPage",
    "expected_method": "open",
    "expected_call": "await loginPage.open(process.env.BASE_URL || '/');",
    "expected_locator_key": ""
  },
  {
    "step_id": "STEP_002",
    "input_step": "Enter username as 'standard_user'",
    "expected_page": "LoginPage",
    "expected_method": "enterUsername",
    "expected_call": "await loginPage.enterUsername('standard_user');",
    "expected_locator_key": "userNameInput"
  }
]
```

Then run:

```bash
python -m enterprise_rag_playwright.cli generate-tests --framework-dir examples/sample_framework --testcase-file examples/functional_testcases/login_and_new_button.md --workspace workspace --output-dir output/generated --model-validation --golden-file validation/golden_login.json --validation-backends deterministic,huggingface
```

### Runtime validation output files

```text
output/generated/reports/model_validation_matrix.csv
output/generated/reports/model_validation_matrix.json
output/generated/reports/model_validation_summary.json
output/generated/reports/model_validation_gate.json
output/generated/reports/model_validation_report.json
output/generated/reports/model_validation_ragaai_export.jsonl
```

### New CSV columns in v47

```text
token_precision
token_recall
token_f1
rouge1
rouge2
rougeL
bleu
```

### Environment switches

```env
MODEL_VALIDATION_ENABLED=false
MODEL_VALIDATION_BACKENDS=deterministic,huggingface
MODEL_VALIDATION_GOLDEN_FILE=
MODEL_VALIDATION_FAIL_ON_GATE=false
MODEL_VALIDATION_DEEPEVAL_THRESHOLD=0.80
MODEL_VALIDATION_RAGAS_THRESHOLD=0.80
MODEL_VALIDATION_MAX_LLM_EVAL_ROWS=20

# v47 text similarity metrics
MODEL_VALIDATION_ENABLE_TEXT_METRICS=true
MODEL_VALIDATION_GATE_TEXT_METRICS=false
MODEL_VALIDATION_TEXT_SIMILARITY_THRESHOLD=0.80
MODEL_VALIDATION_ROUGE_L_THRESHOLD=0.75
MODEL_VALIDATION_BLEU_THRESHOLD=0.20
```

Set `MODEL_VALIDATION_ENABLED=true` to calculate the matrix automatically during every `generate-tests` run.

Set `MODEL_VALIDATION_GATE_TEXT_METRICS=true` only when you have a reliable golden file and want token-F1/ROUGE/BLEU to fail the CI/CD gate.

=============================================================================================================================

FINAL COMMANDS:

```bash
python -m venv venv
venv\Scripts\activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip install -e .
playwright install  # uses Playwright >= 1.56 from requirements.txt
```

For the sample Playwright framework:

```bash
cd examples/sample_framework
npm install  # sample packages use @playwright/test ^1.56.0
npx playwright install
cd ../..
```

## 1. Index the existing framework

```bash
python -m enterprise_rag_playwright.cli index-framework --framework-dir examples/sample_framework --workspace workspace
```

## 2. Scan the AUT automatically

```bash
python -m enterprise_rag_playwright.cli scan-dom --base-url https://www.saucedemo.com --workspace workspace
```
## 3. Guided capture for manual exploration

```bash
python -m enterprise_rag_playwright.cli start-guided-capture --base-url https://www.saucedemo.com --workspace workspace
```
```bash
python -m enterprise_rag_playwright.cli start-guided-capture --base-url https://www.saucedemo.com --workspace workspace --inspector
```

```bash
python -m enterprise_rag_playwright.cli save-captured-locators --workspace workspace
```

## 4. Materialize pageObjects from the guided capture catalog

```bash
python -m enterprise_rag_playwright.cli materialize-pageobjects --framework-dir examples/sample_framework --workspace workspace --output-dir output/generated
```

## 5. Prepare the framework

```bash
python -m enterprise_rag_playwright.cli prepare-framework --framework-dir examples/sample_framework --workspace workspace --output-dir output/generated
```

## 6. Generate tests from the catalog

```bash
python -m enterprise_rag_playwright.cli generate-tests --framework-dir examples/sample_framework --testcase-file examples/functional_testcases/login_and_new_button.md --workspace workspace --output-dir output/generated --model-validation --golden-file validation/golden_login_sample.json --validation-backends deterministic,huggingface
```

