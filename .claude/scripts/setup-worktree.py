#!/usr/bin/env python3
"""Install what verification needs in a new checkout, from the lockfiles only, reusing the shared package caches.

  setup-worktree.py [--root DIR] [--print] [--allow-scripts]    --print lists the commands and runs nothing
  setup-worktree.py --selftest

npm and pnpm install scripts are off unless --allow-scripts. uv can still run a build backend, so use it on your own
branches, never on an unread branch from a fork.
A folder without a lockfile is skipped, never installed. Exit: 0 all succeeded, 1 a command failed.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

LOCKFILES = {
    "package-lock.json": ["npm", "ci", "--prefer-offline"],
    "pnpm-lock.yaml": ["pnpm", "install", "--frozen-lockfile", "--prefer-offline"],
    "uv.lock": ["uv", "sync", "--locked"],
    "pubspec.lock": ["flutter", "pub", "get", "--enforce-lockfile"],
}
SKIP = {".git", "node_modules", ".dart_tool", "build", "dist", "target", ".venv", ".claude"}


def plan(root: Path, allow_scripts: bool = False) -> list[tuple[str, list[str]]]:
    steps = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP)
        rel = os.path.relpath(dirpath, root)
        for lock, cmd in LOCKFILES.items():
            if lock in filenames:
                quiet = cmd[0] in {"npm", "pnpm"} and not allow_scripts
                steps.append((rel, [*cmd, "--ignore-scripts"] if quiet else cmd))
    return steps


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--print", action="store_true", dest="show")
    parser.add_argument("--selftest", action="store_true")
    parser.add_argument("--allow-scripts", action="store_true")
    args = parser.parse_args(argv)
    if args.selftest:
        return selftest()
    steps = plan(args.root, args.allow_scripts)
    if not steps:
        print("setup-worktree: no lockfile found, nothing to install")
    failed = 0
    for rel, cmd in steps:
        line = f"{rel}: {' '.join(cmd)}"
        if args.show:
            print(line)
        elif not shutil.which(cmd[0]):
            print(f"BLOCKED {line} ({cmd[0]} is not installed)")
            failed += 1
        else:
            code = subprocess.run(cmd, cwd=args.root / rel).returncode
            print(f"{'ok' if code == 0 else 'FAIL'} {line} (exit {code})")
            failed += code != 0
    return 1 if failed else 0


def selftest() -> int:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        for rel in ("api/uv.lock", "web/package-lock.json", "web/node_modules/x/package-lock.json",
                    "app/pubspec.lock", "loose/package.json", ".claude/worktrees/l/uv.lock"):
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_text("", encoding="utf-8")
        got = [(rel, cmd[0]) for rel, cmd in plan(root)]
        want = [("api", "uv"), ("app", "flutter"), ("web", "npm")]
        good = got == want
        off = [c for _, c in plan(root) if c[0] == "npm"]
        on = [c for _, c in plan(root, True) if c[0] == "npm"]
        good = good and "--ignore-scripts" in off[0] and "--ignore-scripts" not in on[0]
        print(f"  {'ok  ' if good else 'FAIL'} one locked install per lockfile, none elsewhere {'' if good else got}")
    print("selftest PASS" if good else "selftest FAIL")
    return 0 if good else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
