#!/usr/bin/env python3
"""Update a project's installed kit from this checkout without overwriting what the project changed.

  sync-toolkit.py --target DIR            dry run: list what would change
  sync-toolkit.py --target DIR --apply    write the additions and safe updates, and record the version
  sync-toolkit.py --target DIR --apply --resolved PATH    record that you merged this conflict by hand
  sync-toolkit.py --selftest

A file is updated only when the project's copy is what was installed before: the version recorded in
`.claude/toolkit-lock.json`, or (before the first sync) any version the kit ever committed. Anything else is
reported and left alone. Nothing is deleted. A recorded file the project removed stays removed.
CLAUDE.md, settings.json, .mcp.json and the MCP allowlist are never written: merge them by hand.
Exit: 0 no conflicts, 1 conflicts to merge by hand, 2 nothing was judged (bad source, target or lock file).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

LOCK = ".claude/toolkit-lock.json"
FOLDERS = tuple(f".claude/{d}/" for d in ("skills", "agents", "commands", "hooks", "rules", "scripts", "hookify"))
FILES = (".claude/SKILLS_GUIDE.md", ".claude/context-canaries.tsv", ".claude/security-patterns.yaml",
         ".claude/claude-security-guidance.md", "docs/plans/TEMPLATE.md", "git-hooks/pre-commit-secrets.sh")
SEEDED = (".claude/rules/lessons.md",)  # the project's own content once it exists
BY_HAND = ("CLAUDE.md", ".claude/settings.json", ".mcp.json", ".claude/mcp-allowlist.txt")


class Refused(Exception):
    pass


def git(root: Path, *args: str) -> str:
    done = subprocess.run(["git", "-c", "core.quotePath=false", "-C", str(root), *args], capture_output=True, text=True)
    if done.returncode != 0:
        raise Refused(f"git {args[0]} failed in {root}: {done.stderr.strip()[:200]}")
    return done.stdout


def blob(path: Path) -> str:
    data = path.read_bytes()
    return hashlib.sha1(b"blob %d\0" % len(data) + data, usedforsecurity=False).hexdigest()


def managed(rel: str) -> bool:
    name = rel.rsplit("/", 1)[-1]
    return (rel.startswith(FOLDERS) or rel in FILES
            or (rel == f".claude/{name}" and name.startswith("hookify.") and name.endswith(".local.md")))


def source_files(source: Path) -> dict[str, tuple[str, int]]:
    """rel -> (blob id, permissions) for every committed kit file; refuses uncommitted kit changes."""
    changes = git(source, "status", "--porcelain", "-z", "--no-renames", "--untracked-files=all").split("\0")
    dirty = [line[3:] for line in changes if managed(line[3:])]
    if dirty:
        raise Refused(f"the kit has uncommitted changes, so it has no version to record: {', '.join(dirty[:3])}")
    out = {}
    for line in git(source, "ls-files", "-s").splitlines():
        meta, rel = line.split("\t", 1)
        mode, sha, _ = meta.split()
        if managed(rel) and mode in ("100644", "100755"):
            out[rel] = (sha, 0o755 if mode == "100755" else 0o644)
    if not out:
        raise Refused(f"no kit files found in {source}")
    return out


def history(source: Path) -> dict[str, set[str]]:
    """Every version of every file the kit has committed: the baseline for a project that has no lock file yet."""
    seen: dict[str, set[str]] = {}
    for line in git(source, "log", "--format=", "--raw", "--no-abbrev", "--no-renames", "HEAD").splitlines():
        if line.startswith(":"):
            meta, rel = line.split("\t", 1)
            seen.setdefault(rel, set()).add(meta.split()[3])
    return seen


def read_lock(target: Path) -> dict[str, str]:
    path = target / LOCK
    if not path.exists():
        return {}
    try:
        files = json.loads(path.read_text(encoding="utf-8"))["files"]
        if not all(isinstance(v, str) for v in files.values()):
            raise ValueError("a version is not text")
        return dict(files)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        # guessing a baseline here could overwrite a file the project reverted on purpose
        raise Refused(f"{LOCK} is unreadable ({type(exc).__name__}): restore it from git") from exc


def linked(target: Path, rel: str) -> bool:
    here = target
    for part in Path(rel).parts:
        here = here / part
        if here.is_symlink():
            return True
    return False


def plan(source: Path, target: Path, resolved: list[str]) -> tuple[dict[str, str], dict[str, str], dict]:
    """(status per file, lock to record, kit files)."""
    kit, lock, past = source_files(source), read_lock(target), history(source)
    for rel in resolved:  # merged by hand: this kit version is now the base, so only a newer one conflicts again
        if rel not in kit or not (target / rel).is_file():
            raise Refused(f"--resolved {rel}: not a kit file present in the project")
        lock[rel] = kit[rel][0]
    status, record = {}, dict(lock)
    for rel, (new, _) in sorted(kit.items()):
        dest, base = target / rel, lock.get(rel)
        if linked(target, rel) or (dest.exists() and not dest.is_file()):
            status[rel] = "conflict"
            continue
        have = blob(dest) if dest.exists() else None
        if have is None:
            status[rel] = "removed" if base else "add"
        elif have == new:
            status[rel] = "same"
        elif rel in SEEDED:
            status[rel] = "custom"
        elif base:
            status[rel] = "update" if have == base else "custom" if new == base else "conflict"
        else:
            status[rel] = "update" if have in past.get(rel, set()) else "conflict"
        if status[rel] in ("add", "same", "update"):
            record[rel] = new
    for rel in lock:
        if rel not in kit and (target / rel).exists():
            status[rel] = "gone"
    return status, record, kit


def sync(source: Path, target: Path, apply: bool, resolved: list[str]) -> int:
    source, target = source.resolve(), target.resolve()
    if not target.is_dir() or target == source or source in target.parents:
        raise Refused(f"{target} is not a separate project folder")
    if linked(target, LOCK):
        raise Refused(f"{LOCK} is a link")
    status, record, kit = plan(source, target, resolved)
    version = git(source, "rev-parse", "HEAD").strip()
    for kind, title in (("add", "add"), ("update", "update"), ("custom", "kept: changed by the project"),
                        ("removed", "kept removed by the project"), ("gone", "no longer in the kit (left in place)"),
                        ("conflict", "CONFLICT: merge by hand")):
        names = [rel for rel, got in status.items() if got == kind]
        if names:
            print(f"{title} ({len(names)})")
            print("\n".join(f"  {rel}" for rel in names))
    for rel in BY_HAND:
        if (source / rel).is_file() and (target / rel).is_file() and blob(source / rel) != blob(target / rel):
            print(f"never written, differs from the kit: {rel}")
    hook, scan = target / ".git/hooks/pre-commit", source / "git-hooks/pre-commit-secrets.sh"
    if hook.is_file() and scan.is_file() and blob(hook) != blob(scan):
        print("your .git/hooks/pre-commit differs from the kit's secret scan: copy or merge it, the sync never writes it")
    conflicts = sum(got == "conflict" for got in status.values())
    writes = [rel for rel, got in status.items() if got in ("add", "update")]
    if apply:
        for rel in writes:
            dest = target / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes((source / rel).read_bytes())
            dest.chmod(kit[rel][1])
        lock = target / LOCK
        lock.parent.mkdir(parents=True, exist_ok=True)
        lock.write_text(json.dumps({"source_commit": version, "files": record}, indent=1, sort_keys=True) + "\n",
                        encoding="utf-8")
    print(f"{'APPLIED' if apply else 'DRY RUN'} kit {version[:12]}: {len(writes)} file(s) "
          f"{'written' if apply else 'would be written'}, {conflicts} conflict(s)")
    if conflicts and apply:
        print("The kit is partly updated until the conflicts are merged: run your verification before relying on it.")
    return 1 if conflicts else 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--target", type=Path)
    parser.add_argument("--source", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--selftest", action="store_true")
    parser.add_argument("--resolved", action="append", default=[], metavar="PATH")
    args = parser.parse_args(argv)
    if args.selftest:
        return selftest()
    if not args.target:
        parser.error("--target is required")
    try:
        return sync(args.source, args.target, args.apply, args.resolved)
    except (Refused, OSError) as exc:
        print(f"sync-toolkit: {exc}", file=sys.stderr)
        return 2


def selftest() -> int:
    import contextlib  # noqa: PLC0415
    import io  # noqa: PLC0415

    failures = []

    def ok(passed: bool, label: str) -> None:
        print(f"  {'ok' if passed else 'FAIL'} {label}")
        if not passed:
            failures.append(label)

    def put(root: Path, rel: str, text: str) -> None:
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text)

    def commit(root: Path) -> None:
        git(root, "add", "-A")
        git(root, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false",
            "commit", "-qm", "c")

    def run(source: Path, target: Path, *extra: str) -> tuple[int, str]:
        said = io.StringIO()
        with contextlib.redirect_stdout(said), contextlib.redirect_stderr(said):
            code = main(["--source", str(source), "--target", str(target), *extra])
        return code, said.getvalue()

    with tempfile.TemporaryDirectory() as tmp:
        kit, app = Path(tmp) / "kit", Path(tmp) / "app"
        kit.mkdir()
        git(kit, "init", "-q")
        names = [f".claude/skills/{n}.md" for n in ("old", "mine", "same", "dropped", "later")]
        for rel in names:
            put(kit, rel, "v1\n")
        put(kit, ".claude/rules/lessons.md", "kit lessons\n")
        put(kit, ".claude/settings.json", "{}\n")
        put(kit, "README.md", "not part of an install\n")
        commit(kit)
        put(kit, ".claude/skills/old.md", "v2\n")
        put(kit, ".claude/skills/mine.md", "v2\n")
        put(kit, ".claude/skills/new.md", "v2\n")
        commit(kit)
        put(app, ".claude/skills/old.md", "v1\n")  # an untouched older copy, no lock file yet
        put(app, ".claude/skills/mine.md", "the project's words\n")
        put(app, ".claude/skills/same.md", "v1\n")
        put(app, ".claude/rules/lessons.md", "our lessons\n")
        put(app, ".claude/settings.json", '{"ours":1}\n')
        outside = Path(tmp) / "outside.md"
        outside.write_text("v1\n")
        (app / ".claude/skills/later.md").symlink_to(outside)

        code, said = run(kit, app)
        ok(code == 1 and "DRY RUN" in said, "dry run reports conflicts with exit 1")
        ok((app / ".claude/skills/old.md").read_text() == "v1\n" and not (app / LOCK).exists(), "dry run writes nothing")
        code, said = run(kit, app, "--apply")
        read = lambda rel: (app / rel).read_text()  # noqa: E731
        ok(read(".claude/skills/old.md") == "v2\n", "an untouched older copy is updated")
        ok(read(".claude/skills/new.md") == "v2\n", "a new kit file is added")
        ok(read(".claude/skills/mine.md") == "the project's words\n" and code == 1, "a customized file is never overwritten")
        ok(read(".claude/rules/lessons.md") == "our lessons\n", "the project's lessons are never overwritten")
        ok(read(".claude/settings.json") == '{"ours":1}\n' and "never written" in said, "settings are left to the person")
        ok(outside.read_text() == "v1\n", "a link is not followed")
        ok(not (app / "README.md").exists(), "files outside the install set stay in the kit")
        ok(json.loads(read(LOCK))["source_commit"] == git(kit, "rev-parse", "HEAD").strip(), "the version is recorded")

        (app / ".claude/skills/dropped.md").unlink()
        (app / ".claude/skills/later.md").unlink()
        put(app, ".claude/skills/new.md", "edited after install\n")
        put(app, ".claude/skills/same.md", "reverted\n")
        put(kit, ".claude/skills/old.md", "v3\n")
        put(kit, ".claude/skills/new.md", "v3\n")
        put(kit, ".claude/skills/dropped.md", "v3\n")
        (kit / ".claude/rules/lessons.md").unlink()
        commit(kit)
        code, said = run(kit, app, "--apply")
        ok(read(".claude/skills/old.md") == "v3\n", "a recorded, untouched file is updated")
        ok(read(".claude/skills/new.md") == "edited after install\n" and code == 1, "edited on both sides: conflict, kept")
        ok(read(".claude/skills/same.md") == "reverted\n", "changed by the project only: kept")
        ok(not (app / ".claude/skills/dropped.md").exists(), "a file the project removed stays removed")
        ok((app / ".claude/rules/lessons.md").exists(), "nothing is deleted when the kit drops a file")

        put(app, ".claude/skills/new.md", "v3 plus ours\n")  # the conflict, merged by hand
        merged = (".claude/skills/new.md",)
        code, said = run(kit, app, "--apply", "--resolved", *merged, "--resolved", ".claude/skills/mine.md")
        ok(code == 0 and read(merged[0]) == "v3 plus ours\n", "a hand merge is recorded and the conflict clears")
        put(kit, merged[0], "v4\n")
        commit(kit)
        ok(run(kit, app, "--apply")[0] == 1 and read(merged[0]) == "v3 plus ours\n", "a newer kit version conflicts again")
        ok(run(kit, app, "--apply", "--resolved", "README.md")[0] == 2, "only a kit file can be marked merged")
        put(app, ".git/hooks/pre-commit", "old scan\n")
        put(kit, "git-hooks/pre-commit-secrets.sh", "new scan\n")
        commit(kit)
        ok(".git/hooks/pre-commit differs" in run(kit, app)[1], "a stale installed scan is reported")

        put(kit, ".claude/skills/old.md", "v1\n")
        code, said = run(kit, app, "--apply")
        ok(code == 2 and read(".claude/skills/old.md") == "v3\n", "an uncommitted kit is refused")
        git(kit, "checkout", "-q", "--", ".claude/skills/old.md")
        put(app, LOCK, "not json")
        put(app, ".claude/skills/old.md", "v1\n")
        code, said = run(kit, app, "--apply")
        ok(code == 2 and read(".claude/skills/old.md") == "v1\n", "a broken lock file stops the run, no guessing")
        ok(run(kit, kit)[0] == 2, "the kit is not its own target")

    print("selftest FAIL" if failures else "selftest PASS")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
