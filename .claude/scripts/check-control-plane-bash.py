#!/usr/bin/env python3
"""PreToolUse Bash|Shell: deny shell mutation of control-plane paths.

Splits on && || ; and inspects bash -c payloads. Covers cp/mv/tee/ln, redirects,
rm/chmod, git checkout/restore of those paths, session-mcp-governance.sh --approve,
and apply-aisec-hook-registration.py without --check/--selftest/--dry-run.
Destinations are realpath-resolved (symlink / alternate path).

Not a shell AST. Residual: python -c / node -e / sourced scripts, dd, sed -i,
eval, xargs, git checkout <branch> with no path, process substitution.
Path hooks are not OS isolation. Exit 2 = deny.
Test: python3 .claude/scripts/check-control-plane-bash.py --selftest
"""
from __future__ import annotations

import json
import os
import re
import shlex
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))


def _policy():
    from control_plane_paths import is_control_plane  # noqa: PLC0415
    return is_control_plane

REDIR = re.compile(r'(?:^|[\s;|&]|[^>\s;|&])(?:\d*)(?:>>|>\||>)\s*([^\s|&;<>]+)')
COPY_DEST_VERBS = {"cp", "install", "ln", "link", "rsync"}
MOVE_VERBS = {"mv"}
MUTATE_VERBS = {"rm", "chmod", "chown", "truncate"}
WRAPPERS = {"env", "command", "nice", "nohup", "time", "timeout", "sudo", "exec"}
SPLIT = re.compile(r"(?:&&|\|\||;|\n|(?<!&)&(?!&)|(?<![>|])\|(?!\|))")
INNER = re.compile(r"""(?:ba)?sh\s+-c\s+(['\"])(.*?)\1""", re.S)
CURL_OUT = re.compile(r'(?:^|\s)(?:-o|--output|-O|--output-document)\s+([^\s|&;<>]+)')


def resolve(tok: str, cwd: str, root: str) -> str:
    t = tok.strip("'\"")
    t = t.replace("$CLAUDE_PROJECT_DIR", root).replace("${CLAUDE_PROJECT_DIR}", root)
    t = t.replace("$HOME", os.path.expanduser("~")).replace("${HOME}", os.path.expanduser("~"))
    if t.startswith("~/"):
        t = os.path.expanduser(t)
    if os.path.isabs(t):
        return os.path.realpath(t)
    return os.path.realpath(os.path.join(cwd or root, t))


def tokens(cmd: str) -> list[str]:
    try:
        return shlex.split(cmd, posix=True)
    except ValueError:
        return cmd.split()


def unwrap(parts: list[str]) -> list[str]:
    i = 0
    while i < len(parts):
        base = os.path.basename(parts[i])
        if base in WRAPPERS:
            i += 1
            while i < len(parts) and "=" in parts[i] and not parts[i].startswith("-"):
                i += 1
            while i < len(parts) and parts[i].startswith("-"):
                i += 1
            continue
        return parts[i:]
    return parts


def destinations(cmd: str, cwd: str, root: str) -> list[str]:
    found: list[str] = []
    for m in REDIR.finditer(cmd):
        found.append(resolve(m.group(1), cwd, root))
    for m in CURL_OUT.finditer(cmd):
        found.append(resolve(m.group(1), cwd, root))
    parts = unwrap(tokens(cmd))
    if not parts:
        return found
    verb = os.path.basename(parts[0])
    args = [a for a in parts[1:] if not a.startswith("-") or a in {"--", "-"}]
    if verb in COPY_DEST_VERBS and args:
        if verb == "cp" and "-t" in parts:
            try:
                t_idx = parts.index("-t")
                found.append(resolve(parts[t_idx + 1], cwd, root))
            except (ValueError, IndexError):
                found.append(resolve(args[0], cwd, root))
        else:
            found.append(resolve(args[-1], cwd, root))
    if verb in MOVE_VERBS:
        for a in args:
            found.append(resolve(a, cwd, root))
    if verb == "tee":
        for a in parts[1:]:
            if not a.startswith("-"):
                found.append(resolve(a, cwd, root))
    if verb in MUTATE_VERBS:
        for a in args:
            found.append(resolve(a, cwd, root))
    if verb == "git" and len(parts) >= 2:
        rest = parts[1:]
        if rest and rest[0] == "-C" and len(rest) >= 3:
            rest = rest[2:]
        sub = rest[0] if rest else ""
        if sub in {"checkout", "restore", "rm", "mv"}:
            for a in rest[1:]:
                if a.startswith("-"):
                    continue
                found.append(resolve(a, cwd, root))
    return found


def pieces(cmd: str) -> list[str]:
    out = [cmd]
    for inner in INNER.findall(cmd):
        out.append(inner[1] if isinstance(inner, tuple) else inner)
    split: list[str] = []
    for chunk in out:
        split.extend(p for p in SPLIT.split(chunk) if p.strip())
    return split or [cmd]


def collapsed(s: str) -> str:
    return s.replace("'", "").replace('"', "")


def is_approve(cmd: str) -> bool:
    c = collapsed(cmd)
    if "session-mcp-governance.sh" in c and "--approve" in c:
        return True
    if "apply-aisec-hook-registration.py" in c:
        if "--apply" in c:
            return True
        if "--check" in c or "--selftest" in c or "--dry-run" in c:
            return False
        return True
    return False


def check(cmd: str, cwd: str, root: str) -> str | None:
    if is_approve(cmd):
        return (
            "BLOCKED: agent cannot approve MCP config or apply hook registration. "
            "A human must run that from their own terminal after review. "
            "Residual: globbed or generated script names; require a human TTY outside the agent."
        )
    running = cwd
    for piece in pieces(cmd):
        toks = tokens(piece)
        if toks and os.path.basename(toks[0]) in {"cd", "pushd"} and len(toks) >= 2:
            running = resolve(toks[-1], running, root)
        for dest in destinations(piece, running, root):
            try:
                is_control_plane = _policy()
            except Exception:
                return "BLOCKED: control-plane bash hook error (fail-closed)."
            if is_control_plane(dest, root):
                return (
                    f"BLOCKED: shell mutation of control-plane path {dest}. "
                    "Edit in the IDE as a human. Residual: python -c / node -e / sourced scripts / sed -i / dd."
                )
    return None


def selftest() -> int:
    fail = 0
    root = "/repo"
    blocked = [
        "cp a .claude/settings.json",
        "mv x CLAUDE.md",
        "echo hi > .mcp.json",
        "tee .claude/hooks/pre-bash-guard.py",
        "true && cp a .claude/settings.json",
        'bash -c "cp a .claude/settings.json"',
        "bash .claude/hooks/session-mcp-governance.sh --approve",
        "git checkout HEAD -- .claude/settings.json",
        "bash .claude/hooks/session-mcp-governance.sh --appr''ove",
        "cd .claude && echo x > settings.json",
        "python3 .claude/scripts/apply-aisec-hook-registration.py",
        "python3 .claude/scripts/apply-aisec-hook-registration.py --apply",
        "python3 .claude/scripts/apply-aisec-hook-registration.py --check --apply",
        "python3 .claude/scripts/apply-aisec-hook-registration.py --check --profile low-risk --apply",
        "cp a .CLAUDE/settings.json",
        "echo x>.mcp.json",
        "mv .claude/settings.json /tmp/x",
        "rm -rf .claude",
        "true\ncp a .claude/settings.json",
        "true & cp a .claude/settings.json",
        "env cp a .claude/settings.json",
        "curl -o .claude/settings.json http://example.test/x",
        "git rm .claude/settings.json",
        "git -C . rm .claude/settings.json",
        "sudo rm .claude/settings.json",
        "cp a $HOME/.claude/settings.json",
    ]
    allowed = [
        "echo hi > /tmp/x",
        "cp a build/out",
        "git add .claude/settings.json",
        "grep CLAUDE.md",
        "python3 .claude/scripts/apply-aisec-hook-registration.py --check",
        "python3 .claude/scripts/apply-aisec-hook-registration.py --dry-run",
        "python3 .claude/scripts/apply-aisec-hook-registration.py --selftest",
        "bash .claude/hooks/session-mcp-governance.sh --selftest",
    ]
    for c in blocked:
        msg = check(c, root, root)
        if not msg:
            print(f"  FAIL should BLOCK: {c!r}")
            fail += 1
        else:
            print(f"  ok   block {c!r}")
    for c in allowed:
        msg = check(c, root, root)
        if msg:
            print(f"  FAIL should ALLOW: {c!r} ({msg})")
            fail += 1
        else:
            print(f"  ok   allow {c!r}")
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
        inp = data.get("tool_input") or {}
        if not isinstance(inp, dict):
            print("BLOCKED: malformed PreToolUse payload (fail-closed).", file=sys.stderr)
            return 2
        cmd = inp.get("command") or inp.get("cmd") or ""
        root = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
        cwd = data.get("cwd") or root
        msg = check(cmd, cwd, root)
        if msg:
            print(msg, file=sys.stderr)
            return 2
        return 0
    except Exception:
        print("BLOCKED: control-plane bash hook error (fail-closed).", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
