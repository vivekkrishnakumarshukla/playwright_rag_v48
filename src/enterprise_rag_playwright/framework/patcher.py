from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

from enterprise_rag_playwright.utils.files import read_text, write_text

PATCH_MARKER = "// === AI GENERATED PATCH ==="


def _find_block_end(text: str, start_index: int) -> int:
    depth = 0
    in_string = False
    quote = ""
    escape = False
    for idx in range(start_index, len(text)):
        char = text[idx]
        if in_string:
            if escape:
                escape = False
                continue
            if char == "\\":
                escape = True
                continue
            if char == quote:
                in_string = False
            continue
        if char in ("'", '"', '`'):
            in_string = True
            quote = char
            continue
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return idx
    return len(text) - 1


def _find_class_block(text: str) -> tuple[str, int, int, int] | None:
    match = re.search(r"class\s+([A-Za-z0-9_]+)\s*\{", text)
    if not match:
        return None
    class_name = match.group(1)
    open_index = match.end() - 1
    close_index = _find_block_end(text, open_index)
    return class_name, match.start(), open_index, close_index


def _insert_after_class_open(text: str, insertion: str) -> str:
    block = _find_class_block(text)
    if not block:
        return text
    _, _, open_index, _ = block
    return text[: open_index + 1] + "\n" + insertion + text[open_index + 1 :]


def _insert_before_class_end(text: str, insertion: str) -> str:
    block = _find_class_block(text)
    if not block:
        return text
    _, _, _, close_index = block
    return text[:close_index] + "\n" + insertion + "\n" + text[close_index:]


def _replace_member(text: str, member_pattern: str, replacement: str) -> str:
    pattern = re.compile(member_pattern, flags=re.MULTILINE | re.DOTALL)
    match = pattern.search(text)
    if not match:
        return _insert_before_class_end(text, replacement)
    brace_index = text.find("{", match.start(), match.end())
    if brace_index == -1:
        return text[: match.start()] + replacement + text[match.end() :]
    end = _find_block_end(text, brace_index)
    prefix = text[: match.start()].rstrip()
    suffix = text[end + 1 :]
    return prefix + "\n" + replacement + suffix


def _remove_member_by_name(text: str, name: str) -> str:
    pattern = re.compile(rf"\s*(?:private\s+|protected\s+)?{re.escape(name)}\s*\([^)]*\)\s*(?::\s*[^\{{]+)?\s*\{{", flags=re.MULTILINE)
    while True:
        match = pattern.search(text)
        if not match:
            return text
        brace_index = text.find("{", match.start(), match.end())
        if brace_index == -1:
            return text
        end = _find_block_end(text, brace_index)
        text = text[: match.start()].rstrip() + text[end + 1 :]


def _is_typescript(path: Path) -> bool:
    return path.suffix.lower() == ".ts"


def derive_locator_export_name(locator_file: Path) -> str:
    text = read_text(locator_file) if locator_file.exists() else ""
    match = re.search(r"(?:exports\.|export\s+const\s+)([A-Za-z_][A-Za-z0-9_]*)\s*=", text)
    if match:
        return match.group(1)
    stem = locator_file.stem
    return stem[:1].lower() + stem[1:] + "Locators"


def normalize_locator_file(locator_file: Path) -> Path:
    export_name = derive_locator_export_name(locator_file)
    is_ts = _is_typescript(locator_file)
    if not locator_file.exists():
        content = f"export const {export_name} = {{\n}};\n" if is_ts else f"exports.{export_name} = {{\n}};\n"
        write_text(locator_file, content)
        return locator_file

    text = read_text(locator_file)
    if re.search(r"(?:exports\.[A-Za-z_][A-Za-z0-9_]*|export\s+const\s+[A-Za-z_][A-Za-z0-9_]*)\s*=\s*\{", text):
        if not text.endswith("\n"):
            text += "\n"
        write_text(locator_file, text)
        return locator_file

    comments = [m.group(1).rstrip() for m in re.finditer(r"^\s*//\s?(.*)$", text, flags=re.MULTILINE)]
    assignments: list[str] = []
    for match in re.finditer(r"this\.([A-Za-z_][A-Za-z0-9_]*)\s*=\s*([\"'][^\"']+[\"'])\s*;?", text):
        assignments.append(f"  {match.group(1)}: {match.group(2)},")
    body_lines: list[str] = []
    body_lines.extend(assignments)
    for comment in comments:
        if comment:
            body_lines.append(f"  // {comment}")
    body = "\n".join(body_lines)
    if is_ts:
        content = f"export const {export_name} = {{\n{body}\n}};\n" if body else f"export const {export_name} = {{\n}};\n"
    else:
        content = f"exports.{export_name} = {{\n{body}\n}};\n" if body else f"exports.{export_name} = {{\n}};\n"
    write_text(locator_file, content)
    return locator_file


def ensure_locator_file(locator_file: Path) -> Path:
    return normalize_locator_file(locator_file)


def _module_path(from_file: Path, target_file: Path) -> str:
    module_path = os.path.relpath(target_file, start=from_file.parent).replace("\\", "/")
    if not module_path.startswith("."):
        module_path = "./" + module_path
    if module_path.endswith(".js") or module_path.endswith(".ts"):
        module_path = module_path[:-3]
    return module_path


def _constructor_source(is_ts: bool) -> str:
    return "  constructor(page: Page) {\n    this.page = page;\n  }" if is_ts else "  constructor(page) {\n    this.page = page;\n  }"


def _resolve_definition_source(is_ts: bool) -> str:
    if is_ts:
        return """  private _escapeRegex(value: string): string {
    return value.replace(/[.*+?^${}()|[\\]\\\\]/g, '\\\\$&');
  }

  private _matcher(value: any, exact?: boolean): any {
    if (value instanceof RegExp) return value;
    if (typeof value !== 'string') return value;
    return exact ? value : new RegExp(this._escapeRegex(value), 'i');
  }

  private _withFallback(primary: Locator, definition: any): Locator {
    if (definition?.fallback && typeof definition.fallback === 'string') {
      return primary.or(this.page.locator(definition.fallback)).first();
    }
    return primary.first();
  }

  private _resolveDefinition(definition: any): Locator {
    if (!definition) return this.page.locator('body');
    if (typeof definition === 'string') return this.page.locator(definition).first();
    if (definition.kind === 'selector') return this.page.locator(definition.value || definition.fallback || 'body').first();
    if (definition.kind === 'role') {
      const options: any = { ...(definition.options || {}) };
      if (definition.name) options.name = this._matcher(definition.name, definition.exact);
      return this._withFallback(this.page.getByRole(definition.role, options), definition);
    }
    if (definition.kind === 'label') return this._withFallback(this.page.getByLabel(this._matcher(definition.value, definition.exact)), definition);
    if (definition.kind === 'placeholder') return this._withFallback(this.page.getByPlaceholder(this._matcher(definition.value, definition.exact)), definition);
    if (definition.kind === 'text') return this._withFallback(this.page.getByText(this._matcher(definition.value, definition.exact)), definition);
    if (definition.kind === 'testid') return this.page.locator(definition.fallback || `[data-testid="${definition.value}"], [data-test="${definition.value}"], [data-qa="${definition.value}"]`).first();
    if (typeof definition?.value === 'string') return this.page.locator(definition.value).first();
    if (typeof definition?.fallback === 'string') return this.page.locator(definition.fallback).first();
    return this.page.locator('body');
  }"""
    return """  _escapeRegex(value) {
    return String(value).replace(/[.*+?^${}()|[\\]\\\\]/g, '\\\\$&');
  }

  _matcher(value, exact) {
    if (value instanceof RegExp) return value;
    if (typeof value !== 'string') return value;
    return exact ? value : new RegExp(this._escapeRegex(value), 'i');
  }

  _withFallback(primary, definition) {
    if (definition && definition.fallback && typeof definition.fallback === 'string') {
      return primary.or(this.page.locator(definition.fallback)).first();
    }
    return primary.first();
  }

  _resolveDefinition(definition) {
    if (!definition) return this.page.locator('body');
    if (typeof definition === 'string') return this.page.locator(definition).first();
    if (definition.kind === 'selector') return this.page.locator(definition.value || definition.fallback || 'body').first();
    if (definition.kind === 'role') {
      const options = { ...(definition.options || {}) };
      if (definition.name) options.name = this._matcher(definition.name, definition.exact);
      return this._withFallback(this.page.getByRole(definition.role, options), definition);
    }
    if (definition.kind === 'label') return this._withFallback(this.page.getByLabel(this._matcher(definition.value, definition.exact)), definition);
    if (definition.kind === 'placeholder') return this._withFallback(this.page.getByPlaceholder(this._matcher(definition.value, definition.exact)), definition);
    if (definition.kind === 'text') return this._withFallback(this.page.getByText(this._matcher(definition.value, definition.exact)), definition);
    if (definition.kind === 'testid') return this.page.locator(definition.fallback || `[data-testid="${definition.value}"], [data-test="${definition.value}"], [data-qa="${definition.value}"]`).first();
    if (definition && typeof definition.value === 'string') return this.page.locator(definition.value).first();
    if (definition && typeof definition.fallback === 'string') return this.page.locator(definition.fallback).first();
    return this.page.locator('body');
  }"""


def _resolve_by_key_source(is_ts: bool, locator_export: str) -> str:
    if is_ts:
        return f"""  protected _resolveByKey(key: string): Locator {{
    return this._resolveDefinition(({locator_export} as Record<string, any>)[key]);
  }}"""
    return f"""  _resolveByKey(key) {{
    return this._resolveDefinition({locator_export}[key]);
  }}"""


def _template_page_file(page_file: Path, locator_file: Path) -> str:
    class_name = page_file.stem
    locator_export = derive_locator_export_name(locator_file)
    module_path = _module_path(page_file, locator_file)
    base_module_path = _module_path(page_file, page_file.parent / f'BasePage{page_file.suffix}')
    if _is_typescript(page_file):
        return f"""import {{ expect, type Locator, type Page }} from '@playwright/test';
import {{ BasePage }} from '{base_module_path}';
import {{ {locator_export} }} from '{module_path}';

export class {class_name} {{
  private page: Page;
  private base: BasePage;

  constructor(page: Page) {{
    this.page = page;
    this.base = new BasePage(page);
  }}

{_resolve_definition_source(True)}

{_resolve_by_key_source(True, locator_export)}

  protected _selectorByKey(key: string): string {{
    const definition = ({locator_export} as Record<string, any>)[key];
    if (typeof definition === 'string') return definition;
    if (typeof definition?.value === 'string') return definition.value;
    if (typeof definition?.fallback === 'string') return definition.fallback;
    return 'body';
  }}
}}
"""
    return f"""const {{ expect }} = require('@playwright/test');
const {{ BasePage }} = require('{base_module_path}');
const {{ {locator_export} }} = require('{module_path}');

class {class_name} {{
  constructor(page) {{
    this.page = page;
    this.base = new BasePage(page);
  }}

{_resolve_definition_source(False)}

{_resolve_by_key_source(False, locator_export)}

  _selectorByKey(key) {{
    const definition = {locator_export}[key];
    if (typeof definition === 'string') return definition;
    if (definition && typeof definition.value === 'string') return definition.value;
    if (definition && typeof definition.fallback === 'string') return definition.fallback;
    return 'body';
  }}
}}

module.exports = {class_name};
module.exports.{class_name} = {class_name};
"""


def ensure_page_file(page_file: Path, locator_file: Path) -> Path:
    ensure_locator_file(locator_file)
    if page_file.exists():
        try:
            from enterprise_rag_playwright.framework.page_integrity import enforce_single_page_class
            enforce_single_page_class(page_file)
        except Exception:
            pass
    if not page_file.exists():
        write_text(page_file, _template_page_file(page_file, locator_file))
        return page_file

    text = read_text(page_file)
    block = _find_class_block(text)
    if not block:
        write_text(page_file, _template_page_file(page_file, locator_file))
        return page_file

    locator_export = derive_locator_export_name(locator_file)
    module_path = _module_path(page_file, locator_file)
    is_ts = _is_typescript(page_file)
    if is_ts:
        expect_import = "import { expect, type Locator, type Page } from '@playwright/test';"
        base_import = f"import {{ BasePage }} from '{_module_path(page_file, page_file.parent / f'BasePage{page_file.suffix}')}';"
        locator_import = f"import {{ {locator_export} }} from '{module_path}';"
        import_lines = [line for line in text.splitlines() if line.startswith("import ")]
        body_lines = [line for line in text.splitlines() if not line.startswith("import ")]
    else:
        expect_import = "const { expect } = require('@playwright/test');"
        base_import = f"const {{ BasePage }} = require('{_module_path(page_file, page_file.parent / f'BasePage{page_file.suffix}')}');"
        locator_import = f"const {{ {locator_export} }} = require('{module_path}');"
        import_lines = [line for line in text.splitlines() if line.startswith("const ")]
        body_lines = [line for line in text.splitlines() if not line.startswith("const ")]
    new_imports: list[str] = []
    if expect_import not in import_lines:
        new_imports.append(expect_import)
    new_imports.extend(import_lines)
    if base_import not in new_imports:
        new_imports.append(base_import)
    if locator_import not in new_imports:
        new_imports.append(locator_import)
    text = "\n".join(new_imports + body_lines)
    if not text.endswith("\n"):
        text += "\n"

    block = _find_class_block(text)
    if not block:
        write_text(page_file, _template_page_file(page_file, locator_file))
        return page_file
    class_name, _, open_index, close_index = block
    expected_class_name = page_file.stem
    if class_name != expected_class_name:
        write_text(page_file, _template_page_file(page_file, locator_file))
        return page_file
    class_body = text[open_index + 1 : close_index]

    if is_ts and "private page: Page;" not in class_body and "constructor(private page: Page)" not in class_body:
        text = _insert_after_class_open(text, "  private page: Page;\n  private base: BasePage;\n")
    elif not is_ts and "this.base = new BasePage(page);" not in class_body:
        pass

    constructor_src = "  constructor(page: Page) {\n    this.page = page;\n    this.base = new BasePage(page);\n  }" if is_ts else "  constructor(page) {\n    this.page = page;\n    this.base = new BasePage(page);\n  }"
    text = _replace_member(text, r"\s*constructor\s*\([^)]*\)\s*\{.*?\n\s*\}", constructor_src)
    if "constructor(" not in text:
        text = _insert_after_class_open(text, constructor_src + "\n")

    for helper_name in ("_escapeRegex", "_matcher", "_withFallback"):
        text = _remove_member_by_name(text, helper_name)
    text = _replace_member(text, r"\s*(?:private\s+)?_resolveDefinition\s*\([^)]*\)\s*(?::\s*[^\{]+)?\s*\{.*?\n\s*\}", _resolve_definition_source(is_ts))
    text = _replace_member(text, r"\s*(?:protected\s+)?_resolveByKey\s*\([^)]*\)\s*(?::\s*[^\{]+)?\s*\{.*?\n\s*\}", _resolve_by_key_source(is_ts, locator_export))
    selector_src = f"""  protected _selectorByKey(key: string): string {{
    const definition = ({locator_export} as Record<string, any>)[key];
    if (typeof definition === 'string') return definition;
    if (typeof definition?.value === 'string') return definition.value;
    if (typeof definition?.fallback === 'string') return definition.fallback;
    return 'body';
  }}""" if is_ts else f"""  _selectorByKey(key) {{
    const definition = {locator_export}[key];
    if (typeof definition === 'string') return definition;
    if (definition && typeof definition.value === 'string') return definition.value;
    if (definition && typeof definition.fallback === 'string') return definition.fallback;
    return 'body';
  }}"""
    text = _replace_member(text, r"\s*(?:protected\s+)?_selectorByKey\s*\([^)]*\)\s*(?::\s*[^\{]+)?\s*\{.*?\n\s*\}", selector_src)


    if is_ts and f"export class {class_name}" not in text:
        text = re.sub(rf"class\s+{re.escape(class_name)}", f"export class {class_name}", text, count=1)
    if not is_ts and "module.exports" not in text:
        text = text.rstrip() + f"\n\nmodule.exports = {class_name};\nmodule.exports.{class_name} = {class_name};\n"
    if not text.endswith("\n"):
        text += "\n"
    write_text(page_file, text)
    try:
        from enterprise_rag_playwright.framework.page_integrity import enforce_single_page_class
        enforce_single_page_class(page_file)
    except Exception:
        pass
    return page_file


def _js_literal(value: Any) -> str:
    if isinstance(value, str):
        escaped = value.replace("\\", "\\\\").replace("'", "\\'")
        return f"'{escaped}'"
    return json.dumps(value, ensure_ascii=False)


def _needs_property_comma(prefix: str) -> bool:
    meaningful = [line.strip() for line in prefix.splitlines() if line.strip() and not line.strip().startswith('//')]
    if not meaningful:
        return False
    last = meaningful[-1]
    if last.endswith('{') or last.endswith(','):
        return False
    return ':' in last


def upsert_locator(locator_file: Path, key: str, value: Any, comment: str = "") -> None:
    ensure_locator_file(locator_file)
    text = read_text(locator_file)
    pattern = re.compile(rf"(^\s*{re.escape(key)}\s*:\s*.*?,?$)", flags=re.MULTILINE)
    line = f"  {key}: {_js_literal(value)},"
    block = line if not comment else f"  // {comment}\n{line}"
    if pattern.search(text):
        text = pattern.sub(line, text)
        write_text(locator_file, text if text.endswith("\n") else text + "\n")
        return
    close_index = text.rfind("}")
    prefix = text[:close_index].rstrip() if close_index != -1 else text.rstrip()
    suffix = text[close_index:] if close_index != -1 else "\n};\n"
    if _needs_property_comma(prefix):
        prefix += ","
    updated = prefix + "\n" + block + "\n" + suffix.lstrip()
    write_text(locator_file, updated if updated.endswith("\n") else updated + "\n")


def append_locator(locator_file: Path, key: str, value: Any, comment: str = "") -> None:
    ensure_locator_file(locator_file)
    text = read_text(locator_file)
    if re.search(rf"\b{re.escape(key)}\b\s*:", text):
        return
    upsert_locator(locator_file, key, value, comment=comment)


def ensure_locator_import(page_file: Path, locator_file: Path) -> str:
    ensure_page_file(page_file, locator_file)
    export_name = derive_locator_export_name(locator_file)
    module_path = _module_path(page_file, locator_file)
    is_ts = _is_typescript(page_file)
    import_line = f"import {{ {export_name} }} from '{module_path}';" if is_ts else f"const {{ {export_name} }} = require('{module_path}');"
    text = read_text(page_file)
    if import_line not in text:
        lines = text.splitlines()
        insert_at = 0
        prefix = "import " if is_ts else "const "
        while insert_at < len(lines) and lines[insert_at].startswith(prefix):
            insert_at += 1
        lines.insert(insert_at, import_line)
        write_text(page_file, "\n".join(lines) + "\n")
    return export_name


def ensure_expect_import(page_file: Path) -> None:
    text = read_text(page_file)
    required = "import { expect, type Locator, type Page } from '@playwright/test';" if _is_typescript(page_file) else "const { expect } = require('@playwright/test');"
    if required in text:
        return
    write_text(page_file, required + "\n" + text)


def append_method(page_file: Path, method_name: str, params: list[str], method_body: str) -> None:
    text = read_text(page_file)
    if re.search(rf"\b{re.escape(method_name)}\s*\(", text):
        return
    typed_params = params if not _is_typescript(page_file) else [f"{p}: string" if ":" not in p else p for p in params]
    insertion = f"  {PATCH_MARKER}\n  async {method_name}({', '.join(typed_params)}) {method_body}\n"
    updated = _insert_before_class_end(text, insertion)
    write_text(page_file, updated if updated.endswith("\n") else updated + "\n")


def replace_method_body(page_file: Path, method_name: str, method_body: str) -> None:
    text = read_text(page_file)
    pattern = re.compile(rf"(?P<head>(?:async\s+)?{re.escape(method_name)}\s*\([^)]*\)\s*(?::\s*[^\{{]+)?\s*)\{{", flags=re.MULTILINE)
    match = pattern.search(text)
    if not match:
        append_method(page_file, method_name, [], method_body)
        return
    start = match.end() - 1
    end = _find_block_end(text, start)
    replacement = match.group("head") + method_body
    updated = text[: match.start()] + replacement + text[end + 1 :]
    write_text(page_file, updated if updated.endswith("\n") else updated + "\n")
