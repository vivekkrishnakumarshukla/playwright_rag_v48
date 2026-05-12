from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List, Tuple

from enterprise_rag_playwright.dom.crawler import load_dom_inventory
from enterprise_rag_playwright.dom.resolver import resolve_locator_candidates
from enterprise_rag_playwright.framework.analyzer import analyze_framework, write_manifest
from enterprise_rag_playwright.framework.page_catalog import page_file_for_class, page_object_file_for_class
from enterprise_rag_playwright.framework.page_integrity import enforce_page_files_integrity
from enterprise_rag_playwright.generation.action_parser import _infer_page_hint, _simple_action_guess
from enterprise_rag_playwright.generation.page_object_completer import complete_or_create_method
from enterprise_rag_playwright.models.domain import StepAction
from enterprise_rag_playwright.providers.base import LLMProvider
from enterprise_rag_playwright.utils.files import read_text


INFRA_METHODS = {'goto', 'locator', 'getByRole', 'getByText', 'getByLabel', 'getByPlaceholder'}


def _variable_classes(spec_text: str) -> Dict[str, str]:
    mapping: Dict[str, str] = {}
    pattern = re.compile(r"\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*new\s+([A-Za-z_$][\w$]*)\s*\(")
    for match in pattern.finditer(spec_text):
        mapping[match.group(1)] = match.group(2)
    return mapping


def _step_from_raw(raw_text: str, index: int = 0) -> StepAction:
    action, target, value, expected = _simple_action_guess(raw_text)
    return StepAction(
        index=index,
        raw_text=raw_text,
        action=action,
        target=target,
        value=value,
        expected=expected,
        page_hint=_infer_page_hint(raw_text, action, target, expected),
        data_key='',
    )


def _raw_step_from_method(method_name: str) -> str:
    words = re.sub(r'([a-z0-9])([A-Z])', r'\1 \2', method_name or '').strip()
    lower = words.lower()
    if lower.startswith(('enter ', 'type ', 'fill ')):
        return words
    if lower.startswith(('verify ', 'assert ')):
        return words
    if lower.startswith(('click ', 'tap ', 'press ')):
        return words
    if method_name in {'open', 'navigate', 'goto'}:
        return 'Open the application URL'
    return words or method_name


def _spec_step_calls(spec_text: str) -> List[Tuple[int, str, str, str]]:
    """Return (step_index, raw_step, variable, method) for generated page calls.

    New v43 specs are clean orchestration files and intentionally do not embed step comments.
    Older specs may still have // Step N comments. Support both formats so the contract guard
    can still create any missing page method deterministically.
    """
    calls: List[Tuple[int, str, str, str]] = []
    current_index = 0
    current_step = ''
    inferred_index = 0
    step_re = re.compile(r"^\s*//\s*(?:UNMAPPED\s+)?Step\s+(\d+)\s*:\s*(.+?)\s*$")
    call_re = re.compile(r"\bawait\s+([A-Za-z_$][\w$]*)\.([A-Za-z_$][\w$]*)\s*\(")
    for line in spec_text.splitlines():
        step_match = step_re.match(line)
        if step_match:
            current_index = int(step_match.group(1))
            current_step = step_match.group(2).strip()
            continue
        call_match = call_re.search(line)
        if call_match:
            inferred_index += 1
            variable = call_match.group(1)
            method_name = call_match.group(2)
            calls.append((current_index or inferred_index, current_step or _raw_step_from_method(method_name), variable, method_name))
            current_index = 0
            current_step = ''
    return calls


def _method_exists(manifest, class_name: str, method_name: str) -> bool:
    return any(method.class_name == class_name and method.method_name == method_name for method in manifest.methods)


def ensure_spec_methods_exist(
    provider: LLMProvider,
    spec_path: Path,
    framework_dir: Path,
    workspace_dir: Path,
) -> List[dict]:
    """Create deterministic page methods for every generated spec call that is missing.

    This prevents runtime errors like TypeError: loginPage.open is not a function after an
    LLM/autofix pass changes page files or a user starts from comment-only page classes.
    """
    changes: List[dict] = []
    if not spec_path.exists():
        return changes
    enforce_page_files_integrity(framework_dir)
    manifest = analyze_framework(framework_dir)
    spec_text = read_text(spec_path)
    var_classes = _variable_classes(spec_text)
    snapshots = load_dom_inventory(workspace_dir)

    for step_index, raw_step, variable, method_name in _spec_step_calls(spec_text):
        if method_name in INFRA_METHODS:
            continue
        class_name = var_classes.get(variable)
        if not class_name or _method_exists(manifest, class_name, method_name):
            continue
        page_file = page_file_for_class(framework_dir, manifest, class_name)
        locator_file = page_object_file_for_class(framework_dir, manifest, class_name)
        step = _step_from_raw(raw_step, step_index)
        scoped = [snap for snap in snapshots if class_name.replace('Page', '').lower() in f"{snap.title} {snap.url} {snap.route_template or ''}".lower()]
        candidates = resolve_locator_candidates(step, scoped or snapshots, top_k=8) if snapshots else []
        complete_or_create_method(
            provider=provider,
            step=step,
            class_name=class_name,
            page_file=page_file,
            locator_file=locator_file,
            existing_method=None,
            locator_candidates=candidates,
            allow_create_method=True,
            forced_method_name=method_name,
        )
        changes.append({
            'step_index': step_index,
            'step': raw_step,
            'class_name': class_name,
            'variable_name': variable,
            'method_name': method_name,
            'action': 'created_missing_page_method_for_spec_contract',
        })
        manifest = analyze_framework(framework_dir)

    if changes:
        write_manifest(manifest, workspace_dir)
    enforce_page_files_integrity(framework_dir)
    return changes


def validate_spec_methods_exist(spec_path: Path, framework_dir: Path) -> List[dict]:
    if not spec_path.exists():
        return []
    manifest = analyze_framework(framework_dir)
    spec_text = read_text(spec_path)
    var_classes = _variable_classes(spec_text)
    problems: List[dict] = []
    for step_index, raw_step, variable, method_name in _spec_step_calls(spec_text):
        class_name = var_classes.get(variable, '')
        if not class_name or method_name in INFRA_METHODS:
            continue
        if not _method_exists(manifest, class_name, method_name):
            problems.append({
                'step_index': step_index,
                'step': raw_step,
                'variable_name': variable,
                'class_name': class_name,
                'method_name': method_name,
                'issue': 'spec_calls_missing_page_method',
            })
    return problems
