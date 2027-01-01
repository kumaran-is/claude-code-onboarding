#!/usr/bin/env python3
"""Deterministic Git, claim and merge-gate steps of the `/next` issue lifecycle.

  lifecycle.py preflight                    repo state, integration branch and saved run, as JSON
  lifecycle.py sync                         move a clean checkout to the latest origin/<integration branch>
  lifecycle.py start <issue> <slug>         sync, claim the issue, branch from the synchronized base
  lifecycle.py phase <name> [--plan FILE]   record where the run is: planned, plan-approved, implementing, pr-open
  lifecycle.py scope <text>                 record an authorized multi-issue scope ("wave 3"); "" clears it
  lifecycle.py merge-gates <pr> <sha>       check every gate for that commit; print the merge command (never merges)
  lifecycle.py auto-merge <pr> <sha>        `/next --auto` only, and only when the target branch opts in: qualify and merge
  lifecycle.py finish <pr>                  after a merge (by anyone): sync, delete the branch, release the claim
  lifecycle.py release <issue>              drop this checkout's claim on an abandoned issue
  lifecycle.py recover <issue>              take over a claim left by another session (a human approves this command)
  lifecycle.py --selftest

The merge itself is `gh pr merge ... --match-head-commit <sha>`, run as its own command so that Claude Code
prompts a person (settings `ask` rule); a headless run cannot answer. Fail-closed: REFUSED on stderr, exit 3.

Config (optional) `.claude/lifecycle.json`: integration_branch, merge_method (squash|merge),
require_security_signoff, auto_merge ("enabled"; anything else is disabled), auto_merge_checks (required CI check names; [] = no CI), auto_merge_paths (trees that may merge
on their own; default in merge_policy.py). Defaults: develop when origin has it else origin's default branch, squash,
false, disabled. auto-merge reads them from the target branch on origin, so only a merged change turns it on. Its
evidence is local and written by this user's own processes: it is not server-side enforcement.
State: <git-dir>/claude-state/lifecycle.json (per checkout). Claim: refs/claims/issue-<N> on origin.
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

CONFIG = ".claude/lifecycle.json"
GREEN = {"SUCCESS", "NEUTRAL", "SKIPPED"}
PHASES = ("claimed", "planned", "plan-approved", "implementing", "pr-open")
PR_FIELDS = "number,state,headRefOid,headRefName,baseRefName,isDraft,mergeable,statusCheckRollup,mergeCommit,closingIssuesReferences,reviewDecision"


class Refused(Exception):
    pass


def need(cond: object, why: str) -> None:
    if not cond:
        raise Refused(why)


def run(root: Path, *cmd: str, ok: tuple[int, ...] = (0,), timeout: int = 120) -> str:
    try:
        done = subprocess.run(list(cmd), cwd=root, capture_output=True, text=True, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise Refused(f"cannot run {cmd[0]}: {type(exc).__name__}") from exc
    need(done.returncode in ok, f"{' '.join(cmd[:3])} failed: {done.stderr.strip()[:300]}")
    return done.stdout.strip()


def config(root: Path) -> dict:
    path = root / CONFIG
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise Refused(f"{CONFIG} is not readable JSON") from exc
    need(isinstance(data, dict), f"{CONFIG} is not an object")
    return data


def has_origin(root: Path) -> bool:
    return "origin" in run(root, "git", "remote").split()


def integration_branch(root: Path, settings: dict | None = None) -> str:
    name = (config(root) if settings is None else settings).get("integration_branch")
    if name:
        need(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]*", str(name)), f"invalid integration_branch in {CONFIG}")
        return str(name)
    if run(root, "git", "rev-parse", "--verify", "--quiet", "refs/remotes/origin/develop", ok=(0, 1)):
        return "develop"
    head = run(root, "git", "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD", ok=(0, 1))
    return head.removeprefix("origin/") or "main"


def merged_pr_for(root: Path, branch: str, base: str, tip: str = "") -> int | None:
    """The merged PR that contains this branch's commits; a reused branch name must not match an older PR.
    None: no merged PR under that name. Refused: there is one, but it cannot be tied to these commits."""
    tip = tip or run(root, "git", "rev-parse", "--verify", f"refs/heads/{branch}")
    found = json.loads(run(root, "gh", "pr", "list", "--head", branch, "--base", base,
                           "--state", "merged", "--json", "number,headRefOid", timeout=20))
    for pr in found:
        head = str(pr["headRefOid"])
        if head == tip:
            return pr["number"]
        run(root, "git", "fetch", "--quiet", "origin", head, ok=(0, 1, 128))  # "Update branch" moves the head
        if run(root, "git", "rev-list", "--count", f"{head}..{tip}", ok=(0, 128)) == "0":
            return pr["number"]
    need(not found, f"a merged PR exists for {branch} but not for its current commits")
    return None


def trusted_config(root: Path, base: str) -> dict:
    """The gate settings committed on the merge target: a PR cannot relax the gates that judge it."""
    run(root, "git", "fetch", "--quiet", "origin", f"+refs/heads/{base}:refs/remotes/origin/{base}")
    # full ref names throughout: a tag or branch called origin/<base> must never stand in for the remote one
    text = run(root, "git", "--no-replace-objects", "show", f"refs/remotes/origin/{base}:{CONFIG}", ok=(0, 128))
    try:
        data = json.loads(text or "{}")
    except ValueError as exc:
        raise Refused(f"{CONFIG} on {base} is not readable JSON") from exc
    need(isinstance(data, dict), f"{CONFIG} on {base} is not an object")
    return data


def state_file(root: Path) -> Path:
    git_dir = Path(run(root, "git", "rev-parse", "--git-dir"))
    return (git_dir if git_dir.is_absolute() else root / git_dir) / "claude-state" / "lifecycle.json"


def load(root: Path) -> dict:
    path = state_file(root)
    if not path.is_file():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:  # a corrupt record is never "free"
        raise Refused(f"{path} is corrupt; inspect it before continuing") from exc


def save(root: Path, state: dict) -> None:
    path = state_file(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2), encoding="utf-8")
    tmp.replace(path)


def session() -> str:
    return os.environ.get("CLAUDE_CODE_SESSION_ID") or "terminal"


def owned_by_other(state: dict) -> bool:
    return bool(state.get("issue")) and state.get("session") != session()


def uncommitted(root: Path) -> list[str]:
    """Work a branch switch must not carry or lose. Plans and sign-off documents travel with the checkout."""
    text = run(root, "git", "status", "--porcelain", "-z", "--no-renames", "-uall")
    entries = [e for e in text.split("\0") if e]
    # run() strips the output, so the first entry may have lost the leading blank of its two status columns
    names = [e[3:] if len(e) > 2 and e[2] == " " else e[2:] for e in entries]
    return [n for n in names if not re.match(r"docs/(plans|approvals)/", n)]


def plan_digest(root: Path, plan: str) -> str:
    path = root / plan
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else ""


def preflight(root: Path) -> dict:
    base = integration_branch(root)
    state = load(root)
    git_dir = state_file(root).parent.parent
    busy = [n for n in ("MERGE_HEAD", "CHERRY_PICK_HEAD", "rebase-merge", "rebase-apply") if (git_dir / n).exists()]
    counts = "0\t0"
    if run(root, "git", "rev-parse", "--verify", "--quiet", f"refs/remotes/origin/{base}", ok=(0, 1)) and \
            run(root, "git", "rev-parse", "--verify", "--quiet", f"refs/heads/{base}", ok=(0, 1)):
        counts = run(root, "git", "rev-list", "--left-right", "--count", f"{base}...refs/remotes/origin/{base}")
    ahead, behind = counts.split()
    report = {"integration_branch": base, "branch": run(root, "git", "branch", "--show-current") or "(detached)",
              "uncommitted": uncommitted(root)[:20], "operation_in_progress": busy,
              "base_ahead_of_origin": int(ahead), "base_behind_origin": int(behind), "run": state or None,
              "owned_by_another_session": owned_by_other(state)}
    if state.get("phase") == "pr-open":  # someone else may have merged it since this run last looked
        try:
            report["merged_pr"] = merged_pr_for(root, state["branch"], base)
        except (Refused, ValueError, KeyError, TypeError, IndexError):
            report["merged_pr"] = "unknown"
    if state.get("plan_digest"):
        report["plan_approval_current"] = plan_digest(root, state.get("plan", "")) == state["plan_digest"]
    return report


def sync(root: Path) -> str:
    """Put a clean checkout on the latest origin/<base>; never over local-only commits or uncommitted work."""
    base = integration_branch(root)
    need(has_origin(root), "no origin remote: there is no trusted baseline to synchronize with")
    other = uncommitted(root)
    need(not other, f"uncommitted work in the checkout, nothing was moved: {other[:5]}")
    remote = f"refs/remotes/origin/{base}"
    run(root, "git", "fetch", "--quiet", "origin", f"+refs/heads/{base}:{remote}")
    if not run(root, "git", "branch", "--show-current"):
        need(run(root, "git", "for-each-ref", "--contains", "HEAD", "--count=1"),
             "the detached HEAD has commits that are on no branch; give them a branch first")
    git_dir, common = run(root, "git", "rev-parse", "--path-format=absolute", "--git-dir", "--git-common-dir").split("\n")
    if git_dir != common:  # a linked worktree cannot switch to a base another checkout holds: detach at the trusted tip
        run(root, "git", "switch", "--quiet", "--detach", remote)
        return run(root, "git", "rev-parse", "HEAD")
    local =run(root, "git", "rev-parse", "--verify", "--quiet", f"refs/heads/{base}", ok=(0, 1))
    if local:
        ahead = run(root, "git", "rev-list", "--count", f"{remote}..refs/heads/{base}")
        need(ahead == "0", f"local {base} has {ahead} commit(s) that are not on origin/{base}; nothing was checked out")
    run(root, "git", "switch", "--quiet", *([base] if local else ["-c", base, "--no-track", remote]))
    run(root, "git", "merge", "--ff-only", "--quiet", remote)
    head = run(root, "git", "rev-parse", "HEAD")
    need(head == run(root, "git", "rev-parse", remote), f"{base} is not at origin/{base} after the update")
    return head


def claim_ref(issue: int) -> str:
    return f"refs/claims/issue-{issue}"


def remote_claim(root: Path, issue: int) -> str:
    line = run(root, "git", "ls-remote", "origin", claim_ref(issue))
    return line.split()[0] if line else ""


def claim(root: Path, issue: int, expected: str = "") -> str:
    """Create (or, with `expected`, replace) the claim ref atomically: the server refuses if it changed."""
    ref = claim_ref(issue)
    tree = run(root, "git", "hash-object", "-w", "-t", "tree", os.devnull)
    sha = run(root, "git", "commit-tree", tree, "-m", f"claim issue {issue} by {session()} at {time.time_ns()}")
    done = subprocess.run(["git", "push", "--quiet", f"--force-with-lease={ref}:{expected}", "origin", f"{sha}:{ref}"],
                          cwd=root, capture_output=True, text=True, timeout=120, check=False)
    need(done.returncode == 0, f"issue #{issue} could not be claimed (another execution holds {ref}, or the push "
                               f"failed): {done.stderr.strip()[:200]}")
    return sha


def unclaim(root: Path, issue: int, sha: str) -> None:
    if sha and remote_claim(root, issue) == sha:
        run(root, "git", "push", "--quiet", f"--force-with-lease={claim_ref(issue)}:{sha}", "origin", f":{claim_ref(issue)}")


def held(root: Path, state: dict) -> None:
    need(remote_claim(root, state["issue"]) == state.get("claim"),
         f"the claim on #{state['issue']} was taken over or removed on origin; stop and tell the user")


def start(root: Path, issue: int, slug: str) -> str:
    state = load(root)
    need(not owned_by_other(state), f"another session is working on #{state.get('issue')} in this checkout "
                                    f"(since {state.get('since')}); resume it there or `recover {state.get('issue')}`")
    if state.get("issue") == issue:
        held(root, state)
        run(root, "git", "switch", "--quiet", state["branch"])
        return f"RESUME #{issue} on {state['branch']} at phase {state.get('phase')}"
    need(not state.get("issue"), f"#{state.get('issue')} is unfinished (phase {state.get('phase')}); finish or release it")
    need(re.fullmatch(r"[a-z0-9][a-z0-9-]{0,60}", slug), "slug must be lower-case words joined by '-'")
    head = sync(root)
    branch = f"feature/{issue}-{slug}"
    need(not run(root, "git", "branch", "--list", branch), f"branch {branch} already exists; check what is on it first")
    sha = claim(root, issue)
    try:
        run(root, "git", "switch", "--quiet", "-c", branch)
    except Refused:
        unclaim(root, issue, sha)
        raise
    save(root, {**{k: v for k, v in state.items() if k == "scope"}, "issue": issue, "branch": branch, "claim": sha,
                "base_sha": head, "session": session(), "phase": "claimed",
                "since": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
    return f"STARTED #{issue} on {branch} from {head[:12]}"


def set_phase(root: Path, name: str, plan: str = "") -> str:
    need(name in PHASES, f"phase must be one of {', '.join(PHASES)}")
    state = load(root)
    need(state.get("issue") and not owned_by_other(state), "this session has no run in this checkout")
    held(root, state)
    state["phase"] = name
    if plan:
        need((root / plan).is_file(), f"no plan file at {plan}")
        state["plan"] = plan
    if name == "plan-approved":  # a resume hint, not proof of approval: a changed plan must be approved again
        need(state.get("plan"), "record the plan first: phase planned --plan <file>")
        state["plan_digest"] = plan_digest(root, state["plan"])
    save(root, state)
    return f"#{state['issue']} {name}"


def release(root: Path, issue: int) -> str:
    state = load(root)
    need(state.get("issue") == issue and not owned_by_other(state), f"this session does not hold #{issue}")
    unclaim(root, issue, state.get("claim", ""))
    save(root, {k: v for k, v in state.items() if k == "scope"})
    return f"released #{issue}"


def recover(root: Path, issue: int) -> str:
    state = load(root)
    need(not state.get("issue") or state["issue"] == issue, f"this checkout holds #{state.get('issue')}, not #{issue}")
    branch = state.get("branch") or run(root, "git", "branch", "--show-current")
    need(branch.startswith(f"feature/{issue}-"), f"switch to the feature/{issue}-... branch first. If none exists, the "
                                                 f"claim is abandoned: git push origin :{claim_ref(issue)}")
    sha = claim(root, issue, remote_claim(root, issue))
    save(root, {**state, "issue": issue, "branch": branch, "claim": sha, "session": session(),
                "phase": state.get("phase", "claimed")})
    return f"recovered #{issue} on {branch}"


def pr_view(root: Path, number: int) -> dict:
    text = run(root, "gh", "pr", "view", str(number), "--json", PR_FIELDS)
    try:
        return json.loads(text)
    except ValueError as exc:
        raise Refused("gh pr view returned no JSON") from exc


def github_gates(pr: dict) -> list[str]:
    bad = []
    if pr.get("isDraft"):
        bad.append("the PR is a draft")
    if pr.get("reviewDecision") == "CHANGES_REQUESTED":
        bad.append("a reviewer requested changes")
    if pr.get("mergeable") != "MERGEABLE":
        bad.append(f"GitHub reports mergeable={pr.get('mergeable')}")
    for check in pr.get("statusCheckRollup") or []:
        result = check.get("conclusion") or check.get("state") or check.get("status") or "UNKNOWN"
        if result not in GREEN:
            bad.append(f"check {check.get('name') or check.get('context')} is {result}")
    return bad


def evidence(root: Path) -> list[tuple[str, str, str]]:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import review_state  # noqa: PLC0415 - a missing helper refuses through the caller

    return [("verify pre-pr", *review_state.stamp_check(root, "verify", ("pre-pr",))),
            ("review", *review_state.review_check(root)),
            ("lessons review", *review_state.stamp_check(root, "lessons"))]


def merge_gates(root: Path, number: int, sha: str, proof=evidence) -> str:
    pr = pr_view(root, number)
    settings = trusted_config(root, pr["baseRefName"])
    base = integration_branch(root, settings)
    need(pr["state"] == "OPEN", f"PR #{number} is {pr['state']}; use `finish {number}` for a merged PR")
    need(pr["baseRefName"] == base, f"PR #{number} targets {pr['baseRefName']}, not {base}")
    head = pr["headRefOid"]
    need(len(sha) >= 12 and head.startswith(sha),
         f"reviewed commit {sha or '(none)'} is not the PR head {head[:12]}: review and approve the current head")
    state = load(root)
    if state.get("issue") and state.get("branch") == pr["headRefName"]:
        held(root, state)
    bad = github_gates(pr)
    here = run(root, "git", "rev-parse", "HEAD")
    if here != head:
        bad.append(f"the checkout is at {here[:12]}, not the PR head, so its evidence cannot be read")
    else:
        if uncommitted(root):
            bad.append(f"uncommitted work: {uncommitted(root)[:5]}")
        bad += [f"{label} evidence is {state}: {why}" for label, state, why in proof(root) if state != "VALID"]
        if settings.get("require_security_signoff"):
            short = run(root, "git", "rev-parse", "--short", "HEAD")
            if not list((root / "docs/approvals").glob(f"security-*-{short}.md")):
                bad.append(f"no security sign-off: a person saves docs/approvals/security-YYYY-MM-DD-{short}.md")
    need(not bad, "merge gates not met:\n  - " + "\n  - ".join(bad))
    method = settings.get("merge_method", "squash")
    need(method in ("squash", "merge"), f"merge_method in {CONFIG} must be squash or merge")
    note = "" if pr.get("statusCheckRollup") else "\nNOTE: GitHub ran no checks on this PR; the local evidence is the only verification."
    harness = run(root, "git", "diff", "--name-only", f"refs/remotes/origin/{base}...HEAD", "--", ".claude", ".github", "CLAUDE.md", ".mcp.json")
    if harness:
        note += f"\nNOTE: this PR changes the harness itself; review these first: {' '.join(harness.split()[:8])}"
    return (f"GATES PASS for PR #{number} at {head}{note}\n"
            f"Run this as its own command so a person approves it:\n"
            f"gh pr merge {number} --{method} --match-head-commit {head}")


def kit(name: str):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    return __import__(name)  # a missing helper raises; main() turns that into a refusal


def policy_reasons(root: Path, target: str, head: str, trees: object) -> tuple[list[str], list[str]]:
    """(why a person merges, changed files), judged by the merge_policy.py committed on the target branch."""
    source = run(root, "git", "--no-replace-objects", "show", f"refs/remotes/origin/{target}:.claude/scripts/merge_policy.py")
    policy: dict = {"__name__": "trusted_merge_policy"}
    exec(compile(source, "merge_policy.py@target", "exec"), policy)  # noqa: S102 - the merged, trusted copy
    if trees is not None:
        need(isinstance(trees, list) and trees and all(isinstance(t, str) and re.fullmatch(r"[\w.-]+(/[\w.-]+)*/", t)
             for t in trees), f"auto_merge_paths in {CONFIG} must be a list of folders ending in /")
    chosen = tuple(trees) if trees else policy["ORDINARY"]
    base = f"refs/remotes/origin/{target}"
    return (policy["manual_changes"](root, base, head, chosen),
            [path for *_, path in policy["changes"](root, base, head)])


def auto_merge(root: Path, number: int, sha: str, proof=evidence, coverage=None, unattended=None) -> str:
    """Merge one `/next --auto` PR without a person, or refuse and leave it for one. Never retries or forces."""
    review_state = kit("review_state")
    unattended = unattended or (lambda: review_state.is_auto(root, session()))
    coverage = coverage or (lambda files: review_state.review_coverage(root, files))
    # the target comes from the default base's copy of the config, never from the PR or the checkout
    default = integration_branch(root, {})
    target = integration_branch(root, trusted_config(root, default))
    settings = trusted_config(root, target)
    need(settings.get("auto_merge") == "enabled",
         f"auto_merge is not \"enabled\" in {CONFIG} on origin/{target}: a person merges this PR")
    need(unattended(), "not a `/next --auto` session: a person merges this PR")
    pr = pr_view(root, number)
    need(pr.get("baseRefName") == target, f"PR #{number} targets {pr.get('baseRefName')}, not {target}")
    state = load(root)
    need(state.get("issue") and state.get("branch") == pr.get("headRefName") and not owned_by_other(state),
         "this session does not hold the claim for this PR's branch")
    held(root, state)
    merge_gates(root, number, sha, proof)  # open, mergeable, green, this head checked out and clean, evidence VALID
    head = pr["headRefOid"]
    # GitHub lists no check until a workflow registers and reports a skipped one as fine, so the target names the
    # checks that must have SUCCEEDED; [] says this repository has no CI
    expected = settings.get("auto_merge_checks")
    need(isinstance(expected, list) and all(isinstance(n, str) for n in expected),
         f"set auto_merge_checks in {CONFIG} on the target to the required check names ([] for a repository without CI)")
    passed = {c.get("name") or c.get("context") for c in pr.get("statusCheckRollup") or []
              if (c.get("conclusion") or c.get("state")) == "SUCCESS"}
    need(set(expected) <= passed, f"required checks have not succeeded: {', '.join(sorted(set(expected) - passed))}")
    need(run(root, "git", "merge-base", "--is-ancestor", f"refs/remotes/origin/{target}", head, ok=(0, 1)) == ""
         and run(root, "git", "rev-list", "--count", f"{head}..refs/remotes/origin/{target}") == "0",
         f"the branch is behind origin/{target}: update it, verify and review again")
    manual, files = policy_reasons(root, target, head, settings.get("auto_merge_paths"))
    gaps = [f"a person merges {reason}" for reason in manual] + coverage(files)
    need(not gaps, "auto-merge not qualified:\n  - " + "\n  - ".join(gaps))
    # requalify what can move while the checks ran: the opt-in, the target and the PR head
    need(trusted_config(root, target) == settings, "the target's merge settings changed during qualification")
    need(run(root, "git", "rev-list", "--count", f"{head}..refs/remotes/origin/{target}") == "0", "the target moved; requalify")
    latest = pr_view(root, number)
    need(latest.get("headRefOid") == head, "the PR head moved; requalify")
    need(not github_gates(latest), f"the PR changed during qualification: {github_gates(latest)}")
    method = settings.get("merge_method", "squash")
    run(root, "gh", "pr", "merge", str(number), f"--{method}", "--match-head-commit", head)
    after = pr_view(root, number)
    need(after.get("state") == "MERGED" and after.get("mergeCommit"),
         f"gh accepted the merge but PR #{number} is {after.get('state')}; treat it as not merged")
    return f"AUTO-MERGED PR #{number} at {head} into {target}; now run `finish {number}`"


def clean_lanes(root: Path, base: str) -> list[str]:
    """Remove finished lane worktrees after a merge. lanes.py keeps anything unsure; a failure here is only reported,
    because the merge is already reconciled."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "next-issue" / "scripts"))
    try:
        import lanes  # noqa: PLC0415 - optional part of the kit

        return [f"lanes: {line}" for line in lanes.cleanup(root, base, True) if line != "no registered lane"]
    except Exception as exc:  # noqa: BLE001 - reported, never hidden
        return [f"lanes NOT cleaned: {type(exc).__name__}: {exc}"]


def finish(root: Path, number: int) -> str:
    pr = pr_view(root, number)
    need(pr["state"] == "MERGED" and pr.get("mergeCommit"), f"PR #{number} is {pr['state']}, not merged; nothing was changed")
    need(pr["baseRefName"] == integration_branch(root), f"PR #{number} was merged into {pr['baseRefName']}")
    state = load(root)
    mine = state.get("branch") == pr["headRefName"]
    need(not (mine and owned_by_other(state)), "another session owns this run")
    if state.get("issue") and not mine:
        return (f"PR #{number} is merged. The checkout was left alone: #{state['issue']} is in progress on "
                f"{state.get('branch')}")
    sync(root)
    run(root, "git", "merge-base", "--is-ancestor", pr["mergeCommit"]["oid"], "HEAD")
    lines = [f"PR #{number} is merged and {pr['baseRefName']} is synchronized"]
    lines += clean_lanes(root, pr["baseRefName"])  # first: a branch held by a worktree cannot be deleted
    branch = pr["headRefName"]
    tip = run(root, "git", "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}", ok=(0, 1))
    held_by_worktree = f"branch refs/heads/{branch}" in run(root, "git", "worktree", "list", "--porcelain").splitlines()
    if tip and held_by_worktree:
        lines.append(f"local branch {branch} KEPT: a worktree has it checked out")
    elif tip == pr["headRefOid"]:  # every local commit went through the PR (also true after a squash)
        run(root, "git", "branch", "--quiet", "-D", branch)
        lines.append(f"local branch {branch} deleted")
    elif tip:
        lines.append(f"local branch {branch} KEPT: it has commits that are not in the merged PR")
    if mine:
        unclaim(root, state["issue"], state.get("claim", ""))
        save(root, {k: v for k, v in state.items() if k == "scope"})
        lines.append(f"claim on #{state['issue']} released")
    closes = [r["number"] for r in pr.get("closingIssuesReferences") or []]
    lines.append(f"issues this PR closes: {closes or 'none'}")
    if load(root).get("scope"):
        lines.append(f"authorized scope '{load(root)['scope']}': select the next issue and stop at its plan")
    return "\n".join(lines)


def main(argv: list[str], root: Path) -> int:
    try:
        cmd, args = (argv[0] if argv else ""), argv[1:]
        if cmd == "preflight" and not args:
            print(json.dumps(preflight(root), indent=2))
        elif cmd == "sync" and not args:
            need(not load(root).get("issue"), "an issue run is open in this checkout; resume, finish or release it")
            print(f"synchronized at {sync(root)[:12]}")
        elif cmd == "start" and len(args) == 2 and args[0].isdigit():
            print(start(root, int(args[0]), args[1]))
        elif cmd == "phase" and (len(args) == 1 or (len(args) == 3 and args[1] == "--plan")):
            print(set_phase(root, args[0], args[2] if len(args) == 3 else ""))
        elif cmd == "scope" and len(args) == 1:
            save(root, {**load(root), "scope": args[0]})
            print(f"scope: {args[0] or '(single issue)'}")
        elif cmd == "merge-gates" and len(args) == 2 and args[0].isdigit():
            print(merge_gates(root, int(args[0]), args[1]))
        elif cmd == "auto-merge" and len(args) == 2 and args[0].isdigit():
            print(auto_merge(root, int(args[0]), args[1]))
        elif cmd == "finish" and len(args) == 1 and args[0].isdigit():
            print(finish(root, int(args[0])))
        elif cmd in ("release", "recover") and len(args) == 1 and args[0].isdigit():
            print((release if cmd == "release" else recover)(root, int(args[0])))
        else:
            print(__doc__, file=sys.stderr)
            return 2
    except Refused as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 3
    return 0


FAKE_GH = """#!/usr/bin/env python3
import sys
from pathlib import Path
box = Path(__file__).resolve().parent.parent
if sys.argv[1:3] == ["pr", "view"]:
    print((box / "pr.json").read_text())
elif sys.argv[1:3] == ["pr", "list"]:  # read-only; missing file = GitHub unreachable
    if not (box / "merged.json").exists():
        sys.exit(1)
    print((box / "merged.json").read_text())
elif sys.argv[1:3] == ["pr", "merge"] and (box / "allow-merge").exists():
    import json
    pr = json.loads((box / "pr.json").read_text())
    pr.update(state="MERGED", mergeCommit={"oid": pr["headRefOid"]})
    (box / "pr.json").write_text(json.dumps(pr))
    (box / "merge-call.txt").write_text(" ".join(sys.argv[1:]))
else:
    with (box / "other-gh-calls.log").open("a") as log:
        log.write(" ".join(sys.argv[1:]) + "\\n")
    sys.exit(1)
"""


def selftest() -> int:
    box = Path(tempfile.mkdtemp(prefix="lifecycle-selftest-"))
    fail = 0
    saved = dict(os.environ)
    os.environ.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
                      GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t", CLAUDE_CODE_SESSION_ID="one")

    def git(where: Path, *args: str) -> str:
        return run(where, "git", *args)

    def commit(where: Path, name: str, text: str = "x") -> str:
        (where / name).write_text(text, encoding="utf-8")
        git(where, "add", name)
        git(where, "commit", "-qm", name)
        return git(where, "rev-parse", "HEAD")

    def call(where: Path, *args: str) -> tuple[int, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(list(args), where)
        return code, out.getvalue() + err.getvalue()

    def check(label: str, got: tuple[int, str], code: int, needle: str = "") -> None:
        nonlocal fail
        ok = got[0] == code and needle in got[1]
        fail += not ok
        print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f": {got}"))

    def true(label: str, cond: bool) -> None:
        check(label, (0 if cond else 1, ""), 0)

    try:
        origin, one, two = box / "origin.git", box / "one", box / "two"
        git(box, "init", "-q", "--bare", "-b", "develop", str(origin))
        git(box, "clone", "-q", str(origin), str(one))
        git(one, "switch", "-q", "-c", "develop")
        commit(one, "base.txt")
        git(one, "push", "-q", "origin", "develop")
        git(box, "clone", "-q", str(origin), str(two))
        upstream = commit(two, "upstream.txt")
        git(two, "push", "-q", "origin", "develop")

        (one / "base.txt").write_text("mine", encoding="utf-8")
        check("sync refuses uncommitted work", call(one, "sync"), 3, "base.txt")
        true("uncommitted work is untouched", (one / "base.txt").read_text() == "mine")
        git(one, "checkout", "-q", "--", "base.txt")
        local = commit(one, "local.txt")
        check("sync refuses local-only commits", call(one, "sync"), 3, "not on origin/develop")
        true("the local commit is untouched", git(one, "rev-parse", "HEAD") == local)
        git(one, "reset", "-q", "--hard", "HEAD~1")
        check("sync fast-forwards to the trusted base", call(one, "sync"), 0, upstream[:12])

        check("start branches from the synchronized base", call(one, "start", "7", "add-thing"), 0, "STARTED #7")
        true("branch name and base", git(one, "branch", "--show-current") == "feature/7-add-thing"
             and git(one, "rev-parse", "HEAD") == upstream)
        check("another clone cannot claim the same issue", call(two, "start", "7", "add-thing"), 3, "could not be claimed")
        true("the refused clone stays on the base", git(two, "branch", "--show-current") == "develop")
        lane = box / "lane"  # the main checkout holds develop, so a linked worktree cannot switch to it
        git(two, "worktree", "add", "-q", "--detach", str(lane), "origin/develop")
        check("a linked worktree starts its own issue", call(lane, "start", "9", "lane-work"), 0, "STARTED #9")
        check("and releases it", call(lane, "release", "9"), 0)
        true("the main checkout stayed on the base", git(two, "branch", "--show-current") == "develop")
        os.environ["CLAUDE_CODE_SESSION_ID"] = "two"
        check("another session cannot take the checkout", call(one, "start", "8", "other"), 3, "another session")
        check("another session cannot record phases", call(one, "phase", "implementing"), 3, "no run")
        os.environ["CLAUDE_CODE_SESSION_ID"] = "one"
        check("the same session resumes", call(one, "start", "7", "add-thing"), 0, "RESUME #7")
        check("a second issue waits for the first", call(one, "start", "8", "other"), 3, "unfinished")

        (one / "docs/plans").mkdir(parents=True)
        (one / "docs/plans/7.md").write_text("plan", encoding="utf-8")
        check("approval needs a recorded plan", call(one, "phase", "plan-approved"), 3, "record the plan")
        call(one, "phase", "planned", "--plan", "docs/plans/7.md")
        call(one, "phase", "plan-approved")
        check("approval is current", call(one, "preflight"), 0, '"plan_approval_current": true')
        (one / "docs/plans/7.md").write_text("changed plan", encoding="utf-8")
        check("a changed plan needs approval again", call(one, "preflight"), 0, '"plan_approval_current": false')
        os.environ["CLAUDE_CODE_SESSION_ID"] = "two"
        git(one, "switch", "-q", "develop")
        saved_state = load(one)
        state_file(one).unlink()
        check("recover refuses outside the issue's branch", call(one, "recover", "7"), 3, "feature/7-")
        save(one, saved_state)
        git(one, "switch", "-q", "feature/7-add-thing")
        check("a new session recovers an interrupted run", call(one, "recover", "7"), 0, "recovered #7")
        check("and resumes it", call(one, "start", "7", "add-thing"), 0, "RESUME #7")

        mine = load(one)
        git(two, "push", "-q", "--force", "origin", "HEAD:refs/claims/issue-7")
        check("a taken-over claim stops resume", call(one, "start", "7", "add-thing"), 3, "taken over")
        check("a taken-over claim stops phases", call(one, "phase", "implementing"), 3, "taken over")
        git(one, "push", "-q", "--force", "origin", f"{mine['claim']}:refs/claims/issue-7")

        git(one, "add", "docs/plans/7.md")
        head = commit(one, "feature.txt")
        git(one, "push", "-q", "origin", "feature/7-add-thing")
        (box / "bin").mkdir()
        (box / "bin/gh").write_text(FAKE_GH, encoding="utf-8")
        (box / "bin/gh").chmod(0o755)
        os.environ["PATH"] = f"{box / 'bin'}{os.pathsep}{os.environ['PATH']}"
        pr = {"number": 3, "state": "OPEN", "headRefOid": head, "headRefName": "feature/7-add-thing", "baseRefName": "develop",
              "isDraft": False, "mergeable": "MERGEABLE", "statusCheckRollup": [{"name": "ci", "conclusion": "SUCCESS"}],
              "mergeCommit": None, "closingIssuesReferences": [{"number": 7}]}

        def view(**change) -> None:
            (box / "pr.json").write_text(json.dumps({**pr, **change}), encoding="utf-8")

        def gates(sha: str, proof) -> tuple[int, str]:
            try:
                return 0, merge_gates(one, 3, sha, proof)
            except Refused as exc:
                return 3, str(exc)

        valid = lambda _root: [("review", "VALID", "")]  # noqa: E731
        view()
        call(one, "phase", "pr-open")
        check("an unreachable PR list is unknown, never 'not merged'", call(one, "preflight"), 0, '"merged_pr": "unknown"')
        (box / "merged.json").write_text('[{"number": 2, "headRefOid": "0"}]', encoding="utf-8")
        check("an older PR from a reused branch name is not this merge", call(one, "preflight"), 0, '"merged_pr": "unknown"')
        tip = run(one, "git", "rev-parse", "HEAD")
        (box / "merged.json").write_text(json.dumps([{"number": 3, "headRefOid": tip}]), encoding="utf-8")
        check("a resumed run sees an external merge", call(one, "preflight"), 0, '"merged_pr": 3')
        (box / "merged.json").write_text("[]", encoding="utf-8")
        check("an open PR is not reported as merged", call(one, "preflight"), 0, '"merged_pr": null')
        check("gates pass and print the SHA-bound command",gates(head, valid), 0, f"--squash --match-head-commit {head}")
        check("an unreviewed commit is refused", gates("0" * 40, valid), 3, "is not the PR head")
        check("a missing approval SHA is refused", gates("", valid), 3, "(none)")
        check("missing evidence is refused", gates(head, lambda _r: [("review", "MISSING", "none")]), 3, "review evidence is MISSING")
        check("real evidence reader refuses an unreviewed tree", call(one, "merge-gates", "3", head), 3, "evidence is")
        view(statusCheckRollup=[{"name": "ci", "conclusion": "FAILURE"}])
        check("a failing check is refused", gates(head, valid), 3, "check ci is FAILURE")
        view(headRefOid=upstream)
        check("a moved head is refused", gates(head, valid), 3, "is not the PR head")
        view()
        (two / ".claude").mkdir(exist_ok=True)
        (two / CONFIG).write_text('{"require_security_signoff": true}', encoding="utf-8")
        git(two, "add", CONFIG)
        git(two, "commit", "-qm", "require sign-off")
        git(two, "push", "-q", "origin", "develop")
        check("the merge target's gate settings apply, not the PR's", gates(head, valid), 3, "no security sign-off")
        git(two, "rm", "-q", CONFIG)
        git(two, "commit", "-qm", "drop requirement")
        git(two, "push", "-q", "origin", "develop")
        check("finish refuses an unmerged PR", call(one, "finish", "3"), 3, "not merged")
        true("merge-gates and finish never merged", not (box / "other-gh-calls.log").exists())

        def auto(sha: str = head, coverage=lambda _f: [], unattended=lambda: True, proof=valid) -> tuple[int, str]:
            try:
                return 0, auto_merge(one, 3, sha, proof, coverage, unattended)
            except Refused as exc:
                return 3, str(exc)

        def settings(**values) -> None:
            git(two, "pull", "-q", "origin", "develop")
            (two / ".claude/scripts").mkdir(parents=True, exist_ok=True)
            (two / CONFIG).write_text(json.dumps(values), encoding="utf-8")
            policy_source = Path(__file__).with_name("merge_policy.py").read_text(encoding="utf-8")
            (two / ".claude/scripts/merge_policy.py").write_text(policy_source, encoding="utf-8")
            git(two, "add", ".claude")
            git(two, "commit", "-qm", "merge settings", "--allow-empty")
            git(two, "push", "-q", "origin", "develop")

        def refresh() -> str:  # bring the PR branch up to the target and point the fake PR at it
            git(one, "fetch", "-q", "origin")
            git(one, "merge", "-q", "--no-edit", "origin/develop")
            git(one, "push", "-q", "origin", "feature/7-add-thing")
            pr["headRefOid"] = git(one, "rev-parse", "HEAD")
            view()
            return pr["headRefOid"]

        (one / CONFIG).parent.mkdir(parents=True, exist_ok=True)
        (one / CONFIG).write_text('{"auto_merge": "enabled"}', encoding="utf-8")
        check("auto-merge ignores an opt-in that is only in the checkout", auto(), 3, "is not \"enabled\"")
        git(one, "add", CONFIG)
        git(one, "stash", "-q")
        planted = git(one, "rev-parse", "stash@{0}")  # a commit that opts in, named like the remote target
        git(one, "stash", "pop", "-q")
        git(one, "tag", "origin/develop", planted)
        check("a tag called origin/develop cannot stand in for the target", auto(), 3, "is not \"enabled\"")
        git(one, "tag", "-d", "origin/develop")
        git(one, "reset", "-q")
        (one / CONFIG).unlink()
        settings(auto_merge="disabled", auto_merge_paths=["src/"])
        check("disabled never merges", auto(), 3, "is not \"enabled\"")
        settings(auto_merge="enabled", auto_merge_checks=["ci"])
        head = refresh()
        check("a root file outside the ordinary trees waits for a person", auto(head), 3, "a person merges feature.txt")
        settings(auto_merge="enabled", auto_merge_checks=["ci"], auto_merge_paths=["docs/"])
        head = refresh()
        check("still manual outside the project's trees", auto(head), 3, "a person merges feature.txt")
        git(one, "rm", "-q", "feature.txt")
        (one / "src").mkdir(exist_ok=True)
        head = commit(one, "src/app.ts")
        git(one, "push", "-q", "origin", "feature/7-add-thing")
        settings(auto_merge="enabled", auto_merge_checks=["ci"])
        pr["headRefOid"] = head
        view()
        check("a branch behind the target is refused", auto(head), 3, "behind origin/develop")
        head = refresh()
        (box / "allow-merge").touch()
        check("an attended session cannot auto-merge", auto(head, unattended=lambda: False), 3, "not a `/next --auto`")
        view(statusCheckRollup=[])
        check("a required check that has not registered is refused", auto(head), 3, "have not succeeded: ci")
        view(statusCheckRollup=[{"name": "ci", "conclusion": "SKIPPED"}])
        check("a skipped required check is refused", auto(head), 3, "have not succeeded: ci")
        view(reviewDecision="CHANGES_REQUESTED")
        check("a requested change is refused", auto(head), 3, "requested changes")
        view()
        check("missing review coverage is refused", auto(head, coverage=lambda _f: ["not covered"]), 3, "not covered")
        check("stale evidence is refused", auto(head, proof=lambda _r: [("review", "CHANGED", "x")]), 3, "CHANGED")
        check("a moved head is refused", auto("0" * 40), 3, "is not the PR head")
        view(statusCheckRollup=[{"name": "ci", "status": "IN_PROGRESS"}])
        check("a pending check is refused", auto(head), 3, "IN_PROGRESS")
        view(baseRefName="release")
        check("another base branch is refused", auto(head), 3, "targets release")
        view()
        true("no refusal reached gh pr merge", not (box / "merge-call.txt").exists())
        check("a qualified PR merges at its exact head", auto(head), 0, "AUTO-MERGED PR #3")
        true("the merge is bound to the head", f"--match-head-commit {head}" in (box / "merge-call.txt").read_text())
        (box / "allow-merge").unlink()
        view()
        check("a merge gh does not perform is not reported as merged", auto(head), 3, "gh pr merge failed")
        (box / "other-gh-calls.log").unlink(missing_ok=True)
        git(two, "pull", "-q", "origin", "develop")
        git(two, "rm", "-rq", ".claude")
        git(two, "commit", "-qm", "drop settings")
        git(two, "push", "-q", "origin", "develop")
        head = refresh()

        # a person squash-merges outside this session
        git(two, "fetch", "-q", "origin")
        git(two, "merge", "-q", "--squash", "origin/feature/7-add-thing")
        git(two, "commit", "-qm", "squash #3")
        git(two, "push", "-q", "origin", "develop")
        merged = git(two, "rev-parse", "HEAD")
        call(one, "scope", "wave 1")
        view(state="MERGED", mergeCommit={"oid": merged})
        check("finish reconciles an external merge", call(one, "finish", "3"), 0, "claim on #7 released")
        true("base synchronized and branch removed", git(one, "rev-parse", "HEAD") == merged
             and not git(one, "branch", "--list", "feature/7-add-thing"))
        true("claim removed from origin", not git(one, "ls-remote", "origin", "refs/claims/issue-7"))
        git(one, "switch", "-q", "--detach")
        orphan = commit(one, "orphan.txt")
        check("sync refuses to abandon detached commits", call(one, "sync"), 3, "no branch")
        true("the detached commit is still checked out", git(one, "rev-parse", "HEAD") == orphan)
        git(one, "switch", "-q", "develop")
        check("finish is idempotent and keeps the authorized scope", call(one, "finish", "3"), 0, "authorized scope 'wave 1'")
        check("the next issue starts from the new base", call(one, "start", "8", "next-thing"), 0, merged[:12])
        check("repeating finish leaves the next run's checkout alone", call(one, "finish", "3"), 0, "left alone")
        true("still on the next branch", git(one, "branch", "--show-current") == "feature/8-next-thing")
        check("release drops the claim", call(one, "release", "8"), 0, "released #8")
        true("claim removed after release", not git(one, "ls-remote", "origin", "refs/claims/issue-8"))

        done = one / ".claude" / "worktrees" / "done"
        with (one / ".git" / "info" / "exclude").open("a", encoding="utf-8") as handle:
            handle.write("/.claude/worktrees/\n")  # as the kit's .gitignore does; else the lane is uncommitted work
        git(one, "fetch", "-q", "origin")
        git(one, "worktree", "add", "-q", "-b", "lane-done", str(done), "origin/develop")
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "next-issue" / "scripts"))
        import lanes  # noqa: PLC0415
        lanes.register(one, str(done), ["src/"])
        (done / "src").mkdir(exist_ok=True)
        work = commit(done, "src/lane.txt")
        lanes.check(one, str(done), {"head": work, "commits": [work], "files": ["src/lane.txt"]})
        git(done, "push", "-q", "origin", "lane-done:develop")
        check("finish removes a finished lane worktree", call(one, "finish", "3"), 0, "lanes: removed")
        true("the lane folder is gone and its branch is kept",
             not done.exists() and bool(git(one, "branch", "--list", "lane-done")))
        squashed = one / ".claude" / "worktrees" / "squashed"
        git(one, "worktree", "add", "-q", "-b", "lane-squashed", str(squashed), "origin/develop")
        lanes.register(one, str(squashed), ["docs/"])
        (squashed / "docs").mkdir(exist_ok=True)
        tip = commit(squashed, "docs/squashed.txt")  # never pushed to develop: only a merged PR can vouch for it
        lanes.check(one, str(squashed), {"head": tip, "commits": [tip], "files": ["docs/squashed.txt"]})
        (box / "merged.json").write_text(json.dumps([{"number": 5, "headRefOid": "0" * 40}]))
        check("a merged PR of other commits keeps the lane", call(one, "finish", "3"), 0, "no merged PR")
        true("the lane is still there", squashed.is_dir())
        (box / "merged.json").write_text(json.dumps([{"number": 5, "headRefOid": tip}]))
        check("finish removes a squash-merged lane", call(one, "finish", "3"), 0, "lanes: removed")
        true("the squashed lane folder is gone", not squashed.exists())
        (box / "merged.json").unlink()

        git(one, "switch", "-q", "--detach")
        held_lane = one / ".claude" / "worktrees" / "held"
        git(one, "worktree", "add", "-q", "-b", "feature/7-add-thing", str(held_lane), pr["headRefOid"])
        check("finish keeps a branch another worktree holds", call(one, "finish", "3"), 0, "a worktree has it checked out")
        true("the held worktree is untouched", held_lane.is_dir())
    finally:
        os.environ.clear()
        os.environ.update(saved)
        shutil.rmtree(box, ignore_errors=True)
    print("selftest PASS" if fail == 0 else "selftest FAIL")
    return 1 if fail else 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--selftest"]:
        raise SystemExit(selftest())
    raise SystemExit(main(sys.argv[1:], Path(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()).resolve()))
