#!/usr/bin/env python3
"""Move an issue's card on the configured GitHub Project board, then read it back.

  board.py move ISSUE todo|in_progress|in_review|done|blocked
  board.py --selftest

The board comes from OWNER=, REPO= and PROJECT_NUMBER= in docs/github-issues-strategy/repo-config.md or
.github/project-config.md; a project with other status names adds e.g. STATUS_IN_PROGRESS=Doing. With no board
configured it says NOT APPLICABLE and exits 0. Exit 1: the card was not moved. Exit 3: gh or the board refused.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

CONFIGS = ("docs/github-issues-strategy/repo-config.md", ".github/project-config.md")
STATUSES = {"todo": "Todo", "in_progress": "In Progress", "in_review": "In Review", "done": "Done", "blocked": "Blocked"}
LIMIT = 1000


class Refused(Exception):
    pass


def gh(*args: str) -> dict:
    done = subprocess.run(["gh", *args, "--format", "json"], capture_output=True, text=True, timeout=120, check=False)
    if done.returncode != 0:
        raise Refused(f"gh {' '.join(args[:2])} failed: {done.stderr.strip()[:200]}")
    return json.loads(done.stdout)


def config(root: Path) -> dict[str, str]:
    """{} only when no file names a board. A board that is named but unreadable is refused, never skipped."""
    for name in CONFIGS:
        path = root / name
        text = path.read_text(encoding="utf-8") if path.is_file() else ""
        if "PROJECT_NUMBER" not in text:
            continue
        pairs = re.findall(r"""^[\s>*`|-]*(?:export\s+)?([A-Z_]+)\s*=\s*["']?([^"'`#|*\n]*?)["'`*|]*\s*(?:#.*)?$""", text, re.M)
        found = {key: value.strip() for key, value in pairs}
        if not (found.get("OWNER") and found.get("REPO") and found.get("PROJECT_NUMBER", "").isdigit()):
            raise Refused(f"{name} names a board but OWNER=, REPO= and a numeric PROJECT_NUMBER= are not all readable")
        return found
    return {}


def card(run: Callable[..., dict], where: list[str], repo: str, issue: int) -> dict:
    listed = run("project", "item-list", *where, "--limit", str(LIMIT)).get("items") or []
    if len(listed) >= LIMIT:
        raise Refused(f"the board returned {LIMIT} items, so it may be cut off")
    mine = [i for i in listed if (i.get("content") or {}).get("number") == issue
            and i["content"].get("type") == "Issue" and str(i["content"].get("repository", "")).casefold() == repo.casefold()]
    if len(mine) != 1:
        raise Refused(f"#{issue} of {repo} has {len(mine)} cards on the board")
    return mine[0]


def move(root: Path, issue: int, status: str, run: Callable[..., dict] = gh) -> tuple[int, str]:
    cfg = config(root)
    if not cfg:
        return 0, "NOT APPLICABLE: no Project board is configured"
    wanted = cfg.get(f"STATUS_{status.upper()}", STATUSES[status]).strip()
    number, owner = cfg["PROJECT_NUMBER"], cfg["OWNER"].strip()
    where = [number, "--owner", owner]
    field = next((f for f in run("project", "field-list", *where).get("fields") or [] if f.get("name") == "Status"), {})
    option = next((o for o in field.get("options") or [] if o["name"].casefold() == wanted.casefold()), None)
    if not option:
        raise Refused(f"the board has no Status option '{wanted}' (set STATUS_{status.upper()}= in the config)")
    repo = cfg["REPO"] if "/" in cfg["REPO"] else f"{owner}/{cfg['REPO']}"
    item = card(run, where, repo, issue)
    if str(item.get("status", "")).casefold() == wanted.casefold():
        return 0, f"UNCHANGED: #{issue} is already '{option['name']}'"
    run("project", "item-edit", "--id", item["id"], "--project-id", run("project", "view", *where)["id"],
        "--field-id", field["id"], "--single-select-option-id", option["id"])
    now = str(card(run, where, repo, issue).get("status", ""))
    if now.casefold() != wanted.casefold():
        return 1, f"NOT MOVED: #{issue} still reads '{now}'"
    return 0, f"MOVED: #{issue} to '{option['name']}' (read back)"


def selftest() -> int:
    fails: list[str] = []

    def ok(cond: bool, label: str) -> None:
        print(f"  {'ok  ' if cond else 'FAIL'} {label}")
        if not cond:
            fails.append(label)

    def board(status: str, *, writes: bool = True, copies: int = 1) -> tuple[Callable[..., dict], list[str]]:
        state, calls = {"status": status}, []

        def run(*args: str) -> dict:
            calls.append(args[1])
            if args[1] == "field-list":
                return {"fields": [{"name": "Status", "id": "F", "options": [{"id": "1", "name": "Todo"}, {"id": "2", "name": "Doing"}, {"id": "3", "name": "Done"}]}]}
            if args[1] == "item-list":
                content = {"number": 7, "type": "Issue", "repository": "o/app"}
                return {"items": [{"id": "I", "status": state["status"], "content": content}] * copies}
            if args[1] == "item-edit" and writes:
                state["status"] = "Done"
            return {"id": "P"}

        return run, calls

    def refused(fn: Callable[[], object], label: str) -> None:
        try:
            fn()
            ok(False, label)
        except Refused:
            ok(True, label)

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        run, calls = board("Todo")
        ok(move(root, 7, "done", run)[1].startswith("NOT APPLICABLE") and not calls, "no board configured: nothing is called")
        (root / ".github").mkdir()
        (root / ".github" / "project-config.md").write_text("OWNER=o\nREPO=app\n`PROJECT_NUMBER=3`\nSTATUS_IN_PROGRESS=Doing\n")
        ok(move(root, 7, "done", run)[1].startswith("MOVED") and "item-edit" in calls, "a card is moved and read back")
        run, calls = board("Done")
        ok(move(root, 7, "done", run)[1].startswith("UNCHANGED") and "item-edit" not in calls, "the same status writes nothing")
        run, _ = board("Todo", writes=False)
        ok(move(root, 7, "done", run)[0] == 1, "a write the board did not keep is reported")
        run, calls = board("Todo")
        refused(lambda: move(root, 7, "in_review", run), "a status the board does not have is refused")
        refused(lambda: move(root, 8, "done", run), "an issue with no card is refused")
        refused(lambda: move(root, 7, "done", board("Todo", copies=2)[0]), "two matching cards are refused")
        ok(move(root, 7, "in_progress", board("Doing")[0])[1].startswith("UNCHANGED"), "a configured status name is used")
        conf = root / ".github" / "project-config.md"
        for text in ('OWNER = o\n**REPO=app**\nexport PROJECT_NUMBER="3" # board\n', "| OWNER=o |\n- REPO=o/App\nPROJECT_NUMBER=3\n"):
            conf.write_text(text)
            ok(move(root, 7, "done", board("Todo")[0])[1].startswith("MOVED"), f"a common config spelling is read: {text[:14]!r}")
        for text, label in (("OWNER=o\nPROJECT_NUMBER=3\n", "no REPO="), ("OWNER=o\nREPO=app\nPROJECT_NUMBER=three\n", "a bad number")):
            conf.write_text(text)
            refused(lambda: move(root, 7, "done", board("Todo")[0]), f"a named but unreadable board is refused: {label}")
        conf.write_text("OWNER=other\nREPO=app\nPROJECT_NUMBER=3\n")
        refused(lambda: move(root, 7, "done", board("Todo")[0]), "another owner's repository of the same name is not moved")

    print("selftest PASS" if not fails else f"selftest FAIL ({len(fails)})")
    return 1 if fails else 0


def main(argv: list[str]) -> int:
    if argv == ["--selftest"]:
        return selftest()
    if len(argv) != 3 or argv[0] != "move" or not argv[1].isdigit() or argv[2] not in STATUSES:
        print(__doc__, file=sys.stderr)
        return 2
    try:
        rc, message = move(Path(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()), int(argv[1]), argv[2])
    except (Refused, OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 3
    print(message)
    return rc


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
