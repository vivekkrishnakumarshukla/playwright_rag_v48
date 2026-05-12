from __future__ import annotations

from pathlib import Path
from typing import Dict, List

from enterprise_rag_playwright.framework.language import selected_source_extensions
from enterprise_rag_playwright.utils.files import iter_files

# Files/folders below are generated artifacts or dependency metadata. Indexing
# them can create huge chunks and poor retrieval context without improving reuse.
IGNORED_DIR_PARTS = {
    "node_modules",
    ".git",
    ".idea",
    ".vscode",
    "coverage",
    "dist",
    "build",
    ".next",
    "playwright-report",
    "test-results",
    "blob-report",
    ".auth",
    "__pycache__",
}

IGNORED_FILE_NAMES = {
    "package-lock.json",
    "pnpm-lock.yaml",
    "yarn.lock",
    "npm-shrinkwrap.json",
}


def _is_ignored(path: Path) -> bool:
    parts = set(path.parts)
    if parts.intersection(IGNORED_DIR_PARTS):
        return True
    if path.name.lower() in IGNORED_FILE_NAMES:
        return True
    return False


def categorize_file(path: Path) -> str:
    normalized = "/".join(path.parts).lower()
    if "/pages/" in normalized:
        return "page_methods"
    if "/pageobjects/" in normalized:
        return "page_locators"
    if "/tests/" in normalized:
        return "test"
    if "/testfixtures/" in normalized or "/fixtures/" in normalized:
        return "fixture"
    if "/utils/" in normalized:
        return "utility"
    if path.suffix.lower() in {".md", ".txt"}:
        return "document"
    return "code"


def scan_framework_files(framework_dir: Path) -> List[Dict[str, str]]:
    files: List[Dict[str, str]] = []
    allowed_exts = selected_source_extensions(framework_dir)
    for path in iter_files(framework_dir):
        if _is_ignored(path):
            continue
        if path.suffix.lower() in {'.js', '.ts', '.jsx', '.tsx'} and path.suffix.lower() not in allowed_exts:
            continue
        files.append({
            "file_path": str(path),
            "relative_path": str(path.relative_to(framework_dir)),
            "category": categorize_file(path),
        })
    return sorted(files, key=lambda item: item["relative_path"])
