# V46 Runtime Model Validation Matrix

This build adds an optional runtime model validation matrix to the existing RAG Playwright generation flow.

The normal generator is unchanged. When validation is enabled, the framework writes extra reports under `output/generated/reports/` after `generate-tests` or `generate-tests-from-catalog`.

## Why this is useful

The generated Playwright spec must remain a thin orchestration layer:

```text
spec.js
  -> pages.<PageName>.js public methods
      -> pageObjects.<PageName>.js locators
```

The runtime validation matrix checks that generated output follows this architecture and gives management a measurable report for release readiness.

## What is calculated by default

The deterministic backend is built in and requires no extra packages.

It calculates:

| Metric | Meaning |
|---|---|
| step_coverage | Number of functional steps mapped into script actions |
| page_file_accuracy | Generated page class has a real page file |
| method_existence_accuracy | Generated call has a real method in the page class |
| locator_reference_accuracy | Generated method/step locator key exists in pageObjects |
| page_variable_accuracy | Script variable matches generated page class |
| spec_shape_compliance | Spec does not contain page classes, inline locators, or direct page.locator usage |
| spec_contract_compliance | Spec calls methods that exist |
| page_method_owner_compliance | Spec calls method from the page that owns it |
| duplicate_locator_groups | Duplicate locator values in pageObjects |
| playwright_final_status | Final Playwright runtime validation status |

## Optional scoring backends

Install optional dependencies:

```bash
pip install -r requirements-eval.txt
```

Then enable any backend:

```bash
--validation-backends deterministic,huggingface,deepeval,ragas,ragaai
```

### Hugging Face Evaluate

Used for deterministic accuracy calculations. If a golden file is supplied, it calculates exact call/page/method/locator accuracy. Without a golden file, it calculates runtime conformance accuracy for mapped steps, method existence, page files, and locator references.

### DeepEval

Uses LLM-as-judge scoring over generated action, functional step, and retrieved framework context. Enable only when your judge model credentials are configured.

### RAGAS

Evaluates RAG-style data with question, answer, contexts, and ground truth/reference. Enable only when your RAGAS judge model is configured.

### RagaAI

The repo exports `model_validation_ragaai_export.jsonl` with `prompt`, `response`, `expected_response`, and `context`. Push this file using your enterprise-approved RagaAI Catalyst connector.

## Command: generate one script with runtime validation

```bash
python -m enterprise_rag_playwright.cli generate-tests \
  --framework-dir examples/sample_framework \
  --testcase-file examples/functional_testcases/login_and_new_button.md \
  --workspace workspace \
  --output-dir output/generated \
  --model-validation \
  --validation-backends deterministic,huggingface
```

## Command: fail CI/CD if validation gate fails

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

## Command: calculate matrix for an already generated spec

```bash
python -m enterprise_rag_playwright.cli calculate-model-validation \
  --framework-dir examples/sample_framework \
  --spec-file output/generated/tests/login_and_new_button.spec.js \
  --traceability-file output/generated/reports/traceability.json \
  --workspace workspace \
  --output-dir output/generated \
  --validation-backends deterministic,huggingface
```

## Optional golden file

Create a JSON file such as `validation/golden_login.json`:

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

Run with:

```bash
python -m enterprise_rag_playwright.cli generate-tests \
  --framework-dir examples/sample_framework \
  --testcase-file examples/functional_testcases/login_and_new_button.md \
  --workspace workspace \
  --output-dir output/generated \
  --model-validation \
  --golden-file validation/golden_login.json \
  --validation-backends deterministic,huggingface
```

## Output files

```text
output/generated/reports/model_validation_matrix.csv
output/generated/reports/model_validation_matrix.json
output/generated/reports/model_validation_summary.json
output/generated/reports/model_validation_gate.json
output/generated/reports/model_validation_report.json
output/generated/reports/model_validation_ragaai_export.jsonl
```

## Environment switches

```env
MODEL_VALIDATION_ENABLED=false
MODEL_VALIDATION_BACKENDS=deterministic,huggingface
MODEL_VALIDATION_GOLDEN_FILE=
MODEL_VALIDATION_FAIL_ON_GATE=false
MODEL_VALIDATION_DEEPEVAL_THRESHOLD=0.80
MODEL_VALIDATION_RAGAS_THRESHOLD=0.80
MODEL_VALIDATION_MAX_LLM_EVAL_ROWS=20
```

Set `MODEL_VALIDATION_ENABLED=true` when you want validation to run automatically without passing `--model-validation`.
