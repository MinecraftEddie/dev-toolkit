#!/usr/bin/env python3
"""
validate_refs.py — Validate code references against a context snapshot.

Usage:
    python validate_refs.py --snapshot snapshot.json --check-functions "func_a,ClassB.method_c"
    python validate_refs.py --snapshot snapshot.json --check-imports "module_x,module_y"
    python validate_refs.py --snapshot snapshot.json --check-files "src/core.py,src/utils.py"
    python validate_refs.py --snapshot snapshot.json --check-all-from "src/new_file.py"
"""

import argparse
import json
import sys
from difflib import get_close_matches
from pathlib import Path


def load_snapshot(path: str) -> dict:
    return json.loads(Path(path).read_text())


def check_files(snapshot: dict, file_paths: list[str]) -> list[dict]:
    """Check if files exist in the snapshot."""
    known_paths = {f["path"] for f in snapshot["file_tree"]}
    results = []

    for fp in file_paths:
        fp = fp.strip()
        if not fp:
            continue

        if fp in known_paths:
            # Check staleness
            file_info = next(f for f in snapshot["file_tree"] if f["path"] == fp)
            modified_files = snapshot["git"]["uncommitted_changes"]["modified"]
            status = "STALE" if fp in modified_files else "VALID"
            results.append({
                "ref": fp,
                "status": status,
                "detail": f"Last modified: {file_info['modified']}" + (
                    " (has uncommitted changes)" if status == "STALE" else ""
                ),
            })
        else:
            # Fuzzy match
            close = get_close_matches(fp, known_paths, n=3, cutoff=0.5)
            if close:
                results.append({
                    "ref": fp,
                    "status": "MOVED",
                    "detail": f"Not found. Similar paths: {', '.join(close)}",
                })
            else:
                results.append({
                    "ref": fp,
                    "status": "MISSING",
                    "detail": "File does not exist in the project tree",
                })

    return results


def check_functions(snapshot: dict, func_names: list[str]) -> list[dict]:
    """Check if functions/methods exist in the snapshot signatures."""
    # Build lookup: name -> [(file, signature)]
    lookup: dict[str, list[tuple[str, dict]]] = {}
    for filepath, sigs in snapshot.get("python_signatures", {}).items():
        for sig in sigs:
            name = sig["name"]
            lookup.setdefault(name, []).append((filepath, sig))

            # Also index as Class.method
            if sig["type"] == "class":
                for method in sig.get("methods", []):
                    qualified = f"{name}.{method}"
                    lookup.setdefault(qualified, []).append((filepath, {
                        "type": "method",
                        "name": qualified,
                        "class": name,
                    }))

    results = []
    for func in func_names:
        func = func.strip()
        if not func:
            continue

        if func in lookup:
            locations = lookup[func]
            files = [loc[0] for loc in locations]
            modified = snapshot["git"]["uncommitted_changes"]["modified"]
            stale = any(f in modified for f in files)
            results.append({
                "ref": func,
                "status": "STALE" if stale else "VALID",
                "detail": f"Found in: {', '.join(files)}" + (
                    " (file has uncommitted changes)" if stale else ""
                ),
            })
        else:
            # Fuzzy match
            all_names = list(lookup.keys())
            close = get_close_matches(func, all_names, n=3, cutoff=0.5)
            if close:
                results.append({
                    "ref": func,
                    "status": "MOVED",
                    "detail": f"Not found. Similar: {', '.join(close)}",
                })
            else:
                results.append({
                    "ref": func,
                    "status": "MISSING",
                    "detail": "Function/method does not exist in any tracked Python file",
                })

    return results


def check_imports(snapshot: dict, import_names: list[str]) -> list[dict]:
    """Check if imports resolve to known modules in the project."""
    # Build set of importable module paths from file tree
    known_modules = set()
    for f in snapshot["file_tree"]:
        if f["extension"] == ".py":
            # Convert path to module notation
            module = f["path"].replace("/", ".").replace("\\", ".")
            if module.endswith(".py"):
                module = module[:-3]
            if module.endswith(".__init__"):
                module = module[:-9]
            known_modules.add(module)
            # Also add parent packages
            parts = module.split(".")
            for i in range(1, len(parts)):
                known_modules.add(".".join(parts[:i]))

    results = []
    for imp in import_names:
        imp = imp.strip()
        if not imp:
            continue

        # Check if it's a project-internal import
        if imp in known_modules or any(imp.startswith(m + ".") for m in known_modules):
            results.append({
                "ref": imp,
                "status": "VALID",
                "detail": "Resolves to a project module",
            })
        else:
            # Could be a stdlib or third-party import — that's fine
            close = get_close_matches(imp, known_modules, n=3, cutoff=0.5)
            if close:
                results.append({
                    "ref": imp,
                    "status": "MOVED",
                    "detail": f"Not a known project module. Similar: {', '.join(close)} (might be stdlib/third-party — check manually)",
                })
            else:
                results.append({
                    "ref": imp,
                    "status": "EXTERNAL",
                    "detail": "Not a project module (likely stdlib or third-party — OK if intended)",
                })

    return results


def print_results(results: list[dict], label: str):
    """Pretty-print validation results."""
    if not results:
        return

    print(f"\n{'='*60}")
    print(f"  {label}")
    print(f"{'='*60}")

    status_emoji = {
        "VALID": "✅",
        "STALE": "⚠️ ",
        "MISSING": "❌",
        "MOVED": "🔀",
        "EXTERNAL": "📦",
    }

    for r in results:
        emoji = status_emoji.get(r["status"], "❓")
        print(f"  {emoji} [{r['status']}] {r['ref']}")
        print(f"     {r['detail']}")

    # Summary
    statuses = [r["status"] for r in results]
    if "MISSING" in statuses:
        print(f"\n  🚨 HALLUCINATION RISK: {statuses.count('MISSING')} missing reference(s)")
    if "STALE" in statuses:
        print(f"  ⚠️  STALE CONTEXT: {statuses.count('STALE')} file(s) changed since last read")
    if all(s in ("VALID", "EXTERNAL") for s in statuses):
        print(f"\n  ✅ All references validated")


def main():
    parser = argparse.ArgumentParser(description="Validate code references against snapshot")
    parser.add_argument("--snapshot", required=True, help="Path to context_snapshot.json")
    parser.add_argument("--check-files", help="Comma-separated file paths to validate")
    parser.add_argument("--check-functions", help="Comma-separated function/method names")
    parser.add_argument("--check-imports", help="Comma-separated import names")
    parser.add_argument("--json", action="store_true", help="Output as JSON")
    args = parser.parse_args()

    snapshot = load_snapshot(args.snapshot)
    all_results = {}

    if args.check_files:
        results = check_files(snapshot, args.check_files.split(","))
        all_results["files"] = results
        if not args.json:
            print_results(results, "FILE VALIDATION")

    if args.check_functions:
        results = check_functions(snapshot, args.check_functions.split(","))
        all_results["functions"] = results
        if not args.json:
            print_results(results, "FUNCTION/METHOD VALIDATION")

    if args.check_imports:
        results = check_imports(snapshot, args.check_imports.split(","))
        all_results["imports"] = results
        if not args.json:
            print_results(results, "IMPORT VALIDATION")

    if args.json:
        print(json.dumps(all_results, indent=2))

    # Exit code: 1 if any MISSING found
    has_missing = any(
        r["status"] == "MISSING"
        for group in all_results.values()
        for r in group
    )
    sys.exit(1 if has_missing else 0)


if __name__ == "__main__":
    main()
