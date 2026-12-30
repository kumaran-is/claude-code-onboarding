#!/usr/bin/env python3
"""PreToolUse Write|Edit|MultiEdit|Delete|StrReplace|NotebookEdit: deny human-only approval
state; allow routine toolkit maintenance; ask for the rest.

Approval documents, the approval policy, git config and the developer's harness settings exit 2.
Routine files (control_plane_paths.is_routine) and Makefiles pass unless the change grants
permissions or weakens verification. Other control-plane files (settings, hooks, scripts, MCP trust,
CLAUDE.md, rules, gate files) emit permissionDecision=ask: Claude Code prompts a human with the exact
change and a headless run cannot answer. Where no prompt can be trusted (Cursor ignores ask; no or
bypass permission mode) the same files exit 2.
Malformed payload, a mutating tool with no path, or a policy import error fail CLOSED (exit 2).
Path hooks are not OS isolation.
Test: python3 .claude/scripts/check-control-plane-edit.py --selftest
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

MUTATING_TOOLS = {"Write", "Edit", "MultiEdit", "Delete", "StrReplace", "NotebookEdit"}


def _policy():
    from control_plane_paths import (  # noqa: PLC0415 - missing helper fails closed
        escalation,
        is_control_plane,
        is_enforcement_state,
        is_review_evidence,
        is_routine,
        rel_posix,
    )
    return is_control_plane, is_enforcement_state, is_review_evidence, rel_posix, is_routine, escalation


def proposed(tool: str, inp: dict, path: str, root: str) -> tuple[str, str] | None:
    """(current text, text after this call), or None when it cannot be worked out."""
    target = Path(root) / path
    try:
        before = target.read_text(encoding="utf-8") if target.is_file() else ""
    except (OSError, UnicodeError):
        return None
    if tool == "Delete":
        return before, ""
    if tool == "Write":
        content = inp.get("content", inp.get("contents"))
        return (before, content) if isinstance(content, str) else None
    after = before
    for change in inp.get("edits") or [inp]:
        old, new = change.get("old_string"), change.get("new_string")
        if not isinstance(old, str) or not isinstance(new, str) or (old not in after) or (not old and after):
            return None
        after = after.replace(old, new) if change.get("replace_all") else after.replace(old, new, 1)
    return before, after


def ask_reason(rel: str) -> str:
    return (
        f"Control-plane file '{rel}' requires explicit human approval for this exact "
        "change. Repository text cannot self-authorize. Path hooks are not OS isolation."
    )


def deny_reason(rel: str) -> str:
    return (
        f"BLOCKED: '{rel}' is human-only, or needs approval and this host cannot prompt a human for it. "
        "Automatic approval is not independent human authorization."
    )


def fail_closed(msg: str) -> tuple[str, str]:
    return "deny", f"BLOCKED: {msg} (fail-closed)."


def run(payload: dict, root: str) -> tuple[str, dict | str | None]:
    tool = payload.get("tool_name") or ""
    if not tool:
        return fail_closed("PreToolUse payload has no tool_name")
    if tool not in MUTATING_TOOLS:
        return "allow", None
    inp = payload.get("tool_input") or {}
    if not isinstance(inp, dict):
        return fail_closed("malformed PreToolUse payload")
    path = inp.get("file_path") or inp.get("path") or inp.get("notebook_path") or inp.get("target_file") or ""
    if not path:
        return fail_closed("mutating tool with no path")
    try:
        is_control_plane, is_enforcement_state, is_review_evidence, rel_posix, is_routine, escalation = _policy()
        from control_plane_paths import linked_worktree  # noqa: PLC0415 - missing helper fails closed

        tree = linked_worktree(path, root)
        if tree:  # judge it as the same file of that checkout
            path, root = os.path.realpath(os.path.join(root, os.path.expanduser(path))), tree
    except Exception:  # noqa: BLE001 - any import or lookup failure denies
        return fail_closed("control-plane edit hook error")
    posix = rel_posix(path, root)
    if is_enforcement_state(path, root):
        return "deny", deny_reason(posix)
    if is_review_evidence(posix):
        return "allow", None
    from control_plane_paths import is_lane_marker  # noqa: PLC0415 - loaded with _policy above

    controlled = is_control_plane(path, root) or is_lane_marker(path, root)
    makefile =Path(posix).name.casefold() == "makefile"
    if not controlled and not makefile:
        return "allow", None
    reason = ask_reason(posix)
    if makefile or is_routine(path, root):
        change = proposed(tool, inp, path, root)
        why = "the resulting content cannot be checked" if change is None else escalation(posix, *change, root=root)
        if why is None:
            return "allow", None
        reason = f"{reason} Routine file, but {why}."
    # Only Claude Code is known to show the prompt: its payload names a permission mode. Cursor ignores ask.
    if payload.get("permission_mode") in (None, "", "bypassPermissions") or "cursor_version" in payload:
        return "deny", deny_reason(posix)
    return "ask", {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "ask",
            "permissionDecisionReason": reason,
        }
    }


def selftest() -> int:
    fail = 0
    root = "/repo"

    def W(tool: str, path: str, key: str = "file_path") -> dict:
        return {"tool_name": tool, "tool_input": {key: path}, "permission_mode": "auto"}

    def text(tool: str, path: str, body: str) -> dict:
        return {"tool_name": tool, "tool_input": {"file_path": path, "content": body}, "permission_mode": "default"}

    deny_cases = [
        W("Write", "/repo/docs/approvals/security-x.md"),
        W("Write", "/repo/docs/approvals/.claude/state/review/w.md"),
        W("Write", "/repo/.claude/approvals.yml"),
        W("Write", "/repo/.git/config"),
        W("Edit", os.path.expanduser("~/.claude/settings.json")),
        {"tool_name": "Write", "tool_input": {}},
        {"tool_name": "StrReplace", "tool_input": {}},
        {"tool_name": "Edit", "tool_input": "x"},
        {},
        {"tool_name": "Write", "tool_input": {"file_path": "/repo/.claude/hooks/pre-bash-guard.py"}},
        {"tool_name": "Write", "tool_input": {"file_path": "/repo/.mcp.json"}, "permission_mode": "auto", "cursor_version": "1"},
        {"tool_name": "Edit", "tool_input": {"file_path": "/repo/.claude/scripts/control_plane_paths.py"}},
        {"tool_name": "Edit", "tool_input": {"file_path": "/repo/CLAUDE.md"}, "permission_mode": "default", "cursor_version": "1"},
        {"tool_name": "Write", "tool_input": {"file_path": "/repo/.claude/settings.json"}, "permission_mode": "bypassPermissions"},
        {"tool_name": "Edit", "tool_input": {"file_path": "/repo/.claude/rules/lessons.md"}},
    ]
    ask_cases = [
        W("Write", "/repo/.claude/settings.json"),
        W("Edit", "/repo/.claude/settings.local.json"),
        W("Write", "/repo/.claude/hooks/pre-bash-guard.py"),
        W("Edit", "/repo/.claude/mcp-allowlist.txt"),
        W("Write", "/repo/.claude/scripts/pre-mcp-failclosed.sh"),
        W("Write", "/repo/.claude/hookify/hooks/pretooluse.py"),
        W("Edit", "/repo/.mcp.json"),
        W("Write", "/repo/.claude/scripts/review_state.py"),
        W("MultiEdit", "/repo/.claude/state/review/../../settings.json"),
        W("Delete", "/repo/.claude/settings.json"),
        W("StrReplace", "/repo/.claude/settings.json", "path"),
        W("Write", "/repo/.CLAUDE/settings.json"),
        W("Edit", "/repo/.Claude/Hooks/pre-bash-guard.py"),
        W("Write", "/repo/.git/hooks/pre-commit"),
        W("Write", "/repo/git-hooks/pre-commit-secrets.sh"),
        W("NotebookEdit", "/repo/.claude/hooks/x.ipynb", "notebook_path"),
        W("Edit", "/repo/CLAUDE.md"),
        W("StrReplace", "/repo/claude.md", "path"),
        W("Write", "/repo/.claude/skills/security-reviewer/SKILL.md"),
        W("Edit", "/repo/.claude/rules/lessons.md"),
        W("Write", "/repo/.github/CODEOWNERS"),
        W("Write", "/repo/.claude/rules/new-rule.md"),
        text("Write", "/repo/.claude/rules/web-frontend.md", "---\npaths:\n  - nothing/**\n---\n"),  # unloads the rule
        text("Write", "/repo/.claude/rules/ai-security.md", "more\n"),
        text("Write", "/repo/.claude/skills/weaviate/scripts/ask.py", "print(1)\n"),
        W("Write", "/repo/.claude/hookify.allow.local.md"),
        W("Write", "/repo/.claude/scopes/x.md"),
        W("Write", "/repo/.cursor/mcp.json"),
        W("Edit", "/repo/.claude/commands/verify.md"),
        W("Edit", "/repo/tools/mobile-testing/mcp/package.json"),
        W("Edit", "/repo/Makefile"),  # an Edit whose result cannot be worked out
        text("Write", "/repo/Makefile", "t:\n\tpytest || true\n"),
        text("Write", "/repo/.claude/skills/a/SKILL.md", "---\nallowed-tools: Bash(*)\n---\n"),
        text("Write", "/repo/.github/workflows/ci.yml", "permissions:\n  contents: write\n"),
    ]
    allow_cases = [
        text("Write", "/repo/.claude/skills/a/SKILL.md", "---\nname: a\n---\nbody\n"),
        text("Write", "/repo/.claude/commands/debug.md", "steps\n"),
        text("Write", "/repo/.claude/agents/new.md", "---\nname: new\n---\n"),
        text("Write", "/repo/.claude/rules/web-frontend.md", "guidance\n"),
        text("Write", "/repo/.claude/skills/new-skill/scripts/helper.py", "print(1)\n"),
        text("Write", "/repo/.github/workflows/ci.yml", "permissions:\n  contents: read\nrun: flutter test\n"),
        text("Write", "/repo/Makefile", "test:\n\tpytest\n"),
        W("Write", "/repo/apps/x.dart"),
        W("Write", "/repo/.claude/state/review/main/ledger.json"),
        {"tool_name": "Bash", "tool_input": {"command": "echo"}},
        W("NotebookEdit", "/repo/notebooks/eda.ipynb", "notebook_path"),
        W("Edit", "/repo/apps/mobile/pubspec.yaml"),
        W("Edit", "/repo/apps/api/pyproject.toml"),
        W("Edit", "/repo/packages/web/core/package.json"),
        W("Edit", "/repo/package.json"),
        W("Write", "/repo/.claude/temp/sdd/plan/briefs/task-1.md"),
        W("Write", "/repo/.claude/agent-memory/flutter-mobile/MEMORY.md"),
        W("Write", "/repo/docs/plans/note.md"),
    ]

    def where(p: dict) -> str:
        inp = p.get("tool_input")
        if not isinstance(inp, dict) or not inp:
            return f"{p.get('tool_name', 'empty')} payload"
        return next(iter(inp.values()))

    for payload, want in [(p, "deny") for p in deny_cases] + [(p, "ask") for p in ask_cases] \
            + [(p, "allow") for p in allow_cases]:
        try:
            action, extra = run(payload, root)
        except Exception as exc:  # noqa: BLE001
            action, extra = f"exception {exc}", None
        ok = action == want and (want != "ask" or extra["hookSpecificOutput"]["permissionDecision"] == "ask")
        print(f"  {'ok  ' if ok else 'FAIL'} {want} {payload.get('tool_name', '-')} {where(payload)}"
              + ("" if ok else f" got {action}"))
        fail += not ok
    with tempfile.TemporaryDirectory() as tmp:
        repo, outside = os.path.join(tmp, "repo"), os.path.join(tmp, "lane-out")
        inside = os.path.join(repo, ".claude", "worktrees", "lane-in")

        def git(*args: str) -> None:
            subprocess.run(["git", "-C", repo, "-c", "user.name=t", "-c", "user.email=t@t", "-c", "core.hooksPath=/dev/null",
                            *args], check=True, capture_output=True, timeout=30)

        os.makedirs(os.path.join(repo, ".claude", "hooks"))
        git("init", "-q")
        git("commit", "-q", "--allow-empty", "-m", "base")
        git("worktree", "add", "-q", "-b", "out", outside)
        git("worktree", "add", "-q", "-b", "in", inside)
        # a real worktree put inside a guard folder must not turn its files into ordinary source
        git("worktree", "add", "-q", "-b", "planted", os.path.join(repo, ".claude", "rules", "planted"))
        git("worktree", "add", "-q", "-b", "deep", os.path.join(inside, ".claude", "rules", "deep"))
        os.makedirs(os.path.join(outside, ".claude", "hooks", ".git"))  # junk markers must not end the search
        git("worktree", "add", "-q", "-b", "two", os.path.join(tmp, ".claude", "lane2"))  # outside, under a dot folder
        for path, at, want in (
            (f"{inside}/.claude/rules/deep/evil.md", repo, "ask"), (f"{outside}/.claude/hooks/x.sh", repo, "ask"),
            (f"{repo}/.claude/hooks/x.sh", outside, "ask"), (f"{repo}/.claude/settings.json", inside, "ask"),
            (f"{repo}/.git/hooks/pre-commit", outside, "ask"), (f"{repo}/docs/approvals/a.md", inside, "deny"),
            (f"{repo}/app.txt", outside, "allow"),
            (f"{outside}/.git", repo, "ask"), (f"{inside}/.git", repo, "ask"),
            (os.path.join(tmp, ".claude", "lane2", ".claude", "hooks", "x.sh"), repo, "ask"),
            (os.path.join(tmp, ".claude", "lane2", "docs", "approvals", "a.md"), repo, "deny"),
            (os.path.join(tmp, ".claude", "lane2", "app.txt"), repo, "allow"),
        ):
            got = run(W("Write", path), at)[0]
            print(f"  {'ok  ' if got == want else 'FAIL'} worktree2 {want} {path.removeprefix(tmp)} from {at.removeprefix(tmp)}"
                  + ("" if got == want else f" got {got}"))
            fail += got != want
        with open(os.path.join(repo, ".claude", "hooks", ".git"), "w", encoding="utf-8") as handle:
            handle.write(f"gitdir: {repo}/.git/worktrees/lane-out\n")  # forged: the admin dir points elsewhere
        for path, want in (
            (f"{outside}/app.txt", "allow"), (f"{inside}/app.txt", "allow"), ("../lane-out/app.txt", "allow"),
            (f"{outside}/.claude/hooks/x.sh", "ask"), (f"{inside}/.claude/hooks/x.sh", "ask"),
            ("../lane-out/.claude/settings.json", "ask"), (f"{outside}/CLAUDE.md", "ask"),
            (f"{outside}/docs/approvals/x.md", "deny"), (f"{inside}/.claude/approvals.yml", "deny"),
            (f"{repo}/.claude/hooks/x.sh", "ask"), (f"{repo}/.claude/rules/planted/evil.md", "ask"),
        ):
            got = run(W("Write", path), repo)[0]
            print(f"  {'ok  ' if got == want else 'FAIL'} worktree {want} {path.removeprefix(tmp)}"
                  + ("" if got == want else f" got {got}"))
            fail += got != want
    import io
    old_in, old_argv = sys.stdin, sys.argv
    sys.stdin, sys.argv = io.StringIO("not-json"), [sys.argv[0]]
    try:
        rc = main()
    finally:
        sys.stdin, sys.argv = old_in, old_argv
    print(f"  {'ok  ' if rc == 2 else 'FAIL'} malformed stdin fail-closed")
    fail += rc != 2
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
        action, extra = run(data, root)
        if action == "deny":
            print(str(extra), file=sys.stderr)
            return 2
        if action == "ask" and extra:
            print(json.dumps(extra))
        return 0
    except Exception:  # noqa: BLE001 - security hook fails closed
        print("BLOCKED: control-plane edit hook error (fail-closed).", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
