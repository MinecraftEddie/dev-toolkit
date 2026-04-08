---
name: context-guard
description: >
  Anti-hallucination guard that validates file paths, function names, imports, and class
  references against actual repo state before writing code. Use this skill at session start
  to snapshot the project, and before every file edit to validate references. Trigger when
  Claude references files, functions, or imports — especially in long sessions where context
  rot degrades accuracy. Also trigger on "check refs", "validate", "are you hallucinating",
  "refresh context", "snapshot", or when Claude seems confused about file state.
---

# Context Guard — Anti-Hallucination

## Session Start

Run this at the start of every coding session:

```bash
python $SKILL_DIR/scripts/context_snapshot.py --root . --output .context-snapshot.json
```

This snapshots: file tree, Python function/class signatures, import graph, git state.

## Before Writing Code That References Other Files

```bash
python $SKILL_DIR/scripts/validate_refs.py \
  --snapshot .context-snapshot.json \
  --check-files "src/module.py,src/other.py" \
  --check-functions "func_name,ClassName.method" \
  --check-imports "module_a,module_b"
```

## Interpret Results

- **VALID** — reference confirmed, proceed
- **STALE** — file changed since last read, RE-READ it before editing
- **MISSING** — reference does NOT exist, you are hallucinating, STOP
- **MOVED** — fuzzy match found at different path, use the correct one
- **EXTERNAL** — not a project module (stdlib/third-party), OK if intended

## Rules

1. Run snapshot at session start, every time
2. Before editing: validate all file/function/import refs
3. If MISSING: stop immediately, do not write code with phantom refs
4. If STALE: re-read the file before editing
5. When in doubt: RE-READ, never assume file state from memory
6. Re-snapshot after major refactors
