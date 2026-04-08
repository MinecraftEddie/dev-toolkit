#!/usr/bin/env python3
"""
context_snapshot.py — Capture full repo state for context loss detection.

Usage:
    python context_snapshot.py --root /path/to/project --output /tmp/context_snapshot.json
    python context_snapshot.py --root . --output snapshot.json --max-depth 5
"""

import argparse
import ast
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path


def get_file_tree(root: Path, max_depth: int = 6) -> list[dict]:
    """Walk the repo and capture file metadata."""
    IGNORE_DIRS = {
        ".git", "__pycache__", "node_modules", ".venv", "venv",
        ".mypy_cache", ".pytest_cache", ".tox", "dist", "build",
        ".eggs", "*.egg-info", ".ruff_cache",
    }
    TRACKED_EXTENSIONS = {
        ".py", ".js", ".ts", ".jsx", ".tsx", ".json", ".yaml", ".yml",
        ".toml", ".cfg", ".ini", ".md", ".sql", ".sh", ".env",
    }

    files = []
    root = root.resolve()

    for dirpath, dirnames, filenames in os.walk(root):
        # Prune ignored dirs
        dirnames[:] = [
            d for d in dirnames
            if d not in IGNORE_DIRS and not d.endswith(".egg-info")
        ]

        depth = len(Path(dirpath).relative_to(root).parts)
        if depth > max_depth:
            dirnames.clear()
            continue

        for fname in filenames:
            fpath = Path(dirpath) / fname
            if fpath.suffix not in TRACKED_EXTENSIONS:
                continue
            try:
                stat = fpath.stat()
                files.append({
                    "path": str(fpath.relative_to(root)),
                    "size_bytes": stat.st_size,
                    "modified": datetime.fromtimestamp(stat.st_mtime).isoformat(),
                    "extension": fpath.suffix,
                })
            except OSError:
                continue

    return files


def extract_python_signatures(filepath: Path) -> list[dict]:
    """Extract function/class/method signatures from a Python file."""
    try:
        source = filepath.read_text(encoding="utf-8", errors="replace")
        tree = ast.parse(source, filename=str(filepath))
    except (SyntaxError, UnicodeDecodeError):
        return []

    signatures = []

    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            args = []
            for arg in node.args.args:
                annotation = ""
                if arg.annotation:
                    try:
                        annotation = f": {ast.unparse(arg.annotation)}"
                    except Exception:
                        pass
                args.append(f"{arg.arg}{annotation}")

            signatures.append({
                "type": "function",
                "name": node.name,
                "args": args,
                "line": node.lineno,
                "decorators": [
                    ast.unparse(d) if hasattr(ast, "unparse") else ""
                    for d in node.decorator_list
                ],
            })

        elif isinstance(node, ast.ClassDef):
            bases = []
            for base in node.bases:
                try:
                    bases.append(ast.unparse(base))
                except Exception:
                    pass
            signatures.append({
                "type": "class",
                "name": node.name,
                "bases": bases,
                "line": node.lineno,
                "methods": [
                    n.name for n in node.body
                    if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)
                ],
            })

    return signatures


def extract_imports(filepath: Path) -> list[str]:
    """Extract all import statements from a Python file."""
    try:
        source = filepath.read_text(encoding="utf-8", errors="replace")
        tree = ast.parse(source, filename=str(filepath))
    except (SyntaxError, UnicodeDecodeError):
        return []

    imports = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.append(alias.name)
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            for alias in node.names:
                imports.append(f"{module}.{alias.name}")

    return imports


def get_git_state(root: Path) -> dict:
    """Capture recent git history and uncommitted changes."""
    def run_git(cmd: list[str]) -> str:
        try:
            result = subprocess.run(
                ["git", "-C", str(root)] + cmd,
                capture_output=True, text=True, timeout=10,
            )
            return result.stdout.strip() if result.returncode == 0 else ""
        except (subprocess.TimeoutExpired, FileNotFoundError):
            return ""

    # Recent commits
    log_output = run_git([
        "log", "--oneline", "--no-decorate", "-n", "10", "--format=%h|%s|%ai"
    ])
    commits = []
    for line in log_output.splitlines():
        parts = line.split("|", 2)
        if len(parts) == 3:
            commits.append({
                "hash": parts[0],
                "message": parts[1],
                "date": parts[2],
            })

    # Uncommitted changes
    diff_stat = run_git(["diff", "--stat", "--no-color"])
    staged_stat = run_git(["diff", "--staged", "--stat", "--no-color"])

    # Changed files
    changed_files = run_git(["diff", "--name-only"]).splitlines()
    staged_files = run_git(["diff", "--staged", "--name-only"]).splitlines()
    untracked = run_git(["ls-files", "--others", "--exclude-standard"]).splitlines()

    return {
        "recent_commits": commits,
        "uncommitted_changes": {
            "modified": changed_files,
            "staged": staged_files,
            "untracked": untracked[:20],  # cap at 20
            "diff_stat": diff_stat[:500] if diff_stat else None,
            "staged_stat": staged_stat[:500] if staged_stat else None,
        },
        "branch": run_git(["branch", "--show-current"]),
    }


def build_snapshot(root: Path, max_depth: int = 6) -> dict:
    """Build the full context snapshot."""
    root = root.resolve()

    # File tree
    file_tree = get_file_tree(root, max_depth)

    # Python signatures and imports
    signatures = {}
    import_graph = {}
    for f in file_tree:
        if f["extension"] == ".py":
            fpath = root / f["path"]
            sigs = extract_python_signatures(fpath)
            if sigs:
                signatures[f["path"]] = sigs
            imps = extract_imports(fpath)
            if imps:
                import_graph[f["path"]] = imps

    # Git state
    git_state = get_git_state(root)

    return {
        "timestamp": datetime.now().isoformat(),
        "root": str(root),
        "total_files": len(file_tree),
        "file_tree": file_tree,
        "python_signatures": signatures,
        "import_graph": import_graph,
        "git": git_state,
    }


def main():
    parser = argparse.ArgumentParser(description="Capture repo context snapshot")
    parser.add_argument("--root", required=True, help="Project root directory")
    parser.add_argument("--output", required=True, help="Output JSON path")
    parser.add_argument("--max-depth", type=int, default=6, help="Max directory depth")
    args = parser.parse_args()

    root = Path(args.root)
    if not root.is_dir():
        print(f"Error: {root} is not a directory", file=sys.stderr)
        sys.exit(1)

    snapshot = build_snapshot(root, args.max_depth)

    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(snapshot, indent=2))

    print(f"Snapshot saved: {output}")
    print(f"  Files tracked: {snapshot['total_files']}")
    print(f"  Python files with signatures: {len(snapshot['python_signatures'])}")
    print(f"  Git branch: {snapshot['git']['branch']}")
    print(f"  Uncommitted modified: {len(snapshot['git']['uncommitted_changes']['modified'])}")


if __name__ == "__main__":
    main()
