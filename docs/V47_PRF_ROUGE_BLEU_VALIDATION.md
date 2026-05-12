# V47 Precision / Recall / F1 / ROUGE / BLEU Validation

V47 extends the runtime model validation matrix with additional evaluator-friendly metrics.

## Added metrics

| Metric | Level | Meaning |
|---|---|---|
| mapping_precision | summary | Precision for mapped functional steps |
| mapping_recall | summary | Recall for mapped functional steps |
| mapping_f1 | summary | F1 for mapped functional steps |
| method_precision / recall / f1 | summary | Whether expected page methods exist |
| page_precision / recall / f1 | summary | Whether expected page files/classes exist |
| locator_precision / recall / f1 | summary | Whether referenced locator keys exist |
| token_precision | row | Token overlap precision between actual and golden expected call |
| token_recall | row | Token overlap recall between actual and golden expected call |
| token_f1 | row | Token overlap F1 between actual and golden expected call |
| rouge1 | row | Unigram overlap F1 between actual and golden expected call |
| rouge2 | row | Bigram overlap F1 between actual and golden expected call |
| rougeL | row | Longest-common-subsequence F1 between actual and golden expected call |
| bleu | row | Smoothed sentence BLEU between actual and golden expected call |

## Golden file requirement

ROUGE and BLEU require a reference output. For this framework, that reference is `expected_call` in the golden file.

If no `expected_call` is available, the CSV leaves token/ROUGE/BLEU fields blank and sets:

```text
text_metric_available=0
text_reference_source=not_available
```

This avoids fake perfect scores.

## Example command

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

## Environment switches

```env
MODEL_VALIDATION_ENABLE_TEXT_METRICS=true
MODEL_VALIDATION_GATE_TEXT_METRICS=false
MODEL_VALIDATION_TEXT_SIMILARITY_THRESHOLD=0.80
MODEL_VALIDATION_ROUGE_L_THRESHOLD=0.75
MODEL_VALIDATION_BLEU_THRESHOLD=0.20
```

`MODEL_VALIDATION_GATE_TEXT_METRICS=false` is the safe default. Turn it on only when a trusted golden file is available.

## Why both deterministic and Hugging Face metrics?

The deterministic backend always works and produces the CSV columns.

The Hugging Face backend optionally calculates library-based precision/recall/F1/ROUGE/BLEU when `evaluate`, `rouge-score`, and `sacrebleu` are installed.
