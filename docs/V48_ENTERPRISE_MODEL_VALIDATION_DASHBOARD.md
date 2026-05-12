# V48 Enterprise Model Validation Dashboard

This version extends v47 and fixes false method-existence failures in runtime model validation.

## Fixed

- JavaScript parser now handles regex literals inside method bodies.
- Runtime validation re-scans current `pages/` and `pageObjects/` before scoring.
- Locator keys are inferred from page method bodies when generation decisions do not carry a locator key.
- Hugging Face precision/recall/F1 gracefully falls back for metric versions that do not support `zero_division`.

## New management artifacts

- `model_validation_dashboard.html`: self-contained searchable/filterable HTML dashboard.
- `model_validation_executive_report.md`: management-friendly summary.
- Existing CSV/JSON reports remain unchanged and still generated.

## Dashboard use

Open `output/generated/reports/model_validation_dashboard.html` in a browser. No server or internet connection is required.

## Strong validation mode

Use a golden file to calculate token precision, token recall, token F1, ROUGE, and BLEU. Without a golden file, those text-similarity metrics are intentionally blank/null, because there is no trusted reference call to compare against.
