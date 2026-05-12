from __future__ import annotations

import csv
import json
import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

import orjson

from enterprise_rag_playwright.framework.analyzer import analyze_framework
from enterprise_rag_playwright.generation.spec_contract_guard import validate_spec_methods_exist
from enterprise_rag_playwright.generation.spec_owner_guard import validate_spec_method_ownership
from enterprise_rag_playwright.generation.spec_shape_guard import validate_spec_shape
from enterprise_rag_playwright.models.domain import GenerationDecision, FrameworkManifest
from enterprise_rag_playwright.reporting.model_validation_dashboard import write_html_dashboard, write_markdown_report


@dataclass(slots=True)
class RuntimeValidationConfig:
    enabled: bool = False
    backends: list[str] | None = None
    golden_file: Path | None = None
    fail_on_gate: bool = False
    strict_thresholds: bool = True
    deepeval_threshold: float = 0.80
    ragas_threshold: float = 0.80
    max_llm_eval_rows: int = 20
    enable_text_similarity_metrics: bool = True
    gate_text_similarity_metrics: bool = False
    text_similarity_threshold: float = 0.80
    rouge_l_threshold: float = 0.75
    bleu_threshold: float = 0.20


def _bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    return str(value).strip().lower() in {'1', 'true', 'yes', 'y', 'on'}


def _norm(value: str | None) -> str:
    return re.sub(r'[^a-z0-9]+', '', value or '', flags=re.IGNORECASE).lower()


def _extract_call_parts(call: str) -> tuple[str, str]:
    match = re.search(r"await\s+([A-Za-z_$][\w$]*)\.([A-Za-z_$][\w$]*)\s*\(", call or '')
    if not match:
        return '', ''
    return match.group(1), match.group(2)


def _class_to_var(class_name: str) -> str:
    return class_name[:1].lower() + class_name[1:] if class_name else ''


def _var_to_class_name(variable_name: str) -> str:
    if not variable_name:
        return ''
    value = variable_name.strip()
    if value.endswith('Page') and value[:1].islower():
        return value[:1].upper() + value[1:]
    return value[:1].upper() + value[1:] if value else ''


def _normalize_class_name(value: str | None, actual_variable: str | None = None) -> str:
    candidate = (value or '').strip()
    if not candidate and actual_variable:
        candidate = _var_to_class_name(actual_variable)
    if candidate and candidate[:1].islower():
        candidate = _var_to_class_name(candidate)
    return candidate


def _method_by_name(manifest: FrameworkManifest, class_name: str, method_name: str):
    wanted_class = _norm(_normalize_class_name(class_name))
    wanted_method = _norm(method_name)
    for method in manifest.methods:
        if _norm(method.class_name) == wanted_class and _norm(method.method_name) == wanted_method:
            return method
    return None


def _infer_locator_key_from_method(manifest: FrameworkManifest, class_name: str, method_name: str) -> str:
    method = _method_by_name(manifest, class_name, method_name)
    if not method or not method.body:
        return ''
    patterns = [
        r"_resolveByKey\(\s*['\"]([^'\"]+)['\"]\s*\)",
        r"_selectorByKey\(\s*['\"]([^'\"]+)['\"]\s*\)",
        r"Locators\.([A-Za-z_$][\w$]*)",
        r"locators\.([A-Za-z_$][\w$]*)",
    ]
    for pattern in patterns:
        match = re.search(pattern, method.body)
        if match:
            return match.group(1).strip()
    return ''


def _page_file_exists(manifest: FrameworkManifest, class_name: str) -> bool:
    wanted = _norm(_normalize_class_name(class_name))
    for file_path in manifest.page_files:
        if _norm(Path(file_path).stem) == wanted:
            return True
    return False


def _method_exists(manifest: FrameworkManifest, class_name: str, method_name: str) -> bool:
    return _method_by_name(manifest, class_name, method_name) is not None


def _locator_exists(manifest: FrameworkManifest, locator_key: str) -> bool:
    if not locator_key:
        return True
    wanted = _norm(locator_key)
    for locator in manifest.locators:
        if _norm(locator.key) == wanted:
            return True
    return False


def _method_context(manifest: FrameworkManifest, class_name: str, method_name: str) -> str:
    normalized_class = _normalize_class_name(class_name)
    method = _method_by_name(manifest, normalized_class, method_name)
    if method:
        params = ', '.join(method.parameters)
        body_preview = re.sub(r'\s+', ' ', method.body or '').strip()[:500]
        return f"pages/{Path(method.file_path).name} has {method.class_name}.{method.method_name}({params}). Body: {body_preview}"
    return f"No current page method found for {normalized_class}.{method_name}. Re-run validation after generation or inspect pages/{normalized_class}.js."


def _locator_context(manifest: FrameworkManifest, locator_key: str) -> str:
    if not locator_key:
        return 'No locator needed for this step.'
    wanted = _norm(locator_key)
    for locator in manifest.locators:
        if _norm(locator.key) == wanted:
            return f"pageObjects/{Path(locator.file_path).name} has locator key {locator.key}: {locator.value}"
    return f"No manifest locator found for key {locator_key}"


def _read_json(path: Path) -> Any:
    try:
        return orjson.loads(path.read_bytes())
    except Exception:
        return json.loads(path.read_text(encoding='utf-8'))


def _load_golden(path: Path | None) -> dict[str, dict[str, Any]]:
    if not path or not path.exists():
        return {}
    payload = _read_json(path)
    rows = payload.get('rows', payload) if isinstance(payload, dict) else payload
    golden: dict[str, dict[str, Any]] = {}
    if not isinstance(rows, list):
        return golden
    for row in rows:
        if not isinstance(row, dict):
            continue
        key_candidates = [
            str(row.get('id') or '').strip(),
            str(row.get('step_id') or '').strip(),
            str(row.get('input_step') or row.get('functional_step') or '').strip().lower(),
        ]
        for key in key_candidates:
            if key:
                golden[key] = row
    return golden


def _golden_for_decision(golden: dict[str, dict[str, Any]], decision: GenerationDecision) -> dict[str, Any]:
    step = decision.step
    candidates = [
        f"STEP_{step.index:03d}",
        f"step_{step.index}",
        str(step.index),
        (step.raw_text or '').strip().lower(),
    ]
    for candidate in candidates:
        if candidate in golden:
            return golden[candidate]
    return {}


def _status(value: bool) -> str:
    return 'PASS' if value else 'FAIL'


def _safe_ratio(numerator: int, denominator: int) -> float:
    if denominator <= 0:
        return 1.0
    return round(numerator / denominator, 4)



def _safe_mean(values: list[float]) -> float:
    clean = [float(value) for value in values if isinstance(value, (int, float))]
    if not clean:
        return 0.0
    return round(sum(clean) / len(clean), 4)


def _tokenize_for_similarity(value: str | None) -> list[str]:
    """Tokenize code/text for lightweight similarity metrics.

    This is deliberately dependency-free so the deterministic validation matrix works
    even when Hugging Face Evaluate is not installed. It handles Playwright calls,
    camelCase method names, quoted strings, and normal natural-language text.
    """
    if not value:
        return []
    text = re.sub(r'([a-z0-9])([A-Z])', r'\1 \2', str(value))
    return [token.lower() for token in re.findall(r"[A-Za-z0-9_]+", text)]


def _ngram_counts(tokens: list[str], n: int) -> Counter[tuple[str, ...]]:
    if n <= 0 or len(tokens) < n:
        return Counter()
    return Counter(tuple(tokens[index:index + n]) for index in range(0, len(tokens) - n + 1))


def _counter_overlap(left: Counter, right: Counter) -> int:
    return sum((left & right).values())


def _prf(predicted_tokens: list[str], reference_tokens: list[str]) -> tuple[float | None, float | None, float | None]:
    if not predicted_tokens or not reference_tokens:
        return None, None, None
    predicted = Counter(predicted_tokens)
    reference = Counter(reference_tokens)
    overlap = _counter_overlap(predicted, reference)
    precision = overlap / max(sum(predicted.values()), 1)
    recall = overlap / max(sum(reference.values()), 1)
    f1 = 0.0 if precision + recall == 0 else (2 * precision * recall) / (precision + recall)
    return round(precision, 4), round(recall, 4), round(f1, 4)


def _rouge_n(predicted_tokens: list[str], reference_tokens: list[str], n: int) -> float | None:
    predicted = _ngram_counts(predicted_tokens, n)
    reference = _ngram_counts(reference_tokens, n)
    if not predicted or not reference:
        return None
    overlap = _counter_overlap(predicted, reference)
    precision = overlap / max(sum(predicted.values()), 1)
    recall = overlap / max(sum(reference.values()), 1)
    if precision + recall == 0:
        return 0.0
    return round((2 * precision * recall) / (precision + recall), 4)


def _lcs_length(left: list[str], right: list[str]) -> int:
    if not left or not right:
        return 0
    previous = [0] * (len(right) + 1)
    for token_left in left:
        current = [0]
        for idx, token_right in enumerate(right, start=1):
            if token_left == token_right:
                current.append(previous[idx - 1] + 1)
            else:
                current.append(max(previous[idx], current[-1]))
        previous = current
    return previous[-1]


def _rouge_l(predicted_tokens: list[str], reference_tokens: list[str]) -> float | None:
    if not predicted_tokens or not reference_tokens:
        return None
    lcs = _lcs_length(predicted_tokens, reference_tokens)
    precision = lcs / max(len(predicted_tokens), 1)
    recall = lcs / max(len(reference_tokens), 1)
    if precision + recall == 0:
        return 0.0
    return round((2 * precision * recall) / (precision + recall), 4)


def _sentence_bleu(predicted_tokens: list[str], reference_tokens: list[str], max_n: int = 4) -> float | None:
    """Small smoothed sentence BLEU implementation for code-line comparison.

    BLEU was created for translation, not code architecture validation. Here it is
    used as an auxiliary lexical-similarity metric against a golden expected call.
    """
    if not predicted_tokens or not reference_tokens:
        return None
    precisions: list[float] = []
    for n in range(1, max_n + 1):
        predicted = _ngram_counts(predicted_tokens, n)
        reference = _ngram_counts(reference_tokens, n)
        predicted_total = sum(predicted.values())
        if predicted_total == 0:
            precisions.append(1.0)
            continue
        overlap = _counter_overlap(predicted, reference)
        # add-one smoothing prevents zeroing the whole score for short Playwright calls
        precisions.append((overlap + 1.0) / (predicted_total + 1.0))
    pred_len = len(predicted_tokens)
    ref_len = len(reference_tokens)
    brevity_penalty = 1.0 if pred_len > ref_len else math.exp(1.0 - (ref_len / max(pred_len, 1)))
    log_precision = sum(math.log(max(value, 1e-12)) for value in precisions) / max_n
    return round(brevity_penalty * math.exp(log_precision), 4)


def _text_similarity_metrics(prediction: str, reference: str) -> dict[str, Any]:
    predicted_tokens = _tokenize_for_similarity(prediction)
    reference_tokens = _tokenize_for_similarity(reference)
    precision, recall, f1 = _prf(predicted_tokens, reference_tokens)
    return {
        'text_metric_available': int(precision is not None and recall is not None and f1 is not None),
        'token_precision': precision,
        'token_recall': recall,
        'token_f1': f1,
        'rouge1': _rouge_n(predicted_tokens, reference_tokens, 1),
        'rouge2': _rouge_n(predicted_tokens, reference_tokens, 2),
        'rougeL': _rouge_l(predicted_tokens, reference_tokens),
        'bleu': _sentence_bleu(predicted_tokens, reference_tokens),
    }


def _classification_prf(flags: list[int]) -> dict[str, float]:
    """Precision/recall/F1 for pass-vs-expected-pass binary vectors.

    The validation rows model every golden/reference step as an expected positive.
    A flag of 1 means the framework generated the expected positive correctly.
    """
    if not flags:
        return {'precision': 0.0, 'recall': 0.0, 'f1': 0.0}
    true_positive = sum(1 for flag in flags if int(flag) == 1)
    false_negative = sum(1 for flag in flags if int(flag) != 1)
    false_positive = 0
    precision = true_positive / max(true_positive + false_positive, 1)
    recall = true_positive / max(true_positive + false_negative, 1)
    f1 = 0.0 if precision + recall == 0 else (2 * precision * recall) / (precision + recall)
    return {'precision': round(precision, 4), 'recall': round(recall, 4), 'f1': round(f1, 4)}


def _collect_duplicate_locator_values(manifest: FrameworkManifest) -> list[dict[str, Any]]:
    by_file_value: dict[tuple[str, str], list[str]] = {}
    for locator in manifest.locators:
        normalized_value = re.sub(r'\s+', ' ', locator.value or '').strip().lower()
        if not normalized_value:
            continue
        by_file_value.setdefault((locator.file_path, normalized_value), []).append(locator.key)
    duplicates = []
    for (file_path, value), keys in by_file_value.items():
        unique_keys = list(dict.fromkeys(keys))
        if len(unique_keys) > 1:
            duplicates.append({'file_path': file_path, 'locator_value': value, 'keys': unique_keys, 'duplicate_count': len(unique_keys)})
    return duplicates


def _playwright_status(validation_report_path: Path | None) -> str:
    if not validation_report_path or not validation_report_path.exists():
        return 'not_available'
    try:
        payload = _read_json(validation_report_path)
        return str(payload.get('final_status') or 'unknown')
    except Exception:
        return 'unreadable'


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames: list[str] = []
    for row in rows:
        for key in row.keys():
            if key not in fieldnames:
                fieldnames.append(key)
    with path.open('w', encoding='utf-8', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, '') for key in fieldnames})


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(orjson.dumps(payload, option=orjson.OPT_INDENT_2))


def _run_huggingface_backend(rows: list[dict[str, Any]], golden_available: bool) -> dict[str, Any]:
    """Run Hugging Face Evaluate metrics when installed.

    The backend reports deterministic classification metrics plus optional NLP
    similarity metrics when golden/reference calls are available. The framework
    also computes dependency-free fallback text metrics, so this backend is an
    enhancement rather than a hard runtime dependency.
    """
    try:
        import evaluate  # type: ignore
    except Exception as exc:
        return {'status': 'skipped', 'reason': f'huggingface evaluate is not installed: {exc}'}

    try:
        accuracy = evaluate.load('accuracy')
        references = [1] * len(rows)
        mapped = [int(row.get('mapped') == 1) for row in rows]
        method_exists = [int(row.get('method_exists') == 1) for row in rows]
        page_exists = [int(row.get('page_file_exists') == 1) for row in rows]
        locator_exists = [int(row.get('locator_exists') == 1) for row in rows]
        payload: dict[str, Any] = {
            'status': 'passed',
            'runtime_step_coverage': accuracy.compute(predictions=mapped, references=references).get('accuracy', 0.0) if rows else 1.0,
            'runtime_method_existence_accuracy': accuracy.compute(predictions=method_exists, references=references).get('accuracy', 0.0) if rows else 1.0,
            'runtime_page_file_accuracy': accuracy.compute(predictions=page_exists, references=references).get('accuracy', 0.0) if rows else 1.0,
            'runtime_locator_reference_accuracy': accuracy.compute(predictions=locator_exists, references=references).get('accuracy', 0.0) if rows else 1.0,
            'runtime_mapping_precision': _classification_prf(mapped)['precision'],
            'runtime_mapping_recall': _classification_prf(mapped)['recall'],
            'runtime_mapping_f1': _classification_prf(mapped)['f1'],
            'golden_available': golden_available,
        }

        # Optional evaluate metrics: precision/recall/f1. Fall back gracefully.
        try:
            hf_precision = evaluate.load('precision')
            hf_recall = evaluate.load('recall')
            hf_f1 = evaluate.load('f1')
            try:
                payload['runtime_hf_precision'] = hf_precision.compute(predictions=mapped, references=references, zero_division=0).get('precision', 0.0) if rows else 1.0
                payload['runtime_hf_recall'] = hf_recall.compute(predictions=mapped, references=references, zero_division=0).get('recall', 0.0) if rows else 1.0
                payload['runtime_hf_f1'] = hf_f1.compute(predictions=mapped, references=references, zero_division=0).get('f1', 0.0) if rows else 1.0
            except TypeError:
                payload['runtime_hf_precision'] = hf_precision.compute(predictions=mapped, references=references).get('precision', 0.0) if rows else 1.0
                payload['runtime_hf_recall'] = hf_recall.compute(predictions=mapped, references=references).get('recall', 0.0) if rows else 1.0
                payload['runtime_hf_f1'] = hf_f1.compute(predictions=mapped, references=references).get('f1', 0.0) if rows else 1.0
        except Exception as exc:
            payload['classification_prf_status'] = f'skipped: {exc}'

        if golden_available:
            exact = [int(row.get('expected_call_match') == 1) for row in rows if row.get('expected_call')]
            page = [int(row.get('expected_page_match') == 1) for row in rows if row.get('expected_page')]
            method = [int(row.get('expected_method_match') == 1) for row in rows if row.get('expected_method')]
            locator = [int(row.get('expected_locator_match') == 1) for row in rows if row.get('expected_locator_key')]
            if exact:
                payload['golden_exact_call_accuracy'] = accuracy.compute(predictions=exact, references=[1] * len(exact)).get('accuracy', 0.0)
                payload.update({f'golden_exact_call_{key}': value for key, value in _classification_prf(exact).items()})
            if page:
                payload['golden_page_accuracy'] = accuracy.compute(predictions=page, references=[1] * len(page)).get('accuracy', 0.0)
                payload.update({f'golden_page_{key}': value for key, value in _classification_prf(page).items()})
            if method:
                payload['golden_method_accuracy'] = accuracy.compute(predictions=method, references=[1] * len(method)).get('accuracy', 0.0)
                payload.update({f'golden_method_{key}': value for key, value in _classification_prf(method).items()})
            if locator:
                payload['golden_locator_accuracy'] = accuracy.compute(predictions=locator, references=[1] * len(locator)).get('accuracy', 0.0)
                payload.update({f'golden_locator_{key}': value for key, value in _classification_prf(locator).items()})

            predictions = [row.get('actual_call', '') for row in rows if row.get('expected_call')]
            references_text = [row.get('expected_call', '') for row in rows if row.get('expected_call')]
            if predictions and references_text:
                payload['golden_text_metric_rows'] = len(predictions)
                try:
                    rouge = evaluate.load('rouge')
                    rouge_scores = rouge.compute(predictions=predictions, references=references_text) or {}
                    for key, value in rouge_scores.items():
                        if isinstance(value, (int, float)):
                            payload[f'hf_{key}'] = round(float(value), 4)
                except Exception as exc:
                    payload['hf_rouge_status'] = f'skipped: {exc}'
                try:
                    bleu = evaluate.load('bleu')
                    bleu_score = bleu.compute(predictions=predictions, references=[[ref] for ref in references_text]) or {}
                    if 'bleu' in bleu_score:
                        payload['hf_bleu'] = round(float(bleu_score['bleu']), 4)
                except Exception as exc:
                    payload['hf_bleu_status'] = f'skipped: {exc}'
        return payload
    except Exception as exc:
        return {'status': 'failed', 'reason': str(exc)}

def _rows_for_llm_eval(rows: list[dict[str, Any]], max_rows: int) -> list[dict[str, Any]]:
    eligible = [row for row in rows if row.get('mapped') == 1 and row.get('actual_call')]
    return eligible[:max(0, max_rows)]


def _run_deepeval_backend(rows: list[dict[str, Any]], threshold: float, max_rows: int) -> dict[str, Any]:
    try:
        from deepeval import evaluate as deepeval_evaluate  # type: ignore
        from deepeval.metrics import AnswerRelevancyMetric, FaithfulnessMetric, ContextualRelevancyMetric  # type: ignore
        from deepeval.test_case import LLMTestCase  # type: ignore
    except Exception as exc:
        return {'status': 'skipped', 'reason': f'deepeval is not installed or importable: {exc}'}

    selected = _rows_for_llm_eval(rows, max_rows)
    if not selected:
        return {'status': 'skipped', 'reason': 'no mapped rows available for DeepEval'}
    try:
        test_cases = []
        for row in selected:
            contexts = [value for value in [row.get('method_context'), row.get('locator_context')] if value]
            test_cases.append(LLMTestCase(
                input=row.get('input_step', ''),
                actual_output=row.get('actual_call', ''),
                expected_output=row.get('expected_call') or row.get('actual_call', ''),
                retrieval_context=contexts,
            ))
        metrics = [
            AnswerRelevancyMetric(threshold=threshold),
            FaithfulnessMetric(threshold=threshold),
            ContextualRelevancyMetric(threshold=threshold),
        ]
        result = deepeval_evaluate(test_cases=test_cases, metrics=metrics)
        # DeepEval result object shape can change. Keep raw string plus best-effort row count.
        return {'status': 'passed', 'rows_evaluated': len(test_cases), 'threshold': threshold, 'raw_result': str(result)}
    except Exception as exc:
        return {'status': 'failed', 'reason': str(exc), 'rows_attempted': len(selected)}


def _run_ragas_backend(rows: list[dict[str, Any]], threshold: float, max_rows: int) -> dict[str, Any]:
    try:
        from datasets import Dataset  # type: ignore
        from ragas import evaluate as ragas_evaluate  # type: ignore
        try:
            from ragas.metrics import faithfulness, answer_relevancy, context_precision, context_recall  # type: ignore
            metrics = [faithfulness, answer_relevancy, context_precision, context_recall]
        except Exception:
            from ragas.metrics import Faithfulness, ResponseRelevancy, ContextPrecision, ContextRecall  # type: ignore
            metrics = [Faithfulness(), ResponseRelevancy(), ContextPrecision(), ContextRecall()]
    except Exception as exc:
        return {'status': 'skipped', 'reason': f'ragas/datasets is not installed or importable: {exc}'}

    selected = _rows_for_llm_eval(rows, max_rows)
    if not selected:
        return {'status': 'skipped', 'reason': 'no mapped rows available for RAGAS'}
    try:
        dataset = Dataset.from_dict({
            'question': [row.get('input_step', '') for row in selected],
            'answer': [row.get('actual_call', '') for row in selected],
            'contexts': [[value for value in [row.get('method_context'), row.get('locator_context')] if value] for row in selected],
            'ground_truth': [row.get('expected_call') or row.get('actual_call', '') for row in selected],
            'reference': [row.get('expected_call') or row.get('actual_call', '') for row in selected],
        })
        result = ragas_evaluate(dataset, metrics=metrics)
        as_dict = result.to_pandas().mean(numeric_only=True).to_dict() if hasattr(result, 'to_pandas') else dict(result)
        status = 'passed'
        low_scores = {k: v for k, v in as_dict.items() if isinstance(v, (int, float)) and v < threshold}
        if low_scores:
            status = 'warning'
        return {'status': status, 'rows_evaluated': len(selected), 'threshold': threshold, 'scores': as_dict, 'low_scores': low_scores}
    except Exception as exc:
        return {'status': 'failed', 'reason': str(exc), 'rows_attempted': len(selected)}


def _run_ragaai_placeholder(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Provide RagaAI-ready export instead of forcing a proprietary SDK at runtime.

    RagaAI deployments differ by enterprise account/workspace. The framework exports the
    required prompt/response/context fields so teams can push the data using their approved
    Catalyst client or REST integration.
    """
    return {
        'status': 'export_ready',
        'rows_exported': len(rows),
        'message': 'RagaAI-ready rows are available in model_validation_ragaai_export.jsonl. Upload/push them with your enterprise RagaAI Catalyst connector.',
    }


def _write_ragaai_export(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', encoding='utf-8') as handle:
        for row in rows:
            payload = {
                'prompt': row.get('input_step', ''),
                'response': row.get('actual_call', ''),
                'expected_response': row.get('expected_call') or row.get('actual_call', ''),
                'context': [value for value in [row.get('method_context'), row.get('locator_context')] if value],
                'metadata': {
                    'step_id': row.get('step_id'),
                    'action': row.get('action'),
                    'page': row.get('actual_page'),
                    'method': row.get('actual_method'),
                    'locator_key': row.get('actual_locator_key'),
                    'token_precision': row.get('token_precision'),
                    'token_recall': row.get('token_recall'),
                    'token_f1': row.get('token_f1'),
                    'rouge1': row.get('rouge1'),
                    'rouge2': row.get('rouge2'),
                    'rougeL': row.get('rougeL'),
                    'bleu': row.get('bleu'),
                },
            }
            handle.write(json.dumps(payload, ensure_ascii=False) + '\n')


def run_model_validation_matrix(
    *,
    decisions: Iterable[GenerationDecision],
    framework_dir: Path,
    spec_path: Path,
    output_dir: Path,
    validation_report_path: Path | None = None,
    config: RuntimeValidationConfig | None = None,
) -> dict[str, Any]:
    config = config or RuntimeValidationConfig(enabled=True)
    reports_dir = output_dir / 'reports'
    reports_dir.mkdir(parents=True, exist_ok=True)

    manifest = analyze_framework(framework_dir)
    golden = _load_golden(config.golden_file)
    golden_available = bool(golden)

    rows: list[dict[str, Any]] = []
    decisions_list = list(decisions)
    for decision in decisions_list:
        step = decision.step
        actual_call = decision.code_line if not decision.is_unmapped else ''
        actual_var, actual_method = _extract_call_parts(actual_call)
        actual_page = _normalize_class_name(decision.page_name or actual_var, actual_var)
        actual_method_name = decision.method_name or actual_method
        inferred_locator_key = _infer_locator_key_from_method(manifest, actual_page, actual_method_name)
        actual_locator_key = decision.locator_key or inferred_locator_key
        expected_var = _class_to_var(actual_page)
        method_exists = _method_exists(manifest, actual_page, actual_method_name)
        page_exists = _page_file_exists(manifest, actual_page)
        locator_exists = _locator_exists(manifest, actual_locator_key)
        golden_row = _golden_for_decision(golden, decision)
        expected_call = str(golden_row.get('expected_call') or '').strip()
        expected_page = str(golden_row.get('expected_page') or '').strip()
        expected_method = str(golden_row.get('expected_method') or '').strip()
        expected_locator_key = str(golden_row.get('expected_locator_key') or '').strip()
        mapped = int(not decision.is_unmapped and bool(actual_call.strip()))
        text_reference = expected_call
        text_reference_source = 'golden_expected_call' if expected_call else 'not_available'
        text_metrics = (
            _text_similarity_metrics(actual_call, text_reference)
            if config.enable_text_similarity_metrics and text_reference
            else {
                'text_metric_available': 0,
                'token_precision': None,
                'token_recall': None,
                'token_f1': None,
                'rouge1': None,
                'rouge2': None,
                'rougeL': None,
                'bleu': None,
            }
        )
        row = {
            'step_id': f'STEP_{step.index:03d}',
            'step_index': step.index,
            'input_step': step.raw_text,
            'action': step.action,
            'target': step.target,
            'value': step.value,
            'expected_text': step.expected,
            'decision_type': decision.decision_type,
            'actual_call': actual_call,
            'actual_page': actual_page,
            'actual_variable': actual_var,
            'actual_method': actual_method_name,
            'actual_locator_key': actual_locator_key,
            'mapped': mapped,
            'page_file_exists': int(page_exists),
            'method_exists': int(method_exists),
            'locator_exists': int(locator_exists),
            'variable_matches_page': int((not actual_var) or actual_var == expected_var),
            'expected_call': expected_call,
            'expected_page': expected_page,
            'expected_method': expected_method,
            'expected_locator_key': expected_locator_key,
            'text_reference_source': text_reference_source,
            'text_metric_available': text_metrics['text_metric_available'],
            'token_precision': text_metrics['token_precision'],
            'token_recall': text_metrics['token_recall'],
            'token_f1': text_metrics['token_f1'],
            'rouge1': text_metrics['rouge1'],
            'rouge2': text_metrics['rouge2'],
            'rougeL': text_metrics['rougeL'],
            'bleu': text_metrics['bleu'],
            'expected_call_match': int(bool(expected_call) and actual_call.strip() == expected_call),
            'expected_page_match': int(bool(expected_page) and _norm(actual_page) == _norm(expected_page)),
            'expected_method_match': int(bool(expected_method) and _norm(actual_method_name) == _norm(expected_method)),
            'expected_locator_match': int(bool(expected_locator_key) and _norm(actual_locator_key) == _norm(expected_locator_key)),
            'method_context': _method_context(manifest, actual_page, actual_method_name),
            'locator_context': _locator_context(manifest, actual_locator_key),
            'status': _status(bool(mapped and page_exists and method_exists and locator_exists)),
            'explanation': decision.explanation,
        }
        rows.append(row)

    duplicate_locators = _collect_duplicate_locator_values(manifest)
    spec_shape_issues = validate_spec_shape(spec_path) if spec_path.exists() else [{'issue': 'spec file not found', 'path': str(spec_path)}]
    spec_contract_issues = validate_spec_methods_exist(spec_path, framework_dir) if spec_path.exists() else [{'issue': 'spec file not found', 'path': str(spec_path)}]
    spec_owner_issues = validate_spec_method_ownership(spec_path, framework_dir) if spec_path.exists() else [{'issue': 'spec file not found', 'path': str(spec_path)}]
    playwright_status = _playwright_status(validation_report_path)

    total = len(rows)
    mapped_count = sum(int(row['mapped']) for row in rows)
    method_count = sum(int(row['method_exists']) for row in rows)
    page_count = sum(int(row['page_file_exists']) for row in rows)
    locator_count = sum(int(row['locator_exists']) for row in rows)
    variable_count = sum(int(row['variable_matches_page']) for row in rows)
    text_metric_rows = [row for row in rows if int(row.get('text_metric_available') or 0) == 1]
    mapped_prf = _classification_prf([int(row.get('mapped') or 0) for row in rows])
    method_prf = _classification_prf([int(row.get('method_exists') or 0) for row in rows])
    page_prf = _classification_prf([int(row.get('page_file_exists') or 0) for row in rows])
    locator_prf = _classification_prf([int(row.get('locator_exists') or 0) for row in rows])

    summary: dict[str, Any] = {
        'enabled': True,
        'total_steps': total,
        'mapped_steps': mapped_count,
        'unmapped_steps': total - mapped_count,
        'step_coverage': _safe_ratio(mapped_count, total),
        'page_file_accuracy': _safe_ratio(page_count, total),
        'method_existence_accuracy': _safe_ratio(method_count, total),
        'locator_reference_accuracy': _safe_ratio(locator_count, total),
        'page_variable_accuracy': _safe_ratio(variable_count, total),
        'mapping_precision': mapped_prf['precision'],
        'mapping_recall': mapped_prf['recall'],
        'mapping_f1': mapped_prf['f1'],
        'method_precision': method_prf['precision'],
        'method_recall': method_prf['recall'],
        'method_f1': method_prf['f1'],
        'page_precision': page_prf['precision'],
        'page_recall': page_prf['recall'],
        'page_f1': page_prf['f1'],
        'locator_precision': locator_prf['precision'],
        'locator_recall': locator_prf['recall'],
        'locator_f1': locator_prf['f1'],
        'text_metric_rows': len(text_metric_rows),
        'avg_token_precision': _safe_mean([row.get('token_precision') for row in text_metric_rows]),
        'avg_token_recall': _safe_mean([row.get('token_recall') for row in text_metric_rows]),
        'avg_token_f1': _safe_mean([row.get('token_f1') for row in text_metric_rows]),
        'avg_rouge1': _safe_mean([row.get('rouge1') for row in text_metric_rows]),
        'avg_rouge2': _safe_mean([row.get('rouge2') for row in text_metric_rows]),
        'avg_rougeL': _safe_mean([row.get('rougeL') for row in text_metric_rows]),
        'avg_bleu': _safe_mean([row.get('bleu') for row in text_metric_rows]),
        'spec_shape_compliance': 1.0 if not spec_shape_issues else 0.0,
        'spec_contract_compliance': 1.0 if not spec_contract_issues else 0.0,
        'page_method_owner_compliance': 1.0 if not spec_owner_issues else 0.0,
        'duplicate_locator_groups': len(duplicate_locators),
        'playwright_final_status': playwright_status,
        'golden_file': str(config.golden_file) if config.golden_file else '',
        'golden_available': golden_available,
    }

    if golden_available:
        exact_rows = [row for row in rows if row.get('expected_call')]
        page_rows = [row for row in rows if row.get('expected_page')]
        method_rows = [row for row in rows if row.get('expected_method')]
        locator_rows = [row for row in rows if row.get('expected_locator_key')]
        exact_prf = _classification_prf([int(r['expected_call_match']) for r in exact_rows])
        golden_page_prf = _classification_prf([int(r['expected_page_match']) for r in page_rows])
        golden_method_prf = _classification_prf([int(r['expected_method_match']) for r in method_rows])
        golden_locator_prf = _classification_prf([int(r['expected_locator_match']) for r in locator_rows])
        summary.update({
            'golden_exact_call_accuracy': _safe_ratio(sum(int(r['expected_call_match']) for r in exact_rows), len(exact_rows)),
            'golden_exact_call_precision': exact_prf['precision'],
            'golden_exact_call_recall': exact_prf['recall'],
            'golden_exact_call_f1': exact_prf['f1'],
            'golden_page_accuracy': _safe_ratio(sum(int(r['expected_page_match']) for r in page_rows), len(page_rows)),
            'golden_page_precision': golden_page_prf['precision'],
            'golden_page_recall': golden_page_prf['recall'],
            'golden_page_f1': golden_page_prf['f1'],
            'golden_method_accuracy': _safe_ratio(sum(int(r['expected_method_match']) for r in method_rows), len(method_rows)),
            'golden_method_precision': golden_method_prf['precision'],
            'golden_method_recall': golden_method_prf['recall'],
            'golden_method_f1': golden_method_prf['f1'],
            'golden_locator_accuracy': _safe_ratio(sum(int(r['expected_locator_match']) for r in locator_rows), len(locator_rows)),
            'golden_locator_precision': golden_locator_prf['precision'],
            'golden_locator_recall': golden_locator_prf['recall'],
            'golden_locator_f1': golden_locator_prf['f1'],
        })

    thresholds = {
        'step_coverage': 0.95,
        'page_file_accuracy': 1.0,
        'method_existence_accuracy': 1.0,
        'locator_reference_accuracy': 0.95,
        'mapping_f1': config.text_similarity_threshold if config.gate_text_similarity_metrics else 0.0,
        'spec_shape_compliance': 1.0,
        'spec_contract_compliance': 1.0,
        'page_method_owner_compliance': 1.0,
        'duplicate_locator_groups': 0,
    }
    if config.gate_text_similarity_metrics and text_metric_rows:
        thresholds['avg_token_f1'] = config.text_similarity_threshold
        thresholds['avg_rougeL'] = config.rouge_l_threshold
        thresholds['avg_bleu'] = config.bleu_threshold
    gate_failures: list[dict[str, Any]] = []
    for metric, threshold in thresholds.items():
        value = summary.get(metric)
        if metric == 'duplicate_locator_groups':
            if int(value or 0) > threshold:
                gate_failures.append({'metric': metric, 'value': value, 'threshold': threshold, 'operator': '<='})
        else:
            if float(value or 0.0) < threshold:
                gate_failures.append({'metric': metric, 'value': value, 'threshold': threshold, 'operator': '>='})
    if playwright_status == 'failed':
        gate_failures.append({'metric': 'playwright_final_status', 'value': playwright_status, 'threshold': 'not failed', 'operator': '!='})

    backends = [backend.strip().lower() for backend in (config.backends or ['deterministic']) if backend.strip()]
    backend_results: dict[str, Any] = {'deterministic': {'status': 'passed'}}
    if 'huggingface' in backends or 'hf' in backends:
        backend_results['huggingface'] = _run_huggingface_backend(rows, golden_available=golden_available)
    if 'deepeval' in backends:
        backend_results['deepeval'] = _run_deepeval_backend(rows, threshold=config.deepeval_threshold, max_rows=config.max_llm_eval_rows)
    if 'ragas' in backends:
        backend_results['ragas'] = _run_ragas_backend(rows, threshold=config.ragas_threshold, max_rows=config.max_llm_eval_rows)
    if 'ragaai' in backends or 'raga' in backends:
        backend_results['ragaai'] = _run_ragaai_placeholder(rows)

    ragaai_export_path = reports_dir / 'model_validation_ragaai_export.jsonl'
    _write_ragaai_export(ragaai_export_path, rows)

    gate = {
        'status': 'passed' if not gate_failures else 'failed',
        'failures': gate_failures,
        'thresholds': thresholds,
        'fail_on_gate': config.fail_on_gate,
    }
    payload = {
        'summary': summary,
        'gate': gate,
        'backend_results': backend_results,
        'global_issues': {
            'spec_shape_issues': spec_shape_issues,
            'spec_contract_issues': spec_contract_issues,
            'page_method_owner_issues': spec_owner_issues,
            'duplicate_locators': duplicate_locators,
        },
        'artifacts': {
            'matrix_csv': str(reports_dir / 'model_validation_matrix.csv'),
            'matrix_json': str(reports_dir / 'model_validation_matrix.json'),
            'summary_json': str(reports_dir / 'model_validation_summary.json'),
            'gate_json': str(reports_dir / 'model_validation_gate.json'),
            'dashboard_html': str(reports_dir / 'model_validation_dashboard.html'),
            'executive_markdown': str(reports_dir / 'model_validation_executive_report.md'),
            'ragaai_export_jsonl': str(ragaai_export_path),
        },
    }

    _write_csv(reports_dir / 'model_validation_matrix.csv', rows)
    _write_json(reports_dir / 'model_validation_matrix.json', rows)
    _write_json(reports_dir / 'model_validation_summary.json', {'summary': summary, 'backend_results': backend_results})
    _write_json(reports_dir / 'model_validation_gate.json', gate)
    write_html_dashboard(reports_dir / 'model_validation_dashboard.html', rows, summary, gate, backend_results, payload['global_issues'])
    write_markdown_report(reports_dir / 'model_validation_executive_report.md', summary, gate, payload['artifacts'])
    _write_json(reports_dir / 'model_validation_report.json', payload)
    return payload
