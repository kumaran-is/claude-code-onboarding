#!/usr/bin/env python3
"""PreToolUse Write|Edit|MultiEdit: deny agent mutation of control-plane files.

Cursor auto-approves permissionDecision=ask, so this kit denies rather than asks.
Humans edit these files in the IDE; hook registration uses the installer.
Malformed payload is fail-closed (exit 2). Path hooks are not OS isolation.
Test: python3 .claude/scripts/check-control-plane-edit.py --selftest
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))


def _policy():
    from control_plane_paths import (  # noqa: PLC0415
        is_control_plane,
        is_enforcement_state,
        is_review_evidence,
        rel_posix,
    )
    return is_control_plane, is_enforcement_state, is_review_evidence, rel_posix


def deny_reason(rel: str, enforcement: bool) -> str:
    if enforcement:
        return (
            f"BLOCKED: enforcement/approval file '{rel}' cannot be rewritten by the agent. "
            "Change it from a human terminal or python3 .claude/scripts/apply-aisec-hook-registration.py. "
            "Automatic approval is not independent human authorization."
        )
    return (
        f"BLOCKED: control-plane file '{rel}' requires a human editor, not agent Write/Edit. "
        "Cursor ignores permissionDecision=ask, so this kit denies. "
        "Path hooks are not OS isolation."
    )


def run(payload: dict, root: str) -> int:
    tool = payload.get("tool_name") or ""
    if not tool:
        print("BLOCKED: PreToolUse payload has no tool_name (fail-closed).", file=sys.stderr)
        return 2
    if tool not in {"Write", "Edit", "MultiEdit", "Delete", "StrReplace", "NotebookEdit"}:
        return 0
    inp = payload.get("tool_input") or {}
    if not isinstance(inp, dict):
        print("BLOCKED: malformed PreToolUse payload (fail-closed).", file=sys.stderr)
        return 2
    path = inp.get("file_path") or inp.get("path") or inp.get("notebook_path") or inp.get("target_file") or ""
    if not path:
        print("BLOCKED: mutating tool with no path (fail-closed).", file=sys.stderr)
        return 2
    try:
        is_control_plane, is_enforcement_state, is_review_evidence, rel_posix = _policy()
    except Exception:
        print("BLOCKED: control-plane edit hook error (fail-closed).", file=sys.stderr)
        return 2
    posix = rel_posix(path, root)
    if is_review_evidence(posix):
        return 0
    if is_enforcement_state(path, root) or is_control_plane(path, root):
        print(deny_reason(posix, is_enforcement_state(path, root)), file=sys.stderr)
        return 2
    return 0


def selftest() -> int:
    fail = 0
    root = "/repo"

    def probe(payload: dict) -> int:
        try:
            return run(payload, root)
        except Exception as exc:  # noqa: BLE001
            print(f"  FAIL exception {exc}")
            return -1

    deny_cases = [
        {"tool_name": "Write", "tool_input": {"file_path": "/repo/.claude/settings.json"}},
        {"tool_name": "Edit", "tool_input": {"file_path": "/repo/.claude/hooks/pre-bash-guard.py"}},
        {"tool_name": "Write", "tool_input": {"file_path": "/repo/.mcp.json"}},
        {"tool_name": "Edit", "tool_input": {"file_path": "/repo/CLAUDE.md"}},
        {"tool_name": "Write", "tool_input": {"file_path": "/repo/.claude/skills/security-reviewer/SKILL.md"}},
        {"tool_name": "MultiEdit", "tool_input": {"file_path": "/repo/.github/workflows/toolkit-lint.yml"}},
        {"tool_name": "Delete", "tool_input": {"file_path": "/repo/.claude/settings.json"}},
        {"tool_name": "StrReplace", "tool_input": {"path": "/repo/.claude/settings.json"}},
        {"tool_name": "Write", "tool_input": {"file_path": "/repo/.CLAUDE/settings.json"}},
        {"tool_name": "Edit", "tool_input": {"file_path": "/repo/.Claude/Hooks/pre-bash-guard.py"}},
        {"tool_name": "StrReplace", "tool_input": {"path": "/repo/claude.md"}},
        {"tool_name": "Write", "tool_input": {"file_path": "/repo/docs/approvals/.claude/state/review/w.md"}},
        {"tool_name": "Write", "tool_input": {"file_path": "/repo/.claude/state/review/../../settings.json"}},
        {"tool_name": "Write", "tool_input": {"file_path": "/repo/.git/config"}},
        {"tool_name": "Edit", "tool_input": {"file_path": "/repo/tools/mobile-testing/mcp/package.json"}},
        {"tool_name": "NotebookEdit", "tool_input": {"notebook_path": "/repo/.claude/hooks/x.ipynb"}},
        {},
    ]
    allow_cases = [
        {"tool_name": "NotebookEdit", "tool_input": {"notebook_path": "/repo/notebooks/eda.ipynb"}},
        {"tool_name": "Write", "tool_input": {"file_path": "/repo/apps/api/src/main.ts"}},
        {"tool_name": "Edit", "tool_input": {"file_path": "/repo/README.md"}},
        {"tool_name": "Bash", "tool_input": {"command": "echo hi"}},
        {"tool_name": "Write", "tool_input": {"file_path": "/repo/docs/plans/note.md"}},
        {"tool_name": "Edit", "tool_input": {"file_path": "/repo/package.json"}},
        {"tool_name": "Edit", "tool_input": {"file_path": "/repo/apps/api/pyproject.toml"}},
        {"tool_name": "Edit", "tool_input": {"file_path": "/repo/apps/mobile/pubspec.yaml"}},
    ]
    for p in deny_cases:
        rc = probe(p)
        inp = p.get("tool_input", {})
        loc = inp.get("file_path") or inp.get("path") or inp.get("notebook_path") or "empty payload"
        if rc != 2:
            print(f"  FAIL should deny {loc}: rc={rc}")
            fail += 1
        else:
            print(f"  ok   deny {loc}")
    for p in allow_cases:
        rc = probe(p)
        if rc != 0:
            print(f"  FAIL should allow {p}: rc={rc}")
            fail += 1
        else:
            print(f"  ok   allow {p.get('tool_input', {}).get('file_path', p['tool_name'])}")
    rc = probe({"tool_name": "Write", "tool_input": {}})
    if rc != 2:
        print(f"  FAIL Write with no path must fail-closed, rc={rc}")
        fail += 1
    else:
        print("  ok   Write with no path fail-closed")
    rc = probe({"tool_name": "StrReplace", "tool_input": {}})
    if rc != 2:
        print(f"  FAIL StrReplace with no path must fail-closed, rc={rc}")
        fail += 1
    else:
        print("  ok   StrReplace with no path fail-closed")
    import io
    buf = io.StringIO("not-json")
    old_in, old_argv = sys.stdin, sys.argv
    sys.stdin = buf
    sys.argv = [sys.argv[0]]
    try:
        rc = main()
    finally:
        sys.stdin = old_in
        sys.argv = old_argv
    if rc != 2:
        print(f"  FAIL malformed stdin must fail-closed, rc={rc}")
        fail += 1
    else:
        print("  ok   malformed stdin fail-closed")
    print("selftest PASS" if fail == 0 else "selftest FAIL")
    return 1 if fail else 0


def main() -> int:
    if len(sys.argv) > 1 and sys.argv[1] == "--selftest":
        return selftest()
    try:
        data = json.load(sys.stdin)
        if not isinstance(data, dict):
            print("BLOCKED: malformed PreToolUse payload (fail-closed).", file=sys.stderr)
            return 2
        root = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
        return run(data, root)
    except Exception:
        print("BLOCKED: control-plane edit hook error (fail-closed).", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
