#!/usr/bin/env python3
"""Run a command while holding a named lock shared by every worktree of this repository.

Use it for what only one run can have at a time: a device or emulator, a local database, a fixed port.

  with-lock.py <name> -- <command> [args...]     exit code = the command's; 2 = usage or no lock
  with-lock.py --selftest

The lock is an OS file lock in the git common directory. The command inherits it, so it is released only when the
command and anything it left running have ended. Waiting has no time limit.
"""

from __future__ import annotations

import contextlib
import fcntl
import io
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def lock_path(root: Path, name: str) -> Path:
    done = subprocess.run(["git", "-C", str(root), "rev-parse", "--path-format=absolute", "--git-common-dir"],
                          capture_output=True, text=True, timeout=30)
    if done.returncode != 0:
        raise OSError(f"not a git repository: {root}")
    return Path(done.stdout.strip()) / "claude-state" / "locks" / f"{name}.lock"


def run_locked(root: Path, name: str, cmd: list[str]) -> int:
    path = lock_path(root, name)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as held:
        try:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print(f"with-lock: waiting, another run holds '{name}'", file=sys.stderr, flush=True)
            fcntl.flock(held, fcntl.LOCK_EX)
        # the command inherits the lock, so killing this wrapper does not free it while the command still runs
        # (a daemon the command leaves behind keeps it too)
        return subprocess.run(cmd, cwd=root, pass_fds=(held.fileno(),)).returncode


def main(argv: list[str]) -> int:
    if argv == ["--selftest"]:
        return selftest()
    if len(argv) < 3 or argv[1] != "--" or not re.fullmatch(r"[a-z0-9-]+", argv[0]):
        print(__doc__, file=sys.stderr)
        return 2
    try:
        return run_locked(Path.cwd(), argv[0], argv[2:])
    except OSError as exc:
        print(f"with-lock: {exc}", file=sys.stderr)
        return 2


def selftest() -> int:
    fail = 0

    def ok(cond: bool, name: str) -> None:
        nonlocal fail
        fail += not cond
        print(f"  {'ok  ' if cond else 'FAIL'} {name}")

    with tempfile.TemporaryDirectory() as td:
        root = Path(td) / "repo"
        root.mkdir()
        for args in (["init", "-q"], ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "i"],
                     ["worktree", "add", "-q", "--detach", str(Path(td) / "lane")]):
            subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)
        ok(lock_path(root, "db").resolve() == lock_path(Path(td) / "lane", "db").resolve(),
           "every worktree shares one lock")
        # each child writes start, waits, writes end: overlapping runs would interleave the lines
        child = "import time,sys;f=open(sys.argv[1],'a');f.write('s\\n');f.flush();time.sleep(0.5);f.write('e\\n')"

        def race(names: tuple[str, str]) -> str:
            log = Path(td) / f"{'-'.join(names)}.log"
            procs = [subprocess.Popen([sys.executable, __file__, n, "--", sys.executable, "-c", child, str(log)],
                                      cwd=root, stderr=subprocess.DEVNULL) for n in names]
            for proc in procs:
                proc.wait(timeout=30)
            return log.read_text().replace("\n", "")

        ok(race(("db", "db")) == "sese", "the same lock runs one at a time")
        ok(race(("db", "device")) == "ssee", "different locks run together")
        ok(run_locked(root, "db", [sys.executable, "-c", "raise SystemExit(7)"]) == 7, "the command's exit code passes through")
        ok(run_locked(root, "db", [sys.executable, "-c", ""]) == 0, "a failed run leaves the lock free")
        slow = subprocess.Popen([sys.executable, __file__, "db", "--", "sleep", "3"], cwd=root)
        time.sleep(1)
        slow.kill()
        slow.wait(timeout=30)
        started = time.monotonic()
        run_locked(root, "db", [sys.executable, "-c", ""])
        ok(time.monotonic() - started > 1, "a killed wrapper keeps the lock until its command ends")
        with contextlib.redirect_stderr(io.StringIO()):
            refused = main(["Bad Name", "--", "true"]) == 2 and main(["db"]) == 2
        ok(refused, "bad usage is refused")
    print("selftest PASS" if not fail else "selftest FAIL")
    return 1 if fail else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
