#!/usr/bin/env python3
"""Review state for the opt-in enforcement kit: findings ledger + content-fingerprinted evidence stamps.

State lives under <git-common-dir>/claude-state/review/<branch>/ (inside .git: never in the working tree): ledger.json, stamps/<name>.json and the
opt-in marker `enabled`. Hooks import this file; humans and Claude use the CLI.

  review_state.py init | enabled | disable
  review_state.py findings add --reviewer R --severity S --summary T [--location L]
  review_state.py findings list [--state OPEN]
  review_state.py findings close ID --class CONTROL|MECHANISM|STATIC|NOCONTROL --evidence TEXT
  review_state.py findings dismiss ID --reason TEXT [--decision WORDS]   (required for HIGH and CRITICAL)
  review_state.py findings fail ID --note TEXT       (a close did not survive re-verification)
  review_state.py findings blocking                  (exit 1 when any finding blocks)
  review_state.py findings rereview                  (reviewers whose findings were closed since their last report)
  review_state.py stamp write NAME [--note TEXT] [--mode MODE] [--exit-code N]
                                                     (after the check PASSED on the current tree;
                                                     /verify records its mode: quick | pre-commit | full | pre-pr;
                                                     the Stop hook records ralph. Non-zero --exit-code is refused.)
  review_state.py stamp check NAME [--mode M1,M2]    (VALID | INSUFFICIENT | CHANGED | EXPIRED | MISSING | UNKNOWN;
                                                     exit 0 only on VALID; --mode requires one of those modes)
  review_state.py history [--files a,b] [--uncommitted]   (optional git log/blame for /review-code)
  review_state.py --selftest

Rules (verification-before-completion/reference/verification-loop.md §4):
  - closing needs an evidence class; STATIC evidence must cite path:line; evidence/reasons >= 20 chars.
  - 2 failed closes -> INVESTIGATION_REQUIRED, which closes only with CONTROL or MECHANISM evidence.
  - review round = most reports by any one reviewer; rounds 1-2 block on every open finding, round 3+
    only on CRITICAL/HIGH (MEDIUM/LOW stay open and go into the PR body).
  - a stamp is VALID only when the working-tree content fingerprint matches and it is younger than
    REVIEW_STAMP_MAX_AGE_HOURS (default 72). Anything else is not valid evidence.
"""
from __future__ import annotations

import argparse
import contextlib
import fnmatch
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

SEVERITIES = ("CRITICAL", "HIGH", "MEDIUM", "LOW")
CLASSES = ("CONTROL", "MECHANISM", "STATIC", "NOCONTROL")
OPEN_STATES = ("OPEN", "INVESTIGATION_REQUIRED")
FINDING_RE = re.compile(
    r"^\s*(?:[-*]\s*)?`?FINDING:\s*(CRITICAL|HIGH|MEDIUM|LOW)\s*\|\s*([^|]+?)\s*\|\s*(.+?)\s*`?\s*$", re.M)
NONE_RE = re.compile(r"^\s*(?:[-*]\s*)?`?FINDINGS:\s*none\b", re.M | re.I)
CONTRACT = (
    "FINDINGS LEDGER CONTRACT (enforcement kit is on for this branch): end your report with one line per "
    "finding, exactly `FINDING: <CRITICAL|HIGH|MEDIUM|LOW> | <path:line or area> | <one-line summary>`, "
    "or the single line `FINDINGS: none`. Lines in any other shape are not recorded. "
    "Name each changed file you actually read on its own line, `REVIEWED: <repo-relative path>`: an automatic merge "
    "needs every changed file named by both code-reviewer and security-reviewer. If this change needs a person to "
    "merge it, add `MERGE-MANUAL: <reason>` on its own line; it holds the whole branch, so otherwise write no such line.")
REVIEWED_RE = re.compile(r"^\s*(?:[-*]\s*)?`?REVIEWED:\s*`?([^`\n]+?)`?\s*$", re.M)
MERGE_MANUAL_RE = re.compile(r"^[ \t>*_`#|+\-\[\]\d.)]*MERGE-MANUAL[ \t*_`]*[:\-\u2014\u2013]?\s*(.*)$", re.M | re.I)
COVERAGE_REVIEWERS = ("code-reviewer", "security-reviewer")


def git(*args: str, cwd: Path, env: dict | None = None, timeout: int = 20) -> str:
    out = subprocess.run(["git", *args], cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout)
    if out.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {out.stderr.strip()[:200]}")
    return out.stdout.strip()


def project_root() -> Path:
    env = os.environ.get("CLAUDE_PROJECT_DIR")
    if env:
        return Path(env)
    try:
        return Path(git("rev-parse", "--show-toplevel", cwd=Path.cwd()))
    except (RuntimeError, OSError):
        return Path.cwd()


def state_base(root: Path) -> Path:
    """Runtime state lives in the repository's git directory, never in the working tree (nothing to ignore or
    commit; linked worktrees share it). Outside git: a per-project folder in the system temp directory."""
    try:
        common = Path(git("rev-parse", "--git-common-dir", cwd=root))
        return (common if common.is_absolute() else root / common).resolve() / "claude-state"
    except (RuntimeError, OSError):
        import hashlib
        return Path(tempfile.gettempdir()) / "claude-state" / hashlib.sha256(str(root.resolve()).encode()).hexdigest()[:12]


def state_dir(root: Path) -> Path:
    try:
        branch = git("rev-parse", "--abbrev-ref", "HEAD", cwd=root)
    except (RuntimeError, OSError):
        branch = "no-git"
    def safe(name: str) -> Path:
        return state_base(root) / "review" / re.sub(r"[^A-Za-z0-9._-]", "__", name)

    here = safe(branch)
    if not here.is_dir():  # `git branch -m` must not leave open findings behind under the old name
        try:
            for line in git("reflog", "show", "--format=%gs", f"refs/heads/{branch}", cwd=root).splitlines():
                old = re.match(r"Branch: renamed refs/heads/(\S+) to refs/heads/", line)
                live = git("for-each-ref", "--format=%(refname)", "refs/heads", cwd=root).splitlines()
                if old and f"refs/heads/{old.group(1)}" not in live and safe(old.group(1)).is_dir():
                    os.replace(safe(old.group(1)), here)
                    break
        except (RuntimeError, OSError):
            pass  # no reflog (detached or new branch): nothing to carry over
    return here


def is_enabled(root: Path) -> bool:
    return os.environ.get("CLAUDE_ENFORCEMENT_KIT") == "1" or (state_dir(root) / "enabled").is_file()


def auto_marker(root: Path, session: str, kind: str) -> Path:
    """Per-session markers for `/next --auto`: `requested` (the user typed it) and `planned` (plan reviewed).
    Only hooks write them; they live outside the per-branch folders because the run starts on the base branch."""
    return state_base(root) / "next-auto-sessions" / f"{re.sub(r'[^A-Za-z0-9._-]', '_', session)}.{kind}"


def mark_auto(root: Path, session: str, kind: str, note: str = "") -> None:
    path = auto_marker(root, session, kind)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"at": time.time(), "note": note}) + "\n")


def is_auto(root: Path, session: str) -> bool:
    return bool(session) and auto_marker(root, session, "requested").is_file()


def plan_kind(root: Path, tree: Path) -> str:
    """The marker name for a plan review of `tree`. A lane's review is bound to its path AND branch; "" (never
    reviewed) when the lane's branch cannot be read."""
    if tree.resolve() == root.resolve():
        return "planned"
    branch = lane_branch(tree)
    if not branch:
        return ""
    folder = re.sub(r"[^A-Za-z0-9_-]", "_", tree.name)  # the coordinator expires a story's lane by this name
    return f"planned.{folder}." + hashlib.sha256(f"{tree.resolve()}\0{branch}".encode()).hexdigest()[:16]


def lane_branch(tree: Path) -> str:
    """The branch a lane is on, also while it is being rebased; "" when it is plainly detached or unreadable."""
    try:
        return git("symbolic-ref", "--quiet", "HEAD", cwd=tree).strip()
    except (RuntimeError, OSError, subprocess.TimeoutExpired):
        pass
    try:
        git_dir = Path(git("rev-parse", "--absolute-git-dir", cwd=tree).strip())
        for name in ("rebase-merge/head-name", "rebase-apply/head-name"):
            if (git_dir / name).is_file():
                return (git_dir / name).read_text(encoding="utf-8").strip()
    except (RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
        print(f"review_state: branch of {tree} not readable ({type(exc).__name__})", file=sys.stderr)
    return ""


def plan_pending(root: Path, session: str, tree: Path | None = None) -> bool:
    """An unattended run that has not had the independent plan review of this checkout yet."""
    if not is_auto(root, session):
        return False
    kind = plan_kind(root, tree or root)
    return not (kind and auto_marker(root, session, kind).is_file())


def forget_plans(root: Path, session: str) -> None:
    folder = auto_marker(root, session, "planned")
    for marker in folder.parent.glob(folder.name + "*"):
        marker.unlink(missing_ok=True)


@contextlib.contextmanager
def ledger(root: Path, write: bool = False):
    """Yield the ledger dict under an exclusive lock; persist atomically when write=True."""
    import fcntl
    d = state_dir(root)
    d.mkdir(parents=True, exist_ok=True)
    path = d / "ledger.json"
    with open(d / ".lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        data = json.loads(path.read_text()) if path.is_file() else {"next_id": 1, "findings": [], "reports": {}}
        yield data
        if write:
            fd, tmp = tempfile.mkstemp(dir=d)
            with os.fdopen(fd, "w") as fh:
                json.dump(data, fh, indent=2)
            os.replace(tmp, path)


def review_round(data: dict) -> int:
    counts: dict[str, int] = {}
    for rep in data["reports"].values():
        counts[rep["reviewer"]] = counts.get(rep["reviewer"], 0) + 1
    return max(counts.values(), default=0)


def blocking(data: dict) -> list[dict]:
    late = review_round(data) >= 3
    return [f for f in data["findings"] if f["state"] in OPEN_STATES
            and (not late or f["severity"] in ("CRITICAL", "HIGH") or f["state"] == "INVESTIGATION_REQUIRED")]


def add_finding(data: dict, reviewer: str, severity: str, summary: str, location: str = "-", agent_id: str = "") -> dict:
    severity = severity.upper()
    if severity not in SEVERITIES:
        raise ValueError(f"severity must be one of {SEVERITIES}")
    for f in data["findings"]:  # the same reviewer re-reporting an open finding does not duplicate it
        if f["state"] in OPEN_STATES and f["reviewer"] == reviewer and f["summary"] == summary and f["location"] == location:
            return f
    f = {"id": f"F{data['next_id']}", "reviewer": reviewer, "severity": severity, "location": location,
         "summary": summary, "state": "OPEN", "attempts": 0, "agent_id": agent_id, "opened": time.time(),
         "resolution": None}
    data["next_id"] += 1
    data["findings"].append(f)
    return f


def record_report(data: dict, reviewer: str, agent_id: str, text: str, tree: str = "") -> tuple[str, int]:
    """Parse a reviewer report. Returns (status, count): status is recorded | duplicate | none | missing.
    `tree` is the fingerprint the reviewer saw (set by the SubagentStop hook): review_check() trusts only that."""
    for reason in MERGE_MANUAL_RE.findall(text or ""):  # sticky, and kept even from a report with no finding line
        hold = f"{reviewer}: {reason.strip('*_` ')[:200] or 'no reason given'}"
        if hold not in data.setdefault("holds", []):
            data["holds"].append(hold)
    rows = FINDING_RE.findall(text or "")
    if agent_id and agent_id in data["reports"]:  # a handback then a final message: keep anything only the second says
        for sev, loc, summary in rows:
            add_finding(data, reviewer, sev, summary, loc, agent_id)
        return "duplicate", 0
    if not rows and not NONE_RE.search(text or ""):
        return "missing", 0
    for sev, loc, summary in rows:
        add_finding(data, reviewer, sev, summary, loc, agent_id)
    data["reports"][agent_id or f"anon-{len(data['reports']) + 1}"] = {"reviewer": reviewer, "at": time.time(),
                                                                       "count": len(rows), "tree": tree,
                                                                       "reviewed": sorted(set(REVIEWED_RE.findall(text)))}
    return ("recorded" if rows else "none"), len(rows)


def find(data: dict, fid: str) -> dict:
    for f in data["findings"]:
        if f["id"] == fid:
            return f
    raise ValueError(f"no finding {fid}")


def close(data: dict, fid: str, klass: str, evidence: str) -> dict:
    f = find(data, fid)
    klass = klass.upper()
    if f["state"] not in OPEN_STATES:
        raise ValueError(f"{fid} is {f['state']}, not open")
    if klass not in CLASSES:
        raise ValueError(f"class must be one of {CLASSES}")
    if len(evidence.strip()) < 20:
        raise ValueError("evidence must say what proves it (>= 20 chars)")
    if klass == "STATIC" and not re.search(r"\S+:\d+", evidence):
        raise ValueError("STATIC evidence must cite path:line")
    if f["state"] == "INVESTIGATION_REQUIRED" and klass not in ("CONTROL", "MECHANISM"):
        raise ValueError(f"{fid} failed twice: close it only with CONTROL or MECHANISM evidence")
    f.update(state="CLOSED", resolution={"class": klass, "evidence": evidence.strip(), "at": time.time()})
    return f


def dismiss(data: dict, fid: str, reason: str, decision: str = "") -> dict:
    """One finding, one reason. HIGH and CRITICAL also need the person's own words (a record, not proof of them)."""
    f = find(data, fid)
    reason, decision = reason.strip(), decision.strip()
    if len(reason) < 20:
        raise ValueError("a dismissal needs a reason (>= 20 chars)")
    if any(g is not f and (g.get("resolution") or {}).get("evidence") == reason for g in data["findings"]):
        raise ValueError("that reason already dismissed or closed another finding: judge each one on its own")
    if f["severity"] in ("CRITICAL", "HIGH") and len(decision) < 10:
        raise ValueError(f"{fid} is {f['severity']}: fix it, or quote the person's decision with --decision '<words>'")
    resolution = {"class": "DISMISSED", "evidence": reason, "at": time.time()}
    f.update(state="DISMISSED", resolution={**resolution, "decision": decision} if decision else resolution)
    return f


def fail(data: dict, fid: str, note: str) -> dict:
    f = find(data, fid)
    f["attempts"] += 1
    f["state"] = "INVESTIGATION_REQUIRED" if f["attempts"] >= 2 else "OPEN"
    f.setdefault("notes", []).append(note)
    return f


def rereview(data: dict) -> list[str]:
    last: dict[str, float] = {}
    for rep in data["reports"].values():
        last[rep["reviewer"]] = max(last.get(rep["reviewer"], 0), rep["at"])
    owners = {f["reviewer"] for f in data["findings"]
              if f["state"] == "CLOSED" and f["resolution"]["at"] > last.get(f["reviewer"], 0)}
    owners |= {f["reviewer"] for f in data["findings"] if f["state"] in OPEN_STATES}
    return sorted(owners)


# ── content-fingerprinted evidence stamps ─────────────────────────────────────────────────────────
SCOPES = {  # stamps whose evidence covers only part of the tree; every other stamp covers all of it
    "ui-web": [":(glob)**/*.tsx", ":(glob)**/*.jsx", ":(glob)**/*.component.*", ":(glob)**/src/app/**"],
    "ui-mobile": [":(glob)**/lib/**/*.dart", ":(glob)**/pubspec.yaml"],
}


GIT_BUDGET_S = 10  # each git call stays well under the hook timeouts (10-30 s), so a timeout reaches our handler


def non_impacting(root: Path) -> list[str]:
    """Markdown folders whose edits keep `verify` evidence valid: `non_impacting` in the lifecycle config committed on
    the merge target, so the branch under review cannot exempt its own files. Any doubt means nothing is exempt."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import lifecycle

    try:
        base = lifecycle.integration_branch(root, {})
        text = lifecycle.run(root, "git", "--no-replace-objects", "show",
                             f"refs/remotes/origin/{base}:{lifecycle.CONFIG}", ok=(0, 128), timeout=GIT_BUDGET_S)
        patterns = json.loads(text or "{}").get("non_impacting", [])
        # a literal first folder (never .claude), ending .md: never code, instructions or the whole tree
        return [p for p in patterns if re.fullmatch(r"(?!\.)[\w.-]+/(?:[\w.*-]+/)*[\w.*-]*\.md", p)
                and not {".", ".."} & set(p.split("/"))]
    except (lifecycle.Refused, OSError, ValueError, AttributeError, TypeError, subprocess.TimeoutExpired):
        return []


def plain_docs(root: Path, patterns: list[str]) -> set[str]:
    """Files matching `patterns` that impact selection also calls plain documentation. A pattern alone never exempts
    an instruction file, a prompt, a design document or a symlink."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("impact", Path(__file__).resolve().parent / "check-verify-impact.py")
    impact = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(impact)
    listed = git("ls-files", "-z", "-c", "-o", "--exclude-standard", "--", *[f":(glob){p}" for p in patterns], cwd=root)
    return {n for n in listed.split("\0")
            if n and not (root / n).is_symlink() and impact.classify_file(n) == "docs"
            and not impact.is_instruction_file(n) and not impact.DESIGN_SURFACE_RE.search(n.lower())}


def fingerprint(root: Path, scope: list[str] | None = None, skip: list[str] | None = None) -> str:
    """sha256 over (path, executable bit, content | symlink target | submodule commit) for tracked + untracked
    files in scope (.gitignore respected). Hashed in Python from the -z list, so odd file names are exact.
    The index is never written."""
    import hashlib
    # docs/approvals holds the human-saved Security Lock: saving it must not invalidate verify/review evidence.
    spec = (scope or ["."]) + [":(exclude).claude/state", ":(exclude)docs/approvals"]
    exempt = plain_docs(root, skip) if skip else set()
    out = subprocess.run(["git", "ls-files", "-z", "-c", "-o", "--exclude-standard", "--", *spec], cwd=root,
                         capture_output=True, timeout=GIT_BUDGET_S)
    if out.returncode != 0:
        raise RuntimeError(f"git ls-files: {out.stderr.decode(errors='replace').strip()[:200]}")
    digest = hashlib.sha256()
    for raw in sorted(set(out.stdout.split(b"\0"))):
        if not raw or os.fsdecode(raw) in exempt:
            continue
        path = root / os.fsdecode(raw)
        digest.update(raw + b"\0")
        if path.is_symlink():
            digest.update(b"L" + os.fsencode(os.readlink(path)))
        elif path.is_dir():  # a submodule (gitlink): its checked-out commit
            sub = subprocess.run(["git", "-C", str(path), "rev-parse", "HEAD"], capture_output=True, timeout=GIT_BUDGET_S)
            digest.update(b"S" + sub.stdout.strip())
        elif path.is_file():
            digest.update(b"X" if os.access(path, os.X_OK) else b"F")
            with open(path, "rb") as fh:
                for chunk in iter(lambda: fh.read(1 << 20), b""):
                    digest.update(chunk)
        else:
            digest.update(b"D")  # tracked but deleted
        digest.update(b"\0")
    return digest.hexdigest()


REVIEW_FIX = ("dispatch the stack's reviewer agents on the current tree (/review-code) and resolve every blocking "
              "finding; the SubagentStop hook records their reports. This evidence cannot be written by hand")


# A path can show that a change is inert, never that code is safe: everything else goes to the security reviewer.
INERT_SUFFIXES = (".css", ".scss", ".less", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".ico", ".svg.png", ".woff",
                  ".woff2", ".ttf", ".arb")
DOC_SUFFIXES = (".md", ".txt", ".rst", ".adoc")
PRESENTATIONAL = re.compile(r"(^|/)(components|widgets|atoms|molecules)/.*\.(tsx|jsx|dart)$")
INSTRUCTIONS = re.compile(r"(^|/)(prompts?|agents|skills|commands|rules|hooks|\.claude)/|(^|/)(claude|agents)\.md$")


def security_reason(path: str) -> str:
    """Why a change to `path` needs the security reviewer; "" when the path gives no reason."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from merge_policy import MANUAL_NAMES, SENSITIVE, TEST_PATH

    low = path.casefold()
    name = low.rsplit("/", 1)[-1]
    if name.endswith(DOC_SUFFIXES) and (INSTRUCTIONS.search(low) or "prompt" in low or name == "gemini.md"):
        return "instructions an agent or model follows"
    if "requirements" in low.split("/")[:-1]:
        return "dependency list"
    if name in ("readme.md", "changelog.md") or (low.startswith("docs/") and name.endswith(DOC_SUFFIXES)):
        return ""
    if any(part.startswith((".github", ".gitlab", ".circleci", ".env", ".npmrc", ".pypirc", ".mcp", ".cursor", ".husky"))
           for part in low.split("/")):
        return "tool, pipeline or environment configuration"
    if any(fnmatch.fnmatchcase(name, pattern) for pattern in MANUAL_NAMES):
        return "dependency, build or gate configuration"
    if name.endswith(INERT_SUFFIXES) or name in (".gitignore", ".editorconfig", "license"):
        return ""
    words = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", path).casefold()
    found = next((why for why, pattern in SENSITIVE if pattern.search(low) or pattern.search(words)), "")
    if found:
        return found
    if TEST_PATH.search(path) or (PRESENTATIONAL.search(low) and not re.search(r"html|markdown|frame|webview", low)):
        return ""
    return "source or unknown file"


def security_review_reasons(root: Path) -> list[str]:
    """Why this branch needs a security-reviewer report; [] when no changed path gives a reason. Unknown -> required."""
    names = changed_names(root)
    if names is None:
        return ["what changed cannot be read"]
    found = [f"{n}: {why}" for n in sorted(names) if (why := security_reason(n))]
    if names and not found:  # the selector's own security audit covers unknown impact, which no path list knows
        try:
            impact = impact_module()
            gates = impact.select(root, impact.stage_files(root, None, "frozen"), "frozen")["gates"]
            found = [f"impact selection asks for `{g}`" for g in gates if g.startswith("security audit")]
        except Exception as exc:  # noqa: BLE001 - any failure to select means the impact is unknown
            found = [f"impact cannot be selected ({type(exc).__name__})"]
    return (["enforcement files changed"] if enforcement_changed(root) else []) + found


def enforcement_changed(root: Path) -> bool:
    """True when the branch or working tree touches a non-routine control-plane file (hooks, gates, settings, rules)."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from control_plane_paths import is_control_plane, is_routine

    names = changed_names(root)
    if names is None:
        return True  # what changed is unknown: require the security review
    return any(is_control_plane(n, str(root)) and not is_routine(n, str(root)) for n in names)


def changed_names(root: Path) -> set[str] | None:
    """Files the branch and working tree change against the merge target; None when that cannot be told."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import lifecycle

    names: set[str] = set()
    try:
        # before the first commit there is no HEAD (a detached checkout with no local branch still has one)
        born = lifecycle.run(root, "git", "rev-parse", "--verify", "--quiet", "HEAD", ok=(0, 1))
        queries = [("diff", "--name-only", "--no-renames", "-z", "HEAD" if born else "--cached"),
                   ("ls-files", "--others", "--exclude-standard", "-z")]
        remotes = git("remote", cwd=root).split()
        if born and ("origin" in remotes or git("for-each-ref", "refs/remotes/origin", cwd=root)):
            # never let the branch under review choose its base: read the configured name from the default base
            base = lifecycle.integration_branch(root, {})
            text = lifecycle.run(root, "git", "--no-replace-objects", "show", f"refs/remotes/origin/{base}:{lifecycle.CONFIG}", ok=(0, 128))
            base = lifecycle.integration_branch(root, json.loads(text) if text else {})
            queries.append(("diff", "--name-only", "--no-renames", "-z", f"refs/remotes/origin/{base}...HEAD"))
        elif born:  # no origin: compare with the local integration branch when there is one
            local = git("for-each-ref", "--format=%(refname:short)", "refs/heads", cwd=root).splitlines()
            base = next((b for b in ("develop", "main", "master") if b in local), "")
            if base:
                queries.append(("diff", "--name-only", "--no-renames", "-z", f"{base}...HEAD"))
            elif remotes:
                return None
        for args in queries:
            names.update(git(*args, cwd=root).split("\0"))
    except (RuntimeError, OSError, ValueError, AttributeError, subprocess.TimeoutExpired, lifecycle.Refused):
        return None
    skip = (".claude/state/", "docs/approvals/")  # same exclusions as fingerprint: a saved Lock is not a change to review
    return {n for n in names if n and not n.startswith(skip)}


def review_check(root: Path) -> tuple[str, str]:
    """Reviewer-approval evidence: every reviewer's LATEST report was recorded by the SubagentStop hook against the
    current tree, and no finding blocks. A stamp file or a CLI call cannot produce it (stamp_write refuses 'review')."""
    try:
        with ledger(root) as data:
            latest: dict[str, dict] = {}
            for rep in data["reports"].values():
                if rep["reviewer"] not in latest or rep["at"] >= latest[rep["reviewer"]]["at"]:
                    latest[rep["reviewer"]] = rep
            rows = blocking(data)
    except (ValueError, KeyError, TypeError, AttributeError) as exc:  # corrupt ledger: never VALID
        return "UNKNOWN", f"unreadable review ledger ({type(exc).__name__}); re-run the reviewers. {REVIEW_FIX}"
    if not latest:
        return "MISSING", "no reviewer report has been recorded on this branch"
    if "security-reviewer" not in latest and (needed := security_review_reasons(root)):
        return "MISSING", f"a security-reviewer report is required ({'; '.join(needed[:3])}). {REVIEW_FIX}"
    try:
        current = fingerprint(root)
    except (RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
        return "UNKNOWN", f"cannot fingerprint the tree: {exc}"
    stale = sorted(r for r, rep in latest.items() if rep.get("tree") != current)
    if stale:
        return "CHANGED", f"files changed since {', '.join(stale)} last reviewed (re-dispatch them)"
    if rows:
        return "BLOCKED", f"{len(rows)} blocking finding(s) open: {', '.join(f['id'] for f in rows[:6])}"
    age_h = (time.time() - min(rep["at"] for rep in latest.values())) / 3600
    if age_h > float(os.environ.get("REVIEW_STAMP_MAX_AGE_HOURS", "72")):
        return "EXPIRED", f"the oldest current review is {age_h:.0f}h old"
    return "VALID", f"{len(latest)} reviewer(s) reviewed the current tree; no blocking findings"


def review_coverage(root: Path, files: list[str]) -> list[str]:
    """What keeps the recorded reviews from covering `files`; [] when each required reviewer read all of them on the
    current tree and nobody held the branch for a person. A named file is a claim, not proof of review quality."""
    try:
        current = fingerprint(root)
        with ledger(root) as data:
            holds = [f"held for a person by {h}" for h in data.get("holds", [])]
            read = {r: {f for rep in data["reports"].values() if rep["reviewer"] == r and rep.get("tree") == current
                        for f in rep.get("reviewed", [])} for r in COVERAGE_REVIEWERS}
    except (RuntimeError, OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.TimeoutExpired) as exc:
        return [f"review coverage cannot be read ({type(exc).__name__})"]
    for reviewer, seen in read.items():
        missed = sorted(set(files) - seen)
        if missed:
            holds.append(f"{reviewer} did not name {len(missed)} changed file(s) on this tree: {', '.join(missed[:5])}")
    return holds if files else [*holds, "no changed file to cover"]


def stamp_write(root: Path, name: str, note: str = "", mode: str = "", exit_code: int = 0,
                extra: dict | None = None) -> dict:
    if name == "review":
        raise ValueError("'review' evidence comes only from recorded reviewer reports; " + REVIEW_FIX)
    if int(exit_code) != 0:
        raise ValueError(
            "stamp write refuses non-zero --exit-code; a FAIL is not PASS evidence "
            "(model-written PASS claims are not a substitute for the runner)"
        )
    if name not in STAMP_NAMES:  # a name is a file name: `./verify` or `Verify` would write the same record
        raise ValueError(f"unknown stamp name; one of: {', '.join(STAMP_NAMES)}")
    if name == "lessons" and not re.search(r"no new lesson|\d+ routed", note, re.IGNORECASE):
        raise ValueError("a 'lessons' stamp records the outcome: --note \"<N> routed\" or \"no new lesson\"")
    d = state_dir(root) / "stamps"
    d.mkdir(parents=True, exist_ok=True)
    scope = SCOPES.get(name)
    rec = {
        "name": name,
        "tree": fingerprint(root, scope, non_impacting(root) if name == "verify" else None),
        "scope": scope,
        "at": time.time(),
        "note": note,
        "mode": mode,
        "exit_code": 0,
        **(extra or {}),
    }
    fd, tmp = tempfile.mkstemp(dir=d)
    with os.fdopen(fd, "w") as fh:
        json.dump(rec, fh, indent=2)
    os.replace(tmp, d / f"{name}.json")
    return rec


def stamp_check(root: Path, name: str, modes: tuple[str, ...] = ()) -> tuple[str, str]:
    """`modes`: the stamp must come from one of these runs (a quick /verify runs no tests, so it can never
    stand in for a full one). A stamp without a recorded mode fails that requirement: fail closed."""
    path = state_dir(root) / "stamps" / f"{name}.json"
    if not path.is_file():
        return "MISSING", f"no '{name}' stamp for this branch"
    try:
        rec = json.loads(path.read_text())
        tree, at = rec["tree"], float(rec["at"])
    except (ValueError, KeyError, TypeError, OSError) as exc:
        return "UNKNOWN", f"unreadable '{name}' stamp ({type(exc).__name__}): write it again"
    if modes and rec.get("mode") not in modes:
        return "INSUFFICIENT", (f"'{name}' was recorded by a {rec.get('mode') or 'mode-less'} run; "
                                f"this gate needs {' or '.join(modes)}")
    try:
        current = fingerprint(root, rec.get("scope"), non_impacting(root) if name == "verify" else None)
    except (RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
        return "UNKNOWN", f"cannot fingerprint the tree: {exc}"
    if current != tree:
        return "CHANGED", f"files changed since '{name}' passed"
    gates = rec.get("gates")
    if name == "verify" and rec.get("mode") == "pre-pr" and not (
            rec.get("name") == name and isinstance(gates, list) and gates
            and all(isinstance(g, dict) and g.get("status") == "PASS" for g in gates)):
        return "INSUFFICIENT", "'verify' has no record of gates that ran: use `review_state.py run --mode pre-pr`"
    recorded = rec.get("tools")
    if recorded and ("unavailable" in recorded.values() or tool_versions(set(recorded), root) != recorded):
        return "CHANGED", f"tool versions changed since '{name}' passed"
    age_h = (time.time() - at) / 3600
    if age_h > float(os.environ.get("REVIEW_STAMP_MAX_AGE_HOURS", "72")):
        return "EXPIRED", f"'{name}' passed {age_h:.0f}h ago"
    return "VALID", f"'{name}' matches the current tree ({rec.get('note') or 'no note'})"


BUG_SUBJ = re.compile(r"\b(fix|fixed|fixes|bug|hotfix|regress|regression|npe)\b", re.I)


def collect_history(
    root: Path,
    files: list[str] | None = None,
    uncommitted: bool = True,
    max_files: int = 20,
    max_commits: int = 8,
) -> dict:
    """Optional git log/blame package for /review-code. Fail-open: never a review finding."""
    try:
        git("rev-parse", "--is-inside-work-tree", cwd=root)
    except (RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
        return {"skipped": True, "reason": str(exc)[:200], "files": []}
    names = list(files or [])
    if not names:
        try:
            diff = git("diff", "--name-only", "HEAD", cwd=root) if uncommitted else git("diff", "--name-only", cwd=root)
            extra = git("ls-files", "--others", "--exclude-standard", cwd=root) if uncommitted else ""
            names = [n for n in (diff + "\n" + extra).splitlines() if n.strip()]
        except (RuntimeError, OSError, subprocess.TimeoutExpired):
            names = []
    rows: list[dict] = []
    for path in names[:max_files]:
        try:
            tracked = git("ls-files", "--", path, cwd=root)
        except (RuntimeError, OSError, subprocess.TimeoutExpired):
            tracked = ""
        if not tracked.strip():
            rows.append({"path": path, "new_file": True, "commits": [], "bug_signals": [], "blame": []})
            continue
        try:
            log = git(
                "log", "-n", str(max_commits), "--follow",
                "--format=%H%x09%s%x09%an", "--", path, cwd=root,
            )
        except (RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
            rows.append({"path": path, "new_file": False, "commits": [], "bug_signals": [f"log skipped: {exc}"[:120]], "blame": []})
            continue
        commits: list[dict] = []
        authors: set[str] = set()
        signals: list[str] = []
        for line in log.splitlines():
            parts = line.split("\t", 2)
            if len(parts) < 3:
                continue
            sha, subject, author = parts
            commits.append({"sha": sha[:12], "subject": subject, "author": author})
            authors.add(author)
            if BUG_SUBJ.search(subject):
                signals.append(f"recent {subject} ({sha[:12]})")
        if len(authors) >= 4:
            signals.append(f"{len(authors)} authors on file")
        blame: list[dict] = []
        if signals:
            try:
                porcelain = git("blame", "-L", "1,20", "--line-porcelain", "--", path, cwd=root, timeout=15)
                sha = ""
                summary = ""
                for line in porcelain.splitlines():
                    if len(line) >= 40 and line[0] in "0123456789abcdef" and " " in line[:41]:
                        sha = line.split(" ", 1)[0][:12]
                    elif line.startswith("summary "):
                        summary = line[8:]
                        if sha and BUG_SUBJ.search(summary) and not any(b.get("sha") == sha for b in blame):
                            blame.append({"sha": sha, "summary": summary})
            except (RuntimeError, OSError, subprocess.TimeoutExpired):
                blame = []  # blame is optional; log signals still stand
        rows.append({"path": path, "new_file": False, "commits": commits, "bug_signals": signals, "blame": blame})
    return {
        "skipped": False,
        "files": rows,
        "note": "Optional. Cite in FINDING: SEVERITY | path:line | summary; missing history is not a finding.",
    }


# ── CLI ──────────────────────────────────────────────────────────────────────────────────────────
# ── gate runner: `verify` evidence comes from commands this script ran itself ───────────────────────

RECIPES = {  # the scripted gates stay in the documents that explain them; this runs those blocks
    "flutter": ("commands/verify.md", "<<'FLUTTER_GATE'"),
    "web": ("skills/verification-before-completion/reference/verify-web-gate.md", "<<'WEB_GATE'"),
    "node": ("skills/verification-before-completion/reference/verify-node-gate.md", "<<'NODE_GATE'"),
    "parity": ("commands/verify.md", "# Parity gate:"),
}
# Every gate the selector names needs a step that `covers` it, or it is BLOCKED. These are reviewer evidence instead.
BY_REVIEW = ("instruction review", "security audit")
STAMP_NAMES = ("verify", "lessons", "ui-web", "ui-mobile")
GATES_RAN = {"gates": [{"gate": "fixture", "exit": 0, "status": "PASS"}]}  # selftests of the callers of a stamp
VERSIONED = {"uv", "node", "npm", "java", "flutter", "dart", "actionlint", "docker", "terraform"}


def impact_module():
    import importlib.util

    spec = importlib.util.spec_from_file_location("impact", Path(__file__).resolve().parent / "check-verify-impact.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def recipe_body(block: str) -> str:
    """The script inside a `bash <<'NAME'` block: run from a file, so no child can read the rest of it from stdin."""
    found = re.search(r"(?ms)^[^\n]*bash <<'(\w+)'\n(.*?)^\1$", block)
    return found.group(2) if found else block


def recipe(name: str) -> str:
    rel, marker = RECIPES[name]
    text = (Path(__file__).resolve().parent.parent / rel).read_text(encoding="utf-8")
    block = next((b for b in re.findall(r"(?ms)^```bash\n(.*?)^```", text) if marker in b), "")
    if not block:
        raise ValueError(f"{rel} has no `{marker}` block")
    return block


def tool_versions(names: set[str], root: Path | None = None) -> dict[str, str]:
    out = {}
    for name in sorted(names):
        try:
            done = subprocess.run([name, "--version"], capture_output=True, text=True, timeout=GIT_BUDGET_S, cwd=root)
            out[name] = (done.stdout or done.stderr).strip().splitlines()[0] if done.returncode == 0 else "unavailable"
        except (OSError, IndexError, subprocess.TimeoutExpired):
            out[name] = "unavailable"
    return out


def plan_steps(root: Path, impact_result: dict, mode: str, work: Path, kept) -> tuple[list[dict], list[str]]:
    """The commands for the selected gates, cheap ones first, and the reasons anything selected cannot run."""
    kit = Path(__file__).resolve().parent.parent
    gates, stacks, files = impact_result["gates"], set(impact_result["stacks"]), impact_result["files"]
    steps: list[dict] = []
    blocked: list[str] = []

    def add(label: str, argv: list[str], cwd: Path = root, uses: tuple[str, ...] = (), junit: Path | None = None,
            covers: tuple[str, ...] = (), verdict: str = "", ok: tuple[int, ...] = (0,), stack: bool = True):
        steps.append({"label": label, "argv": argv, "cwd": cwd, "junit": junit, "covers": covers, "verdict": verdict,
                      "ok": ok, "stack": stack, "uses": set(uses) | ({argv[0]} & VERSIONED)})

    def script(label: str, rel: str, *args: str, covers: tuple[str, ...] = (), ok: tuple[int, ...] = (0,),
               stack: bool = False) -> None:
        if not (kit / rel).is_file():
            blocked.append(f"{label}: {rel} is missing from the kit")
            return
        runner = [sys.executable] if rel.endswith(".py") else ["bash"]
        add(label, [*runner, str(kit / rel), *args], covers=covers, ok=ok, stack=stack)

    def block(label: str, name: str, uses: tuple[str, ...], covers: tuple[str, ...], stack: bool = True) -> None:
        try:
            path = work / f"{name}.sh"
            path.write_text(recipe_body(recipe(name)), encoding="utf-8")
        except (OSError, ValueError) as exc:
            blocked.append(f"{label}: {exc}")
            return
        # a selected stack must answer PASS: NOT APPLICABLE means it checked nothing
        verdict = rf"(?m)^{name.upper()} VERDICT: {'PASS' if stack else '(PASS|NOT APPLICABLE)'}\b"
        add(label, ["bash", str(path)], uses=uses, covers=covers, verdict=verdict, stack=stack)

    def folders(stack: str, *markers: str) -> list[Path]:
        listed = [root / c["path"] for c in impact_result.get("components", []) if c["stack"] == stack]
        if listed:
            return listed
        found = []
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = kept(dirpath, dirnames, {".git", "node_modules", ".venv", "build", "target", "dist", ".claude"})
            if set(markers) & set(filenames):
                found.append(Path(dirpath))
        return found

    app = impact_result["scope"] == "app"
    if "python" in stacks:
        for folder in folders("python", "pyproject.toml", "requirements.txt"):
            where = folder.relative_to(root).as_posix()
            if not any((p / "uv.lock").is_file() for p in (folder, *folder.parents) if p == root or root in p.parents):
                blocked.append(f"python {where}: no uv.lock")
                continue
            junit = work / f"junit-{len(steps)}.xml"
            for label, argv, covers in (("lock", ["uv", "lock", "--check"], ()), ("sync", ["uv", "sync", "--locked"], ()),
                                        ("ruff", ["uv", "run", "--no-sync", "ruff", "check", "."], ("ruff",)),
                                        ("format", ["uv", "run", "--no-sync", "ruff", "format", "--check", "."], ()),
                                        ("mypy", ["uv", "run", "--no-sync", "mypy"], ("mypy",))):
                add(f"python {where}: {label}", argv, folder, covers=covers)
            add(f"python {where}: pytest", ["uv", "run", "--no-sync", "pytest", "-q", f"--junitxml={junit}"],
                folder, junit=junit, covers=("pytest",))
            project = folder / "pyproject.toml"
            if project.is_file() and re.search(r"(?m)^\s*[\"']?r1\s*[:\"']", project.read_text(errors="replace")):
                r1 = work / f"r1-{len(steps)}.xml"
                add(f"python {where}: pytest r1", ["uv", "run", "--no-sync", "pytest", "-m", "r1", "-q",
                                                     f"--junitxml={r1}"], folder, junit=r1)
            if mode == "pre-pr":
                req = work / f"req-{len(steps)}.txt"
                add(f"python {where}: export", ["uv", "export", "--locked", "--no-dev", "--no-hashes",
                                                  "--no-emit-project", "-o", str(req)], folder)
                add(f"python {where}: audit", ["uv", "run", "--no-sync", "pip-audit", "-r", str(req), "--no-deps",
                                                 "--disable-pip"], folder)
        checked = folders("python", "pyproject.toml", "requirements.txt")
        outside = [f for f in files if f.endswith(".py") and app and not f.startswith(".claude/") and (root / f).is_file()
                   and not any(folder == root or folder in (root / f).parents for folder in checked)]
        if outside:
            blocked.append(f"python: no checked project holds {', '.join(outside[:3])}")
        if app:  # revisions are Python files: the drift check runs whenever Alembic is there
            for folder in folders("alembic", "alembic.ini"):
                add(f"alembic {folder.relative_to(root).as_posix()}: check",
                    ["uv", "run", "--no-sync", "alembic", "check"], folder, covers=("alembic",))
    if "java" in stacks:
        modules = folders("java", "pom.xml")
        reactors: dict[Path, list[str]] = {}
        for module in modules:
            reactor = next((p for p in (module, *module.parents) if (p == root or root in p.parents)
                            and (p / "mvnw").is_file()), None)
            if reactor is None:
                blocked.append(f"java {module.relative_to(root).as_posix()}: no mvnw in it or above it")
            else:
                reactors.setdefault(reactor, []).append(module.relative_to(reactor).as_posix())
        for reactor, names in reactors.items():
            scope = [] if "." in names or not impact_result.get("components") else ["-pl", ",".join(names), "-am"]
            add("java: compile", ["./mvnw", "compile", "-q", *scope], reactor, uses=("java",), covers=("mvnw compile",))
            add("java: test", ["./mvnw", "test", "-q", *scope], reactor, uses=("java",), junit=reactor,
                covers=("mvnw test",))
            if mode == "pre-pr":
                add("java: dependency check", ["./mvnw", "dependency-check:check", "-DfailBuildOnCVSS=7", "-q"],
                    reactor, uses=("java",))
        native = [f for f in files if f.endswith((".java", ".kt"))]
        apps = {root / f.split("android/", 1)[0] for f in native if "android/" in f}
        if not modules and native and all("android/" in f for f in native) and all(
                (a / "pubspec.yaml").is_file() for a in apps):  # Android code of a Flutter app: only a build compiles it
            for folder in sorted(apps):
                add(f"flutter android build {folder.relative_to(root).as_posix()}",
                    ["flutter", "build", "apk", "--debug"], folder, covers=("mvnw",))
    if stacks & {"angular", "react"}:
        block("web gate", "web", ("node", "npm"), ("tsc", "lint", "unit tests", "playwright"))
    if stacks & {"node", "nestjs"}:
        block("node gate", "node", ("node", "npm"), ("tsc", "lint", "node unit tests"))
    if "flutter" in stacks:
        block("flutter gate", "flutter", ("flutter", "dart"), ("dart format", "flutter ", "maestro", "mobilewright"))
    if (root / "iot.config.mk").is_file() and app:
        makefile = next((m for m in ("iot.mk", "Makefile") if (root / m).is_file()), "")
        targets = []
        for target in ("iot-edge-test", "iot-sim-test", "iot-integration", "iot-esp32-test", "iot-esp32-build",
                       "iot-esp32-emulate"):
            if not makefile:
                break
            dry = subprocess.run(["make", "-f", makefile, "-n", target], cwd=root, capture_output=True, text=True,
                                 timeout=60, env={**os.environ, "LC_ALL": "C"})
            if dry.returncode == 0:
                targets.append(target)
            elif not re.search(rf"No rule to make target [`'\"]{target}['\"]", dry.stderr):
                blocked.append(f"iot: {target} is defined but cannot run: {dry.stderr.strip()[-200:]}")
        for target in targets:
            add(f"iot: {target}", ["make", "-f", makefile, target])
        if not targets:
            blocked.append("iot.config.mk is present but no iot make target can run")
    if app and impact_result["selection"] != "EMPTY":
        required = mode == "pre-pr" and bool(stacks & {"angular", "react", "flutter"})
        script("design gate", "scripts/check-design-system.py", "--root", ".",
               *(["--require-designmd-cli"] if required else []), covers=("design-system gate", "contrast and visual"),
               ok=(0,) if required else (0, 3))
        script("ai assets", "scripts/check-ai-assets.py", "--root", ".")
        absent = [n for n in ("check_env_parity.py", "check_l10n_parity.py", "check_l10n_hardcoded.py",
                              "check_deprecations.py", "check-infra-env-ssot.py", "check-design-route-parity.py")
                  if not (kit / "scripts" / n).is_file()]  # a missing checker exits 2, which reads as NOT APPLICABLE
        if absent:
            blocked.append(f"parity gate: missing from the kit: {', '.join(absent)}")
        block("parity gate", "parity", (), (), stack=False)
    if any(g.startswith("doc reference") for g in gates):
        script("doc references", "scripts/check-doc-refs.sh", covers=("doc reference",), stack=True)
    if any(g.startswith("kit lints") for g in gates):
        for name in ("lint-skills", "lint-agents", "lint-commands", "lint-testing-tools", "check-mcp-register",
                     "check-doc-refs"):
            if name != "check-doc-refs" or not any(s["label"] == "doc references" for s in steps):
                script(f"kit: {name}", f"scripts/{name}.sh", covers=("kit lints",), stack=True)
        script("kit: context budget", "scripts/check-context-budget.sh", "--strict")
        for kind, matrix in (("ux", "2026-12-05-ui-ux-standards"), ("iot", "")):
            if kind == "iot":
                if (kit / "scripts/check-iot-traceability.py").is_file() and (root / "docs/plans").is_dir():
                    script("kit: iot traceability", "scripts/check-iot-traceability.py", "--check")
            elif (root / f"docs/plans/{matrix}-traceability.md").is_file():
                script("kit: ux traceability", "scripts/check-ux-traceability.py", "--check",
                       f"docs/plans/{matrix}-traceability.md")
        tested = [p for d in (kit / "hooks", kit / "scripts", kit.parent / "git-hooks") if d.is_dir()
                  for p in sorted(d.iterdir()) if p.suffix in {".py", ".sh"} and b"--selftest" in p.read_bytes()]
        tested += [kit / "skills/next-issue/scripts/lanes.py",
                   kit / "skills/polyglot-monorepo/scripts/discover_monorepo.py"]
        tested += [root / f for f in files if f.startswith(".claude/skills/") and "/scripts/" in f
                   and f.endswith((".py", ".sh")) and (root / f).is_file() and b"--selftest" in (root / f).read_bytes()]
        for path in dict.fromkeys(tested):
            if path.is_file():
                add(f"kit: {path.name} selftest", [sys.executable if path.suffix == ".py" else "bash", str(path), "--selftest"],
                    covers=("kit lints",))
    if any(g.startswith("AISEC") for g in gates):
        script("aisec hooks", "scripts/apply-aisec-hook-registration.py", "--check", covers=("AISEC",), stack=True)
        matrix = "docs/plans/2026-12-05-ai-security-traceability.md"
        if (root / matrix).is_file():
            script("aisec matrix", "scripts/check-aisec-traceability.py", "--check", matrix, covers=("AISEC",))
    present = [f for f in files if (root / f).is_file()]
    workflows = [f for f in present if ".github/" in f]
    images = [f for f in present if Path(f).name.lower().startswith("dockerfile")]
    if "actionlint" in gates:
        add("actionlint", ["actionlint"], covers=("actionlint",))
    if workflows and "actionlint" in gates or images:
        script("pins", "scripts/check-pins.sh", *(workflows if "actionlint" in gates else []), *images,
               covers=("action pin",), stack=True)
    elif "actionlint" in gates:  # workflows only removed: nothing left to pin
        gates = [g for g in gates if not g.startswith("action pin")]
    if "docker config check" in gates:
        for rel in present:
            name = Path(rel).name.lower()
            if "compose" in name and name.endswith((".yml", ".yaml")):
                add(f"compose {rel}", ["docker", "compose", "-f", rel, "config", "-q"], covers=("docker",))
            elif name.startswith("dockerfile"):
                add(f"dockerfile {rel}", ["docker", "build", "--check", "-f", rel, str(Path(rel).parent)],
                    covers=("docker",))
    if "terraform validate" in gates:
        changed = {root / Path(f).parent for f in files if f.endswith((".tf", ".tfvars"))}
        modules = {f for f in changed if f.is_dir() and any(f.glob("*.tf"))} or set(folders_with(root, ".tf", kept))
        for folder in sorted(modules):
            where = folder.relative_to(root).as_posix()
            add(f"terraform {where}", ["terraform", f"-chdir={where}", "validate"], covers=("terraform",))
    if any(g.startswith("nx affected") for g in gates):
        import lifecycle  # noqa: PLC0415 - sibling script

        base = f"origin/{lifecycle.integration_branch(root, {})}"
        add("nx affected", ["env", "-u", "NX_HEAD", "npx", "--no-install", "nx", "affected", "-t", "lint", "test",
                            "build", f"--base={base}"], uses=("node",), covers=("nx affected",))
    if stacks - {"openapi"}:  # consumers of an API description are verified by their own stack's gates
        gates = [g for g in gates if not g.startswith("openapi consumer")]
    for gate in gates:
        if not gate.startswith(BY_REVIEW) and not any(gate.startswith(c) for s in steps for c in s["covers"]):
            blocked.append(f"no command ran for the selected gate `{gate}`")
    if impact_result["selection"] == "FULL" and not any(s["stack"] or s["covers"] for s in steps if s["label"] not in
                                                        ("design gate",)):
        blocked.append("the impact is unknown and no gate covers these files")
    if not steps and not blocked:
        blocked.append("nothing to verify: the change set selects no gate")
    slow = ("pytest", "test", "audit", "dependency check", " gate", "selftest", "iot:", "nx affected")
    steps.sort(key=lambda s: any(k in s["label"] for k in slow))  # stable: cheap checks first, order kept otherwise
    return steps, blocked


def folders_with(root: Path, suffix: str, kept) -> list[Path]:
    found = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = kept(dirpath, dirnames, {".git", "node_modules", ".venv", "build", "target", "dist", ".claude"})
        if any(f.endswith(suffix) for f in filenames):
            found.append(Path(dirpath))
    return found


def executed_tests(junit: Path, since: float = 0) -> int:
    """Tests run in a JUnit file, or in the Surefire reports under a Maven reactor written since `since`.
    0 when a report holds a failure or cannot be read."""
    import xml.etree.ElementTree as ET

    reports = [p for p in junit.glob("**/target/surefire-reports/TEST-*.xml") if p.stat().st_mtime >= since - 1] \
        if junit.is_dir() else [junit]
    try:
        suites = [s for report in reports for s in ET.parse(report).getroot().iter("testsuite")]
        if any(int(s.get("failures", 0)) or int(s.get("errors", 0)) for s in suites):
            return 0
        return sum(int(s.get("tests", 0)) - int(s.get("skipped", 0)) for s in suites)
    except (OSError, ET.ParseError, ValueError):
        return 0


# Settings that let the caller's shell redirect or switch off a gate without touching the tree. A fake tool on PATH
# stays possible: this is a local gate, and CI is the enforcement of record.
DROPPED_ENV = re.compile(r"^(BASH_ENV|ENV|BASH_FUNC_.*|NODE_OPTIONS|MAKEFLAGS|MFLAGS|GRADLE_OPTS|JAVA_TOOL_OPTIONS"
                         r"|JDK_JAVA_OPTIONS|(UV|npm_config|NPM_CONFIG|MAVEN|PYTHON|PYTEST|MYPY|RUFF|GIT)_.*|MYPYPATH)$")
KEPT_ENV = re.compile(r"^(UV_(CACHE_DIR|INDEX.*)|(npm_config|NPM_CONFIG)_(registry|cache))$", re.IGNORECASE)


def gate_env(base: dict, mode: str) -> dict:
    return {**{k: v for k, v in base.items() if KEPT_ENV.match(k) or not DROPPED_ENV.match(k)}, "MODE": mode}


def unproven_units(said: str) -> bool:
    """True when a web or Node gate passed without unit tests that ran, in any package it looked at."""
    return bool(re.search(r"(?m)\| unit[^:|]*: NOT RUN", said)) or not re.search(r"(?m)\| unit[^:|]*: PASS", said)


def run_gates(root: Path, mode: str, force: bool = False) -> int:
    """Run the selected gates. Only an all-PASS `pre-pr` or `full` run on an unchanged tree leaves a `verify` stamp."""
    stamp = state_dir(root) / "stamps" / "verify.json"
    if not force and stamp_check(root, "verify", (mode,))[0] == "VALID" and json.loads(stamp.read_text()).get("gates"):
        print(f"VERIFY {mode}: PASS (reused: inputs and tool versions unchanged; --force to run again)")
        return 0
    stamp.unlink(missing_ok=True)  # an earlier pass says nothing about this run
    impact = impact_module()
    stage = "frozen" if mode == "pre-pr" else "iteration"
    result = impact.select(root, impact.stage_files(root, None, stage), stage)  # no caller-chosen base
    before = fingerprint(root, None, non_impacting(root))
    work = Path(tempfile.mkdtemp(prefix="verify-"))  # logs stay for diagnosis
    steps, blocked = plan_steps(root, result, mode, work, impact.kept)
    print(f"VERIFY {mode}: selection={result['selection']} scope={result['scope']} stacks={result['stacks']}")
    for reason in blocked:
        print(f"  BLOCKED {reason}")
    done, failed = [], bool(blocked)
    for number, step in enumerate(steps):
        if failed:
            print(f"  NOT RUN {step['label']} (an earlier gate did not pass)")
            continue
        log = work / f"{number:02d}.log"
        env = gate_env(dict(os.environ), mode)
        if step["label"].startswith("kit:"):
            env.pop("VERIFY_BASE_SHA", None)  # selftests build their own repositories
        started = time.time()
        try:
            with open(log, "w", encoding="utf-8") as sink:
                code = subprocess.run(step["argv"], cwd=step["cwd"], env=env, stdout=sink, stderr=subprocess.STDOUT,
                                      stdin=subprocess.DEVNULL, check=False).returncode
        except OSError as exc:
            log.write_text(f"{type(exc).__name__}: {exc}\n")
            code = 127
        status = "PASS" if code in step["ok"] else "BLOCKED" if code == 127 else "FAIL"
        why = f"exit {code}"
        said = log.read_text(errors="replace")
        if status == "PASS" and step["verdict"] and not re.search(step["verdict"], said):
            status, why = "BLOCKED", "exit 0 but no PASS verdict: nothing was checked, or the script was cut short"
        if status == "PASS" and step["label"] in ("web gate", "node gate") and unproven_units(said):
            status, why = "BLOCKED", "the selected unit tests did not run in every package"
        if status == "PASS" and step["junit"] and executed_tests(step["junit"], started) < 1:
            status, why = "FAIL", "exit 0 but executed no tests"
        print(f"  {status} {step['label']} ({why}, {time.time() - started:.0f}s, log {log})")
        if status != "PASS":
            failed = True
            print("\n".join(said.splitlines()[-15:]))
        else:  # what a passing gate did not do is still reported
            notes = [line for line in said.splitlines() if re.search(r"NOT RUN \(|: NOT RUN|BLOCKED|^WARN|PARTIAL|REVIEW ", line)]
            if not step["label"].startswith("kit:"):
                print("\n".join(f"      {line[:200]}" for line in notes[:8]), end="\n" if notes else "")
        done.append({"gate": step["label"], "exit": code, "status": status})
    if not failed and fingerprint(root, None, non_impacting(root)) != before:
        failed = True
        print("  FAIL the gates changed the tree: commit or restore the change, then run again")
    by_review = [g for g in result["gates"] if g.startswith(BY_REVIEW)]
    if by_review:
        print(f"  covered by reviewer evidence, not by this run: {', '.join(by_review)}")
    if failed:
        print(f"VERIFY {mode}: FAIL (no evidence recorded)")
        return 1
    stamp_write(root, "verify", f"{len(done)} gate(s) passed", mode=mode,
                extra={"gates": done, "tools": tool_versions(set().union(*(s["uses"] for s in steps), set()), root)})
    print(f"VERIFY {mode}: PASS ({len(done)} gate(s))")
    return 0


def cli(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="review_state.py")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init"); sub.add_parser("enabled"); sub.add_parser("disable")
    fp = sub.add_parser("findings").add_subparsers(dest="op", required=True)
    a = fp.add_parser("add"); a.add_argument("--reviewer", required=True); a.add_argument("--severity", required=True)
    a.add_argument("--summary", required=True); a.add_argument("--location", default="-")
    ls = fp.add_parser("list"); ls.add_argument("--state")
    c = fp.add_parser("close"); c.add_argument("id"); c.add_argument("--class", dest="klass", required=True); c.add_argument("--evidence", required=True)
    dm = fp.add_parser("dismiss"); dm.add_argument("id"); dm.add_argument("--reason", required=True)
    dm.add_argument("--decision", default="")
    fl = fp.add_parser("fail"); fl.add_argument("id"); fl.add_argument("--note", required=True)
    fp.add_parser("blocking"); fp.add_parser("rereview")
    sp = sub.add_parser("stamp").add_subparsers(dest="op", required=True)
    sw = sp.add_parser("write"); sw.add_argument("name"); sw.add_argument("--note", default="")
    sw.add_argument("--mode", default="", choices=["", "quick", "pre-commit", "full", "pre-pr", "ralph"])
    sw.add_argument("--exit-code", type=int, default=0)
    sc = sp.add_parser("check"); sc.add_argument("name"); sc.add_argument("--mode", default="")
    sub.add_parser("security-review", help="say whether this branch needs the security reviewer, and why")
    rn = sub.add_parser("run", help="run the gates impact selection names and record the result")
    rn.add_argument("--mode", default="pre-pr", choices=["full", "pre-pr"])
    rn.add_argument("--force", action="store_true")
    hy = sub.add_parser("history")
    hy.add_argument("--files", default="")
    hy.add_argument("--uncommitted", action="store_true")
    hy.add_argument("--max-files", type=int, default=20)
    hy.add_argument("--max-commits", type=int, default=8)
    args = p.parse_args(argv)
    root = project_root()
    if args.cmd == "history":
        names = [x for x in args.files.split(",") if x.strip()]
        pkg = collect_history(root, names or None, args.uncommitted, args.max_files, args.max_commits)
        print(json.dumps(pkg, indent=2, sort_keys=True))
        return 0
    if args.cmd == "init":
        d = state_dir(root); d.mkdir(parents=True, exist_ok=True); (d / "enabled").write_text("opt-in\n")
        print(f"enforcement kit ON for this branch ({d.relative_to(root)})"); return 0
    if args.cmd == "disable":
        (state_dir(root) / "enabled").unlink(missing_ok=True); print("enforcement kit OFF for this branch"); return 0
    if args.cmd == "enabled":
        on = is_enabled(root); print("on" if on else "off"); return 0 if on else 1
    if args.cmd == "run":
        return run_gates(root, args.mode, args.force)
    if args.cmd == "security-review":
        needed = security_review_reasons(root)
        print("required:\n  " + "\n  ".join(needed[:20]) if needed else "not required by any changed path")
        return 0
    if args.cmd == "stamp":
        if args.op == "write" and args.name != "review" and (args.mode == "pre-pr" or args.name not in STAMP_NAMES):
            print("ERROR: pre-pr evidence comes only from `review_state.py run`, which executes the gates; "
                  f"hand-written names are {', '.join(STAMP_NAMES)}",
                  file=sys.stderr)
            return 2
        if args.op == "check" and args.name == "review":
            status, why = review_check(root); print(f"{status}: {why}"); return 0 if status == "VALID" else 1
        if args.op == "write":
            try:
                rec = stamp_write(root, args.name, args.note, args.mode, args.exit_code)
            except ValueError as exc:
                print(f"ERROR: {exc}", file=sys.stderr); return 2
            print(f"stamp {args.name} = {rec['tree'][:12]}" + (f" ({args.mode})" if args.mode else "")); return 0
        modes = tuple(m for m in args.mode.split(",") if m)
        status, why = stamp_check(root, args.name, modes); print(f"{status}: {why}"); return 0 if status == "VALID" else 1
    try:
        with ledger(root, write=args.op in ("add", "close", "dismiss", "fail")) as data:
            if args.op == "add":
                f = add_finding(data, args.reviewer, args.severity, args.summary, args.location); print(f["id"])
            elif args.op == "list":
                for f in data["findings"]:
                    if not args.state or f["state"] == args.state:
                        print(f"{f['id']}\t{f['state']}\t{f['severity']}\t{f['reviewer']}\t{f['location']}\t{f['summary']}")
                print(f"round {review_round(data)}; {len(blocking(data))} blocking")
            elif args.op == "close":
                close(data, args.id, args.klass, args.evidence); print(f"{args.id} CLOSED ({args.klass.upper()})")
            elif args.op == "dismiss":
                dismiss(data, args.id, args.reason, args.decision); print(f"{args.id} DISMISSED")
            elif args.op == "fail":
                print(f"{args.id} {fail(data, args.id, args.note)['state']}")
            elif args.op == "blocking":
                rows = blocking(data)
                for f in rows:
                    print(f"{f['id']}\t{f['state']}\t{f['severity']}\t{f['reviewer']}\t{f['summary']}")
                print(f"round {review_round(data)}: {len(rows)} blocking finding(s)"); return 1 if rows else 0
            elif args.op == "rereview":
                print(" ".join(rereview(data)) or "none")
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr); return 2
    return 0


def selftest() -> int:
    fails = 0

    def ok(cond: bool, label: str) -> None:
        nonlocal fails
        print(f"  {'ok  ' if cond else 'FAIL'} {label}")
        fails += 0 if cond else 1

    def raises(fn, label: str) -> None:
        try:
            fn(); ok(False, label)
        except ValueError:
            ok(True, label)

    data = {"next_id": 1, "findings": [], "reports": {}}
    rep = "Review done.\nFINDING: HIGH | src/a.py:10 | token not verified\n- `FINDING: LOW | docs | typo`\nHIGH risk overall\n"
    ok(record_report(data, "code-reviewer", "a1", rep) == ("recorded", 2), "positive: two contract lines recorded; prose 'HIGH risk' ignored")
    ok(record_report(data, "code-reviewer", "a1", rep) == ("duplicate", 0), "negative: the same agent_id twice records nothing (no double SubagentStop)")
    ok(record_report(data, "x-reviewer", "a2", "Looks fine to me.") == ("missing", 0), "positive: a report with no contract line is 'missing'")
    ok(record_report(data, "x-reviewer", "a3", "FINDINGS: none") == ("none", 0), "negative: 'FINDINGS: none' is a valid empty report")
    ok(len(blocking(data)) == 2, "round 1: every open finding blocks")
    raises(lambda: close(data, "F1", "STATIC", "looked at it and it is fine now"), "positive: STATIC evidence without path:line is refused")
    raises(lambda: close(data, "F1", "CONTROL", "fixed"), "positive: evidence under 20 chars is refused")
    raises(lambda: close(data, "F1", "GUESS", "x" * 30), "positive: unknown evidence class is refused")
    fail(data, "F1", "test still red"); fail(data, "F1", "still red")
    ok(find(data, "F1")["state"] == "INVESTIGATION_REQUIRED", "2 failed closes escalate to INVESTIGATION_REQUIRED")
    raises(lambda: close(data, "F1", "STATIC", "src/a.py:12 now verifies the token"), "escalated finding refuses STATIC evidence")
    close(data, "F1", "CONTROL", "tests/test_auth.py::test_rejects_unsigned failed before, passes now")
    ok(find(data, "F1")["state"] == "CLOSED", "negative: CONTROL evidence closes an escalated finding")
    ok(rereview(data) == ["code-reviewer"], "rereview names only the owner of open or newly closed findings")
    for i in range(2, 4):  # rounds 2 and 3 for code-reviewer
        record_report(data, "code-reviewer", f"b{i}", "FINDING: MEDIUM | src/b.py:3 | naming\nFINDING: LOW | docs | typo")
    ok(review_round(data) == 3, "round = most reports by one reviewer")
    ok(all(f["severity"] in ("CRITICAL", "HIGH") or f["state"] == "INVESTIGATION_REQUIRED" for f in blocking(data)),
       "round 3+: MEDIUM/LOW stop blocking")
    ok(sum(1 for f in data["findings"] if f["summary"] == "typo") == 1, "an open finding re-reported by its reviewer is not duplicated")

    # dismissal is a judgement on one finding
    ledger_data = {"next_id": 1, "findings": [], "reports": {}}
    for number, severity in enumerate(("HIGH", "MEDIUM", "LOW")):
        add_finding(ledger_data, "code-reviewer", severity, f"summary {number}", f"src/{number}.py")
    why = "not reachable: the caller validates first"
    raises(lambda: dismiss(ledger_data, "F1", why), "positive: a HIGH is not dismissed without a quoted decision")
    ok(dismiss(ledger_data, "F2", why)["state"] == "DISMISSED", "negative: a MEDIUM needs only its reason")
    raises(lambda: dismiss(ledger_data, "F3", why), "positive: one reason cannot dismiss two findings")
    done = dismiss(ledger_data, "F1", "the reviewer misread generated output", "Founder: dismiss F1, it is generated")
    ok(done["resolution"]["decision"].startswith("Founder"), "negative: a quoted decision is recorded with the dismissal")

    for path in ("src/auth/login.ts", "src/users/users.controller.ts", "app/routers/items.py", "package.json", "uv.lock",
                 "api/openapi.yaml", "proto/order.proto", "db/migrations/1.sql", "infra/main.tf", "Dockerfile",
                 ".github/workflows/ci.yml", ".env.example", "lib/services/payment_service.dart", "src/UserRepository.java"):
        ok(bool(security_reason(path)), f"routing: {path} needs a security review")
    for path in ("requirements/prod.txt", "src/agent/system_prompt.md", "src/agent/system_prompt.txt",
                 "app/agent/prompt_templates/x.txt", "GEMINI.md"):
        ok(bool(security_reason(path)), f"routing: a dependency list or prompt ({path}) needs a security review")
    passed = "WEB . | unit (vitest): PASS (exit 0)\n"
    ok(unproven_units("WEB . | unit: NOT RUN (no vitest and no test script)\nWEB VERDICT: PASS\n"),
       "runner: a web app with no tests is not a pass")
    ok(unproven_units(passed + "NODE b | unit: NOT RUN (x)\n"), "runner: one untested package is not a pass")
    ok(not unproven_units(passed), "runner: executed unit tests are enough")
    env = gate_env({"PATH": "p", "UV_PROJECT": "x", "npm_config_script_shell": "true", "MAKEFLAGS": "-n",
                    "MAVEN_OPTS": "-Dx", "UV_CACHE_DIR": "c", "npm_config_registry": "r", "DATABASE_URL": "d"}, "full")
    ok(set(env) == {"PATH", "UV_CACHE_DIR", "npm_config_registry", "DATABASE_URL", "MODE"},
       f"runner: settings that redirect or disable a gate are dropped {sorted(env)}")
    for path in ("src/components/badge.tsx", "lib/widgets/card.dart", "docs/auth-guide.md",
                 "README.md", "src/styles/app.scss", "test/round.spec.ts", "assets/logo.png"):
        ok(not security_reason(path), f"routing: {path} does not")
    for path in ("src/math/round.py", "src/main.ts", "users/views.py", "src/users.service.ts", "index.html",
                 "app/prompts/system.md", ".claude/agents/security-reviewer.md", "src/components/Markdown.tsx",
                 "Jenkinsfile", ".husky/pre-commit"):
        ok(bool(security_reason(path)), f"routing (fail closed): {path} needs a security review")

    ok(all(recipe(name).strip() for name in RECIPES), "runner: every scripted gate block is found in its document")

    # stamps on a throwaway repo
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        try:
            git("init", "-q", cwd=root); (root / "a.txt").write_text("1\n")
            (root / ".gitignore").write_text(".claude/state/\nignored.log\n")
            os.environ.pop("REVIEW_STAMP_MAX_AGE_HOURS", None)
            ok(stamp_check(root, "verify")[0] == "MISSING", "stamp: MISSING before any write")
            full = ("full", "pre-pr")
            stamp_write(root, "verify", "lint only", mode="quick")
            ok(stamp_check(root, "verify", full)[0] == "INSUFFICIENT", "positive: a quick-mode stamp never satisfies a full-mode gate")
            stamp_write(root, "verify", "no mode recorded")
            ok(stamp_check(root, "verify", full)[0] == "INSUFFICIENT", "positive: a mode-less stamp fails closed for a mode gate")
            stamp_write(root, "verify", "pytest 12 passed", mode="pre-pr", extra=GATES_RAN)
            ok(stamp_check(root, "verify", full)[0] == "VALID", "negative: a pre-pr stamp satisfies the gate")
            stamp_write(root, "verify", "pytest 12 passed")
            ok(stamp_check(root, "verify")[0] == "VALID", "negative: unchanged tree -> VALID")
            (root / "docs" / "approvals").mkdir(parents=True)
            (root / "docs" / "approvals" / "security-x.md").write_text("lock\n")
            ok(stamp_check(root, "verify")[0] == "VALID", "negative: saving the Security Lock does not invalidate")
            (root / "docs" / "other.md").write_text("x\n")
            ok(stamp_check(root, "verify")[0] == "CHANGED", "positive: any other new docs file -> CHANGED")
            (root / "docs" / "other.md").unlink()
            (root / "ignored.log").write_text("noise")
            ok(stamp_check(root, "verify")[0] == "VALID", "negative: a gitignored file does not invalidate")
            (root / "b.txt").write_text("new untracked\n")
            ok(stamp_check(root, "verify")[0] == "CHANGED", "positive: an untracked file -> CHANGED")
            (root / "b.txt").unlink(); (root / "a.txt").write_text("2\n")
            ok(stamp_check(root, "verify")[0] == "CHANGED", "positive: an edited file -> CHANGED (content, not mtime)")
            (root / "a.txt").write_text("1\n")
            ok(stamp_check(root, "verify")[0] == "VALID", "negative: content restored -> VALID again")
            # non-impacting folders, on their own repo: this fixture's index must stay untouched
            with tempfile.TemporaryDirectory() as other:
                repo = Path(other)
                git("init", "-q", cwd=repo)
                (repo / ".gitignore").write_text(".claude/state/\n")
                (repo / ".claude").mkdir()
                (repo / ".claude" / "lifecycle.json").write_text(
                    '{"non_impacting": ["notes/**/*.md", "**/*.md", "src/**/*.py", ".claude/**/*.md",'
                    ' "./**/*.md", "./.claude/**/*.md", "notes/../.claude/**/*.md"]}\n')
                ok(non_impacting(repo) == [], "positive: a list only the working tree declares is ignored")
                who = ["-c", "user.email=t@t", "-c", "user.name=t"]
                git("add", "-A", cwd=repo); git(*who, "commit", "-qm", "base", cwd=repo)
                git("update-ref", "refs/remotes/origin/develop", "HEAD", cwd=repo)
                ok(non_impacting(repo) == ["notes/**/*.md"], "positive: only folder-scoped Markdown patterns are accepted")
                stamp_write(repo, "verify", "pytest 12 passed", mode="pre-pr", extra=GATES_RAN)
                stamp_write(repo, "lessons", "no new lesson")
                (repo / "notes").mkdir(); (repo / "notes" / "day.md").write_text("n\n")
                ok(stamp_check(repo, "verify")[0] == "VALID", "negative: a declared note keeps verify evidence")
                ok(stamp_check(repo, "lessons")[0] == "CHANGED", "positive: other evidence still sees the note")
                for name in ("notes/CLAUDE.md", "notes/prompts/sys.md", "notes/.claude/skills/x/SKILL.md",
                             "notes/DESIGN.md"):
                    (repo / name).parent.mkdir(parents=True, exist_ok=True)
                    (repo / name).write_text("x\n")
                    ok(stamp_check(repo, "verify")[0] == "CHANGED", f"positive: {name} is never exempt")
                    (repo / name).unlink()
                (repo / "notes" / "run.py").write_text("x = 1\n")
                ok(stamp_check(repo, "verify")[0] == "CHANGED", "positive: code in a declared folder is never skipped")
            os.environ["REVIEW_STAMP_MAX_AGE_HOURS"] = "0"
            ok(stamp_check(root, "verify")[0] == "EXPIRED", "positive: older than the max age -> EXPIRED")
            os.environ.pop("REVIEW_STAMP_MAX_AGE_HOURS", None)
            ok(not (root / ".git" / "index").exists() or "a.txt" not in git("ls-files", cwd=root), "the real index is never touched")
            (root / "lib").mkdir(); (root / "lib" / "main.dart").write_text("void main() {}\n")
            stamp_write(root, "ui-mobile", "maestro 3 flows passed")
            (root / "a.txt").write_text("outside the UI scope\n")
            ok(stamp_check(root, "ui-mobile")[0] == "VALID", "negative: a scoped stamp ignores files outside its scope")
            (root / "lib" / "main.dart").write_text("void main() { run(); }\n")
            ok(stamp_check(root, "ui-mobile")[0] == "CHANGED", "positive: a scoped stamp sees edits inside its scope")
            stamp_write(root, "verify", "again")
            os.chmod(root / "a.txt", 0o755)
            ok(stamp_check(root, "verify")[0] == "CHANGED", "positive: a mode-only change (chmod +x) -> CHANGED")
            stamp_write(root, "verify", "again")
            (root / " sp ace").write_text("x")
            ok(stamp_check(root, "verify")[0] == "CHANGED", "positive: a file whose name starts with a space -> CHANGED")
            (root / 'q"uote\nnl').write_text("x")
            ok(stamp_check(root, "verify")[0] == "CHANGED", "positive: quote and newline in a file name are hashed, not an error")
            (state_dir(root) / "stamps" / "verify.json").write_text("{not json")
            ok(stamp_check(root, "verify")[0] == "UNKNOWN", "a corrupt stamp is UNKNOWN (never VALID)")
            # reviewer-approval evidence (G2): only hook-recorded reports on the current tree count
            ok(review_check(root)[0] == "MISSING", "review: MISSING before any reviewer report")
            raises(lambda: stamp_write(root, "review", "trust me"), "positive: a hand-written 'review' stamp is refused")
            raises(
                lambda: stamp_write(root, "verify", "model PASS", mode="ralph", exit_code=1),
                "positive: non-zero --exit-code cannot stamp a PASS",
            )
            stamp_write(root, "verify", "hook exit=0 cmd=flutter test", mode="ralph", exit_code=0)
            ok(stamp_check(root, "verify", ("ralph",))[0] == "VALID", "negative: ralph-mode stamp on current tree is VALID")
            ok(stamp_check(root, "verify", ("full", "pre-pr"))[0] == "INSUFFICIENT", "positive: ralph stamp does not satisfy a full/pre-pr gate")
            d = state_dir(root) / "stamps"; d.mkdir(parents=True, exist_ok=True)
            (d / "review.json").write_text(json.dumps({"name": "review", "tree": fingerprint(root), "at": time.time()}))
            ok(review_check(root)[0] == "MISSING", "positive: a forged review.json file is not evidence")
            with ledger(root, write=True) as data:
                record_report(data, "code-reviewer", "r1", "FINDINGS: none", tree=fingerprint(root))
            ok(review_check(root)[0] == "MISSING", "positive: a file of unknown impact without security-reviewer -> MISSING")
            with ledger(root, write=True) as data:
                record_report(data, "security-reviewer", "s1", "FINDINGS: none", tree=fingerprint(root))
            ok(review_check(root)[0] == "VALID", "negative: a clean report on the current tree -> VALID")
            (root / "a.txt").write_text("edited after review\n")
            ok(review_check(root)[0] == "CHANGED", "positive: an edit after the review -> CHANGED")
            with ledger(root, write=True) as data:
                record_report(data, "security-reviewer", "s2", "FINDINGS: none", tree=fingerprint(root))
                record_report(data, "code-reviewer", "r2", "FINDING: HIGH | a.txt:1 | bad", tree=fingerprint(root))
            ok(review_check(root)[0] == "BLOCKED", "positive: a current report with an open finding -> BLOCKED")
            with ledger(root, write=True) as data:
                data["findings"][-1]["state"] = "CLOSED"
                record_report(data, "security-reviewer", "r3", "FINDINGS: none", tree="")
            ok(review_check(root)[0] == "CHANGED", "positive: a report without a recorded tree never counts as current")
            (root / ".claude" / "hooks").mkdir(parents=True)
            (root / ".claude" / "hooks" / "guard.sh").write_text("exit 0\n")
            with ledger(root, write=True) as data:
                data["reports"].clear()
                record_report(data, "code-reviewer", "r4", "FINDINGS: none", tree=fingerprint(root))
            ok(review_check(root)[0] == "MISSING", "positive: a hook change without security-reviewer -> MISSING")
            raises(lambda: stamp_write(root, "lessons"), "positive: a lessons stamp without an outcome is refused")
            ok(stamp_write(root, "lessons", "2 routed")["note"] == "2 routed", "negative: '<N> routed' is accepted")
            ident = ("-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false")
            git("add", "-A", cwd=root)
            git(*ident, "commit", "-qm", "x", cwd=root)
            git("switch", "-qc", "old-name", cwd=root)
            before = state_dir(root)
            (before / "marker").parent.mkdir(parents=True, exist_ok=True)
            (before / "marker").write_text("finding")
            git("branch", "-m", "new-name", cwd=root)
            ok((state_dir(root) / "marker").is_file(), "positive: review state follows a renamed branch")
            git("branch", "old-name", cwd=root)
            git("branch", "-m", "new-name", "moved-again", cwd=root)
            git("switch", "-qc", "new-name", cwd=root)
            git("branch", "-m", "new-name", "kept", cwd=root)
            git("branch", "new-name", cwd=root)
            (state_dir(root).parent / "new-name").mkdir(parents=True, exist_ok=True)
            state_dir(root)
            ok((state_dir(root).parent / "new-name").is_dir(), "negative: a live branch keeps its own review state")

            trunk = root / "trunk-repo"
            trunk.mkdir()
            git("init", "-q", "-b", "trunk", cwd=trunk)
            git(*ident, "commit", "-qm", "base", "--allow-empty", cwd=trunk)
            git("update-ref", "refs/remotes/origin/trunk", "HEAD", cwd=trunk)
            git("symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/trunk", cwd=trunk)
            (trunk / ".claude" / "hooks").mkdir(parents=True)
            (trunk / ".claude" / "hooks" / "gu\u00e4rd.sh").write_text("exit 0\n")
            git("add", "-A", cwd=trunk)
            git(*ident, "commit", "-qm", "hook", cwd=trunk)
            ok(enforcement_changed(trunk), "positive: a committed hook with a non-ASCII name on a 'trunk' repo is seen")
            (trunk / ".claude" / "lifecycle.json").write_text('{"integration_branch": "mine"}')
            git("add", "-A", cwd=trunk)
            git(*ident, "commit", "-qm", "self-base", cwd=trunk)
            git("update-ref", "refs/remotes/origin/mine", "HEAD", cwd=trunk)
            ok(enforcement_changed(trunk), "positive: a branch cannot choose its own review base")
            git("remote", "add", "origin", "../nowhere", cwd=trunk)
            git("update-ref", "-d", "refs/remotes/origin/trunk", cwd=trunk)
            ok(enforcement_changed(trunk), "positive: an uncomparable base counts as an enforcement change")
            with ledger(root, write=True) as data:
                record_report(data, "security-reviewer", "r5", "FINDINGS: none", tree=fingerprint(root))
            ok(review_check(root)[0] == "VALID", "negative: with a current security-reviewer report -> VALID")
        except (RuntimeError, OSError) as exc:
            ok(False, f"stamp fixture: {exc}")

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        git("init", "-q", cwd=root)
        (root / "a b.py").write_text("1\n")
        both = "REVIEWED: `a b.py`\nFINDINGS: none"
        ok(review_coverage(root, ["a b.py"]) != [], "positive: no report -> not covered")
        with ledger(root, write=True) as data:
            record_report(data, "code-reviewer", "c1", both, tree=fingerprint(root))
        ok(any("security-reviewer" in g for g in review_coverage(root, ["a b.py"])), "positive: one reviewer is not enough")
        with ledger(root, write=True) as data:
            record_report(data, "security-reviewer", "s1", both, tree=fingerprint(root))
        ok(review_coverage(root, ["a b.py"]) == [], "negative: both reviewers named every file")
        ok(review_coverage(root, ["a b.py", "other.py"]) != [], "positive: an unnamed changed file holds")
        ok(review_coverage(root, []) != [], "positive: an empty file list is not coverage")
        (root / "a b.py").write_text("2\n")
        ok(review_coverage(root, ["a b.py"]) != [], "positive: a report on an earlier tree does not cover")
        with ledger(root, write=True) as data:
            record_report(data, "code-reviewer", "c2", both, tree=fingerprint(root))
            record_report(data, "security-reviewer", "s2", both, tree=fingerprint(root))
            record_report(data, "x-reviewer", "h1", "- **MERGE-MANUAL:** changes a trust boundary")
        ok(any("trust boundary" in g for g in review_coverage(root, ["a b.py"])), "positive: MERGE-MANUAL holds")
        ok(MERGE_MANUAL_RE.search("the MERGE-MANUAL persistence works") is None, "negative: prose is not a hold")

    hist_line = "FINDING: HIGH | src/a.py:10 | recurring null deref; also in abc1234 fix"
    ok(bool(FINDING_RE.match(hist_line)), "negative: history-citing FINDING line still matches the ledger contract")
    review_cmd = Path(__file__).resolve().parent.parent / "commands" / "review-code.md"
    cmd_text = review_cmd.read_text(encoding="utf-8") if review_cmd.is_file() else ""
    for needle in ("review_state.py history", "FINDING:", "--no-history", "not a new reviewer"):
        ok(needle in cmd_text, f"review-code.md keeps {needle!r}")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        try:
            git("init", "-q", cwd=root)
            ident = ("-c", "user.name=test", "-c", "user.email=test@example.com", "-c", "commit.gpgsign=false")
            (root / "src").mkdir()
            (root / "src" / "a.py").write_text("x = 1\n")
            git("add", "src/a.py", cwd=root)
            git(*ident, "commit", "-q", "-m", "feat: add a.py", cwd=root)
            feat = collect_history(root, ["src/a.py"], uncommitted=False)
            ok(
                feat.get("skipped") is False and feat["files"] and not feat["files"][0]["bug_signals"],
                "negative: feat-only history has no bug_signals",
            )
            (root / "src" / "a.py").write_text("x = 2\n")
            git("add", "src/a.py", cwd=root)
            git(*ident, "commit", "-q", "-m", "fix: npe on empty input", cwd=root)
            fixed = collect_history(root, ["src/a.py"], uncommitted=False)
            ok(
                bool(fixed["files"] and any("fix:" in s for s in fixed["files"][0]["bug_signals"])),
                "positive: fix commit becomes a bug_signal",
            )
            (root / "src" / "new.py").write_text("y = 1\n")
            fresh = collect_history(root, ["src/new.py"], uncommitted=True)
            ok(
                fresh["files"] and fresh["files"][0].get("new_file") and not fresh["files"][0]["bug_signals"],
                "negative: untracked file is new_file with no bug_signals",
            )
        except (RuntimeError, OSError) as exc:
            ok(False, f"history fixture: {exc}")
    with tempfile.TemporaryDirectory() as ng:
        skipped = collect_history(Path(ng), ["a.py"])
        ok(skipped.get("skipped") is True, "negative: non-git dir skips history (exit 0 / fail-open)")
    with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as fake:  # gate runner, fake toolchain
        root, tools = Path(tmp), Path(fake)
        # the fake `uv` passes unless a marker file in the project names the step that must fail
        (tools / "uv").write_text(
            '#!/bin/bash\n[ "$1" = --version ] && { cat "' + str(tools) + '/version"; exit 0; }\n'
            '[ -f fail ] && [[ "$*" == *"$(cat fail)"* ]] && exit 1\n'
            'for a in "$@"; do [[ "$a" == --junitxml=* ]] && printf \'<testsuite tests="%s"/>\' "$(cat count 2>/dev/null '
            '|| echo 2)" > "${a#--junitxml=}"; done\nexit 0\n')
        (tools / "uv").chmod(0o755)
        (tools / "version").write_text("uv 1\n")
        saved_path = os.environ["PATH"]
        os.environ["PATH"] = f"{tools}{os.pathsep}{saved_path}"
        try:
            git("init", "-q", cwd=root)
            (root / ".git" / "info").mkdir(exist_ok=True)
            (root / ".git" / "info" / "exclude").write_text("fail\ncount\n")  # the fake tool's markers, not changes
            (root / "pyproject.toml").write_text("[project]\nname='p'\n")
            (root / "uv.lock").write_text("")
            (root / "a.py").write_text("x = 1\n")

            def gate(force: bool = True) -> tuple[int, str]:
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    rc = run_gates(root, "pre-pr", force=force)
                return rc, out.getvalue()

            rc, said = gate()
            ok(rc == 0 and stamp_check(root, "verify", ("pre-pr",))[0] == "VALID", f"runner: passing gates are stamped {said[-200:]}")
            rc, said = gate(force=False)
            ok(rc == 0 and "reused" in said, "runner: unchanged inputs reuse the result")
            (tools / "version").write_text("uv 2\n")
            ok(stamp_check(root, "verify")[0] == "CHANGED", "runner: a new tool version invalidates the result")
            (tools / "version").write_text("uv 1\n")
            (root / "fail").write_text("mypy")
            rc, said = gate()
            ok(rc == 1 and stamp_check(root, "verify")[0] == "MISSING" and "NOT RUN" in said,
               "runner planted failure: no stamp, later gates are NOT RUN, the earlier stamp is gone")
            (root / "fail").unlink()
            (root / "count").write_text("0")
            rc, said = gate()
            ok(rc == 1 and "executed no tests" in said, "runner planted failure: a suite that ran nothing is not a pass")
            (root / "count").unlink()
            (root / "uv.lock").unlink()
            rc, said = gate()
            ok(rc == 1 and "BLOCKED" in said and stamp_check(root, "verify")[0] == "MISSING", "runner: no lockfile is BLOCKED")
            (root / "uv.lock").write_text("")
            ident = ("-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false")
            git("add", "-A", cwd=root)
            git(*ident, "commit", "-qm", "base", cwd=root)
            git("update-ref", "refs/remotes/origin/main", "HEAD", cwd=root)
            git("symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main", cwd=root)
            rc, said = gate()
            ok(rc == 1 and "nothing to verify" in said, "runner: an empty change set records nothing")
            for files, label in (({"go/main.go": "package main\n"}, "sources no gate covers"),
                                 ({"openapi.yaml": "openapi: 3.1.0\n"}, "a selected gate with no command"),
                                 ({"web/src/app.tsx": "export {}\n"}, "a stack with no package to check"),
                                 ({"scripts/b.py": "y = 1\n", "pyproject.toml": None}, "python with no project file"),
                                 ({"m/pubspec.yaml": "name: m\ndependencies:\n  flutter:\n    sdk: flutter\n",
                                   "m/lib/a.dart": "// a\n", "svc/src/main/java/Pay.java": "class Pay {}\n",
                                   "svc/build.gradle": "// g\n"}, "Gradle Java beside a Flutter app")):
                for rel, text in files.items():
                    target = root / rel
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.unlink() if text is None else target.write_text(text)
                rc, said = gate()
                ok(rc == 1 and stamp_check(root, "verify")[0] == "MISSING", f"runner: {label} is not a pass {said[-300:]}")
                git("reset", "-q", "--hard", cwd=root)
                git("clean", "-qfd", cwd=root)
        finally:
            os.environ["PATH"] = saved_path
        for name in ("verify", "./verify", "../stamps/verify", "Verify"):
            ok(cli(["stamp", "write", name, "--mode", "pre-pr", "--note", "trust me"]) == 2,
               f"runner: pre-pr evidence cannot be written by hand as `{name}`")
        stamp_write(root, "verify", "no gates recorded", mode="pre-pr")
        ok(stamp_check(root, "verify", ("pre-pr",))[0] == "INSUFFICIENT", "runner: pre-pr with no gate record fails closed")
        script = 'WEB_GATE=1 bash <<\'X\'\nfalse_child() { cat >/dev/null; }\nfalse_child\necho "X VERDICT: FAIL"\nexit 1\nX\n'
        body = Path(tmp) / "body.sh"
        body.write_text(recipe_body(script))
        done = subprocess.run(["bash", str(body)], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=20)
        ok(done.returncode == 1 and "VERDICT" in done.stdout, "runner: a child reading stdin cannot swallow the verdict")
    print("selftest PASS" if fails == 0 else "selftest FAIL")
    return 1 if fails else 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--selftest"]:
        sys.exit(selftest())
    sys.exit(cli(sys.argv[1:]))
