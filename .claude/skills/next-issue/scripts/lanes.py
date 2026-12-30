#!/usr/bin/env python3
"""Parallel lane registry: what a lane owns, what its worker really changed, and when its worktree may go.

  lanes.py register PATH --scope PREFIX[,PREFIX...]   record a new lane BEFORE work starts (branch, start SHA, scope)
  lanes.py status                                     every registered lane and why it is kept or removable
  lanes.py check PATH HANDOFF.json                    compare a worker's {"head", "commits", "files"} with Git
  lanes.py cleanup [--apply]                          remove finished lanes; dry run without --apply
  lanes.py --selftest

Only worktrees registered here are ever removed, with `git worktree remove` and no --force. A lane stays when it is
locked, has uncommitted or untracked files, has ignored files a tool cannot rebuild (.env, local data), has a process
working in it (or that cannot be checked), or has commits that are not in origin/<base>. Branches are never deleted.
A squash-merged lane is reported for a person: its commits are not in the base. Optional: without lanes, nothing here
runs. Records live in the repository's common Git directory.
"""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable, Iterator
from pathlib import Path

# ignored folders that tools rebuild; anything else that is ignored keeps the lane
REBUILT = frozenset({"__pycache__", ".dart_tool", "build", "node_modules", ".venv", ".pytest_cache", ".ruff_cache",
                     ".mypy_cache", "dist", ".nx", "coverage", ".angular", "target"})


OUTPUT = frozenset({"build", "dist", "target", "coverage"})  # package caches ship sample keys; outputs should not
SECRETS = (".env*", "*.keystore", "*.jks", "*.pem", "*.key", "*.p12")


class Refused(Exception):
    pass


def git(cwd: Path, *args: str, ok: tuple[int, ...] = (0,)) -> subprocess.CompletedProcess[str]:
    done = subprocess.run(["git", "--no-replace-objects", *args], cwd=cwd, capture_output=True, text=True, timeout=60)
    if done.returncode not in ok:
        raise Refused(f"git {' '.join(args[:2])} failed: {done.stderr.strip()[:200]}")
    return done


def common_dir(cwd: Path) -> Path:
    return Path(git(cwd, "rev-parse", "--path-format=absolute", "--git-common-dir").stdout.strip())


@contextlib.contextmanager
def registry(root: Path, write: bool = False) -> Iterator[dict]:
    folder = common_dir(root) / "claude-state"
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / "lanes.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        path = folder / "lanes.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
        except ValueError as exc:
            raise Refused(f"{path} is corrupt; inspect it before continuing") from exc
        yield data
        if write:
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
            tmp.replace(path)


def worktrees(root: Path) -> dict[str, dict]:
    found: dict[str, dict] = {}
    current: dict = {}
    for line in git(root, "worktree", "list", "--porcelain").stdout.splitlines():
        key, _, value = line.partition(" ")
        if key == "worktree":
            current = found.setdefault(str(Path(value).resolve()), {"main": not found})
        elif key:
            current[key] = value
    return found


def within(name: str, scope: str) -> bool:
    """`name` is the scope itself or inside it; `src/orders` never covers `src/orders-legacy`."""
    base = scope.rstrip("/")
    return name == base or name.startswith(base + "/")


def overlaps(a: list[str], b: list[str]) -> bool:
    return any(within(x.rstrip("/"), y) or within(y.rstrip("/"), x) for x in a for y in b)


def register(root: Path, path: str, scope: list[str]) -> str:
    lane = str(Path(path).resolve())
    info = worktrees(root).get(lane)
    if not info or info["main"]:
        raise Refused(f"{lane} is not a linked worktree of this repository")
    if not scope or any(not s or s.startswith(("/", ".")) or ".." in s for s in scope):
        raise Refused("scope needs repository-relative path prefixes, none hidden or parent-relative")
    with registry(root, write=True) as data:
        if lane in data:
            raise Refused(f"{lane} is already registered")
        clash = [p for p, rec in data.items() if Path(p).is_dir() and overlaps(scope, rec["scope"])]
        if clash:
            raise Refused(f"scope overlaps the lane at {clash[0]}: serialize the two instead")
        data[lane] = {"branch": info.get("branch", "").removeprefix("refs/heads/"), "start": info["HEAD"], "scope": scope,
                      "session": os.environ.get("CLAUDE_CODE_SESSION_ID") or "terminal"}
    return f"registered {lane} at {info['HEAD'][:12]}"


def check(root: Path, path: str, handoff: dict) -> list[str]:
    """What is wrong with a worker's handoff; [] when Git agrees with it and it stayed inside its scope."""
    lane = str(Path(path).resolve())
    with registry(root) as data:
        rec = data.get(lane)
    if not rec:
        return ["the lane was never registered, so its starting commit is unknown"]
    where = Path(lane)
    head = git(where, "rev-parse", "HEAD").stdout.strip()
    bad = []
    if git(where, "merge-base", "--is-ancestor", rec["start"], head, ok=(0, 1)).returncode:
        return [f"HEAD no longer contains the recorded start {rec['start'][:12]}"]
    if handoff.get("head") != head:
        bad.append(f"declared head {str(handoff.get('head'))[:12]} is not {head[:12]}")
    commits = git(where, "rev-list", "--reverse", f"{rec['start']}..{head}").stdout.split()
    if handoff.get("commits") != commits:
        bad.append(f"declared commits differ from Git's {len(commits)} in order")
    files = git(where, "diff", "--name-only", "--no-renames", "-z", rec["start"], head).stdout.split("\0")
    files = sorted(f for f in files if f)
    declared = handoff.get("files")
    if not isinstance(declared, list) or sorted(map(str, declared)) != files:
        bad.append(f"declared files differ from the diff: {', '.join(files[:8])}")
    outside = [f for f in files if not any(within(f, s) for s in rec["scope"])]
    if outside:
        bad.append(f"outside the lane's scope: {', '.join(outside[:8])}")
    if git(where, "status", "--porcelain").stdout.strip():
        bad.append("uncommitted or untracked files are not part of the handoff")
    if not bad and commits:
        with registry(root, write=True) as data:
            data[lane]["checked"] = head
    return bad


def in_use(path: str) -> bool:
    """True when a process works inside `path`, or when that cannot be checked."""
    if not shutil.which("lsof"):
        return True
    done = subprocess.run(["lsof", "-a", "-d", "cwd", "-Fn"], capture_output=True, text=True, timeout=30)
    names = [line[1:] for line in done.stdout.splitlines() if line.startswith("n")]
    return not names or any(n == path or n.startswith(path + os.sep) for n in names)


def keep_reason(root: Path, lane: str, info: dict | None, base: str, busy: Callable[[str], bool]) -> str:
    if info is None or not Path(lane).is_dir():
        return "gone"
    if info["main"]:
        return "the main checkout"
    if "locked" in info:
        return "locked"
    where = Path(lane)
    if git(where, "status", "--porcelain", "-uall").stdout.strip():
        return "uncommitted or untracked files"
    ignored = git(where, "ls-files", "-o", "-i", "--exclude-standard", "--directory", "-z").stdout.split("\0")
    # only a whole ignored folder a tool rebuilds: a file inside a tracked build/ folder is someone's
    personal = [n for n in ignored if n and not (n.endswith("/") and n.rstrip("/").rsplit("/", 1)[-1] in REBUILT)]
    for name in ignored:  # a whole build folder is rebuilt, but a key or env file parked in one is not
        folder = where / name
        if name.endswith("/") and folder.name in OUTPUT and any(
                found for pattern in SECRETS for found in folder.rglob(pattern)):
            personal.append(f"{name} (holds an env or key file)")
    if personal:
        return f"ignored files nothing rebuilds: {', '.join(personal[:4])}"
    if busy(lane):
        return "a process works in it, or that cannot be checked"
    remote = f"refs/remotes/origin/{base}"
    if git(root, "rev-parse", "--verify", "--quiet", remote, ok=(0, 1)).returncode:
        return f"origin/{base} is unknown"
    if git(where, "merge-base", "--is-ancestor", "HEAD", remote, ok=(0, 1)).returncode:
        return f"commits not in origin/{base} (if it was squash-merged, a person removes it)"
    return ""


def cleanup(root: Path, base: str, apply: bool, busy: Callable[[str], bool] = in_use) -> list[str]:
    report = []
    with registry(root, write=apply) as data:
        trees = worktrees(root)
        for lane, rec in list(data.items()):
            info = trees.get(lane)
            why = keep_reason(root, lane, info, base, busy)
            if info and why != "gone" and info.get("branch", "").removeprefix("refs/heads/") != rec["branch"]:
                why = "another branch is checked out there than the one registered"
            if info and not why and info.get("HEAD") != rec.get("checked"):
                why = "no accepted handoff for this head (run `check`): not known to be finished"
            if why == "gone":
                report.append(f"{'forgot' if apply else 'would forget'} {lane}: the folder is gone")
                if apply:
                    del data[lane]
            elif why:
                report.append(f"keep {lane}: {why}")
            elif apply:
                git(root, "worktree", "remove", lane)  # no --force: git refuses what it considers dirty
                del data[lane]
                report.append(f"removed {lane} (branch {rec['branch'] or '(detached)'} kept)")
            else:
                report.append(f"removable {lane}")
    return report or ["no registered lane"]


def base_branch(root: Path) -> str:
    sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))
    import lifecycle  # noqa: PLC0415 - one owner of the integration branch

    try:
        return lifecycle.integration_branch(root)
    except lifecycle.Refused as exc:
        raise Refused(str(exc)) from exc


def main(argv: list[str], root: Path) -> int:
    try:
        cmd, args = (argv[0] if argv else ""), argv[1:]
        if cmd == "register" and len(args) == 3 and args[1] == "--scope":
            print(register(root, args[0], args[2].split(",")))
        elif cmd == "status" and not args:
            print("\n".join(cleanup(root, base_branch(root), False)))
        elif cmd == "check" and len(args) == 2:
            handoff = json.loads(Path(args[1]).read_text(encoding="utf-8"))
            if not isinstance(handoff, dict):
                raise Refused("the handoff must be a JSON object")
            bad = check(root, args[0], handoff)
            print("\n".join(f"REJECT {b}" for b in bad) or "handoff matches Git and stays in scope")
            return 1 if bad else 0
        elif cmd == "cleanup" and args in ([], ["--apply"]):
            git(root, "fetch", "--quiet", "origin", ok=(0, 1, 128))
            print("\n".join(cleanup(root, base_branch(root), bool(args))))
        else:
            print(__doc__, file=sys.stderr)
            return 2
    except (Refused, OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 3
    return 0


def selftest() -> int:
    fails: list[str] = []

    def ok(cond: bool, label: str) -> None:
        print(f"  {'ok  ' if cond else 'FAIL'} {label}")
        if not cond:
            fails.append(label)

    def refused(fn: Callable[[], object], label: str) -> None:
        try:
            fn()
            ok(False, label)
        except Refused:
            ok(True, label)

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        box = Path(tmp).resolve()
        root = box / "repo"
        root.mkdir()
        ident = ("-c", "user.name=t", "-c", "user.email=t@t", "-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false")

        def commit(where: Path, name: str, text: str = "x") -> str:
            (where / name).parent.mkdir(parents=True, exist_ok=True)
            (where / name).write_text(text, encoding="utf-8")
            git(where, "add", "-A")
            git(where, *ident, "commit", "-qm", name)
            return git(where, "rev-parse", "HEAD").stdout.strip()

        git(root, "init", "-q", "-b", "develop")
        commit(root, ".gitignore", ".env\nnode_modules/\n")
        git(root, "update-ref", "refs/remotes/origin/develop", "HEAD")
        one, two = box / "one", box / "two"
        git(root, "worktree", "add", "-q", "-b", "a", str(one))
        git(root, "worktree", "add", "-q", "-b", "b", str(two))
        refused(lambda: register(root, str(root), ["src/"]), "the main checkout is not a lane")
        refused(lambda: register(root, str(one), [".claude/"]), "a hidden scope is refused")
        register(root, str(one), ["src/a/"])
        refused(lambda: register(root, str(two), ["src/"]), "an overlapping scope serializes")
        register(root, str(two), ["src/b/"])

        def run(lane: Path) -> str:
            return next(line for line in cleanup(root, "develop", False, lambda _p: False) if f" {lane}" in line)

        ok("no accepted handoff" in run(one), "a new lane is not removed")
        head = commit(one, "src/a/x.txt")
        good = {"head": head, "commits": [head], "files": ["src/a/x.txt"]}
        ok(check(root, str(one), good) == [], "a true handoff is accepted")
        ok(any("head" in b for b in check(root, str(one), {**good, "head": "0" * 40})), "a forged head is rejected")
        ok(any("commits" in b for b in check(root, str(one), {**good, "commits": []})), "missing commits are rejected")
        ok(any("files" in b for b in check(root, str(one), {**good, "files": []})), "undeclared files are rejected")
        stray = commit(one, "src/b/y.txt")
        ok(any("outside" in b for b in check(root, str(one), {"head": stray, "commits": [head, stray],
               "files": ["src/a/x.txt", "src/b/y.txt"]})), "a change outside the scope is rejected")
        ok(check(root, str(box / "none"), good) != [], "an unregistered lane has no trusted start")
        ok("not in origin/develop" in run(one), "unmerged commits keep the lane")
        ok(not within("src/a-legacy/f", "src/a"), "a sibling folder is outside the scope")
        git(root, "update-ref", "refs/remotes/origin/develop", stray)
        ok("no accepted handoff" in run(one), "a merged head without an accepted handoff stays")
        ok(check(root, str(one), {"head": stray, "commits": [head, stray], "files": ["src/a/x.txt", "src/b/y.txt"]}) != [],
           "a rejected handoff records nothing")
        with registry(root, write=True) as data:  # accept the stray file so the later controls can run
            data[str(one)]["scope"] = ["src/a/", "src/b/y.txt"]
        ok(check(root, str(one), {"head": stray, "commits": [head, stray], "files": ["src/a/x.txt", "src/b/y.txt"]}) == [],
           "an accepted handoff marks the head finished")
        (one / ".env").write_text("SECRET=1\n")
        ok("ignored files" in run(one), "an ignored .env keeps the lane")
        (one / ".env").unlink()
        (one / "tools/build").mkdir(parents=True)
        (one / "tools/build/keep.py").write_text("x")
        git(one, "add", "tools/build/keep.py")
        git(one, *ident, "commit", "-qm", "tracked")
        (one / "tools/build/.env").write_text("SECRET=1\n")
        ok("ignored files" in run(one), "a personal file inside a tracked build folder keeps the lane")
        (one / "tools/build/.env").unlink()
        git(one, "reset", "-q", "--hard", stray)
        git(one, "switch", "-q", "-c", "other")
        ok("another branch" in run(one), "a different branch at the path keeps the lane")
        git(one, "switch", "-q", "a")
        git(one, "config", "core.excludesFile", str(box / "ignore"))
        (box / "ignore").write_text("build/\n")
        (one / "build").mkdir()
        (one / "build/release.keystore").write_text("x")
        ok("key file" in run(one), "a key inside an ignored build folder keeps the lane")
        (one / "build/release.keystore").unlink()
        (one / "node_modules").mkdir()
        (one / "node_modules/x").write_text("x")
        (one / "new.txt").write_text("x")
        ok("untracked" in run(one), "an untracked file keeps the lane")
        (one / "new.txt").unlink()
        ok(any("process" in line for line in cleanup(root, "develop", True, lambda _p: True)) and one.is_dir(),
           "a busy lane stays")
        git(root, "worktree", "lock", str(one))
        ok("locked" in run(one), "a locked lane stays")
        git(root, "worktree", "unlock", str(one))
        ok(run(one).startswith("removable") and one.is_dir(), "a dry run removes nothing")
        cleanup(root, "develop", True, lambda _p: False)
        ok(not one.exists() and two.is_dir(), "apply removes only the finished lane")
        ok(bool(git(root, "branch", "--list", "a").stdout.strip()), "its branch is kept")
        ok(cleanup(root, "develop", True, lambda _p: False) != [], "running it again is safe")
    print("selftest PASS" if not fails else "selftest FAIL")
    return 1 if fails else 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--selftest"]:
        raise SystemExit(selftest())
    raise SystemExit(main(sys.argv[1:], Path(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()).resolve()))
