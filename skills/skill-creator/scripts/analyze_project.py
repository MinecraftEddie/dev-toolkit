#!/usr/bin/env python3
"""
analyze_project.py — Scan a codebase and extract patterns for skill generation.

Usage:
    python analyze_project.py --root /path/to/project --output analysis.json
    python analyze_project.py --root . --output analysis.json --verbose
"""

import argparse
import ast
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path


IGNORE_DIRS = {
    ".git", "__pycache__", "node_modules", ".venv", "venv",
    ".mypy_cache", ".pytest_cache", ".tox", "dist", "build",
    ".eggs", ".ruff_cache",
}


def scan_tree(root: Path, max_depth: int = 6) -> dict:
    """Scan directory structure and categorize files."""
    files_by_type: dict[str, list[str]] = {}
    dir_structure: list[str] = []

    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in IGNORE_DIRS]
        rel = Path(dirpath).relative_to(root)
        depth = len(rel.parts)
        if depth > max_depth:
            dirnames.clear()
            continue

        if depth <= 3:
            dir_structure.append(str(rel) if str(rel) != "." else "/")

        for fname in filenames:
            ext = Path(fname).suffix
            if ext:
                files_by_type.setdefault(ext, []).append(
                    str((Path(dirpath) / fname).relative_to(root))
                )

    return {
        "dir_structure": dir_structure,
        "files_by_type": {k: v for k, v in sorted(files_by_type.items())},
        "file_counts": {k: len(v) for k, v in sorted(files_by_type.items())},
    }


def analyze_python_patterns(root: Path, py_files: list[str]) -> dict:
    """Analyze Python-specific patterns."""
    patterns = {
        "naming": {"snake_case_funcs": 0, "CamelCase_classes": 0, "UPPER_CONSTANTS": 0},
        "imports": {"style": Counter(), "top_packages": Counter()},
        "decorators": Counter(),
        "base_classes": Counter(),
        "type_hints_usage": 0,
        "total_functions": 0,
        "total_classes": 0,
        "docstring_ratio": {"with": 0, "without": 0},
        "error_handling": {"try_except_blocks": 0, "custom_exceptions": []},
        "test_patterns": {
            "framework": None,
            "fixtures": [],
            "assertion_style": Counter(),
            "test_file_count": 0,
        },
    }

    for pyf in py_files[:100]:  # Cap at 100 files
        fpath = root / pyf
        try:
            source = fpath.read_text(encoding="utf-8", errors="replace")
            tree = ast.parse(source)
        except (SyntaxError, UnicodeDecodeError):
            continue

        is_test = "test" in pyf.lower()
        if is_test:
            patterns["test_patterns"]["test_file_count"] += 1

        for node in ast.walk(tree):
            # Imports
            if isinstance(node, ast.Import):
                for alias in node.names:
                    pkg = alias.name.split(".")[0]
                    patterns["imports"]["top_packages"][pkg] += 1
                    patterns["imports"]["style"]["import x"] += 1
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    pkg = node.module.split(".")[0]
                    patterns["imports"]["top_packages"][pkg] += 1
                patterns["imports"]["style"]["from x import y"] += 1

                # Detect test framework
                if node.module and "pytest" in node.module:
                    patterns["test_patterns"]["framework"] = "pytest"
                elif node.module and "unittest" in node.module:
                    patterns["test_patterns"]["framework"] = "unittest"

            # Functions
            elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                patterns["total_functions"] += 1
                if node.returns or any(a.annotation for a in node.args.args):
                    patterns["type_hints_usage"] += 1
                if (node.body and isinstance(node.body[0], ast.Expr)
                        and isinstance(node.body[0].value, ast.Constant)
                        and isinstance(node.body[0].value.value, str)):
                    patterns["docstring_ratio"]["with"] += 1
                else:
                    patterns["docstring_ratio"]["without"] += 1

                # Decorators
                for dec in node.decorator_list:
                    try:
                        patterns["decorators"][ast.unparse(dec)] += 1
                    except Exception:
                        pass

                # Test assertions
                if is_test:
                    for child in ast.walk(node):
                        if isinstance(child, ast.Assert):
                            patterns["test_patterns"]["assertion_style"]["assert"] += 1
                        elif (isinstance(child, ast.Call)
                              and isinstance(child.func, ast.Attribute)
                              and child.func.attr.startswith("assert")):
                            patterns["test_patterns"]["assertion_style"][
                                child.func.attr
                            ] += 1

            # Classes
            elif isinstance(node, ast.ClassDef):
                patterns["total_classes"] += 1
                for base in node.bases:
                    try:
                        patterns["base_classes"][ast.unparse(base)] += 1
                    except Exception:
                        pass
                # Custom exceptions
                base_names = []
                for base in node.bases:
                    try:
                        base_names.append(ast.unparse(base))
                    except Exception:
                        pass
                if any("Exception" in b or "Error" in b for b in base_names):
                    patterns["error_handling"]["custom_exceptions"].append(node.name)

            # Try/except
            elif isinstance(node, ast.Try):
                patterns["error_handling"]["try_except_blocks"] += 1

    # Convert Counters to dicts for JSON
    patterns["imports"]["style"] = dict(patterns["imports"]["style"])
    patterns["imports"]["top_packages"] = dict(
        patterns["imports"]["top_packages"].most_common(20)
    )
    patterns["decorators"] = dict(Counter(patterns["decorators"]).most_common(15))
    patterns["base_classes"] = dict(Counter(patterns["base_classes"]).most_common(15))
    patterns["test_patterns"]["assertion_style"] = dict(
        patterns["test_patterns"]["assertion_style"]
    )

    return patterns


def detect_config_files(root: Path) -> dict:
    """Find and summarize configuration files."""
    config_files = {}
    targets = [
        "CLAUDE.md", "README.md", "pyproject.toml", "setup.cfg", "setup.py",
        "Makefile", "Dockerfile", "docker-compose.yml", "docker-compose.yaml",
        ".pre-commit-config.yaml", ".github/workflows", "Procfile",
        "requirements.txt", "requirements-dev.txt", ".env.example",
        "pytest.ini", "conftest.py", "tox.ini", ".flake8", "ruff.toml",
    ]

    for target in targets:
        path = root / target
        if path.exists():
            if path.is_file():
                try:
                    content = path.read_text(encoding="utf-8", errors="replace")
                    config_files[target] = {
                        "exists": True,
                        "size": len(content),
                        "preview": content[:500],
                    }
                except Exception:
                    config_files[target] = {"exists": True, "readable": False}
            elif path.is_dir():
                children = [f.name for f in path.iterdir() if f.is_file()]
                config_files[target] = {
                    "exists": True,
                    "type": "directory",
                    "files": children[:10],
                }

    return config_files


def detect_architecture_patterns(root: Path, tree_info: dict) -> list[str]:
    """Identify high-level architecture patterns."""
    patterns = []
    dirs = set(tree_info["dir_structure"])
    file_counts = tree_info["file_counts"]

    # Multi-agent
    agent_signals = [d for d in dirs if "agent" in d.lower()]
    if agent_signals:
        patterns.append(f"Multi-agent architecture: {', '.join(agent_signals)}")

    # Core/utils split
    if any("core" in d.lower() for d in dirs):
        patterns.append("Core module separation")
    if any("utils" in d.lower() or "helpers" in d.lower() for d in dirs):
        patterns.append("Utility/helper module pattern")

    # Pipeline
    if any("pipeline" in d.lower() for d in dirs):
        patterns.append("Pipeline architecture")

    # CLI
    if (root / "main.py").exists() or (root / "cli.py").exists():
        patterns.append("CLI entry point")

    # Tests
    test_dirs = [d for d in dirs if "test" in d.lower()]
    if test_dirs:
        patterns.append(f"Test suite: {', '.join(test_dirs)}")

    # Config-heavy
    config_count = sum(1 for f in os.listdir(root)
                       if (root / f).is_file() and f.startswith("."))
    if config_count > 5:
        patterns.append("Config-heavy project (many dotfiles)")

    # Data storage
    if file_counts.get(".db", 0) or file_counts.get(".sqlite", 0):
        patterns.append("SQLite database storage")
    if file_counts.get(".jsonl", 0):
        patterns.append("JSONL logging/data pattern")

    return patterns


def detect_workflow_patterns(root: Path, config_files: dict) -> list[str]:
    """Detect workflow/process patterns from configs."""
    workflows = []

    # CLAUDE.md
    if "CLAUDE.md" in config_files:
        preview = config_files["CLAUDE.md"].get("preview", "")
        if "sprint" in preview.lower():
            workflows.append("Sprint-based development workflow")
        if "review" in preview.lower() or "P0" in preview or "P1" in preview:
            workflows.append("Code review protocol (priority-tiered)")
        if "circuit" in preview.lower() or "safety" in preview.lower():
            workflows.append("Safety/circuit-breaker patterns")

    # Makefile
    if "Makefile" in config_files:
        preview = config_files["Makefile"].get("preview", "")
        targets = re.findall(r"^([a-zA-Z_-]+):", preview, re.MULTILINE)
        if targets:
            workflows.append(f"Makefile targets: {', '.join(targets[:10])}")

    # CI/CD
    if ".github/workflows" in config_files:
        files = config_files[".github/workflows"].get("files", [])
        workflows.append(f"GitHub Actions CI/CD: {', '.join(files)}")

    # Docker
    if "Dockerfile" in config_files:
        workflows.append("Docker containerization")

    return workflows


def build_analysis(root: Path) -> dict:
    """Full project analysis."""
    root = root.resolve()

    tree = scan_tree(root)
    config = detect_config_files(root)
    architecture = detect_architecture_patterns(root, tree)
    workflows = detect_workflow_patterns(root, config)

    py_files = tree["files_by_type"].get(".py", [])
    python_patterns = analyze_python_patterns(root, py_files) if py_files else None

    # Skill candidates
    candidates = []
    if architecture:
        candidates.append({
            "type": "Architecture Skill",
            "reason": f"Detected patterns: {', '.join(architecture[:3])}",
        })
    if python_patterns and python_patterns["test_patterns"]["test_file_count"] > 5:
        candidates.append({
            "type": "Testing Skill",
            "reason": f"{python_patterns['test_patterns']['test_file_count']} test files, "
                      f"framework: {python_patterns['test_patterns']['framework']}",
        })
    if "CLAUDE.md" in config:
        candidates.append({
            "type": "Code Review / Process Skill",
            "reason": "CLAUDE.md found with project-specific rules",
        })
    if workflows:
        candidates.append({
            "type": "Workflow Skill",
            "reason": f"Detected: {', '.join(workflows[:3])}",
        })

    return {
        "project_root": str(root),
        "project_name": root.name,
        "tree_summary": {
            "directories": tree["dir_structure"],
            "file_counts": tree["file_counts"],
            "total_files": sum(tree["file_counts"].values()),
        },
        "config_files": {k: {"exists": True, "size": v.get("size")}
                         for k, v in config.items()},
        "config_previews": config,
        "architecture_patterns": architecture,
        "workflow_patterns": workflows,
        "python_patterns": python_patterns,
        "skill_candidates": candidates,
    }


def main():
    parser = argparse.ArgumentParser(description="Analyze project for skill extraction")
    parser.add_argument("--root", required=True, help="Project root directory")
    parser.add_argument("--output", required=True, help="Output JSON path")
    parser.add_argument("--verbose", action="store_true", help="Print summary")
    args = parser.parse_args()

    root = Path(args.root)
    if not root.is_dir():
        print(f"Error: {root} is not a directory", file=sys.stderr)
        sys.exit(1)

    analysis = build_analysis(root)

    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(analysis, indent=2, default=str))

    if args.verbose or True:  # Always print summary
        print(f"\n{'='*60}")
        print(f"  Project Analysis: {analysis['project_name']}")
        print(f"{'='*60}")
        print(f"  Total files: {analysis['tree_summary']['total_files']}")
        print(f"  Config files: {len(analysis['config_files'])}")
        print(f"  Architecture patterns: {len(analysis['architecture_patterns'])}")
        for p in analysis["architecture_patterns"]:
            print(f"    • {p}")
        print(f"  Workflow patterns: {len(analysis['workflow_patterns'])}")
        for w in analysis["workflow_patterns"]:
            print(f"    • {w}")
        print(f"\n  Skill Candidates:")
        for c in analysis["skill_candidates"]:
            print(f"    🎯 {c['type']}: {c['reason']}")
        print(f"\n  Full analysis saved to: {output}")


if __name__ == "__main__":
    main()
