#!/usr/bin/env python3
"""Classify engineering-harness control-plane paths.

Used by PreToolUse Write/Edit (deny) and check-control-plane-bash.py.
Path policy, not OS isolation. Agent Write/Edit of these paths is denied because
Cursor auto-approves permissionDecision=ask; humans edit in the IDE.
Test: python3 .claude/scripts/control_plane_paths.py --selftest
"""
from __future__ import annotations

import os
from pathlib import Path

EXACT = {
    "CLAUDE.md",
    ".mcp.json",
    ".nvmrc",
    ".node-version",
    "Makefile",
    ".claude/settings.json",
    ".claude/settings.local.json",
    ".claude/mcp-allowlist.txt",
    ".claude/mcp-config.sha256",
    ".cursor/mcp.json",
    ".cursor/rules",
}
LOCKFILE_NAMES = {
    "package-lock.json",
    "uv.lock",
    "pubspec.lock",
    "pnpm-lock.yaml",
    "yarn.lock",
    "poetry.lock",
}
MANIFEST_NAMES = {
    "package.json",
    "pyproject.toml",
    "pubspec.yaml",
}

PREFIXES = (
    ".claude/",
    ".git/hooks/",
    ".github/workflows/",
    ".cursor/",
    "docs/approvals/",
    "tools/mobile-testing/",
    "tools/modern-web-guidance/",
)

ENFORCEMENT_EXACT = {
    ".claude/settings.json",
    ".claude/settings.local.json",
    ".claude/mcp-allowlist.txt",
    ".claude/mcp-config.sha256",
    ".mcp.json",
    ".cursor/mcp.json",
}
ENFORCEMENT_PREFIXES = (".claude/hooks/", ".claude/hookify/", ".claude/scripts/")

REVIEW_PREFIXES = (
    ".claude/state/review/",
    ".git/claude-state/",
)


def _strip_dot_slash(posix: str) -> str:
    posix = posix.replace("\\", "/")
    while posix.startswith("./"):
        posix = posix[2:]
    return posix.lstrip("/")


def _fold(posix: str) -> str:
    return _strip_dot_slash(posix).casefold()


def rel_posix(path: str, root: str | None = None) -> str:
    raw = os.path.expanduser(path or "")
    raw = os.path.normpath(raw.replace("\\", "/"))
    if root:
        root_abs = os.path.normpath(os.path.realpath(root))
        joined = raw if os.path.isabs(raw) else os.path.join(root_abs, raw)
        abs_p = os.path.normpath(os.path.realpath(joined))
        try:
            rel = os.path.relpath(abs_p, root_abs)
        except ValueError:
            return _strip_dot_slash(raw)
        if rel.startswith(".."):
            lex = os.path.normpath(os.path.join(root_abs, raw.lstrip("/")) if not os.path.isabs(raw) else raw)
            try:
                rel2 = os.path.relpath(lex, root_abs)
            except ValueError:
                return _strip_dot_slash(raw)
            if not rel2.startswith(".."):
                return rel2.replace("\\", "/")
            return _strip_dot_slash(raw)
        return rel.replace("\\", "/")
    return _strip_dot_slash(raw)


def is_review_evidence(rel: str) -> bool:
    posix = _fold(rel)
    return any(posix.startswith(_fold(p)) for p in REVIEW_PREFIXES)


def is_user_harness_settings(path: str) -> bool:
    real = os.path.realpath(os.path.expanduser(path or "")).casefold()
    home = os.path.realpath(os.path.expanduser("~")).casefold()
    return real in {
        os.path.join(home, ".claude", "settings.json").casefold(),
        os.path.join(home, ".claude", "settings.local.json").casefold(),
        os.path.join(home, ".claude.json").casefold(),
        os.path.join(home, ".cursor", "hooks.json").casefold(),
        os.path.join(home, ".cursor", "mcp.json").casefold(),
        os.path.join(home, ".cursor", "cli-config.json").casefold(),
    }


def is_enforcement_state(path: str, root: str | None = None) -> bool:
    """Approval and hook configuration the agent must not rewrite (deny)."""
    if is_user_harness_settings(path):
        return True
    posix = _fold(rel_posix(path, root))
    if posix in {_fold(p) for p in ENFORCEMENT_EXACT}:
        return True
    return any(posix.startswith(_fold(p)) for p in ENFORCEMENT_PREFIXES)


def is_control_plane(path: str, root: str | None = None) -> bool:
    if is_user_harness_settings(path):
        return True
    posix = _fold(rel_posix(path, root))
    if is_review_evidence(posix):
        return False
    name = Path(posix).name.casefold()
    if posix in {".claude", ".git"} or posix.rstrip("/") in {".claude", ".git"}:
        return True
    if posix in {_fold(p) for p in EXACT} or name in {"claude.md", ".mcp.json", "settings.local.json"}:
        return True
    if name in {n.casefold() for n in LOCKFILE_NAMES} or name in {n.casefold() for n in MANIFEST_NAMES}:
        return True
    if posix == "makefile" or posix.endswith("/makefile"):
        return True
    return any(posix == _fold(p).rstrip("/") or posix.startswith(_fold(p)) for p in PREFIXES)


def selftest() -> int:
    fail = 0
    root = "/repo"
    cases = [
        ("CLAUDE.md", True),
        (".mcp.json", True),
        (".claude/settings.json", True),
        (".claude/hooks/pre-bash-guard.py", True),
        (".claude/skills/security-reviewer/SKILL.md", True),
        (".github/workflows/toolkit-lint.yml", True),
        ("package-lock.json", True),
        ("apps/mobile/lib/main.dart", False),
        (".claude/state/review/main/ledger.json", False),
        ("README.md", False),
        ("docs/plans/2026-12-05-ai-security-traceability.md", False),
        (".claude", True),
        (".git/hooks/pre-commit", True),
        (".CLAUDE/settings.json", True),
        (".Claude/Hooks/pre-bash-guard.py", True),
        ("claude.md", True),
        ("docs/approvals/.claude/state/review/w.md", True),
        (".claude/rules/.claude/state/review/override.md", True),
        ("tools/mobile-testing/bin/node", True),
        ("tools/mobile-testing/bin/mobile-mcp", True),
        ("tools/mobile-testing/mcp/node_modules/@mobilenext/mobile-mcp/lib/server.js", True),
        ("tools/modern-web-guidance/bin/mwg", True),
        ("tools/modern-web-guidance/README.md", True),
        ("tools/modern-web-guidance/SECURITY.md", True),
        (".nvmrc", True),
    ]
    for path, want in cases:
        got = is_control_plane(path, root)
        if got != want:
            print(f"  FAIL {path}: got {got} want {want}")
            fail += 1
        else:
            print(f"  ok   {path} -> {want}")
    enforcement = [
        (".claude/settings.json", True),
        (".claude/hooks/pre-bash-guard.py", True),
        (".claude/scripts/pre-mcp-failclosed.sh", True),
        (".mcp.json", True),
        ("CLAUDE.md", False),
        (".claude/skills/security-reviewer/SKILL.md", False),
    ]
    for path, want in enforcement:
        got = is_enforcement_state(path, root)
        if got != want:
            print(f"  FAIL enforcement {path}: got {got} want {want}")
            fail += 1
        else:
            print(f"  ok   enforcement {path} -> {want}")
    print("selftest PASS" if fail == 0 else "selftest FAIL")
    return 1 if fail else 0


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "--selftest":
        raise SystemExit(selftest())
    print("usage: control_plane_paths.py --selftest")
    raise SystemExit(2)
