from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Dict, List, Tuple

from enterprise_rag_playwright.framework.analyzer import analyze_framework
from enterprise_rag_playwright.framework.page_catalog import page_file_for_class
from enterprise_rag_playwright.utils.files import read_text, write_text


def _to_var_name(class_name: str) -> str:
    return class_name[:1].lower() + class_name[1:] if class_name else 'pageObject'


def _relative_module(from_dir: Path, target_file: Path) -> str:
    module_path = os.path.relpath(target_file, start=from_dir).replace('\\', '/')
    if not module_path.startswith('.'):
        module_path = './' + module_path
    if module_path.endswith(('.js', '.ts')):
        module_path = module_path[:-3]
    return module_path


def _public_method_owners(manifest) -> Dict[str, List[str]]:
    owners: Dict[str, List[str]] = {}
    for method in manifest.methods:
        if method.class_name == 'BasePage' or method.method_name.startswith('_'):
            continue
        owners.setdefault(method.method_name, [])
        if method.class_name not in owners[method.method_name]:
            owners[method.method_name].append(method.class_name)
    return owners


def _variable_classes(spec_text: str) -> Dict[str, str]:
    mapping: Dict[str, str] = {}
    pattern = re.compile(r"\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*new\s+([A-Za-z_$][\w$]*)\s*\(")
    for match in pattern.finditer(spec_text):
        mapping[match.group(1)] = match.group(2)
    return mapping


def _imported_classes(spec_text: str) -> set[str]:
    imported: set[str] = set()
    # CommonJS named require: const { LoginPage } = require('../pages/LoginPage')
    for match in re.finditer(r"const\s+\{\s*([A-Za-z_$][\w$]*)\s*\}\s*=\s*require\(['\"][^'\"]+['\"]\)", spec_text):
        imported.add(match.group(1))
    # CommonJS default require: const LoginPage = require('../pages/LoginPage')
    for match in re.finditer(r"const\s+([A-Za-z_$][\w$]*)\s*=\s*require\(['\"][^'\"]+['\"]\)", spec_text):
        imported.add(match.group(1))
    for match in re.finditer(r"import\s+\{\s*([A-Za-z_$][\w$]*)\s*\}\s+from\s+['\"][^'\"]+['\"]", spec_text):
        imported.add(match.group(1))
    for match in re.finditer(r"import\s+([A-Za-z_$][\w$]*)\s+from\s+['\"][^'\"]+['\"]", spec_text):
        imported.add(match.group(1))
    return imported


def _ensure_import(text: str, spec_path: Path, framework_dir: Path, manifest, class_name: str) -> str:
    if class_name in _imported_classes(text):
        return text
    page_file = page_file_for_class(framework_dir, manifest, class_name)
    module_path = _relative_module(spec_path.parent, page_file)
    line = f"import {{ {class_name} }} from '{module_path}';" if spec_path.suffix == '.ts' else f"const {class_name} = require('{module_path}');"
    lines = text.splitlines()
    insert_at = 0
    import_prefix = 'import ' if spec_path.suffix == '.ts' else 'const '
    while insert_at < len(lines) and lines[insert_at].startswith(import_prefix):
        insert_at += 1
    lines.insert(insert_at, line)
    return '\n'.join(lines) + ('\n' if text.endswith('\n') else '')


def _ensure_instance(text: str, class_name: str, variable_name: str) -> str:
    var_classes = _variable_classes(text)
    if variable_name in var_classes or class_name in var_classes.values():
        return text
    lines = text.splitlines()
    insert_line = f"  const {variable_name} = new {class_name}(__page);"
    for idx, line in enumerate(lines):
        if re.match(r"\s*const\s+__page\s*=", line):
            lines.insert(idx + 1, insert_line)
            return '\n'.join(lines) + ('\n' if text.endswith('\n') else '')
    for idx, line in enumerate(lines):
        if re.match(r"\s*test\s*\(.*=>\s*\{\s*$", line):
            lines.insert(idx + 1, "  const __page = app.page || app;")
            lines.insert(idx + 2, insert_line)
            return '\n'.join(lines) + ('\n' if text.endswith('\n') else '')
    return text


def _owner_var_for_class(var_classes: Dict[str, str], class_name: str) -> str:
    for variable, existing_class in var_classes.items():
        if existing_class == class_name:
            return variable
    return _to_var_name(class_name)


def enforce_spec_method_ownership(spec_path: Path, framework_dir: Path) -> List[dict]:
    """Repair generated specs so each page-method call uses the page object that owns the method.

    This is a deterministic guard against LLM repair drift. Example: if
    DashboardPage defines clickCheckoutButton() and CheckoutPage does not, the spec must call
    dashboardPage.clickCheckoutButton(), never checkoutPage.clickCheckoutButton().
    """
    if not spec_path.exists():
        return []
    manifest = analyze_framework(framework_dir)
    owners_by_method = _public_method_owners(manifest)
    text = read_text(spec_path)
    original = text
    changes: List[dict] = []

    call_pattern = re.compile(r"\bawait\s+([A-Za-z_$][\w$]*)\.([A-Za-z_$][\w$]*)\s*\(")
    made_call_change = True
    while made_call_change:
        made_call_change = False
        var_classes = _variable_classes(text)
        classes_to_ensure: Dict[str, str] = {}

        def replace_call(match: re.Match[str]) -> str:
            nonlocal made_call_change
            variable = match.group(1)
            method_name = match.group(2)
            current_class = var_classes.get(variable, '')
            owner_classes = owners_by_method.get(method_name, [])
            if not owner_classes or current_class in owner_classes:
                return match.group(0)
            # Only auto-move calls when there is a single authoritative owner. If multiple page
            # classes expose the same method, leave the generated script unchanged.
            if len(owner_classes) != 1:
                return match.group(0)
            owner_class = owner_classes[0]
            owner_var = _owner_var_for_class(var_classes, owner_class)
            classes_to_ensure[owner_class] = owner_var
            made_call_change = True
            changes.append({
                'method_name': method_name,
                'from_variable': variable,
                'from_class': current_class,
                'to_variable': owner_var,
                'to_class': owner_class,
                'reason': 'method is defined on authoritative owner page class',
            })
            return f"await {owner_var}.{method_name}("

        text = call_pattern.sub(replace_call, text)
        for owner_class, owner_var in classes_to_ensure.items():
            text = _ensure_import(text, spec_path, framework_dir, manifest, owner_class)
            text = _ensure_instance(text, owner_class, owner_var)

    if text != original:
        write_text(spec_path, text if text.endswith('\n') else text + '\n')
    return changes


def validate_spec_method_ownership(spec_path: Path, framework_dir: Path) -> List[dict]:
    """Return unresolved page-method calls whose variable class does not own the called method."""
    manifest = analyze_framework(framework_dir)
    owners_by_method = _public_method_owners(manifest)
    text = read_text(spec_path) if spec_path.exists() else ''
    var_classes = _variable_classes(text)
    problems: List[dict] = []
    for match in re.finditer(r"\bawait\s+([A-Za-z_$][\w$]*)\.([A-Za-z_$][\w$]*)\s*\(", text):
        variable, method_name = match.group(1), match.group(2)
        owner_classes = owners_by_method.get(method_name, [])
        current_class = var_classes.get(variable, '')
        if owner_classes and current_class not in owner_classes:
            problems.append({
                'method_name': method_name,
                'variable': variable,
                'variable_class': current_class,
                'owner_classes': owner_classes,
            })
    return problems
