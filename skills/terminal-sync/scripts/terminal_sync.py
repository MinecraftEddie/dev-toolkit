#!/usr/bin/env python3
"""
terminal_sync.py — Coordinate multiple terminal/Claude Code sessions on the same codebase.

Usage:
    python terminal_sync.py register --root . --session-name "main"
    python terminal_sync.py check    --root . --file src/core.py
    python terminal_sync.py update   --root . --file src/core.py --session "main" --action "refactored X"
    python terminal_sync.py lock     --root . --file src/core.py --session "main"
    python terminal_sync.py unlock   --root . --file src/core.py --session "main"
    python terminal_sync.py status   --root .
"""

import argparse
import hashlib
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

SYNC_DIR = ".terminal-sync"
STATE_FILE = "state.json"
LOG_FILE = "session_log.jsonl"
LOCK_EXPIRY_MINUTES = 10


def get_sync_dir(root: Path) -> Path:
    return root / SYNC_DIR


def load_state(root: Path) -> dict:
    state_path = get_sync_dir(root) / STATE_FILE
    if state_path.exists():
        return json.loads(state_path.read_text())
    return {
        "project": root.resolve().name,
        "sessions": {},
        "file_states": {},
        "locks": {},
    }


def save_state(root: Path, state: dict):
    sync_dir = get_sync_dir(root)
    sync_dir.mkdir(parents=True, exist_ok=True)
    (sync_dir / STATE_FILE).write_text(json.dumps(state, indent=2, default=str))


def append_log(root: Path, entry: dict):
    sync_dir = get_sync_dir(root)
    sync_dir.mkdir(parents=True, exist_ok=True)
    entry["timestamp"] = datetime.now().isoformat()
    with open(sync_dir / LOG_FILE, "a") as f:
        f.write(json.dumps(entry) + "\n")


def file_hash(filepath: Path) -> str | None:
    if not filepath.exists():
        return None
    content = filepath.read_bytes()
    return hashlib.md5(content).hexdigest()[:12]


def is_lock_expired(lock_info: dict) -> bool:
    expires = datetime.fromisoformat(lock_info["expires"])
    return datetime.now() > expires


def clean_expired_locks(state: dict) -> int:
    expired = [
        f for f, lock in state["locks"].items()
        if is_lock_expired(lock)
    ]
    for f in expired:
        del state["locks"][f]
    return len(expired)


def clean_stale_sessions(state: dict, timeout_minutes: int = 60) -> int:
    cutoff = datetime.now() - timedelta(minutes=timeout_minutes)
    stale = [
        name for name, info in state["sessions"].items()
        if datetime.fromisoformat(info["last_active"]) < cutoff
    ]
    for name in stale:
        del state["sessions"][name]
    return len(stale)


# ── Commands ─────────────────────────────────────────────

def cmd_register(root: Path, session_name: str):
    state = load_state(root)
    now = datetime.now().isoformat()

    state["sessions"][session_name] = {
        "started": now,
        "last_active": now,
        "files_touched": [],
    }

    clean_expired_locks(state)
    clean_stale_sessions(state)
    save_state(root, state)

    append_log(root, {
        "action": "register",
        "session": session_name,
    })

    active = len(state["sessions"])
    print(f"✅ Session '{session_name}' registered")
    print(f"   Active sessions: {active}")
    if active > 1:
        others = [n for n in state["sessions"] if n != session_name]
        print(f"   Other sessions: {', '.join(others)}")
        print(f"   ⚠️  Multiple sessions active — check before editing shared files")


def cmd_check(root: Path, filepath: str):
    state = load_state(root)
    clean_expired_locks(state)

    # Check lock
    if filepath in state["locks"]:
        lock = state["locks"][filepath]
        if not is_lock_expired(lock):
            print(f"🔒 LOCKED by session '{lock['session']}' (expires {lock['expires']})")
            sys.exit(2)

    # Check file state
    if filepath in state["file_states"]:
        fs = state["file_states"][filepath]
        current_hash = file_hash(root / filepath)

        if current_hash and fs.get("hash") and current_hash != fs["hash"]:
            print(f"⚠️  MODIFIED_BY_OTHER — File changed since last sync")
            print(f"   Last modified by: {fs['last_modified_by']}")
            print(f"   Action: {fs.get('action', 'unknown')}")
            print(f"   At: {fs['last_modified_at']}")
            print(f"   Recommendation: RE-READ this file before editing")
            sys.exit(1)
        elif current_hash != fs.get("hash"):
            print(f"⚠️  MODIFIED_EXTERNALLY — File hash mismatch (edited outside tracked sessions)")
            print(f"   Recommendation: RE-READ this file")
            sys.exit(1)
        else:
            print(f"✅ CLEAR — File state matches last sync")
            print(f"   Last touched by: {fs['last_modified_by']} at {fs['last_modified_at']}")
    else:
        print(f"✅ CLEAR — File not tracked yet (first edit)")

    sys.exit(0)


def cmd_update(root: Path, filepath: str, session: str, action: str):
    state = load_state(root)
    now = datetime.now().isoformat()
    current_hash = file_hash(root / filepath)

    state["file_states"][filepath] = {
        "last_modified_by": session,
        "last_modified_at": now,
        "action": action,
        "hash": current_hash,
    }

    # Update session info
    if session in state["sessions"]:
        state["sessions"][session]["last_active"] = now
        touched = state["sessions"][session].setdefault("files_touched", [])
        if filepath not in touched:
            touched.append(filepath)

    # Release lock if held by this session
    if filepath in state["locks"] and state["locks"][filepath]["session"] == session:
        del state["locks"][filepath]

    save_state(root, state)
    append_log(root, {
        "action": "update",
        "session": session,
        "file": filepath,
        "description": action,
        "hash": current_hash,
    })

    print(f"✅ State updated: {filepath}")
    print(f"   Session: {session}")
    print(f"   Action: {action}")
    print(f"   Hash: {current_hash}")


def cmd_lock(root: Path, filepath: str, session: str):
    state = load_state(root)
    clean_expired_locks(state)

    if filepath in state["locks"]:
        existing = state["locks"][filepath]
        if existing["session"] != session and not is_lock_expired(existing):
            print(f"❌ ALREADY LOCKED by session '{existing['session']}'")
            print(f"   Expires: {existing['expires']}")
            sys.exit(1)

    now = datetime.now()
    state["locks"][filepath] = {
        "session": session,
        "acquired": now.isoformat(),
        "expires": (now + timedelta(minutes=LOCK_EXPIRY_MINUTES)).isoformat(),
    }

    save_state(root, state)
    append_log(root, {
        "action": "lock",
        "session": session,
        "file": filepath,
    })

    print(f"🔒 Locked: {filepath}")
    print(f"   Session: {session}")
    print(f"   Expires in: {LOCK_EXPIRY_MINUTES} minutes")


def cmd_unlock(root: Path, filepath: str, session: str):
    state = load_state(root)

    if filepath in state["locks"]:
        if state["locks"][filepath]["session"] == session:
            del state["locks"][filepath]
            save_state(root, state)
            append_log(root, {
                "action": "unlock",
                "session": session,
                "file": filepath,
            })
            print(f"🔓 Unlocked: {filepath}")
        else:
            owner = state["locks"][filepath]["session"]
            print(f"❌ Cannot unlock — locked by session '{owner}', not '{session}'")
            sys.exit(1)
    else:
        print(f"ℹ️  File was not locked: {filepath}")


def cmd_status(root: Path):
    state = load_state(root)
    expired_locks = clean_expired_locks(state)
    stale_sessions = clean_stale_sessions(state)
    if expired_locks or stale_sessions:
        save_state(root, state)

    print(f"\n{'='*60}")
    print(f"  Terminal Sync Status: {state['project']}")
    print(f"{'='*60}")

    # Sessions
    sessions = state.get("sessions", {})
    print(f"\n  📟 Active Sessions: {len(sessions)}")
    for name, info in sessions.items():
        files_count = len(info.get("files_touched", []))
        print(f"    • {name} (active: {info['last_active']}, files: {files_count})")

    # Recent file changes
    file_states = state.get("file_states", {})
    if file_states:
        print(f"\n  📁 Tracked Files: {len(file_states)}")
        # Sort by most recent
        sorted_files = sorted(
            file_states.items(),
            key=lambda x: x[1].get("last_modified_at", ""),
            reverse=True,
        )
        for fp, info in sorted_files[:15]:
            print(f"    • {fp}")
            print(f"      By: {info['last_modified_by']} | {info.get('action', '?')}")

    # Active locks
    locks = state.get("locks", {})
    if locks:
        print(f"\n  🔒 Active Locks: {len(locks)}")
        for fp, lock in locks.items():
            print(f"    • {fp} — by {lock['session']} (expires {lock['expires']})")

    # Potential conflicts
    if len(sessions) > 1:
        # Find files touched by multiple sessions
        file_sessions: dict[str, list[str]] = {}
        for sname, sinfo in sessions.items():
            for f in sinfo.get("files_touched", []):
                file_sessions.setdefault(f, []).append(sname)
        conflicts = {f: s for f, s in file_sessions.items() if len(s) > 1}
        if conflicts:
            print(f"\n  ⚠️  Potential Conflicts:")
            for fp, sess in conflicts.items():
                print(f"    • {fp} — touched by: {', '.join(sess)}")

    if stale_sessions:
        print(f"\n  🧹 Cleaned {stale_sessions} stale session(s)")
    if expired_locks:
        print(f"  🧹 Cleaned {expired_locks} expired lock(s)")

    print()


# ── Main ─────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Multi-terminal sync for Claude Code")
    parser.add_argument("command", choices=[
        "register", "check", "update", "lock", "unlock", "status",
    ])
    parser.add_argument("--root", required=True, help="Project root directory")
    parser.add_argument("--file", help="File path (relative to root)")
    parser.add_argument("--session", "--session-name", help="Session name")
    parser.add_argument("--action", help="Description of what was done")
    args = parser.parse_args()

    root = Path(args.root).resolve()

    if args.command == "register":
        if not args.session:
            parser.error("--session-name required for register")
        cmd_register(root, args.session)

    elif args.command == "check":
        if not args.file:
            parser.error("--file required for check")
        cmd_check(root, args.file)

    elif args.command == "update":
        if not all([args.file, args.session, args.action]):
            parser.error("--file, --session, and --action required for update")
        cmd_update(root, args.file, args.session, args.action)

    elif args.command == "lock":
        if not all([args.file, args.session]):
            parser.error("--file and --session required for lock")
        cmd_lock(root, args.file, args.session)

    elif args.command == "unlock":
        if not all([args.file, args.session]):
            parser.error("--file and --session required for unlock")
        cmd_unlock(root, args.file, args.session)

    elif args.command == "status":
        cmd_status(root)


if __name__ == "__main__":
    main()
