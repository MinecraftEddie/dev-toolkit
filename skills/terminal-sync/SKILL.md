---
name: terminal-sync
description: >
  Coordinates multiple parallel Claude Code sessions on the same codebase. Prevents
  conflicts and hallucination from concurrent edits with file-level locks, shared state,
  and change tracking. Use when running multiple terminals, parallel sessions, tmux panes,
  or when git shows unexpected changes. Trigger on "other terminal", "parallel session",
  "sync", "another Claude is working", "don't overwrite", or "multi-session".
---

# Terminal Sync — Multi-Session Coordination

## Register This Session (do this first)

```bash
python $SKILL_DIR/scripts/terminal_sync.py register --root . --session "main"
```

## Before Editing a File

```bash
python $SKILL_DIR/scripts/terminal_sync.py check --root . --file <path>
```

- **CLEAR** — safe to edit
- **MODIFIED_BY_OTHER** — another session changed this file, RE-READ first
- **LOCKED** — another session has a lock, wait or coordinate

## After Editing a File

```bash
python $SKILL_DIR/scripts/terminal_sync.py update --root . --file <path> --session "main" --action "<what you did>"
```

## Check Status

```bash
python $SKILL_DIR/scripts/terminal_sync.py status --root .
```

## Lock a File (optional, for critical sections)

```bash
python $SKILL_DIR/scripts/terminal_sync.py lock --root . --file <path> --session "main"
python $SKILL_DIR/scripts/terminal_sync.py unlock --root . --file <path> --session "main"
```

Locks auto-expire after 10 minutes.

## Rules

- Always check before editing shared files
- Always update after editing
- Never silently overwrite — if conflict detected, ask the user
