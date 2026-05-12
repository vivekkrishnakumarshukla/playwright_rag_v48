# Commands

## Index framework
```bash
python -m enterprise_rag_playwright.cli index-framework   --framework-dir examples/sample_framework   --workspace workspace
```

## Scan DOM
```bash
python -m enterprise_rag_playwright.cli scan-dom   --base-url https://www.saucedemo.com/   --workspace workspace
```

## Generate tests
```bash
python -m enterprise_rag_playwright.cli generate-tests   --framework-dir examples/sample_framework   --testcase-file examples/functional_testcases/login_and_new_button.md   --workspace workspace   --output-dir output/generated
```


## bootstrap-framework

Create a starter Playwright framework using `PROGRAMMING_LANGUAGE=javascript|typescript|auto`.

```bash
python -m enterprise_rag_playwright.cli bootstrap-framework --framework-dir examples/sample_framework_js
```


## bootstrap-auth

Creates Playwright storage state from AUTH_* values in .env.

```bash
python -m enterprise_rag_playwright.cli bootstrap-auth --base-url https://your-app.example.com
```

## scan-dom for protected apps

If AUTH_ENABLED=true and AUTH_BOOTSTRAP_ON_SCAN=true, scan-dom will log in automatically, save storage state, and then crawl protected pages.

```bash
python -m enterprise_rag_playwright.cli scan-dom --base-url https://your-app.example.com --workspace workspace
```


## Accessibility-first materialization flow

Recommended order when pageObject files contain `// LOCATOR: key | prompt` comments:

```bash
python -m enterprise_rag_playwright.cli index-framework --framework-dir examples/sample_framework --workspace workspace
python -m enterprise_rag_playwright.cli scan-dom --base-url https://www.saucedemo.com/ --workspace workspace
python -m enterprise_rag_playwright.cli materialize-pageobjects --framework-dir examples/sample_framework --workspace workspace --output-dir output/generated
python -m enterprise_rag_playwright.cli prepare-framework --framework-dir examples/sample_framework --workspace workspace --output-dir output/generated
python -m enterprise_rag_playwright.cli generate-tests --framework-dir examples/sample_framework --testcase-file examples/functional_testcases/login_and_new_button.md --workspace workspace --output-dir output/generated
```

`scan-dom` now creates the primary retrieval source for locator materialization. It captures role/name/label/placeholder/text evidence and stable attributes so `materialize-pageobjects` does not need to rely on noisy XPath guesses.

## Guided capture plus accessibility inventory

```bash
python -m enterprise_rag_playwright.cli scan-dom --base-url https://www.saucedemo.com/ --workspace workspace
python -m enterprise_rag_playwright.cli start-guided-capture --base-url https://www.saucedemo.com/ --workspace workspace
python -m enterprise_rag_playwright.cli save-captured-locators --workspace workspace
python -m enterprise_rag_playwright.cli materialize-pageobjects --framework-dir examples/sample_framework --workspace workspace --output-dir output/generated
```

Guided capture events are now type-safe: input prompts do not consume button events, and button prompts do not consume input events.


## Guided capture Inspector mode

Normal mode is recommended:

```bash
python -m enterprise_rag_playwright.cli start-guided-capture --base-url https://www.saucedemo.com/ --workspace workspace
```

Use Inspector mode only when you need Playwright's debug/pause UI:

```bash
python -m enterprise_rag_playwright.cli start-guided-capture --base-url https://www.saucedemo.com/ --workspace workspace --inspector
```

After interaction, close the browser/Inspector window. The command writes `workspace/dom/guided_capture_session.json` and suppresses expected Playwright target-closed shutdown noise.

## V43 orchestration-only spec contract

Generated Playwright specs are now deterministic orchestration files. They must import page classes and call page methods only.

Allowed in generated specs:

```js
const { test, expect } = require('../testFixtures/base.fixture');
const LoginPage = require('../pages/LoginPage');
const DashboardPage = require('../pages/DashboardPage');

await loginPage.open(process.env.BASE_URL || '/');
await loginPage.enterUsername('standard_user');
await dashboardPage.verifyProductsLabel('Products');
```

Not allowed in generated specs:

```js
class DashboardPage {}
const locators = {};
this.page.locator('...');
_resolveByKey('...');
```

The implementation belongs in `pages/<PageName>.js`; locators belong in `pageObjects/<PageName>.js`.

## Generate multiple specs from multiple Markdown testcases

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

After each run, verify:

```bash
cat output/generated/playwright_validation_report.json
cat output/generated/reports/coverage_summary.json
cat output/generated/reports/unmapped_steps.json
cat output/generated/reports/traceability.json
```

## Switch provider to AWS Bedrock Claude + Cohere

Copy the Bedrock example environment file and fill credentials locally:

```bash
cp .env.bedrock.example .env
```

Windows PowerShell:

```powershell
Copy-Item .env.bedrock.example .env
```

When switching from OpenAI/Azure embeddings to Cohere embeddings, delete the old vector index because embedding dimensions differ:

```bash
rm -rf workspace/index
python -m enterprise_rag_playwright.cli index-framework --framework-dir examples/sample_framework --workspace workspace
```

Windows PowerShell:

```powershell
Remove-Item -Recurse -Force workspace\index
python -m enterprise_rag_playwright.cli index-framework --framework-dir examples/sample_framework --workspace workspace
```

After the provider switch, the normal generation commands remain unchanged.

## V46 Runtime Model Validation Matrix

Generate one script and calculate validation matrix:

```bash
python -m enterprise_rag_playwright.cli generate-tests \
  --framework-dir examples/sample_framework \
  --testcase-file examples/functional_testcases/login_and_new_button.md \
  --workspace workspace \
  --output-dir output/generated \
  --model-validation \
  --validation-backends deterministic,huggingface
```

Generate one script and fail CI/CD if the validation gate fails:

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

Calculate matrix for an already generated script:

```bash
python -m enterprise_rag_playwright.cli calculate-model-validation \
  --framework-dir examples/sample_framework \
  --spec-file output/generated/tests/login_and_new_button.spec.js \
  --traceability-file output/generated/reports/traceability.json \
  --workspace workspace \
  --output-dir output/generated \
  --validation-backends deterministic,huggingface
```

Output reports:

```text
output/generated/reports/model_validation_matrix.csv
output/generated/reports/model_validation_summary.json
output/generated/reports/model_validation_gate.json
output/generated/reports/model_validation_report.json
output/generated/reports/model_validation_ragaai_export.jsonl
```

## V47 validation matrix with PRF / ROUGE / BLEU

```bash
pip install -r requirements-eval.txt

python -m enterprise_rag_playwright.cli generate-tests \
  --framework-dir examples/sample_framework \
  --testcase-file examples/functional_testcases/login_and_new_button.md \
  --workspace workspace \
  --output-dir output/generated \
  --model-validation \
  --golden-file validation/golden_login.json \
  --validation-backends deterministic,huggingface
```

For full-suite validation:

```bash
python -m enterprise_rag_playwright.cli generate-tests-from-catalog \
  --framework-dir examples/sample_framework \
  --catalog-file examples/functional_testcases/catalog.json \
  --workspace workspace \
  --output-dir output/generated \
  --model-validation \
  --validation-backends deterministic,huggingface,deepeval,ragas,ragaai
```

## V48: Generate enterprise Model Validation Matrix dashboard

Single testcase:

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

Catalog-assisted flow:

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

Recalculate validation for an existing spec and traceability file:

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

Open the dashboard:

```text
output/generated/reports/model_validation_dashboard.html
```
