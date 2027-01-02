#!/usr/bin/env python3
"""Parallel lane registry: what a lane owns, what its worker really changed, and when its worktree may go.

  lanes.py register PATH --scope PREFIX[,PREFIX...]   record a new lane BEFORE work starts (branch, start SHA, scope)
  lanes.py status                                     every registered lane and why it is kept or removable
  lanes.py check PATH HANDOFF.json                    compare a worker's {"head", "commits", "files"} with Git
  lanes.py cleanup [--apply]                          remove finished lanes; dry run without --apply
  lanes.py plan SCOPE.json [--done N,M]               order a wave: {"19": {"files": [...], "needs": [...]}}
  lanes.py --selftest

Only worktrees registered here are ever removed, with `git worktree remove` and no --force. A lane stays when it is
locked, has uncommitted or untracked files, has ignored files a tool cannot rebuild (.env, local data), has a process
working in it (or that cannot be checked), or has commits that are neither in origin/<base> nor in a merged PR of its
branch (a squash merge; asked through `gh`, and kept when that cannot be answered). Branches are never deleted.
`lifecycle.py finish` runs the cleanup after a merge. Optional: without lanes, nothing here runs. Records live in the
repository's common Git directory.

Lanes belong in `.claude/worktrees/<name>`, where Claude Code can enter and edit them without asking.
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
SECRETS = (".env*", "*.keystore", "*.jks", "*.pem", "*.key", "*.p12", "*.sqlite", "*.sqlite3", "*.db",
           "*service-account*.json", "*credentials*.json")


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


def bad_scope(scope: object) -> bool:
    return not isinstance(scope, list) or not scope or any(
        not isinstance(s, str) or not s or s.startswith(("/", ".")) or ".." in s or "*" in s for s in scope)


def plan_groups(items: dict, done: set[str] = frozenset(), limit: int = 3) -> tuple[list[list[str]], list[str]]:
    """Order a wave: each group holds at most `limit` stories with disjoint files whose needs are met by `done` or an
    earlier group. Returns (groups, stories that wait and why). A bad or missing scope is refused, never guessed."""
    todo = {}
    for number, item in items.items():
        if not isinstance(item, dict) or bad_scope(item.get("files")) or not isinstance(item.get("needs", []), list):
            raise Refused(f"story {number} needs relative 'files' prefixes (no '*', none hidden) and a 'needs' list")
        if number not in done:
            todo[number] = item
    met, groups = set(done), []
    while todo:
        group: list[str] = []
        for number in sorted(todo, key=lambda n: (len(n), n)):
            needs = {str(n) for n in todo[number].get("needs", [])}
            if len(group) < limit and needs <= met and not any(
                    overlaps(todo[number]["files"], todo[other]["files"]) for other in group):
                group.append(number)
        if not group:
            break
        groups.append(group)
        met |= set(group)
        for number in group:
            del todo[number]
    waiting = [f"{n} waits for {', '.join(sorted({str(x) for x in i.get('needs', [])} - met))}" for n, i in todo.items()]
    return groups, waiting


def register(root: Path, path: str, scope: list[str]) -> str:
    lane = str(Path(path).resolve())
    info = worktrees(root).get(lane)
    if not info or info["main"]:
        raise Refused(f"{lane} is not a linked worktree of this repository")
    if bad_scope(scope):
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


def check(root: Path, path: str, handoff: dict, base: str = "") -> list[str]:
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
    since, own = rec["start"], [f"{rec['start']}..{head}"]
    if base:  # a lane updated from the base is judged on its own changes: what the base already holds is not its work
        upstream = git(where, "rev-parse", "--verify", "--quiet", f"refs/remotes/origin/{base}", ok=(0, 1)).stdout.strip()
        if upstream:
            fork = git(where, "merge-base", upstream, head).stdout.strip()
            if fork != since and not git(where, "merge-base", "--is-ancestor", since, fork, ok=(0, 1)).returncode:
                since, own = fork, [*own, f"^{upstream}"]
    commits = git(where, "rev-list", "--reverse", "--topo-order", *own).stdout.split()
    if handoff.get("commits") != commits:
        bad.append(f"declared commits differ from Git's {len(commits)} in order")
    files = git(where, "diff", "--name-only", "--no-renames", "-z", since, head).stdout.split("\0")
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
    if not path.isascii() and any("\\x" in n for n in names):
        return True  # lsof escaped non-ASCII names (C locale), so they cannot be compared
    return not names or any(n == path or n.startswith(path + os.sep) for n in names)


def in_merged_pr(root: Path, branch: str, base: str, tip: str) -> bool:
    """True only when a merged PR of `branch` contains `tip`; any doubt, including no `gh`, is False."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))
    import lifecycle  # noqa: PLC0415 - one owner of what "merged" means

    try:
        return lifecycle.merged_pr_for(root, branch, base, tip) is not None
    except (lifecycle.Refused, ValueError, KeyError, TypeError) as exc:
        print(f"lanes: merge state of {branch} is unknown: {exc}", file=sys.stderr)
        return False


def keep_reason(root: Path, lane: str, info: dict | None, base: str, busy: Callable[[str], bool],
                merged: Callable[[Path, str, str, str], bool] = in_merged_pr) -> str:
    if info is None or not Path(lane).is_dir():
        return "gone"
    if info["main"]:
        return "the main checkout"
    if "locked" in info:
        return "locked"
    where = Path(lane)
    # The network question comes first, so that every local check below sees the lane as it is at removal time.
    unmerged = ""
    remote = f"refs/remotes/origin/{base}"
    if git(root, "rev-parse", "--verify", "--quiet", remote, ok=(0, 1)).returncode:
        unmerged = f"origin/{base} is unknown"
    elif git(where, "merge-base", "--is-ancestor", "HEAD", remote, ok=(0, 1)).returncode:
        branch = info.get("branch", "").removeprefix("refs/heads/")
        if not (branch and merged(root, branch, base, info["HEAD"])):
            unmerged = f"commits not in origin/{base} and no merged PR of this branch contains them"
    if git(where, "status", "--porcelain", "-uall").stdout.strip():
        return "uncommitted or untracked files"
    # `status` and `worktree remove` are both blind to edits of skip-worktree (S) and assume-unchanged (lowercase) files
    hidden = [entry[2:] for entry in git(where, "ls-files", "-v", "-z").stdout.split("\0")
              if entry and (entry[0] == "S" or entry[0].islower()) and os.path.lexists(where / entry[2:])]
    if hidden:
        return f"files git status cannot see changes in (skip-worktree or assume-unchanged): {', '.join(hidden[:4])}"
    ignored = git(where, "ls-files", "-o", "-i", "--exclude-standard", "--directory", "-z").stdout.split("\0")
    # only a whole ignored folder a tool rebuilds: a file inside a tracked build/ folder is someone's
    personal = [n for n in ignored if n and not (n.endswith("/") and n.rstrip("/").rsplit("/", 1)[-1] in REBUILT)]
    for name in ignored:  # a whole build folder is rebuilt, but a key, env or data file parked in one is not
        folder = where / name
        if not name.endswith("/") or folder.name not in REBUILT:
            continue
        if any(folder.glob(".env*")) or (folder.name in OUTPUT and any(
                found for pattern in SECRETS for found in folder.rglob(pattern))):
            personal.append(f"{name} (holds an env, data or key file)")
    if personal:
        return f"ignored files nothing rebuilds: {', '.join(personal[:4])}"
    if busy(lane):
        return "a process works in it, or that cannot be checked"
    if not unmerged and git(where, "rev-parse", "HEAD").stdout.strip() != info["HEAD"]:
        return "HEAD moved while it was being checked"
    return unmerged


def cleanup(root: Path, base: str, apply: bool, busy: Callable[[str], bool] = in_use,
            merged: Callable[[Path, str, str, str], bool] = in_merged_pr) -> list[str]:
    report = []
    with registry(root, write=apply) as data:
        trees = worktrees(root)
        for lane, rec in list(data.items()):
            info = trees.get(lane)
            try:
                why = keep_reason(root, lane, info, base, busy, merged)
            except (Refused, OSError, subprocess.SubprocessError) as exc:  # one broken lane must not hide the others
                report.append(f"keep {lane}: could not be inspected: {exc}")
                continue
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
                try:
                    git(root, "worktree", "remove", lane)  # no --force: git refuses what it considers dirty
                except (Refused, subprocess.SubprocessError) as exc:  # one stuck lane must not hide the others
                    report.append(f"keep {lane}: removal failed: {exc}")
                    continue
                del data[lane]
                report.append(f"removed {lane} (branch {rec['branch'] or '(detached)'}: not deleted by lanes)")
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
            bad = check(root, args[0], handoff, base_branch(root))
            print("\n".join(f"REJECT {b}" for b in bad) or "handoff matches Git and stays in scope")
            return 1 if bad else 0
        elif cmd == "cleanup" and args in ([], ["--apply"]):
            git(root, "fetch", "--quiet", "origin", ok=(0, 1, 128))
            print("\n".join(cleanup(root, base_branch(root), bool(args))))
        elif cmd == "plan" and (len(args) == 1 or (len(args) == 3 and args[1] == "--done")):
            done = {n for n in args[2].split(",") if n} if len(args) == 3 else set()
            items = json.loads(Path(args[0]).read_text(encoding="utf-8"))
            if not isinstance(items, dict):
                raise Refused("the scope file must be an object of story numbers")
            groups, waiting = plan_groups(items, done)
            for number, group in enumerate(groups, 1):
                print(f"group {number}: {', '.join(group)}")
            print("\n".join(waiting), end="\n" if waiting else "")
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
        wave = {"19": {"files": ["db/"]}, "22": {"files": ["app/"], "needs": [19]}, "23": {"files": ["db/x.sql"]},
                "24": {"files": ["web/"]}, "30": {"files": ["docs/"], "needs": [7]}}
        groups, waiting = plan_groups(wave)
        ok(groups == [["19", "24"], ["22", "23"]], f"dependencies and shared files order the groups: {groups}")
        ok(waiting == ["30 waits for 7"], f"an unmet need outside the wave waits: {waiting}")
        ok(plan_groups(wave, {"19", "7"})[0] == [["22", "23", "24"], ["30"]], "merged stories free their dependents")
        ok(len(plan_groups({str(n): {"files": [f"m{n}/"]} for n in range(5)})[0][0]) == 3, "a group holds at most 3")
        for broken in ({"1": {"files": []}}, {"1": {"files": ["src/*"]}}, {"1": {}}):
            refused(lambda: plan_groups(broken), f"a scope that cannot be judged is refused: {broken['1']}")
        refused(lambda: register(root, str(root), ["src/"]), "the main checkout is not a lane")
        refused(lambda: register(root, str(one), [".claude/"]), "a hidden scope is refused")
        register(root, str(one), ["src/a/"])
        refused(lambda: register(root, str(two), ["src/"]), "an overlapping scope serializes")
        register(root, str(two), ["src/b/"])

        def run(lane: Path, merged: bool = False) -> str:
            report = cleanup(root, "develop", False, lambda _p: False, lambda *_a: merged)
            return next(line for line in report if f" {lane}" in line)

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
        ok("no accepted handoff" in run(one, merged=True), "a merged PR alone does not finish an unchecked lane")
        with registry(root, write=True) as data:
            data[str(one)]["checked"] = stray
        ok(run(one, merged=True).startswith("removable"), "a squash-merged, checked lane is removable")
        with registry(root, write=True) as data:
            del data[str(one)]["checked"]
        ok(not in_merged_pr(root, "a", "develop", stray), "no answer from gh means not merged")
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
        (one / "node_modules").mkdir()
        (one / "node_modules/.env").write_text("SECRET=1\n")
        ok("env, data or key" in run(one), "an env file at the top of a package folder keeps the lane")
        shutil.rmtree(one / "node_modules")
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
        for flag in ("skip-worktree", "assume-unchanged"):
            git(one, "update-index", f"--{flag}", "src/a/x.txt")
            (one / "src/a/x.txt").write_text("hidden edit")
            ok("cannot see" in run(one), f"an edit hidden by {flag} keeps the lane")
            git(one, "update-index", f"--no-{flag}", "src/a/x.txt")
            git(one, "checkout", "-q", "--", "src/a/x.txt")
        ok(run(one).startswith("removable") and one.is_dir(), "a dry run removes nothing")
        def broken(path: str) -> bool:
            if path == str(one):
                raise OSError("no answer")
            return False

        report = cleanup(root, "develop", False, broken, lambda *_a: False)
        ok(any("could not be inspected" in r for r in report) and any(f" {two}" in r for r in report),
           "a lane that cannot be inspected does not stop the others")
        cleanup(root, "develop", True, lambda _p: False)
        ok(not one.exists() and two.is_dir(), "apply removes only the finished lane")
        ok(bool(git(root, "branch", "--list", "a").stdout.strip()), "its branch is kept")
        ok(cleanup(root, "develop", True, lambda _p: False) != [], "running it again is safe")

        three, other = box / "three", box / "other"  # a lane updated from the base after a sibling merged
        git(root, "worktree", "add", "-q", "-b", "c", str(three))
        register(root, str(three), ["src/c/"])
        own = commit(three, "src/c/x.txt")
        git(root, "worktree", "add", "-q", "-b", "sibling", str(other), "refs/remotes/origin/develop")
        git(root, "update-ref", "refs/remotes/origin/develop", commit(other, "src/d/y.txt"))
        git(three, *ident, "merge", "-q", "--no-edit", "refs/remotes/origin/develop")
        update = git(three, "rev-parse", "HEAD").stdout.strip()
        declared = {"head": update, "commits": [own, update], "files": ["src/c/x.txt"]}
        ok(check(root, str(three), declared, "develop") == [], "a sibling's merged work is not the lane's own",)
        stray = commit(three, "src/d/y.txt", "changed by this lane")
        bad = check(root, str(three), {"head": stray, "commits": [own, update, stray],
                                       "files": ["src/c/x.txt", "src/d/y.txt"]}, "develop")
        ok(any("outside" in b for b in bad), f"but editing a sibling's file is still outside the scope: {bad}")
    print("selftest PASS" if not fails else "selftest FAIL")
    return 1 if fails else 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--selftest"]:
        raise SystemExit(selftest())
    raise SystemExit(main(sys.argv[1:], Path(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()).resolve()))
