#!/usr/bin/env python3
"""After a merge, find the issues it unblocked. Dry run unless --apply.

An issue labelled `blocked` is released only when its body names its blockers (`Blocked by: #N, #M`), every one of
them is closed by a pull request that is MERGED into the target branch, and it carries no hold label. A closed issue
without such a PR, a missing permission or an unreadable answer keeps it blocked and is reported. `--apply` removes
only the `blocked` label; it is safe to repeat. Board status follows the project's own mapping (discovery.md).

Usage: reconcile-blockers.py --target BRANCH [--apply] | --selftest
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from collections.abc import Callable

BLOCKERS = re.compile(r"^[ \t]*(?:[-*][ \t]*)?\**Blocked[ -]by\**[ \t]*:\**[ \t]*(.+)$", re.I)
HOLDS = frozenset({"on-hold", "release-hold"})
Gh = Callable[..., str]


def gh(*args: str) -> str:
    return subprocess.run(["gh", *args], capture_output=True, text=True, check=True, timeout=60).stdout


def blockers(body: str) -> list[int] | None:
    """Declared blockers, or None when a declaration cannot be read completely."""
    found: set[int] = set()
    lines = (body or "").splitlines()
    declared = [(n, m.group(1).strip()) for n, line in enumerate(lines) if (m := BLOCKERS.match(line))]
    if len(declared) != len(re.findall(r"blocked[ -]by", body or "", re.I)):
        return None  # a mention this cannot parse ("also blocked by #5", a list under the label)
    for at, line in declared:
        after = next((x for x in lines[at + 1:] if x.strip()), "")
        if re.search(r"(,|&|\band)[\s.*]*$", line) or re.search(r"#\d|/issues/\d", after):
            return None  # the declaration continues on a later line
        refs = re.findall(r"#(\d+)", line)
        if not refs or re.sub(r"#\d+|,|and|\s|\.|\*", "", line):
            return None
        found.update(int(r) for r in refs)
    return sorted(found) or None


def delivered(number: int, target: str, repo: str, run: Gh) -> str:
    """"" when a merged PR into `target` closed the issue, else why not."""
    issue = json.loads(run("issue", "view", str(number), "--json", "state,closedByPullRequestsReferences"))
    if issue["state"] != "CLOSED":
        return f"#{number} is still open"
    for ref in issue.get("closedByPullRequestsReferences") or []:
        where = ref.get("repository") or {}
        if f"{(where.get('owner') or {}).get('login')}/{where.get('name')}".casefold() != repo.casefold():
            continue  # a PR in another repository delivers nothing to this one
        pr = json.loads(run("pr", "view", str(ref["number"]), "--json", "state,baseRefName"))
        if pr["state"] == "MERGED" and pr["baseRefName"] == target:
            return ""
    return (f"#{number} is closed, but no merged PR into {target} closed it (GitHub links a closing PR only when it "
            "targets the default branch: otherwise a person releases this)")


def plan(target: str, run: Gh) -> tuple[list[int], list[str]]:
    listed = json.loads(run("issue", "list", "--state", "open", "--label", "blocked", "--limit", "500",
                            "--json", "number,body,labels"))
    repo = json.loads(run("repo", "view", "--json", "nameWithOwner"))["nameWithOwner"]
    ready: list[int] = []
    kept: list[str] = []
    for issue in listed:
        number = issue["number"]
        if HOLDS & {label["name"].casefold() for label in issue["labels"]}:
            kept.append(f"#{number}: held by label")
            continue
        needs = blockers(issue.get("body") or "")
        if needs is None:
            kept.append(f"#{number}: its blockers are not declared readably")
            continue
        try:
            unmet = [why for n in needs if (why := delivered(n, target, repo, run))]
        except (subprocess.SubprocessError, OSError, ValueError, KeyError, TypeError) as exc:
            unmet = [f"cannot verify ({type(exc).__name__})"]
        if unmet:
            kept.append(f"#{number}: {'; '.join(unmet)}")
        else:
            ready.append(number)
    if len(listed) == 500:
        kept.append("more than 500 blocked issues: the rest were not read")
    return ready, kept


def reconcile(target: str, apply: bool, run: Gh = gh) -> int:
    failed = 0
    ready, kept = plan(target, run)
    for number in ready:
        if not apply:
            print(f"UNBLOCKABLE #{number}")
            continue
        try:
            run("issue", "edit", str(number), "--remove-label", "blocked")
            print(f"UNBLOCKED #{number}")
        except (subprocess.SubprocessError, OSError) as exc:
            failed += 1
            print(f"FAILED #{number}: {type(exc).__name__}; still blocked")
    for line in kept:
        print(f"KEPT {line}")
    print(f"{len(ready)} unblockable, {len(kept)} kept, {failed} failed")
    return 1 if failed else 0


def selftest() -> int:
    fails: list[str] = []

    def ok(cond: bool, label: str) -> None:
        print(f"  {'ok  ' if cond else 'FAIL'} {label}")
        if not cond:
            fails.append(label)

    ok(blockers("Blocked by: #1, #2") == [1, 2], "two blockers read")
    ok(blockers("**Blocked by:** #3 and #4.") == [3, 4], "markdown emphasis read")
    ok(blockers("Blocked by: #1 and the legal decision") is None, "an unreadable extra blocker keeps it blocked")
    ok(blockers("no dependency line") is None, "no declaration keeps it blocked")
    for body in ("Blocked by:\n#1\n#2", "Blocked by: #1,\n#2", "Blocked by: #1\n- #2", "Blocked by: #1\nAlso blocked by #5",
                 "Blocked by: #1\nand #2", "Blocked by: #1\n- [ ] #2", "Blocked by: #1 and\nissue 2", "Blocked by: #1\n**#2**",
                 "Blocked by: #1\nme/app#2", "Blocked by: #1\nhttps://github.com/me/app/issues/2"):
        ok(blockers(body) is None, f"a continued declaration keeps it blocked: {body!r}")

    issues = [
        {"number": 10, "body": "Blocked by: #1, #2", "labels": [{"name": "blocked"}]},
        {"number": 11, "body": "Blocked by: #1, #3", "labels": [{"name": "blocked"}]},
        {"number": 12, "body": "Blocked by: #1", "labels": [{"name": "blocked"}, {"name": "On-Hold"}]},
        {"number": 13, "body": "Blocked by: #4", "labels": [{"name": "blocked"}]},
        {"number": 14, "body": "Blocked by: #9", "labels": [{"name": "blocked"}]},
        {"number": 15, "body": "Blocked by: #5", "labels": [{"name": "blocked"}]},
    ]
    closed_by = {1: 101, 2: 102, 4: 104, 5: 101}
    prs = {101: "develop", 102: "develop", 104: "release"}
    edits: list[str] = []

    def fake(*args: str) -> str:
        if args[:2] == ("issue", "list"):
            return json.dumps(issues)
        if args[:2] == ("issue", "edit"):
            edits.append(args[2])
            return ""
        if args[:2] == ("repo", "view"):
            return json.dumps({"nameWithOwner": "me/app"})
        number = int(args[2])
        if args[0] == "pr":
            return json.dumps({"state": "MERGED", "baseRefName": prs[number]})
        if number == 9:
            raise OSError("no permission")
        return json.dumps({"state": "CLOSED" if number in closed_by else "OPEN",
                           "closedByPullRequestsReferences": [{"number": closed_by[number], "repository": {
                               "name": "other" if number == 5 else "app", "owner": {"login": "me"}}}] if number in closed_by else []})

    ready, kept = plan("develop", fake)
    ok(ready == [10], "only the issue with every blocker merged is released")
    ok(any(line.startswith("#11") and "still open" in line for line in kept), "a partly satisfied issue stays")
    ok(any(line.startswith("#12") and "held" in line for line in kept), "a hold label wins")
    ok(any(line.startswith("#13") and "no merged PR into develop" in line for line in kept), "another base is not delivery")
    ok(any(line.startswith("#14") and "cannot verify" in line for line in kept), "an unreadable blocker stays blocked")
    ok(any(line.startswith("#15") for line in kept), "a PR in another repository is not delivery")
    reconcile("develop", False, fake)
    ok(edits == [], "a dry run changes nothing")
    reconcile("develop", True, fake)
    ok(edits == ["10"], "apply edits only the released issue")
    print("selftest PASS" if not fails else "selftest FAIL")
    return 1 if fails else 0


if __name__ == "__main__":
    args = sys.argv[1:]
    if args == ["--selftest"]:
        raise SystemExit(selftest())
    if len(args) in (2, 3) and args[0] == "--target" and args[2:] in ([], ["--apply"]):
        try:
            raise SystemExit(reconcile(args[1], bool(args[2:])))
        except (subprocess.SubprocessError, OSError, ValueError, KeyError, TypeError) as exc:
            print(f"REFUSED: cannot read GitHub ({type(exc).__name__}); nothing was unblocked", file=sys.stderr)
            raise SystemExit(3) from exc
    print(__doc__, file=sys.stderr)
    raise SystemExit(2)
