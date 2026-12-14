#!/usr/bin/env python3
"""Build a reproducible inventory of tracked files and Python symbols.

Run from any directory in the repository with the standard library. The tool
reads only `git ls-files` paths and does not inspect ignored environments or
local runtime data. It writes the machine-readable inventory when requested.
"""
from __future__ import annotations

import argparse
import ast
import csv
import subprocess
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def category(path: str) -> str:
    """Assign each tracked path to one mutually exclusive reporting group."""
    if path.endswith(".md") or path == "AGENTS.md":
        return "Markdown"
    if path.startswith("backend/tests/") or path.startswith("frontend/tests/") or path.endswith((".spec.ts", ".spec.tsx")) or "/test_" in path or path.endswith("_test.py"):
        return "Tests and fixtures"
    if path.startswith(("backend/app/", "frontend/src/")) or path in {"backend/container_app.py", "backend/kube_bootstrap.py"}:
        return "Application source"
    if path.endswith(".sh") or path.startswith("scripts/") or path in {"run_backend.sh", "run_frontend.sh", "rs_validate_app.sh"}:
        return "Shell and operator tooling"
    if path.startswith(("deploy/", "deployment/", ".github/workflows/")) or "Dockerfile" in path or path.startswith("compose"):
        return "Deployment and CI/CD"
    if path.endswith((".json", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".lock")) or path.startswith(".") or path == "Makefile":
        return "Configuration"
    return "Other"


def python_symbols(path: str) -> list[tuple[str, str, bool]]:
    """Return named Python classes/functions and whether they have docstrings."""
    if not path.endswith(".py"):
        return []
    try:
        tree = ast.parse((ROOT / path).read_text(encoding="utf-8"), filename=path)
    except (OSError, UnicodeError, SyntaxError):
        return []
    found: list[tuple[str, str, bool]] = []

    def walk(node: ast.AST, prefix: str = "") -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                name = f"{prefix}.{child.name}" if prefix else child.name
                kind = "class" if isinstance(child, ast.ClassDef) else "function"
                found.append((kind, name, ast.get_docstring(child, clean=False) is not None))
                walk(child, name if kind == "class" else prefix)
            else:
                walk(child, prefix)

    walk(tree)
    return found


def main() -> None:
    """Write CSV rows and print inventory totals for the current Git index."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="CSV output path, relative to repository root")
    args = parser.parse_args()
    paths = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).decode().split("\0")
    paths = sorted(p for p in paths if p)
    counts = Counter(category(path) for path in paths)
    print(f"Tracked files: {len(paths)}")
    for group, count in sorted(counts.items()):
        print(f"{group}: {count}")
    symbols = [(path, *symbol) for path in paths for symbol in python_symbols(path)]
    print(f"Python classes/functions/methods found structurally: {len(symbols)}")
    print(f"With docstrings: {sum(bool(row[3]) for row in symbols)}")
    if args.output:
        target = args.output if args.output.is_absolute() else ROOT / args.output
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle, lineterminator="\n")
            writer.writerow(["path", "category", "review_status", "documentation_updated", "existing_documentation_sufficient", "inline_documentation_applicable", "exclusion_reason", "canonical_document", "symbol_kind", "symbol", "has_docstring", "remaining_work"])
            for path in paths:
                # Keep one file-level row even when the file contains symbols;
                # symbol rows supplement it rather than replacing its status.
                writer.writerow([path, category(path), "inventory-only", "no", "unreviewed", "unknown", "", "", "", "", "", "semantic review pending"])
                for symbol_path, kind, name, documented in symbols:
                    if symbol_path != path:
                        continue
                    writer.writerow([path, category(path), "inventory-only", "no", "unreviewed", "yes", "", "", kind, name, str(documented).lower(), "semantic review pending"])
        print(f"Wrote {target.relative_to(ROOT) if target.is_relative_to(ROOT) else target}")


if __name__ == "__main__":
    main()
