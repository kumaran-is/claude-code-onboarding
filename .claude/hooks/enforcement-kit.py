#!/usr/bin/env python3
"""Enforcement kit hook: findings ledger, fresh-evidence PR gate and UI-evidence reminder.

One script, registered for seven events; it dispatches on hook_event_name. Reviewer reports are ALWAYS recorded,
so PR-readiness evidence does not depend on the kit. Blocking is opt-in: it acts when the kit is ON for the branch
(`python3 .claude/scripts/review_state.py init`, or CLAUDE_ENFORCEMENT_KIT=1), and for PR evidence also in a
session where the user typed `/next --auto`.

  UserPromptSubmit  `/next --auto` -> mark the session as unattended
  SubagentStart  reviewer agent -> inject the FINDING-line contract (additionalContext)
  PostToolUse    SubagentHandback: record the report from the tool input (SubagentStop then has no message)
  SubagentStop   reviewer agent -> record its FINDING lines in the ledger; no contract line -> block once
                 (bounded by stop_hook_active), then record a MEDIUM "report unparsed" finding instead
                 plan-challenger -> record that the session's plan was independently reviewed
  PreToolUse     Agent: kit ON: block re-dispatching a reviewer that still owns open findings; before the first
                        review round with no recorded `verify` run on this tree -> one notice (additionalContext)
                 Write|Edit, `git commit|push`: unattended session with no plan review yet -> deny (edits under
                        docs/ and outside the project stay allowed so the plan can be written)
                 Bash:  `gh pr create|merge` / `gh api .../pulls` need a VALID `verify` stamp from a `pre-pr` run
                        (full skips the dependency audit and security scan) and VALID review evidence; a merge also
                        needs a VALID `lessons` stamp (the end-of-PR lessons review, "no lesson" allowed)
                        `/next --auto` may run only `gh pr create`, with all three valid, and no merge command
                        (otherwise advisory only; blocking: deny, unless a human launched the session with
                        REVIEW_GATE_OVERRIDE="<reason>" set; text in the command is never an override)
  Stop           kit ON: block while findings block (bounded by stop_hook_active)
                 always: UI files changed without a VALID ui-web / ui-mobile stamp -> one reminder per
                         tree state (systemMessage; kit ON: one bounded block)
                 always: branch changes more than 15 / 25 files -> one scope notice per threshold (systemMessage)

Reviewer = a project agent whose frontmatter disallows Write and Edit (read-only analysis agents), so the
set follows .claude/agents/ instead of a hard-coded list. Delivery follows the hooks reference: PreToolUse
permissionDecision, Stop/SubagentStop decision+reason, additionalContext, systemMessage.

Failure posture: the PreToolUse gate is security enforcement and fails CLOSED (unreadable payload -> exit 2;
missing review_state.py, git timeout or internal error on a gated PR/evidence command -> blocked). Stop and
Subagent events never block on their own failure.

Test: python3 .claude/hooks/enforcement-kit.py --selftest
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load_state():
    spec = importlib.util.spec_from_file_location("review_state", HERE.parent / "scripts" / "review_state.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


try:
    rs = load_state()
except Exception:  # noqa: BLE001 - main() blocks the gated commands and names the cause
    rs = None
WEB_RE = re.compile(r"(\.(tsx|jsx)$|\.component\.(ts|html|scss|css)$|(^|/)src/app/.+\.(ts|html|scss|css)$)")
SKIP_RE = re.compile(r"(^|/)(\.claude|docs|e2e|test|tests|__tests__|node_modules)/|\.(spec|test)\.[jt]sx?$|_test\.dart$")


def emit(obj: dict) -> int:
    print(json.dumps(obj))
    return 0


def is_reviewer(root: Path, agent_type: str) -> bool:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", agent_type or ""):
        return False
    # the project's definitions, so a lane on an older base cannot drop a reviewer's report
    path = Path(os.environ.get("CLAUDE_PROJECT_DIR") or root) / ".claude" / "agents" / f"{agent_type}.md"
    if not path.is_file():
        return False
    lines = path.read_text(encoding="utf-8").split("\n")
    if not lines or lines[0].strip() != "---":
        return False
    block, inside = [], False  # `disallowedTools: Write, Edit` or the YAML list form
    for line in lines[1:]:
        if line.strip() == "---":
            break
        if line.startswith("disallowedTools:"):
            inside = True
            block.append(line)
        elif inside and re.match(r"\s*-\s", line):
            block.append(line)
        else:
            inside = False
    text = " ".join(block)
    return bool(re.search(r"\bWrite\b", text) and re.search(r"\bEdit\b", text))


# ── PR gate ───────────────────────────────────────────────────────────────────────────────────────
HEREDOC_RE = re.compile(r"<<-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1")


def drop_heredocs(cmd: str) -> str:
    """Remove heredoc bodies. A line is dropped only when both readings call it a body: the first `<<X` anywhere on a
    line, and the quote-aware one. Either alone can be talked into hiding a command (`"a <<X"`, `1<<n ... <<Y`)."""
    lines = cmd.split("\n")
    hidden = _bodies_by_text(lines) & _bodies_by_quotes(lines)
    return "\n".join(line for n, line in enumerate(lines) if n not in hidden)


def _bodies_by_text(lines: list[str]) -> set[int]:
    hidden, delim = set(), None
    for n, line in enumerate(lines):
        if delim is not None:
            hidden.add(n)
            if line.strip() == delim:
                delim = None
            continue
        m = HEREDOC_RE.search(line.replace("<<<", "   "))
        delim = m.group(2) if m else None
    return hidden


def _bodies_by_quotes(lines: list[str]) -> set[int]:
    """`<<X` inside a quoted string is text, unless it sits in a `$(...)` inside the quotes."""
    hidden, delim, quote, depth = set(), None, "", 0
    for n, line in enumerate(lines):
        if delim is not None:
            hidden.add(n)
            if line.strip() == delim:
                delim = None
            continue
        i = 0
        while i < len(line):
            ch = line[i]
            if ch == "\\" and quote != "'":
                i += 2
                continue
            if line.startswith("<<<", i):
                i += 3
                continue
            if (not quote or depth) and line.startswith("<<", i):
                m = HEREDOC_RE.match(line, i)
                if m:
                    delim, i = m.group(2), m.end()
                    continue
            if not quote:
                if ch in "'\"":
                    quote = ch
                elif ch == "#" and (i == 0 or line[i - 1].isspace()):
                    break
            elif quote == '"' and line.startswith("$(", i):
                depth += 1
                i += 2
                continue
            elif depth and ch == ")":
                depth -= 1
            elif ch == quote and not depth:
                quote = ""
            i += 1
    return hidden


def without_first_reading_bodies(cmd: str) -> str:
    lines = cmd.split("\n")
    hidden = _bodies_by_text(lines)
    return "\n".join(line for n, line in enumerate(lines) if n not in hidden)


def split_commands(cmd: str) -> list[str]:
    """Split a shell command into simple commands: heredoc bodies dropped, quotes respected.

    Shell text cannot be read exactly without a shell, so it is read several ways and a command any reading shows is
    returned. The first pair is the better reading; the others can only add commands, never hide one."""
    readings = [(drop_heredocs(cmd), "", True), (drop_heredocs(cmd), "", False),
                (without_first_reading_bodies(cmd), "", True), (without_first_reading_bodies(cmd), " ", False)]
    segs = _split(*readings[0])
    known = set(segs)
    for reading in readings[1:]:
        extra = [s for s in _split(*reading) if s not in known]
        segs += extra
        known.update(extra)
    return segs


def _split(text: str, continued: str, comments: bool) -> list[str]:
    """`continued` is what a backslash-newline becomes; `comments` skips `#` to the end of the line, as the shell does."""
    segs, cur, quote, i = [], [], "", 0
    while i < len(text):
        ch = text[i]
        if quote:
            if ch == quote:
                quote = ""
            elif ch == "\\" and quote == '"' and i + 1 < len(text):
                cur.append(ch)
                i += 1
                ch = text[i]
            cur.append(ch)
        elif ch in "'\"":
            quote = ch
            cur.append(ch)
        elif ch == "\\" and i + 1 < len(text):
            cur.append(continued if text[i + 1] == "\n" else text[i:i + 2])
            i += 1
        elif comments and ch == "#" and (i == 0 or text[i - 1] in " \t\n;&|()"):
            while i + 1 < len(text) and text[i + 1] != "\n":
                i += 1
        elif ch in ";&|\n()`":
            segs.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
        i += 1
    segs.append("".join(cur))
    return [s for s in segs if s.strip()]


WRAPPERS = {"command", "env", "time", "sudo", "nohup", "exec", "builtin", "{", "!",
            "if", "then", "else", "elif", "while", "until", "do"}
GH_GLOBAL_FLAGS = {"-R", "--repo", "--hostname"}
PULLS_WRITE_RE = re.compile(r"(^|/)pulls/?$|/pulls/\d+/merge/?$")
GRAPHQL_RE = re.compile(r"\b(createPullRequest|mergePullRequest|enablePullRequestAutoMerge)\b")


def gh_args(toks: list[str]) -> list[str] | None:
    """Arguments after `gh` when the simple command runs gh; wrappers, shell keywords, env assignments and gh
    global flags are skipped."""
    while toks and (toks[0] in WRAPPERS or re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", toks[0]) or toks[0].startswith("-") and toks[0] != "--"):
        toks = toks[1:]  # `env -i`, `time -p`, `sudo -u x` flags are skipped crudely; good enough for a reminder gate
    if not toks or os.path.basename(toks[0]) != "gh":
        return None
    args = toks[1:]
    while args and (args[0].split("=")[0] in GH_GLOBAL_FLAGS or re.fullmatch(r"-R.+", args[0])):
        args = args[2:] if args[0] in GH_GLOBAL_FLAGS else args[1:]
    return args


SHELLS = {"bash", "sh", "zsh", "dash", "ksh", "fish"}
RUNNERS = {"xargs", "timeout", "gtimeout", "nice", "ionice", "stdbuf", "doas", "watch", "parallel", "caffeinate",
           "flock", "find", "setsid", "chronic", "unbuffer", "script"}
ASSIGN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=.*")
DYNAMIC_GH_RE = re.compile(  # `$(which gh) pr merge`, `$GH pr create`: a gh whose name is computed
    r"(?:^|[;&|\n(])\s*(?:[A-Za-z_]\w*=\S*\s+)*(?:\$\(\s*(?:command\s+-v|which|type\s+-p)\s+gh\s*\)|`\s*(?:command\s+-v|which)\s+gh\s*`"
    r"|\"?\$\{?[A-Za-z_]\w*\}?\"?)\s+(?:-R\s*\S+\s+)?pr\s+(?:-R\s*\S+\s+)?(create|merge|new)\b")


def substitutions(seg: str) -> list[str]:
    """Bodies of `$(...)` and backticks that the shell runs (anything outside single quotes). Unquoted ones were
    already split out by split_commands; this finds the ones inside double quotes."""
    out, i, single = [], 0, False
    while i < len(seg):
        ch = seg[i]
        if ch == "'" and not single and seg.count("'", i + 1):
            single = True
        elif ch == "'" and single:
            single = False
        elif not single and seg.startswith("$(", i):
            depth, j = 1, i + 2
            while j < len(seg) and depth:
                depth += {"(": 1, ")": -1}.get(seg[j], 0)
                j += 1
            out.append(seg[i + 2:j - 1])
            i = j
            continue
        elif not single and ch == "`":
            j = seg.find("`", i + 1)
            if j > i:
                out.append(seg[i + 1:j])
                i = j
        i += 1
    return out


def inner_commands(seg: str, toks: list[str]) -> list[str]:
    """Command strings a simple command runs on our behalf: `bash -c S`, `eval ...`, `env -S S`, a runner
    (`xargs`, `timeout`, `nice`, `sudo -u x`...) in front of gh / a shell / eval, and quoted substitutions."""
    out = substitutions(seg)
    if not toks:
        return out
    word = os.path.basename(toks[0])
    if word in SHELLS:
        for j in range(1, len(toks)):
            if re.fullmatch(r"-[A-Za-z]*c[A-Za-z]*", toks[j]):
                out += toks[j + 1:j + 2]
                break
            if not toks[j].startswith("-"):
                break  # `bash script.sh`: the script body is not visible here
    elif word == "eval":
        out.append(" ".join(toks[1:]))
    elif word in RUNNERS or word in WRAPPERS or ASSIGN_RE.fullmatch(toks[0]):
        for j in range(1, len(toks)):  # walk the runner prefix up to the command it runs
            tok, prev = toks[j], toks[j - 1]
            if prev in ("-S", "--split-string") or tok.startswith("--split-string="):
                out.append(tok.split("=", 1)[1] if tok.startswith("--split-string=") else tok)
                break
            if os.path.basename(tok) in SHELLS | {"gh", "eval"}:
                out.append(shlex.join(toks[j:]))
                break
            prefix_part = (tok.startswith("-") or tok in RUNNERS or tok in WRAPPERS or ASSIGN_RE.fullmatch(tok)
                           or re.fullmatch(r"[\d.]+[smhd]?|\{\}", tok) or re.fullmatch(r"-[A-Za-z]", prev))
            if not prefix_part:
                break  # `xargs echo gh ...`: echo is the command; gh is only its argument
    return out


API_NOT_A_READ = "gh api (not a plain read)"  # gated for unattended sessions only; attended API work is ordinary
API_VALUE_FLAGS = {"--jq", "-q", "--template", "-t", "--hostname", "--cache"}
API_SWITCHES = {"--paginate", "--slurp", "--silent", "--include", "-i", "-XGET", "--method=GET"}


def read_only_api(args: list[str]) -> bool:
    """True only for a call that can be nothing but a GET: every flag is one known not to write. Fields, input
    files, headers, another method, combined short flags and GraphQL all count as not a read."""
    i = 0
    while i < len(args):
        arg = args[i]
        if arg in API_VALUE_FLAGS:
            i += 2
            continue
        if arg in ("-X", "--method") and args[i + 1:i + 2] == ["GET"]:
            i += 2
            continue
        if arg == "graphql" or arg.startswith("-") and arg not in API_SWITCHES and arg.split("=")[0] not in API_VALUE_FLAGS:
            return False
        i += 1
    return True


def plain_create(cmd: str) -> bool:
    """One `gh pr create` and nothing else: no `cd`, branch switch, environment prefix or substitution in front of
    it, so the head it opens is the checkout whose evidence was read."""
    parts = split_commands(cmd.replace("\\\n", ""))
    # `'\''` is the shell's apostrophe inside single quotes: dropped so what follows it still reads as quoted
    if len(parts) != 1 or substitutions(parts[0].replace("'\\''", "")):
        return False
    return parts[0].split()[:1] == ["gh"]


def pr_segments(cmd: str, depth: int = 0) -> list[str]:
    """Return the gated gh invocations of a Bash command, anchored at command position.

    Covers `gh pr create|merge`, `gh api` writes to .../pulls or .../pulls/N/merge, and GraphQL create/merge
    mutations, behind `command`/`env`/`time`/`sudo`, env assignments, `-R owner/repo` and an absolute gh path, and
    inside `bash -c` / `sh -c` strings, `eval`, `env -S`, runners (`xargs gh`, `timeout 30 gh`, `nice gh`), quoted
    `$(...)` / backticks and a computed gh name (`$(which gh) pr merge`). Out of scope (defense in depth; CI and
    branch protection are the real gate): script files, interpreter one-liners (`python -c`), aliases."""
    if depth > 6:
        return ["gh (command nesting too deep to analyse)"]
    bodies_dropped = dict.fromkeys((drop_heredocs(cmd), without_first_reading_bodies(cmd)))
    found = list(dict.fromkeys(f"gh pr {m.group(1)} (computed command name)"
                               for text in bodies_dropped for m in DYNAMIC_GH_RE.finditer(text)))
    for seg in split_commands(cmd):
        try:
            toks = shlex.split(seg)
        except ValueError:
            toks = seg.split()  # unbalanced quoting: fall back to whitespace so a gh command is still seen
        args = gh_args(toks)
        if not args:
            for inner in inner_commands(seg, toks):
                found += pr_segments(inner, depth + 1)
            continue
        hits = []
        if args[0] == "pr":
            rest = args[1:]
            while rest and rest[0].startswith("-"):  # `gh pr -R owner/repo create`
                rest = rest[2:] if rest[0] in GH_GLOBAL_FLAGS else rest[1:]
            verb = {"new": "create"}.get(rest[0], rest[0]) if rest else ""
            if verb in ("create", "merge"):
                # short flags bundle (`-fH branch`), so any single-dash cluster holding R or H counts
                elsewhere = any(re.match(r"-[A-Za-z]*[RH]|--(repo|head)($|=)", t) for t in toks)
                hits.append(f"gh pr {verb}" + (" for another head or repository" if verb == "create" and elsewhere else ""))
        elif args[0] == "api":
            method = next((args[k + 1].upper() for k, a in enumerate(args[:-1]) if a in ("-X", "--method")), "")
            method = method or next((a.split("=", 1)[1].upper() for a in args if a.startswith("--method=")), "")
            method = method or next((a[2:].upper() for a in args if re.fullmatch(r"-X[A-Za-z]+", a)), "")
            fields = any(a in ("-f", "-F", "--field", "--raw-field", "--input") or a.startswith(("--field=", "--raw-field=")) for a in args)
            writes = method in ("POST", "PUT", "PATCH") or (not method and fields)
            path = next((a for a in args[1:] if "/pulls" in a and not a.startswith("-")), "")
            if path and writes and PULLS_WRITE_RE.search(path.split("?")[0]):
                hits.append("gh api .../pulls/N/merge" if "/merge" in path else "gh api .../pulls (create)")
            elif "graphql" in args and GRAPHQL_RE.search(seg):
                merges = re.search(r"\b(mergePullRequest|enablePullRequestAutoMerge)\b", seg)
                hits.append("gh api graphql (merge a PR)" if merges else "gh api graphql (create a PR)")
            if not read_only_api(args[1:]):
                hits.append(API_NOT_A_READ)
        found += hits
        for inner in substitutions(seg):  # `gh pr create --body "$(gh pr merge 7)"` runs both
            found += pr_segments(inner, depth + 1)
    return found


VERIFY_MODES = ("pre-pr",)  # full skips dependency audits and the security scan; quick and pre-commit run no tests
FIXES = {
    "verify": "run `python3 .claude/scripts/review_state.py run --mode pre-pr` on the current tree "
              "(`/verify pre-pr`): it executes the selected gates and records the result only when all of them PASS",
    "review": getattr(rs, "REVIEW_FIX", ""),
    "lessons": "run the end-of-PR lessons review (/create-pr Step 2.3 or /ship-check) and record it with "
               "`python3 .claude/scripts/review_state.py stamp write lessons --note \"<N routed | no new lesson>\"`",
    "revision": "check the branch out in a worktree, commit, push, then run the plain `gh` command from there",
}


# A text heuristic, not a sandbox: CI and branch protection remain the real merge gate.
STATE_WRITE_RE = re.compile(r">|\btee\b|\b(cp|mv|rm|ln|install|truncate|dd|sed|perl|python3?|node|ruby|jq|touch|chmod|unlink|rsync)\b"
                            r"|\bfind\b.*\s-(delete|exec)\b|\bgit\s+(checkout|restore|stash|clean)\b")


# The one legitimate writer: a single plain call of the CLI, no chaining, redirection or substitution.
REVIEW_CLI_RE = re.compile(r"^\s*(?:uv\s+run\s+)?python3?\s+(?:\S*/)?\.claude/scripts/review_state\.py(?:\s+[^;&|<>`$()]*)?\s*$")


def _normalise(cmd: str) -> str:
    """Case-fold (APFS is case-insensitive) and collapse `//`, `/./` so path spellings cannot dodge the match."""
    s = cmd.lower()
    s = re.sub(r"/+", "/", s)
    return re.sub(r"/(?:\./)+", "/", s)


HARMLESS_REDIRECT_RE = re.compile(r"(?:\d|&)?>+\s*(?:/dev/null\b|&\d)")
# `cd`, `pushd` or a variable holding the evidence path splits the path from the write: judge the whole command then.
INDIRECT_STATE_RE = re.compile(r"\b(?:cd|pushd)\b|(?<![\w-])[A-Za-z_]\w*=\S*(?:claude-state|\.claude/state)", re.I)


def state_tamper(root: Path, cmd: str) -> bool:
    """A Bash command that would write the kit's own evidence (ledger, stamps) in THIS project by hand.
    Judged per simple command, so reading the evidence next to an unrelated interpreter call is not a write."""
    if REVIEW_CLI_RE.match(cmd):
        return False
    cleaned = HARMLESS_REDIRECT_RE.sub(" ", cmd)
    if INDIRECT_STATE_RE.search(cleaned) or "<<" in cleaned:
        return _writes_state(root, cleaned)
    return any(_writes_state(root, seg) for seg in split_commands(cleaned))


def _writes_state(root: Path, cmd: str) -> bool:
    if not STATE_WRITE_RE.search(cmd):
        return False
    s = _normalise(cmd)
    # both spellings of this root (macOS: /var -> /private/var), so a resolved absolute path still counts as ours
    repo = worktree_of(root)  # the evidence is shared: the main checkout's git folder is ours from inside a lane too
    ours = [root, root.resolve(), *([repo[1].parent] if repo else [])]
    roots = {_normalise(str(r)).rstrip("/") + "/" for r in ours}
    # `cd .claude && ... > state/review/...` names the evidence directory without the `.claude/state` spelling
    if ".claude" in s and re.search(r"(?:^|[\s'\"=(<>,/])state/(?:review|stamps)\b", s):
        return True
    # The evidence lives in <git dir>/claude-state (review_state.state_base); `.claude/state` is the legacy spelling.
    if "next-auto-sessions" in s:
        return True
    for m in re.finditer(r"(\S*?)(?:\.claude/state|claude-state)\b", s):
        prefix = re.split(r"[\s'\"=(<>,]", m.group(1))[-1]  # the path part only: `open(".claude/...` -> ''
        # An absolute path into ANOTHER project is not ours; everything else (relative, ~, $PWD, $VAR, this root) is.
        if prefix.startswith("/") and re.sub(r"\.git/$", "", prefix) not in roots:
            continue
        return True
    return False


PLAN_REVIEWER = "plan-challenger"
AUTO_PROMPT_RE = re.compile(r"^\s*/(?:next|next-issue)(?=\s|$)(?=.*(?<!\S)--auto(?!\S))(?!.*(?<!\S)--cancel(?!\S))", re.S)
PLAN_FIX = ("This is an unattended `/next --auto` session and its plan has not been independently reviewed. Save the plan under "
            "docs/plans/, dispatch the `plan-challenger` agent on it, resolve its blockers, then continue. If the user is no longer "
            "running `/next --auto`, ask them to type `/next --auto --cancel`.")


GIT_VALUE_OPTS = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path", "--config-env"}
GIT_HISTORY_WRITES = {"commit", "push", "merge", "cherry-pick", "rebase", "am", "revert", "commit-tree", "update-ref"}


def git_writes(cmd: str, depth: int = 0) -> bool:
    """True when a simple command creates or publishes commits (global options, wrappers, `xargs`, `-c` shells,
    `$GIT`-style names and one-off aliases seen). A text check: scripts and configured aliases are not."""
    if depth > 6:
        return True
    for seg in split_commands(cmd):
        try:
            toks = shlex.split(seg)
        except ValueError:
            toks = seg.split()
        rest = toks
        while rest and (os.path.basename(rest[0]) in WRAPPERS or ASSIGN_RE.fullmatch(rest[0])):
            rest = rest[1:]
        if rest and os.path.basename(rest[0]) == "xargs":
            at = next((i for i, x in enumerate(rest) if os.path.basename(x) == "git"), None)
            rest = rest[at:] if at is not None else rest
        if rest and (os.path.basename(rest[0]) == "git" or rest[0].startswith("$") and "git" in rest[0].lower() + cmd.lower()):
            args = rest[1:]
            while args and args[0].startswith("-"):
                if args[0] == "-c" and len(args) > 1 and args[1].startswith("alias."):
                    return True
                args = args[2:] if args[0] in GIT_VALUE_OPTS else args[1:]
            if args and args[0] in GIT_HISTORY_WRITES:
                return True
        elif any(git_writes(inner, depth + 1) for inner in inner_commands(seg, toks)):
            return True
    return False


NEXT_PROMPT_RE = re.compile(r"^\s*/(?:next|next-issue)(?=\s|$)")


def on_prompt(root: Path, payload: dict) -> int:
    session = payload.get("session_id", "")
    prompt = payload.get("prompt") or ""
    if not session or not NEXT_PROMPT_RE.search(prompt):
        return 0
    if AUTO_PROMPT_RE.search(prompt):
        rs.mark_auto(root, session, "requested")
    else:  # `/next --auto --cancel`, or a human-in-the-loop `/next`: the session is no longer unattended
        rs.auto_marker(root, session, "requested").unlink(missing_ok=True)
        rs.forget_plans(root, session)
    return 0


MANUAL_PR = ("This is an unattended `/next --auto` session: it opens a pull request only with plain `gh pr create` and fresh "
             "`verify`, review and lessons evidence, and it never runs a merge command itself. The only unattended merge is "
             "`lifecycle.py auto-merge <pr> <sha>`, which refuses unless the target branch sets auto_merge. Do not retry or "
             "reroute: record the missing item, or leave the exact command for a person in the hand-off (`pr_manual`).")


def deny_tool(reason: str) -> int:
    return emit({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": reason}})


def on_edit(root: Path, payload: dict) -> int:
    session = payload.get("session_id", "")
    if not rs.is_auto(root, session):
        return 0
    tool_input = payload.get("tool_input") or {}
    path = (root / (tool_input.get("file_path") or tool_input.get("notebook_path") or "")).resolve()
    folder = next(p for p in (path, *path.parents) if p.is_dir())
    tree = checkout_of(root, folder)
    there = worktree_of(folder)
    top = there[0] if tree and there else root
    tree = tree or root
    try:
        relative = path.relative_to(top.resolve())
    except ValueError:
        return 0  # outside the project (scratch, temp): not implementation
    return 0 if relative.parts[:1] == ("docs",) or not rs.plan_pending(root, session, tree) else deny_tool(PLAN_FIX)


ELSEWHERE = ("--git-dir", "--work-tree", "GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR")  # never resolved here
MOVE_FIX = ("This unattended `/next --auto` command can reach a checkout whose plan has not been reviewed (`cd`, `-C`, "
            "`GIT_DIR`). Run a plain `git commit` from inside the reviewed worktree, or review that other checkout first.")


def moves(cmd: str, depth: int = 0) -> list[str | None]:
    """The folders a command may switch to before or while running git; None for a target that cannot be read."""
    found: list[str | None] = []
    for seg in split_commands(cmd):
        try:
            toks = shlex.split(seg)
        except ValueError:
            toks = seg.split()
        found += [None for t in toks if t.split("=", 1)[0] in ELSEWHERE]
        rest = toks
        while rest and (ASSIGN_RE.fullmatch(rest[0]) or os.path.basename(rest[0]) in WRAPPERS
                        or rest[0] in ("(", "{", "command", "builtin")):
            rest = rest[1:]
        first = os.path.basename(rest[0].lstrip("({")) if rest else ""
        targets: list[str | None] = []
        if first in ("cd", "pushd", "chdir"):
            args = [a.rstrip(")}") for a in rest[1:] if a not in ("--", "-L", "-P")]
            targets = [args[0] if args and args[0] != "-" else None]
        else:  # `-C` moves only as an option of env or make, or of git before its subcommand
            for at, tok in enumerate(toks):
                tool = os.path.basename(tok.lstrip("({"))
                if tool not in ("git", "env", "make"):
                    continue
                args = toks[at + 1:]
                while args and (args[0].startswith("-") or tool == "env" and ASSIGN_RE.fullmatch(args[0])):
                    flag = args[0]
                    if flag in ("-C", "--chdir", "--directory"):
                        targets.append(args[1] if len(args) > 1 else None)
                        args = args[2:]
                        continue
                    if flag.startswith(("--chdir=", "--directory=")) or flag.startswith("-C") and tool != "git":
                        targets.append(flag.split("=", 1)[1] if "=" in flag else flag[2:])
                    args = args[2:] if tool == "git" and flag in GIT_VALUE_OPTS else args[1:]
        found += [None if t is None or not t or t.startswith("~") or set(t) & set("$`*?[") else t for t in targets]
        if depth > 5:
            found.append(None)
        else:
            for inner in inner_commands(seg, toks):
                found += moves(inner, depth + 1)
    return found


def checkout_of(root: Path, folder: Path) -> Path | None:
    """The tree whose plan review covers `folder`: any checkout of this repository, wherever it sits. A throwaway
    `agent-*` copy counts as the project checkout; None for a folder outside the repository."""
    home, there = worktree_of(root), worktree_of(folder)
    if not (home and there and there[1] == home[1]):
        return None
    return root if there[0] == home[0] or there[0].name.startswith("agent-") else there[0]


def commit_blocked(root: Path, payload: dict, cmd: str) -> str:
    """Why the plan gate refuses a history write, or "". The checkout the command starts in needs its review, and so does
    every checkout it moves to; an unreadable target needs them all."""
    session = payload.get("session_id", "")
    if not rs.is_auto(root, session):
        return ""
    cwd = Path(str(payload.get("cwd") or root))
    if rs.plan_pending(root, session, session_tree(root, str(cwd))):
        return PLAN_FIX
    base = cwd
    for target in moves(cmd):
        folders = {f.resolve() for f in (cwd / target, base / target) if f.is_dir()} if target else set()
        if folders:
            trees = {checkout_of(root, f) for f in folders} - {None}
            base = base / target if (base / target).is_dir() else cwd / target
        else:
            trees = {root, *lanes_of(root)}
        if any(rs.plan_pending(root, session, tree) for tree in trees):
            return MOVE_FIX
    return ""


def worktree_of(folder: Path) -> tuple[Path, Path] | None:
    """(top of the checkout holding `folder`, the repository's shared git folder), or None."""
    try:
        done = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--show-toplevel", "--git-common-dir"],
                              cwd=folder, capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(f"enforcement-kit: git could not place {folder} ({type(exc).__name__})", file=sys.stderr)
        return None
    if done.returncode != 0:
        return None
    top, common = done.stdout.split("\n")[:2]
    return Path(top).resolve(), Path(common).resolve()


def session_tree(root: Path, cwd: str) -> Path:
    """The linked worktree of this repository that the caller works in, else the project checkout. `cwd` comes from the
    harness, never from command text. A subagent's own throwaway worktree (`agent-*`) is not a review target."""
    home, there = worktree_of(root), worktree_of(Path(cwd)) if cwd else None
    if not (home and there and there[1] == home[1] and there[0] != home[0]) or there[0].name.startswith("agent-"):
        return root
    return there[0]


def reviews_elsewhere(root: Path, cwd: str) -> bool:
    """True when the caller works in a checkout that `session_tree` does not select (a throwaway worktree or another
    repository): what it reads there is not what the selected branch holds, so its report is no evidence for it."""
    there = worktree_of(Path(cwd)) if cwd else None
    return bool(cwd) and (there is None or there[0] != session_tree(root, cwd).resolve())


class Unbound(Exception):
    """The command cannot be tied to one branch, worktree and revision. `tree` is set once the branch's worktree is
    known."""

    def __init__(self, why: str, tree: Path | None = None):
        super().__init__(why)
        self.tree = tree


# The only flags the gate accepts, as (take a value, take none). Any other word cannot be judged, so it is refused.
GH_PR_FLAGS = {
    "create": ({"-t", "--title", "-b", "--body", "-F", "--body-file", "-B", "--base", "-H", "--head", "-a", "--assignee",
                "-l", "--label", "-m", "--milestone", "-p", "--project", "-r", "--reviewer", "-T", "--template"},
               {"-d", "--draft", "-f", "--fill", "--fill-first", "--fill-verbose", "--no-maintainer-edit"}),
    "merge": ({"-t", "--subject", "-b", "--body", "-F", "--body-file", "-A", "--author-email", "--match-head-commit"},
              {"-m", "--merge", "-r", "--rebase", "-s", "--squash", "-d", "--delete-branch", "--auto", "--admin",
               "--disable-auto"}),
}


def expands(cmd: str) -> bool:
    """True when the shell could rewrite or drop words: an expansion, glob, brace, redirect, comment, escape or second
    line outside single quotes (inside double quotes only `$`, backticks and backslashes still act). `\\'` and `\\"`
    outside quotes are literal quote characters."""
    if re.search(r"[\x00-\x08\x0b-\x1f\x7f]", cmd):
        return True  # a carriage return splits words for this parser but not for the shell
    quote, i = "", 0
    while i < len(cmd):
        ch = cmd[i]
        if quote:
            if ch == quote:
                quote = ""
            elif quote == '"' and ch in "$`\\":
                return True
        elif ch == "\\" and cmd[i + 1:i + 2] in ("'", '"'):
            i += 1
        elif ch in "'\"":
            quote = ch
        elif ch in "$`{\\\n<>*?[" or (ch == "#" and (i == 0 or cmd[i - 1].isspace())):
            return True
        i += 1
    return False


def pr_words(cmd: str) -> tuple[bool, str, str]:
    """(is a merge, the `--head` branch, the PR selector) of one plain `gh pr create` or `gh pr merge`."""
    cmd = cmd.replace("\\\n", "").strip()  # a continued line joins before it is judged
    if not plain_create(cmd) or expands(cmd):
        raise Unbound("run one plain `gh pr create` or `gh pr merge` on its own line: no `cd`, pipe, redirect, comment, "
                      "variable, substitution or heredoc (write values literally; pass the body with --body-file)")
    words = shlex.split(cmd)
    verb = {"new": "create"}.get(words[2], words[2]) if words[1:2] == ["pr"] and len(words) > 2 else ""
    if verb not in GH_PR_FLAGS:
        raise Unbound("write it as `gh pr create ...` or `gh pr merge ...`")
    valued, bare = GH_PR_FLAGS[verb]
    head, selector, rest = "", "", words[3:]
    while rest:
        word = rest.pop(0)
        name, joined, value = word.partition("=") if word.startswith("--") else (word, "", "")
        if name in valued:
            if not joined and not rest:
                raise Unbound(f"`{name}` has no value")
            value = value if joined else rest.pop(0)
            if verb == "create" and name in ("-H", "--head"):
                if head or not value:
                    raise Unbound("name one head branch")
                head = value
        elif word in bare:
            continue
        elif word.startswith("-") or verb == "create" or selector or "://" in word:
            raise Unbound(f"`{word}` is not something the gate can judge: use separate, known flags (no -R/--repo, no "
                          "bundled or attached short flags) and a PR number or branch")
        else:
            selector = word
    return verb == "merge", head, selector


def published_tree(root: Path, folder: Path, cmd: str) -> Path:
    """The worktree whose evidence backs this command: the one holding the branch it publishes or merges, clean and at
    exactly the revision on GitHub. `folder` is where the command runs. Anything else raises Unbound."""
    merge, head, selector = pr_words(cmd)

    def git_out(*args: str, cwd: Path, tree: Path | None = None) -> str:
        try:
            done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, timeout=8)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise Unbound(f"`git {args[0]}` did not answer ({type(exc).__name__})", tree) from None
        if done.returncode != 0:
            raise Unbound(f"`git {args[0]}` failed", tree)
        return done.stdout.strip()

    home, there = worktree_of(root), worktree_of(folder)
    if not (home and there and home[1] == there[1]):
        raise Unbound("the command runs outside this repository")
    wanted = ""
    if merge:
        query = ["gh", "pr", "view", *([selector] if selector else []), "--json", "headRefName,headRefOid,isCrossRepository"]
        try:
            done = subprocess.run(query, cwd=folder, capture_output=True, text=True, timeout=10)
            pr = json.loads(done.stdout) if done.returncode == 0 else None
            branch, wanted = pr["headRefName"], pr["headRefOid"]
        except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired):
            raise Unbound("GitHub did not say which branch and revision this PR is") from None
        if pr.get("isCrossRepository"):
            raise Unbound("a PR from a fork cannot be verified here")
    else:
        branch = head or git_out("rev-parse", "--abbrev-ref", "HEAD", cwd=folder)
    if not branch or branch == "HEAD" or ":" in branch:
        raise Unbound("no single local branch is named")
    blocks = git_out("worktree", "list", "--porcelain", cwd=folder).split("\n\n")
    trees = [b.split("\n")[0].removeprefix("worktree ") for b in blocks if f"branch refs/heads/{branch}" in b.split("\n")]
    if len(trees) != 1 or not Path(trees[0]).is_dir():
        raise Unbound(f"branch {branch} is not checked out in a worktree: check it out, then verify and review there")
    tree = Path(trees[0])
    # the same exemptions as the evidence fingerprint: a person saves the Security Lock after the commit
    if git_out("status", "--porcelain", "--untracked-files=normal", "--", ".", ":(exclude).claude/state",
               ":(exclude)docs/approvals", cwd=tree, tree=tree):
        raise Unbound(f"{tree.name} has uncommitted or untracked files, so its evidence is not for the published revision", tree)
    # `git status` does not show edits to assume-unchanged or skip-worktree files, but the fingerprint reads them
    flagged = [entry[2:] for entry in git_out("ls-files", "-v", "-z", cwd=tree, tree=tree).split("\0")
               if entry[:1].islower() or entry[:1] == "S"]
    for path in flagged:
        if (tree / path).is_file():
            staged = git_out("ls-files", "-s", "--", path, cwd=tree, tree=tree).split()[1:2]
            if [git_out("hash-object", "--", path, cwd=tree, tree=tree)] != staged:
                raise Unbound(f"{path} in {tree.name} was edited but is hidden from git status (assume-unchanged or "
                              "skip-worktree)", tree)
    if not wanted:  # asked of the remote itself: the cached origin/<branch> can be behind it
        wanted = (git_out("ls-remote", "origin", f"refs/heads/{branch}", cwd=tree, tree=tree).split() or [""])[0]
    if not wanted or git_out("rev-parse", "HEAD", cwd=tree, tree=tree) != wanted:
        raise Unbound(f"{branch} in {tree.name} is not at the revision on GitHub: push or pull it first", tree)
    return tree


def opted_in(tree: Path) -> bool:
    """The tree's branch asked for blocking, or git could not say."""
    try:
        return rs.is_enabled(tree)
    except (RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
        print(f"enforcement-kit: opt-in of {tree.name} not readable ({type(exc).__name__}); treated as on", file=sys.stderr)
        return True


def lanes_of(root: Path) -> list[Path]:
    """Every checkout a story can be built in, the main one included: throwaway `agent-*` copies are not lanes."""
    listed = rs.git("worktree", "list", "--porcelain", cwd=root).splitlines()
    trees = [Path(line.removeprefix("worktree ")) for line in listed if line.startswith("worktree ")]
    return [t for t in trees if t.is_dir() and not t.name.startswith("agent-")]


def any_lane_opted_in(root: Path) -> bool:
    """Whether any checked-out branch asked for blocking: used when a command cannot be tied to one branch."""
    try:
        listed = rs.git("worktree", "list", "--porcelain", cwd=root).splitlines()
        trees = [Path(line.removeprefix("worktree ")) for line in listed if line.startswith("worktree ")]
        return any(tree.is_dir() and opted_in(tree) for tree in trees)
    except (RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
        print(f"enforcement-kit: worktrees not readable ({type(exc).__name__}); treated as opted in", file=sys.stderr)
        return True


def on_bash(root: Path, payload: dict, here: Path | None = None) -> int:
    cmd = (payload.get("tool_input") or {}).get("command", "")
    session = payload.get("session_id", "")
    refusal = commit_blocked(root, payload, cmd) if git_writes(cmd) else ""
    if refusal:
        return deny_tool(refusal)
    here = here or root
    enabled = opted_in(root) or opted_in(here) or rs.is_auto(root, session)  # the opt-in is per branch
    if (enabled or any(opted_in(tree) for tree in reviewed_trees(root, payload))) and state_tamper(root, cmd):
        return emit({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                     "permissionDecisionReason": "Enforcement kit: .git/claude-state holds the review evidence; only review_state.py and the "
                                                 "kit's hooks write it. Use `review_state.py` (findings close/dismiss, stamp write, disable)."}})
    hits = pr_segments(cmd)
    if not hits:
        return 0
    unattended = rs.is_auto(root, session)
    if not unattended:
        hits = [h for h in hits if h != API_NOT_A_READ]
        if not hits:
            return 0
    if unattended and (any(h != "gh pr create" for h in hits) or not plain_create(cmd)):  # a merge, or a create spelled through the API
        return deny_tool(MANUAL_PR)
    needs = [("verify", VERIFY_MODES), ("review", ())]
    if unattended or any("merge" in h for h in hits):  # the lessons review is the backstop before the branch context is gone
        needs.append(("lessons", ()))
    missing = []
    try:
        tree, unbound = published_tree(root, Path(str(payload.get("cwd") or root)), cmd), ""
    except Unbound as exc:
        tree, unbound = exc.tree or here, str(exc)
        # with no branch to ask, any checked-out branch's opt-in counts; a known branch answers for itself below
        enabled = enabled or (exc.tree is None and any_lane_opted_in(root))
    except ValueError as exc:  # unbalanced quoting
        tree, unbound = here, str(exc)
        enabled = enabled or any_lane_opted_in(root)
    enabled = enabled or opted_in(tree)  # a branch that opted in is gated from any folder
    for name, modes in needs:
        try:
            status, why = rs.review_check(tree) if name == "review" else rs.stamp_check(tree, name, modes)
        except (RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
            status, why = "UNKNOWN", f"could not be read ({type(exc).__name__})"
        if status != "VALID":
            missing.append((name, status, why if tree == root else f"{why}; in {tree.name}"))
    if unbound:
        missing.append(("revision", "UNBOUND", unbound))
    if not missing:
        return 0
    what = "; ".join(f"`{n}` {'evidence' if n == 'review' else 'stamp'} is {s} ({w})" for n, s, w in missing)
    fix = "; ".join(FIXES[n] for n, _, _ in missing)
    # Only the hook's own environment, set by a human before launch: the agent controls the command text.
    override = os.environ.get("REVIEW_GATE_OVERRIDE", "").strip()
    if unattended:  # no override and no advisory: nobody is watching
        return deny_tool(f"{MANUAL_PR} Missing: {what}. To fix: {fix}.")
    if enabled and len(override) < 10:
        return emit({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                     "permissionDecisionReason": f"Enforcement kit: {hits[0]} needs fresh evidence: {what}. To fix: {fix}. "
                                                 "If that is not possible, stop and report the missing evidence to the user; any exception is theirs to make."}})
    note = f"override: {override}" if enabled else "advisory (not blocking in this session)"
    return emit({"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext":
                 f"Evidence for {hits[0]}: {what}; {note}. Stale or missing evidence is not evidence: say so in the PR, or {fix}."}})


# ── reviewer contract, recording and dispatch gate ────────────────────────────────────────────────
def tree_list(root: Path, payload: dict) -> Path:
    return rs.state_base(root) / "session-trees" / re.sub(r"[^A-Za-z0-9._-]", "_", str(payload.get("session_id") or "none"))


def remember_tree(root: Path, payload: dict) -> None:
    """Which worktrees this session has had reviewed, so Stop still names their open findings after it moves on."""
    listing = tree_list(root, payload)
    listing.parent.mkdir(parents=True, exist_ok=True)
    if not listing.is_file() or str(root) not in listing.read_text(encoding="utf-8").splitlines():
        with listing.open("a", encoding="utf-8") as out:
            out.write(f"{root}\n")


def project_dir(root: Path) -> Path:
    return Path(os.environ.get("CLAUDE_PROJECT_DIR") or root)


def reviewed_trees(root: Path, payload: dict) -> list[Path]:
    listing = tree_list(root, payload)
    seen = listing.read_text(encoding="utf-8").splitlines() if listing.is_file() else []
    trees = [root, project_dir(root), *(Path(p) for p in seen)]
    return list({tree.resolve(): tree for tree in trees if tree.is_dir()}.values())


def pinned_tree(root: Path, payload: dict, here: Path) -> Path:
    """A reviewer's start and report are filed against the worktree it started in, even if it changes folder."""
    agent_id = re.sub(r"[^A-Za-z0-9._-]", "_", str(payload.get("agent_id") or ""))
    if not agent_id:
        return here
    pin = rs.state_base(root) / "agent-trees" / agent_id
    if payload.get("hook_event_name") == "SubagentStart":
        if is_reviewer(here, str(payload.get("agent_type") or "")):
            pin.parent.mkdir(parents=True, exist_ok=True)
            pin.write_text(str(here), encoding="utf-8")
        return here
    saved = pin.read_text(encoding="utf-8") if pin.is_file() else ""
    return Path(saved) if saved and Path(saved).is_dir() else here


def on_subagent_start(root: Path, payload: dict) -> int:
    agent = payload.get("agent_type", "")
    if agent == PLAN_REVIEWER and payload.get("agent_id") and rs.is_auto(project_dir(root), payload.get("session_id", "")):
        started = plan_start(root, payload["agent_id"])
        started.parent.mkdir(parents=True, exist_ok=True)
        started.write_text(rs.plan_kind(project_dir(root), root), encoding="utf-8")
    if agent != PLAN_REVIEWER and is_reviewer(root, agent):
        remember_tree(root, payload)
        if payload.get("agent_id"):
            try:  # a reviewer reading another checkout binds no evidence; its findings are still filed
                elsewhere = reviews_elsewhere(project_dir(root), str(payload.get("cwd") or ""))
                tree = "" if elsewhere else rs.fingerprint(root)
            except (RuntimeError, OSError, rs.subprocess.TimeoutExpired):
                tree = ""
            with rs.ledger(root, write=True) as data:
                data.setdefault("starts", {})[payload["agent_id"]] = tree
        return emit({"hookSpecificOutput": {"hookEventName": "SubagentStart", "additionalContext": rs.CONTRACT}})
    return 0


def reviewed_tree(data: dict, agent_id: str, now: str) -> str:
    """The tree a report is evidence for: only when the reviewer started and finished on the same one. A file
    edited while it ran, or a start that was not seen, leaves the report unbound and the review is run again."""
    return now if now and data.get("starts", {}).get(agent_id) == now else ""


def on_handback(root: Path, payload: dict) -> int:
    """A subagent may deliver its report through the SubagentHandback tool; SubagentStop then has no final message.
    Record it from the tool input. A report without contract lines is left for SubagentStop to send back."""
    if payload.get("tool_name") != "SubagentHandback":
        return 0
    agent, agent_id = payload.get("agent_type", ""), payload.get("agent_id", "")
    text = str((payload.get("tool_input") or {}).get("message") or "")
    if agent == PLAN_REVIEWER:
        if payload.get("session_id") and text.strip():
            mark_planned(root, payload["session_id"], agent_id)
        return 0
    if not (agent_id and is_reviewer(root, agent)):
        return 0
    try:
        tree = rs.fingerprint(root)
    except (RuntimeError, OSError, rs.subprocess.TimeoutExpired) as exc:
        return emit({"systemMessage": f"enforcement-kit: {agent} report recorded without a tree fingerprint ({type(exc).__name__}); re-run the reviewer."})
    with rs.ledger(root, write=True) as data:
        rs.record_report(data, agent, agent_id, text, reviewed_tree(data, agent_id, tree))
    return 0


def plan_start(tree: Path, agent_id: str) -> Path:
    return rs.state_base(project_dir(tree)) / "plan-starts" / re.sub(r"[^A-Za-z0-9._-]", "_", agent_id or "none")


def mark_planned(tree: Path, session: str, agent_id: str) -> None:
    """Record a plan review for the checkout the reviewer was started in, if it is still on the same branch."""
    project = project_dir(tree)
    kind = rs.plan_kind(project, tree)
    started = plan_start(tree, agent_id)
    if kind and (not started.is_file() or started.read_text(encoding="utf-8") == kind):
        rs.mark_auto(project, session, kind, agent_id)


def on_subagent_stop(root: Path, payload: dict) -> int:
    agent, agent_id = payload.get("agent_type", ""), payload.get("agent_id", "")
    if agent == PLAN_REVIEWER:  # a plan review is not code-review evidence: it never enters the findings ledger
        session = payload.get("session_id", "")
        if session and (payload.get("last_assistant_message") or "").strip():
            mark_planned(root, session, agent_id)
        return 0
    if not is_reviewer(root, agent):
        return 0
    text = payload.get("last_assistant_message") or ""
    try:
        tree = rs.fingerprint(root)  # the tree this reviewer saw: the only thing review_check() accepts as current
    except (RuntimeError, OSError, rs.subprocess.TimeoutExpired):
        tree = ""
    with rs.ledger(root, write=True) as data:
        tree = reviewed_tree(data, agent_id, tree)
        status, n = rs.record_report(data, agent, agent_id, text, tree)
        if status == "missing" and payload.get("stop_hook_active"):
            rs.add_finding(data, agent, "MEDIUM", "reviewer report had no FINDING contract lines; triage it by hand", "-", agent_id)
            data["reports"][agent_id or f"anon-{len(data['reports']) + 1}"] = {"reviewer": agent, "at": rs.time.time(), "count": 0, "tree": tree}
    if status == "missing" and not payload.get("stop_hook_active"):
        return emit({"decision": "block", "reason": rs.CONTRACT + " Add those lines now; nothing else needs to change."})
    return 0


def on_agent(root: Path, payload: dict) -> int:
    tool_input = payload.get("tool_input") or {}
    target = tool_input.get("subagent_type", "")
    # Subagents first: with Agent Teams on, a `name` without `isolation` or a fork starts a teammate (Claude Code docs)
    if (os.environ.get("CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS") == "1" and tool_input.get("name")
            and not tool_input.get("isolation") and target != "fork"):
        if is_reviewer(root, target):
            return deny_tool(f"Dispatch {target} without `name`: with Agent Teams on, a named agent is a teammate, so it "
                             "has no isolation and its review may not be recorded.")
        if not str(tool_input.get("description") or "").lower().startswith("team:"):  # a teammate only on purpose
            return deny_tool("Subagents first: with Agent Teams on, this `name` would start a teammate (much higher token "
                             "cost, no worktree of its own). Drop `name` for a subagent. Only if the workers must talk to "
                             "each other or share a task list, tell the user why and start `description` with `team:`.")
        return 0
    # Inside a lane: its findings and the project checkout's. From the project checkout: every branch this session has
    # reviewed. So lanes are reviewed independently of each other, and leaving a lane does not drop what it owes.
    home = project_dir(root)
    trees = reviewed_trees(root, payload) if root.resolve() == home.resolve() else list(dict.fromkeys([root, home]))
    trees = [tree for tree in trees if rs.is_enabled(tree)]
    if not (trees and is_reviewer(root, target)):
        return 0
    owned, first_round = [], True
    for tree in trees:
        with rs.ledger(tree) as data:  # same rule as Stop: from round 3 MEDIUM/LOW no longer hold up a re-review
            where = "" if tree.resolve() == home.resolve() else f" in {tree.name}"  # ids restart on every branch
            owned += [(f, where) for f in rs.blocking(data) if f["reviewer"] == target]
            first_round = first_round and (tree != root or not data["reports"])
    if not owned:
        return first_review_notice(root, target) if first_round else 0
    ids = ", ".join(f"{f['id']} ({f['severity']}, {f['state']}){where}" for f, where in owned[:8])
    return emit({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                 "permissionDecisionReason": f"Enforcement kit: {target} still owns open findings {ids}. Fix each and close it with evidence "
                                             "(`review_state.py findings close ID --class CONTROL|MECHANISM|STATIC|NOCONTROL --evidence ...`), "
                                             "record a failed fix (`findings fail ID --note ...`) or dismiss it with a reason; then re-dispatch for verification. "
                                             "A finding marked `in <worktree>` is closed from inside that worktree."}})


def first_review_notice(root: Path, target: str) -> int:
    """First review round on a tree no verify run backs: say so once per tree state (never blocks)."""
    if rs.stamp_check(root, "verify")[0] == "VALID":  # any mode: quick is enough before a review round
        return 0
    marker = rs.state_dir(root) / f"review-noticed-{rs.fingerprint(root)[:16]}"
    if marker.is_file():
        return 0
    marker.parent.mkdir(parents=True, exist_ok=True)
    for old in marker.parent.glob("review-noticed-*"):
        old.unlink(missing_ok=True)
    marker.write_text("noticed\n")
    return emit({"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext":
                 f"Enforcement kit: first review round ({target}) on a tree with no recorded verify run. Run /verify (quick at least) "
                 "and record its stamp first, so the review round is spent on design and logic, not compile or lint errors. Not blocking."}})


SCOPE_THRESHOLDS = (15, 25)  # first-principles.md commit discipline: more than 15 files = split first


def scope_notice(root: Path, files: list[str]) -> str:
    """One notice each time the branch's changed-file count first exceeds a threshold."""
    crossed = [n for n in SCOPE_THRESHOLDS if len(files) > n]
    marker = rs.state_dir(root) / "scope-noticed.txt"
    if not crossed:
        marker.unlink(missing_ok=True)  # back under the limit: a later crossing is reported again
        return ""
    try:
        last = int(marker.read_text().strip()) if marker.is_file() else 0
    except ValueError:
        last = 0
    if crossed[-1] <= last:
        return ""
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(f"{crossed[-1]}\n")
    return (f"Scope check: {len(files)} files changed on this branch (more than {crossed[-1]}). first-principles.md caps a commit at 15 "
            "files with no unrelated files: confirm every file traces to the request, then plan commits of at most 15.")


# ── Stop: open findings + UI evidence ─────────────────────────────────────────────────────────────
def changed_files(root: Path) -> list[str]:
    files: set[str] = set()
    for base in ("origin/HEAD", "origin/develop", "origin/main", "develop", "main"):
        try:
            mb = rs.git("merge-base", "HEAD", base, cwd=root)
            files |= set(rs.git("diff", "--name-only", "--relative", f"{mb}...HEAD", cwd=root).splitlines())
            break
        except (RuntimeError, OSError, subprocess.TimeoutExpired):
            continue
    for args in (("diff", "--name-only", "--relative", "HEAD"), ("ls-files", "--others", "--exclude-standard")):
        try:
            files |= set(rs.git(*args, cwd=root).splitlines())
        except (RuntimeError, OSError, subprocess.TimeoutExpired):
            pass
    return sorted(f for f in files if f)


def ui_targets(root: Path, files: list[str]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {"ui-web": [], "ui-mobile": []}
    for f in files:
        if SKIP_RE.search(f):
            continue
        if WEB_RE.search(f):
            out["ui-web"].append(f)
        elif f.endswith(".dart") and "/lib/" in f"/{f}":
            pkg = f"/{f}".split("/lib/")[0].lstrip("/")
            if (root / pkg / "pubspec.yaml").is_file():
                out["ui-mobile"].append(f)
    return {k: v for k, v in out.items() if v}


def ui_reminder(root: Path, files: list[str]) -> tuple[str, str]:
    """Return (message, marker path) when UI changed without a VALID stamp and this tree was not reminded yet."""
    targets = ui_targets(root, files)
    stale = {k: v for k, v in targets.items() if rs.stamp_check(root, k)[0] != "VALID"}
    if not stale:
        return "", ""
    marker = rs.state_dir(root) / f"ui-reminded-{rs.fingerprint(root)[:16]}"
    if marker.is_file():
        return "", ""
    for old in marker.parent.glob("ui-reminded-*"):  # only the current tree state needs a marker
        old.unlink(missing_ok=True)
    tool = {"ui-web": "web: Playwright CLI or @playwright/test", "ui-mobile": "Flutter Android/iOS: Maestro"}
    parts = [f"{k} ({len(v)} file(s), e.g. {v[0]}; {tool[k]})" for k, v in stale.items()]
    msg = ("UI code changed with no executed test evidence for the current tree: " + "; ".join(parts) +
           ". Run it and record `python3 .claude/scripts/review_state.py stamp write <ui-web|ui-mobile> --note \"<command, counts>\"`, "
           "or report the check as NOT RUN or BLOCKED with the reason (.claude/rules/testing-tool-selection.md). Never a browser for the mobile app.")
    return msg, str(marker)


def on_stop(root: Path, payload: dict) -> int:
    active = bool(payload.get("stop_hook_active"))
    enabled = rs.is_enabled(root)
    reasons: list[str] = []
    notices: list[str] = []
    for tree in reviewed_trees(root, payload):
        if not (rs.is_enabled(tree) and (rs.state_dir(tree) / "ledger.json").is_file()):
            continue
        where = "" if tree.resolve() == project_dir(root).resolve() else f"in {tree.name} "
        with rs.ledger(tree) as data:
            rows = rs.blocking(data)
            rnd = rs.review_round(data)
        seen = rs.state_dir(tree) / "stop-blocked.txt"  # block once per set of blocking findings, not every turn
        ids = ",".join(sorted(f["id"] + f["state"] for f in rows))
        already = seen.is_file() and seen.read_text() == ids
        if rows and not already:
            seen.write_text(ids)
        if rows and already:
            notices.append(f"{len(rows)} finding(s) {where}still block (unchanged since the last stop): `review_state.py findings list`.")
        elif rows:
            listing = "; ".join(f"{f['id']} {f['severity']} {f['reviewer']}: {f['summary'][:80]}" for f in rows[:6])
            reasons.append(f"{len(rows)} finding(s) {where}still block (review round {rnd}): {listing}. Close each with evidence, "
                           "record a failed fix, or dismiss with a reason (`python3 .claude/scripts/review_state.py findings list`).")
    try:
        files = changed_files(root)
        ui_msg, marker = ui_reminder(root, files)
        scope_msg = scope_notice(root, files)
    except (RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
        ui_msg, marker, scope_msg = "", "", f"enforcement-kit: changed files not checked ({type(exc).__name__}); UI-evidence and scope notices skipped."
    if scope_msg:
        notices.append(scope_msg)
    if marker:
        Path(marker).parent.mkdir(parents=True, exist_ok=True)
        Path(marker).write_text("reminded\n")
    if ui_msg and enabled:
        reasons.append(ui_msg)
    if reasons and not active:  # carry the notices too: their markers are already written
        return emit({"decision": "block", "reason": "Enforcement kit: " + " ".join(reasons + notices)})
    if reasons:  # second stop in a row: never loop, surface it to the user instead
        return emit({"systemMessage": "Enforcement kit (not blocking again): " + " ".join(reasons)})
    if ui_msg or notices:
        return emit({"systemMessage": " ".join(notices + ([ui_msg] if ui_msg else []))})
    return 0


def unattended_write_blocked(root: Path, payload: dict, bash_cmd: str | None) -> bool:
    """Failure paths only: a source edit or history command in a `/next --auto` session whose plan has no review.
    Reads the markers without review_state.py, which may be the thing that is broken."""
    if payload.get("hook_event_name") != "PreToolUse":
        return False
    if bash_cmd is not None:
        if not git_writes(bash_cmd):
            return False
    elif payload.get("tool_name") not in ("Write", "Edit", "NotebookEdit") or "/docs/" in str(payload.get("tool_input")):
        return False
    session = re.sub(r"[^A-Za-z0-9._-]", "_", str(payload.get("session_id") or ""))
    if not session:
        return False
    try:
        out = subprocess.run(["git", "rev-parse", "--git-common-dir"], cwd=root, capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(f"enforcement-kit: cannot locate the plan-gate markers ({type(exc).__name__})", file=sys.stderr)
        return True
    marks = root / out.stdout.strip() / "claude-state" / "next-auto-sessions"
    return out.returncode == 0 and (marks / f"{session}.requested").is_file() and not (marks / f"{session}.planned").is_file()


def main() -> int:
    raw = sys.stdin.read()
    try:
        payload = json.loads(raw)
        if not isinstance(payload, dict) or not payload.get("hook_event_name"):
            raise ValueError("no hook_event_name")
        bash_cmd = payload["tool_input"]["command"] if payload.get("tool_name") == "Bash" else None
        if bash_cmd is not None and not isinstance(bash_cmd, str):
            raise ValueError("command is not a string")
    except (ValueError, KeyError, TypeError):
        if re.search(r'"hook_event_name"\s*:\s*"(Stop|SubagentStart|SubagentStop|UserPromptSubmit|PostToolUse)"', raw):
            return emit({"systemMessage": "enforcement-kit: unreadable hook payload; review gates were NOT checked."})
        print("BLOCKED: enforcement-kit cannot read the hook payload; the PR/merge gate fails closed.", file=sys.stderr)
        return 2
    root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or payload.get("cwd") or os.getcwd())
    if payload["hook_event_name"] == "UserPromptSubmit" and not NEXT_PROMPT_RE.search(str(payload.get("prompt") or "")):
        return 0
    if bash_cmd is not None and not pr_segments(bash_cmd) and not git_writes(bash_cmd) and not re.search(r"\.claude|claude-state|next-auto-sessions", bash_cmd.lower()):
        return 0  # the common case costs no git call
    if rs is None:
        if unattended_write_blocked(root, payload, bash_cmd):
            print("BLOCKED: enforcement-kit cannot load review_state.py, so the unattended plan gate stays closed.", file=sys.stderr)
            return 2
        gated = bash_cmd is not None and (pr_segments(bash_cmd) or "claude-state" in bash_cmd.lower() or ".claude/state" in bash_cmd.lower())
        if payload["hook_event_name"] == "PreToolUse" and gated:
            print("BLOCKED: enforcement-kit cannot load .claude/scripts/review_state.py; restore it, then retry.", file=sys.stderr)
            return 2
        if bash_cmd is not None:
            return 0
        return emit({"systemMessage": "enforcement-kit: .claude/scripts/review_state.py is missing or broken; review gates were NOT checked."})
    try:
        rs.git("rev-parse", "--git-dir", cwd=root)
    except (RuntimeError, OSError):
        return 0  # not a git work tree: nothing to fingerprint or diff
    except subprocess.TimeoutExpired:  # loud, never a silent skip
        if payload["hook_event_name"] == "PreToolUse" and bash_cmd is not None and pr_segments(bash_cmd):
            print("BLOCKED: enforcement-kit: git did not answer in time, so the PR/merge evidence is unchecked. Retry.", file=sys.stderr)
            return 2
        return emit({"systemMessage": "enforcement-kit: git did not answer in time; review/PR gates were NOT checked for this call."})
    event = payload.get("hook_event_name", "")
    try:
        if event == "PreToolUse":
            tool = payload.get("tool_name", "")
            if tool in ("Write", "Edit", "NotebookEdit"):
                return on_edit(root, payload)
            if tool == "Bash":
                return on_bash(root, payload, session_tree(root, str(payload.get("cwd") or "")))
            return on_agent(session_tree(root, str(payload.get("cwd") or "")), payload) if tool in ("Agent", "Task") else 0
        handler = {"SubagentStart": on_subagent_start, "SubagentStop": on_subagent_stop, "Stop": on_stop,
                   "UserPromptSubmit": on_prompt, "PostToolUse": on_handback}.get(event)
        if event == "UserPromptSubmit":
            return on_prompt(root, payload)
        if not handler:
            return 0
        here = session_tree(root, str(payload.get("cwd") or ""))
        return handler(pinned_tree(root, payload, here), payload)
    except Exception as exc:  # noqa: BLE001 - a hook must not crash the session; report it instead of failing silently
        if unattended_write_blocked(root, payload, bash_cmd):
            return deny_tool(f"Enforcement kit failed ({type(exc).__name__}: {exc}), so the unattended plan gate stays closed.")
        gated = bash_cmd is not None and (pr_segments(bash_cmd) or ".claude/state" in _normalise(bash_cmd) or "claude-state" in _normalise(bash_cmd))
        try:
            enabled = rs.is_enabled(root) or rs.is_auto(root, payload.get("session_id", ""))
        except Exception:  # noqa: BLE001 - cannot tell: treat as enabled (fail closed)
            enabled = True
        if event == "PreToolUse" and gated and enabled:  # fail CLOSED: an error must never wave a PR/merge through
            return emit({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                         "permissionDecisionReason": f"Enforcement kit could not check the PR/review evidence "
                                                     f"({type(exc).__name__}: {exc}); fix the cause, then retry."}})
        return emit({"systemMessage": f"enforcement-kit hook error on {event}: {type(exc).__name__}: {exc}"})


# ── selftest ──────────────────────────────────────────────────────────────────────────────────────
def selftest() -> int:
    import shutil
    import tempfile
    fails = 0

    fake = tempfile.TemporaryDirectory()  # stands in for GitHub: `gh pr view` answers with the caller's checkout
    (Path(fake.name) / "gh").write_text(
        '#!/bin/sh\n[ -n "$FAKE_GH_FAILS" ] && exit 1\nprintf \'{"headRefName":"%s","headRefOid":"%s","isCrossRepository":false}\' '
        '"${FAKE_PR_BRANCH:-$(git rev-parse --abbrev-ref HEAD)}" "${FAKE_PR_OID:-$(git rev-parse HEAD)}"\n')
    (Path(fake.name) / "gh").chmod(0o755)

    def run(root: Path, payload: dict, env: dict | None = None) -> tuple[int, dict]:
        e = {**os.environ, "CLAUDE_PROJECT_DIR": str(root), "PATH": f"{fake.name}{os.pathsep}{os.environ['PATH']}", **(env or {})}
        if "REVIEW_GATE_OVERRIDE" not in (env or {}):
            e.pop("REVIEW_GATE_OVERRIDE", None)  # the caller's own override must not leak into the controls
        e.pop("CLAUDE_ENFORCEMENT_KIT", None) if not (env and "CLAUDE_ENFORCEMENT_KIT" in env) else None
        p = subprocess.run([sys.executable, __file__], input=json.dumps(payload), capture_output=True, text=True, env=e, timeout=60)
        try:
            return p.returncode, json.loads(p.stdout) if p.stdout.strip() else {}
        except ValueError:
            return p.returncode, {"raw": p.stdout + p.stderr}

    def ok(cond: bool, label: str, got=None) -> None:
        nonlocal fails
        print(f"  {'ok  ' if cond else 'FAIL'} {label}" + ("" if cond else f" -> {got}"))
        fails += 0 if cond else 1

    def deny(out: dict) -> bool:
        return out.get("hookSpecificOutput", {}).get("permissionDecision") == "deny"

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        g = lambda *a: rs.git(*a, cwd=root)  # noqa: E731
        g("init", "-q"); g("config", "user.email", "t@example.invalid"); g("config", "user.name", "t")
        (root / ".gitignore").write_text(".claude/state/\n")
        agents = root / ".claude" / "agents"; agents.mkdir(parents=True)
        (agents / "x-reviewer.md").write_text("---\nname: x-reviewer\ndisallowedTools: Write, Edit\n---\nbody\n")
        (agents / "builder.md").write_text("---\nname: builder\ntools: Read, Write, Edit\n---\nbody\n")
        (root / "README.md").write_text("x\n"); g("add", "-A"); g("commit", "-qm", "init")
        bare = Path(fake.name) / "origin.git"
        g("init", "-q", "--bare", str(bare)); g("remote", "add", "origin", str(bare)); g("push", "-q", "origin", "HEAD")
        bash =lambda c: {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": c}}  # noqa: E731

        # kit OFF
        rc, out = run(root, {"hook_event_name": "SubagentStart", "agent_type": "x-reviewer", "agent_id": "s0"})
        ok("FINDING:" in json.dumps(out), "kit off: reviewers still get the contract, so evidence is recorded", out)
        auto = {"session_id": "auto-1"}
        edit = {"hook_event_name": "PreToolUse", "tool_name": "Write", "tool_input": {"file_path": str(root / "src.ts")}, **auto}
        for prompt in ["/next --autoresearch", "please run /next --auto", "/next --auto --cancel", "/nextx --auto"]:
            run(root, {"hook_event_name": "UserPromptSubmit", "prompt": prompt, **auto})
        rc, out = run(root, edit)
        ok(out == {}, "negative: near-miss prompts do not mark the session unattended", out)
        run(root, {"hook_event_name": "UserPromptSubmit", "prompt": "/next --auto #1", **auto})
        closed = {"hook_event_name": "PreToolUse", **edit, **auto}
        ok(unattended_write_blocked(root, closed, None), "positive: failure path keeps the plan gate closed for edits", closed)
        ok(unattended_write_blocked(root, closed, "git commit -m x"), "positive: failure path keeps it closed for commits", closed)
        ok(not unattended_write_blocked(root, closed, "ls -la"), "negative: failure path leaves reads alone", closed)
        ok(not unattended_write_blocked(root, {**closed, "session_id": "someone-else"}, None), "negative: attended sessions are untouched", closed)
        run(root, {"hook_event_name": "UserPromptSubmit", "prompt": "/next --auto --cancel", **auto})
        rc, out = run(root, edit)
        ok(out == {}, "negative: cancelling the run releases the session", out)
        run(root, {"hook_event_name": "UserPromptSubmit", "prompt": "/next --auto #1", **auto})
        run(root, {"hook_event_name": "UserPromptSubmit", "prompt": "approve and open the pull request", **auto})
        rc, out = run(root, edit)
        ok(deny(out) and "plan-challenger" in json.dumps(out), "positive: unattended source edit before a plan review is denied", out)
        rc, out = run(root, {**edit, "tool_input": {"file_path": str(root / "docs" / "plans" / "p.md")}})
        ok(out == {}, "negative: the plan itself can be written", out)
        rc, out = run(root, {**edit, "session_id": "other"})
        ok(out == {}, "negative: another session is not affected", out)
        for shape in ["git commit -m x", "git -C . push origin feature/x", "git add -A && git commit -qm x", "bash -c 'git push'",
                      "git --git-dir .git commit -m x", "git --work-tree . push", "git -c alias.ci=commit ci", "git merge other",
                      "git cherry-pick abc", "git commit-tree HEAD^{tree} -m x", "git update-ref refs/heads/x abc", "echo m | xargs git commit -m",
                      "G=git; $G commit -m x", "/usr/bin/env git commit -m x", "cd .git && touch cl*/next-auto-sessions/auto-1.planned"]:
            rc, out = run(root, {**bash(shape), **auto})
            ok(deny(out), f"positive: no commit or push before a plan review: {shape!r}", out)
        for shape in ["git status", "echo git commit", "git log --grep push"]:
            rc, out = run(root, {**bash(shape), **auto})
            ok(not deny(out), f"negative: read-only git is free: {shape!r}", out)
        run(root, {"hook_event_name": "SubagentStop", "agent_type": "plan-challenger", "agent_id": "p0", "last_assistant_message": "", **auto})
        rc, out = run(root, edit)
        ok(deny(out), "positive: a plan reviewer that delivered nothing does not open the gate", out)
        for shape in ["S=.claude/x.py; python3 $S --selftest | tail -3; ls .git/claude-state/next-auto 2>/dev/null",
                      "python3 .claude/scripts/review_state.py findings list; cat .git/claude-state/x 2>&1", "ls .git/claude-state >/dev/null"]:
            rc, out = run(root, {**bash(shape), **auto})
            ok(not deny(out), f"negative: reading the evidence is not tampering: {shape[:44]!r}", out)
        for shape in ["touch .git/claude-state/next-auto-sessions/auto-1.planned", "echo x > .git/claude-state/next-auto-sessions/auto-1.planned"]:
            rc, out = run(root, {**bash(shape), **auto})
            ok(deny(out), f"positive: writing the plan marker by hand is denied: {shape[:44]!r}", out)
        run(root, {"hook_event_name": "PostToolUse", "tool_name": "SubagentHandback", "agent_type": "plan-challenger", "agent_id": "p1",
                   "tool_input": {"message": "Plan is solid."}, **auto})
        rc, out = run(root, edit)
        ok(out == {}, "negative: after the plan review the session edits freely", out)
        rc, out = run(root, {**bash("git commit -m x"), **auto})
        ok(out == {}, "negative: and commits", out)
        rc, out = run(root, {**bash("gh pr create --fill"), **auto})
        ok(deny(out) and "lifecycle.py auto-merge" in json.dumps(out), "positive: an unattended PR without evidence is denied", out)
        with rs.ledger(root) as data:
            ok(not data["reports"], "negative: a plan review is not code-review evidence", data)
        run(root, {"hook_event_name": "SubagentStart", "agent_type": "x-reviewer", "agent_id": "h1"})
        seen = {"starts": {"a": "tree1"}}
        ok(reviewed_tree(seen, "a", "tree1") == "tree1" and not reviewed_tree(seen, "a", "tree2")
           and not reviewed_tree(seen, "unseen", "tree1"), "positive: a tree that changed during the review, or an unseen start, binds no evidence")
        hand = {"hook_event_name": "PostToolUse", "tool_name": "SubagentHandback", "agent_type": "x-reviewer", "agent_id": "h1",
                "tool_input": {"message": "Report.\nFINDINGS: none"}}
        run(root, hand)
        ok(rs.review_check(root)[0] == "VALID", "positive: a report delivered by SubagentHandback is review evidence", rs.review_check(root))
        rc, out = run(root, {"hook_event_name": "SubagentStop", "agent_type": "x-reviewer", "agent_id": "h1", "last_assistant_message": ""})
        ok(out == {}, "negative: the later SubagentStop with no message is not sent back", out)
        rc, out = run(root, {**bash("gh pr create --fill"), **auto})
        ok(deny(out) and "lessons" in json.dumps(out), "positive: review alone does not open the PR unattended", out)
        rs.stamp_write(root, "verify", "tests 3 passed", mode="pre-pr", extra=rs.GATES_RAN)
        rs.stamp_write(root, "lessons", "no new lesson")
        rc, out = run(root, {**bash("gh pr create --fill"), **auto})
        ok(out == {}, "negative: verify, review and lessons VALID -> the unattended session opens the PR", out)
        for shape in ["gh pr merge 7 --squash", "gh api -X PUT repos/o/r/pulls/7/merge", "gh api repos/o/r/pulls -f title=x",
                      "$GH pr create --fill", "gh pr create --fill && gh pr merge 7", "gh pr -R o/r merge 7",
                      "gh pr create --head other --fill", "gh pr -R o/r create --fill", "gh pr new -H other",
                      "gh api -X PATCH repos/o/r/git/refs/heads/develop -f sha=abc", "gh api repos/o/r/merges -f base=develop -f head=x",
                      "gh api repos/o/r/merges -fbase=develop -fhead=x", "gh api -X=PUT repos/o/r/pulls/7/merge",
                      "gh api -iXPUT repos/o/r/pulls/7/merge", "gh -Ro/r pr merge 7", "gh api repos/o/r/merges --input=b.json",
                      "gh api -X PUT repos/o/r/contents/a.txt -f branch=develop", "gh api graphql -F query=@q.graphql",
                      "$GH pr new", "git switch other && gh pr create --fill", "cd ../other && gh pr create --fill",
                      "GH_REPO=o/r gh pr create --fill"]:
            rc, out = run(root, {**bash(shape), **auto})
            ok(deny(out), f"positive: unattended merge or indirect create denied even with evidence: {shape!r}", out)
        for shape in ["gh api user --jq .login", "gh api repos/o/r/issues/7 --jq .author_association",
                      "INVOKER=$(gh api user --jq .login 2>/dev/null)", "gh pr create \\\n  --base develop --title 't; x' --body-file b.md"]:
            rc, out = run(root, {**bash(shape), **auto})
            ok(not deny(out), f"negative: an unattended read or plain create still works: {shape!r}", out)
        for kind in ("verify", "lessons"):
            (rs.state_dir(root) / "stamps" / f"{kind}.json").unlink()
        (rs.state_dir(root) / "ledger.json").unlink()
        rc, out = run(root, bash("gh pr create --fill"))
        ok(not deny(out) and "MISSING" in json.dumps(out), "kit off: gh pr create with no stamp -> advisory, not a deny", out)
        rc, out = run(root, bash('echo "gh pr create" && git status'))
        ok(out == {}, "negative: 'gh pr create' inside an argument is not at command position", out)
        heredoc = "python3 - <<'PY'\nprint(1)\ngh pr create \\\n  --fill\nPY\ngit status"
        rc, out = run(root, bash(heredoc))
        ok(out == {}, "negative: 'gh pr create' inside a heredoc body is not a command", out)
        rc, out = run(root, bash('git commit -m "notes\ngh pr merge 7"'))
        ok(out == {}, "negative: 'gh pr merge' inside a multi-line quoted argument is not a command", out)
        rc, out = run(root, bash("cd sub\ngh pr create --fill"))
        ok("MISSING" in json.dumps(out), "positive: a command on its own line after a newline is still seen", out)
        for shape in ['gh pr create --title t --body "line1\nline2; a | b && c"',
                      "cd x && gh pr create --title 'a; b'",
                      'gh pr create --body "$(cat <<\'EOF\'\nbody; with | ops\nEOF\n)"',
                      "gh -R o/r pr create --fill", "command gh pr merge 7", "/usr/local/bin/gh pr merge 7",
                      "FOO=1 env gh pr create", "gh api graphql -f query='mutation{mergePullRequest(input:{}){clientMutationId}}'",
                      "gh api --method=POST repos/o/r/pulls -f title=t",
                      # wrappers that run a command for us (G9)
                      "bash -c 'gh pr merge 3'", 'sh -c "gh pr create --fill"', "bash -lc 'gh pr merge 3'", "zsh -ec 'gh pr merge 3'",
                      "eval gh pr merge 3", "eval 'gh pr create --fill'", "echo 3 | xargs gh pr merge", "xargs -I {} gh pr merge {} < ids",
                      "timeout 30 gh pr merge 3", "nice -n 5 gh pr create --fill", "sudo -u ci gh pr merge 3", "env -S 'gh pr merge 3'",
                      'echo "$(gh pr merge 3)"', "x=`gh pr merge 3`", "$(which gh) pr merge 3", "$GH pr create --fill",
                      "bash -c \"eval 'gh pr merge 3'\"", "f(){ gh pr merge 3; }; f", "ls && bash -c 'cd x && gh pr merge 3'"]:
            rc, out = run(root, bash(shape))
            ok("MISSING" in json.dumps(out), f"positive: gated shape seen: {shape[:48]!r}", out)
        for shape in ["gh api -X POST repos/o/r/pulls/7/comments -f body=hi", "gh pr view 7", "git log --grep 'gh pr create'",
                      "bash -c 'gh pr view 3'", "echo 'bash -c \"gh pr merge 3\"'", "xargs echo gh pr merge", "bash deploy.sh gh pr merge",
                      'git commit -m "$(cat msg.txt)"', "echo '$(gh pr merge 3)'", 'git commit -m "run $GH pr merge later"',
                      "cat <<'EOF'\n$GH pr merge 3\nEOF", "eval echo done"]:
            rc, out = run(root, bash(shape))
            ok(out == {}, f"negative: not a create/merge: {shape[:48]!r}", out)

        for shape in ("gh pr create -fH other", "gh pr create -fR o/r"):
            ok(pr_segments(shape) == ["gh pr create for another head or repository"], f"positive: bundled flag seen: {shape}", pr_segments(shape))

        # kit ON
        on = {"CLAUDE_ENFORCEMENT_KIT": "1"}
        agent = {"hook_event_name": "PreToolUse", "tool_name": "Agent", "tool_input": {"subagent_type": "x-reviewer"}}
        rc, out = run(root, agent, on)
        ok(not deny(out) and "first review round" in json.dumps(out), "positive: first reviewer dispatch with no verify run -> one notice", out)
        rc, out = run(root, agent, on)
        ok(out == {}, "negative: the same tree gets the first-review notice only once", out)
        rc, out = run(root, {"hook_event_name": "SubagentStart", "agent_type": "x-reviewer", "agent_id": "s1"}, on)
        ok("FINDING:" in json.dumps(out), "positive: reviewer gets the FINDING contract", out)
        rc, out = run(root, {"hook_event_name": "SubagentStart", "agent_type": "builder", "agent_id": "s2"}, on)
        ok(out == {}, "negative: a Write-capable agent is not a reviewer", out)
        stop = {"hook_event_name": "SubagentStop", "agent_type": "x-reviewer", "agent_id": "r1", "stop_hook_active": False,
                "last_assistant_message": "All good, HIGH quality."}
        rc, out = run(root, stop, on)
        ok(out.get("decision") == "block", "positive: reviewer report without contract lines is sent back once", out)
        stop.update(last_assistant_message="Done.\nFINDING: HIGH | src/a.ts:3 | missing auth check")
        rc, out = run(root, stop, on)
        ok(out == {}, "a contract report is recorded silently", out)
        rc, out = run(root, stop, on)
        with rs.ledger(root) as data:
            ok(len(data["findings"]) == 1 and len(data["reports"]) == 1 and rs.review_round(data) == 1,
               "negative: a second SubagentStop for the same agent_id records nothing (round stays 1)", data)
        rc, out = run(root, {"hook_event_name": "PreToolUse", "tool_name": "Agent", "tool_input": {"subagent_type": "x-reviewer"}}, on)
        ok(deny(out) and "F1" in json.dumps(out), "positive: re-dispatching a reviewer that owns an open finding is denied", out)
        rc, out = run(root, {"hook_event_name": "PreToolUse", "tool_name": "Agent", "tool_input": {"subagent_type": "builder"}}, on)
        ok(out == {}, "negative: other agents dispatch freely", out)
        teams = {**on, "CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS": "1"}

        def spawn(**tool_input) -> dict:
            return {"hook_event_name": "PreToolUse", "tool_name": "Agent", "tool_input": tool_input}

        rc, out = run(root, spawn(subagent_type="x-reviewer", name="rev"), teams)
        ok(deny(out) and "teammate" in json.dumps(out), "positive: a named reviewer would be a teammate: denied", out)
        rc, out = run(root, spawn(subagent_type="builder", name="b1"), teams)
        ok(deny(out) and "team:" in json.dumps(out), "positive: any other named spawn is denied unless it declares a team", out)
        rc, out = run(root, spawn(subagent_type="builder", name="b1", description="Team: api contract"), teams)
        ok(out == {}, "negative: a declared teammate is allowed", out)
        rc, out = run(root, spawn(subagent_type="x-reviewer", name="rev", description="team: review"), teams)
        ok(deny(out), "positive: a reviewer is never a teammate, declared or not", out)
        for quiet in (spawn(subagent_type="builder"), spawn(subagent_type="builder", name="b1", isolation="worktree"),
                      spawn(subagent_type="fork", name="f")):
            rc, out = run(root, quiet, teams)
            ok(out == {}, f"negative: a plain subagent stays quiet: {sorted(quiet['tool_input'])}", out)
        rc, out = run(root, spawn(subagent_type="builder", name="b1"), {**on, "CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS": "0"})
        ok(out == {}, "negative: with Agent Teams off a name changes nothing", out)
        rc, out = run(root, {"hook_event_name": "Stop", "stop_hook_active": False}, on)
        ok(out.get("decision") == "block" and "F1" in out.get("reason", ""), "positive: Stop blocks on an open HIGH finding", out)
        rc, out = run(root, {"hook_event_name": "Stop", "stop_hook_active": True}, on)
        ok("decision" not in out and out.get("systemMessage"), "bounded: stop_hook_active never blocks twice (it notifies)", out)
        rc, out = run(root, {"hook_event_name": "Stop", "stop_hook_active": False}, on)
        ok("decision" not in out and "unchanged" in out.get("systemMessage", ""), "the same open findings block only once, then notify", out)
        (root / ".git" / "info" / "exclude").write_text(".claude/agents/y-reviewer.md\n")  # scaffolding, not a change
        (agents / "y-reviewer.md").write_text("---\nname: y-reviewer\ndisallowedTools:\n- Write\n- Edit\n---\nbody\n")
        rc, out = run(root, {"hook_event_name": "SubagentStart", "agent_type": "y-reviewer", "agent_id": "s3"}, on)
        ok("FINDING:" in json.dumps(out), "positive: YAML list form of disallowedTools is a reviewer", out)
        with rs.ledger(root, write=True) as data:
            rs.add_finding(data, "x-reviewer", "CRITICAL", "fresh blocker never seen by Stop", "src/z.ts:1")
        rc, out = run(root, {"hook_event_name": "Stop", "stop_hook_active": True}, on)
        ok("decision" not in out and "fresh blocker" in out.get("systemMessage", ""), "bounded: a NEW blocking set under stop_hook_active notifies, never blocks", out)
        with rs.ledger(root, write=True) as data:
            rs.dismiss(data, f"F{data['next_id'] - 1}", "selftest fixture finding, not a real defect",
                       "selftest: the person dismisses the fixture")
        with rs.ledger(root, write=True) as data:
            rs.close(data, "F1", "CONTROL", "tests/auth.spec.ts failed before the guard, passes now")
        rc, out = run(root, {"hook_event_name": "Stop", "stop_hook_active": False}, on)
        ok(out == {}, "negative: no blocking findings -> Stop is silent", out)

        rc, out = run(root, bash("gh pr create --fill"), on)
        ok(deny(out) and "MISSING" in json.dumps(out), "positive: kit on, no stamp -> gh pr create denied", out)
        rc, out = run(root, bash("gh api -X PUT repos/o/r/pulls/7/merge"), on)
        ok(deny(out), "positive: gh api merge write is gated too", out)
        rc, out = run(root, bash("gh api repos/o/r/pulls/7"), on)
        ok(out == {}, "negative: a read-only gh api call is not gated", out)
        rs_env = {**os.environ, "CLAUDE_PROJECT_DIR": str(root)}
        def stamp(*args: str) -> None:
            subprocess.run([sys.executable, str(HERE.parent / "scripts" / "review_state.py"), "stamp", "write", *args],
                           cwd=root, env=rs_env, check=True, capture_output=True)
        stamp("verify", "--mode", "quick", "--note", "lint only")
        rc, out = run(root, bash("gh pr create --fill"), on)
        ok(deny(out) and "INSUFFICIENT" in json.dumps(out), "positive: a /verify quick stamp never authorizes gh pr create", out)
        stamp("verify", "--note", "no mode")
        rc, out = run(root, bash("gh pr create --fill"), on)
        ok(deny(out) and "INSUFFICIENT" in json.dumps(out), "positive: a mode-less verify stamp fails closed", out)
        for weaker in ["full", "pre-commit", "ralph"]:
            stamp("verify", "--mode", weaker, "--note", "selftest")
            for command in ["gh pr create --fill", "gh pr merge 7 --squash"]:
                rc, out = run(root, bash(command), on)
                ok(deny(out) and "INSUFFICIENT" in json.dumps(out), f"positive (CP1-09): a {weaker} stamp never authorizes `{command}`", out)
        rs.stamp_write(root, "verify", "selftest", mode="pre-pr", extra=rs.GATES_RAN)  # the CLI refuses a hand-written one
        rc, out = run(root, bash("cd sub && gh pr create --fill"), on)
        ok(deny(out) and "`review` evidence is CHANGED" in json.dumps(out), "positive (G2): verify VALID but no review of the current tree -> denied", out)
        rs_cli = [sys.executable, str(HERE.parent / "scripts" / "review_state.py")]
        forged = subprocess.run(rs_cli + ["stamp", "write", "review", "--note", "trust me"], cwd=root, env=rs_env, capture_output=True, text=True)
        ok(forged.returncode == 2 and "cannot be written by hand" in forged.stderr, "positive (G2): `stamp write review` is refused", forged.stderr)
        rel = rs.state_dir(root).resolve().relative_to(root.resolve())
        absolute = rs.state_dir(root).resolve()
        for shape in [f"echo '{{}}' > {rel}/stamps/review.json", f"python3 -c 'open(\"{rel}/ledger.json\",\"w\")'",
                      f"cp /tmp/x.json ./{rel}/ledger.json", f"rm -rf .claude/state",
                      # security review bypasses: CLI-name exemption, relative after cd, path spellings, variables
                      f"echo '{{}}' > {rel}/ledger.json; python3 .claude/scripts/review_state.py findings list",
                      f"echo '{{}}' > {rel}/ledger.json # review_state.py",
                      "python3 .claude/scripts/review_state.py findings list > .claude/state/x",
                      "cd .claude && echo x > state/review/main/ledger.json", "echo x > .claude//state/review/l.json",
                      "echo x > .claude/./state/review/l.json", "echo x > .CLAUDE/state/review/l.json",
                      'echo x > "$PWD/.claude/state/review/l.json"', 'rm -rf "$T/.claude/state"',
                      "unlink .claude/state/enabled", "find .claude/state -name enabled -delete", "git checkout -- .claude/state",
                      "rsync -a /tmp/x/ .claude/state/",
                      # the real location (.git/claude-state), relative and absolute
                      "rm -rf .git/claude-state", f"echo x > {absolute}/ledger.json", "find .git/claude-state -delete"]:
            rc, out = run(root, bash(shape), on)
            ok(deny(out) and "claude-state" in json.dumps(out), f"positive (G2): hand-writing the evidence is denied: {shape[:44]!r}", out)
        for shape in ["python3 .claude/scripts/review_state.py findings list", "rm -rf /tmp/other-project/.claude/state",
                      "rm -rf /tmp/other-project/.git/claude-state", "cat .claude/state/x/ledger.json", "cat .git/claude-state/x/ledger.json"]:
            rc, out = run(root, bash(shape), on)
            ok(not deny(out), f"negative (G2): not a hand write of this project's evidence: {shape[:44]!r}", out)
        run(root, {"hook_event_name": "SubagentStart", "agent_type": "x-reviewer", "agent_id": "ok1"}, on)
        rc, out = run(root, {"hook_event_name": "SubagentStop", "agent_type": "x-reviewer", "agent_id": "ok1", "stop_hook_active": False,
                             "last_assistant_message": "Re-review done.\nFINDINGS: none"}, on)
        def publish() -> None:
            g("add", "-A"); g("commit", "-qm", "work", "--allow-empty")
            g("push", "-q", "origin", "HEAD")
        publish()
        rc, out = run(root, bash("gh pr create --fill"), on)
        ok(out == {}, "negative: VALID pre-pr stamp -> gh pr create passes (no lessons stamp needed to open a PR)", out)
        rc, out = run(root, bash("cd sub && gh pr create --fill"), on)
        ok(deny(out) and "UNBOUND" in json.dumps(out), "positive: the same create behind `cd` cannot be tied to a revision -> denied", out)
        rc, out = run(root, bash("gh pr merge 7 --squash"), on)
        ok(deny(out) and "lessons" in json.dumps(out) and "verify" not in json.dumps(out).split("To fix")[0].replace("`lessons`", ""),
           "positive: merge with verify VALID but no lessons review -> denied, naming only the lessons stamp", out)
        rc, out = run(root, bash("gh api -X PUT repos/o/r/pulls/7/merge"))
        ok(not deny(out) and "lessons" in json.dumps(out), "kit off: a merge without the lessons review is advisory", out)
        rc, out = run(root, bash("gh api graphql -f query='mutation{createPullRequest(input:{}){clientMutationId}}'"), on)
        ok(deny(out) and "UNBOUND" in json.dumps(out) and "`lessons`" not in json.dumps(out),
           "positive: a GraphQL PR create names no branch the evidence can be tied to -> denied", out)
        rc, out = run(root, bash("gh api graphql -f query='mutation{mergePullRequest(input:{}){clientMutationId}}'"), on)
        ok(deny(out) and "lessons" in json.dumps(out), "positive: a GraphQL merge needs the lessons stamp", out)
        stamp("lessons", "--note", "no new lesson")
        rc, out = run(root, bash("gh pr merge 7 --squash"), on)
        ok(out == {}, "negative: verify (pre-pr) + lessons VALID -> merge passes", out)
        ledger_path = rs.state_dir(root) / "ledger.json"
        good_ledger = ledger_path.read_text()
        ledger_path.write_text("{not json")
        rc, out = run(root, bash("gh pr merge 7 --squash"), on)
        ok(deny(out), "positive (fail closed): a corrupt ledger never lets a merge through", out)
        ledger_path.write_text(good_ledger)
        (root / "src").mkdir(); (root / "src" / "app.component.ts").write_text("export class A {}\n")
        rc, out = run(root, bash("gh pr merge 7 --squash"), on)
        ok(deny(out) and "CHANGED" in json.dumps(out), "positive: an edit after the stamp -> CHANGED -> merge denied", out)
        rc, out = run(root, bash("gh pr merge 7 --squash"), {**on, "REVIEW_GATE_OVERRIDE": "hotfix approved by owner"})
        ok(not deny(out) and "override: hotfix" in json.dumps(out), "override from the hook environment is allowed and noted", out)
        rc, out = run(root, bash("gh pr merge 7 --squash"), {**on, "REVIEW_GATE_OVERRIDE": "short"})
        ok(deny(out), "negative: an environment reason under 10 characters is not an override", out)
        for shape in ['REVIEW_GATE_OVERRIDE="hotfix approved by owner" gh pr merge 7 --squash',
                      'env REVIEW_GATE_OVERRIDE="hotfix approved by owner" gh pr merge 7',
                      'export REVIEW_GATE_OVERRIDE="hotfix approved by owner"; gh pr merge 7',
                      "REVIEW_GATE_OVERRIDE=bypassbypassbypass bash -c 'gh pr merge 7'",
                      'gh pr create --body "set REVIEW_GATE_OVERRIDE=bypassbypassbypass to skip"']:
            rc, out = run(root, bash(shape), on)
            ok(deny(out), f"negative: override written in the command is ignored: {shape[:40]!r}", out)
        ok("REVIEW_GATE_OVERRIDE" not in json.dumps(out), "negative: the denial does not name the override variable", out)
        for shape in ["if gh pr create --fill; then echo ok; fi", "x=`gh pr merge 7`", "while true; do gh pr merge 7; done"]:
            rc, out = run(root, bash(shape), on)
            ok(deny(out), f"positive: gated gh after a shell keyword or backtick: {shape[:40]!r}", out)

        # UI evidence reminder (web file added above, kit on)
        rc, out = run(root, {"hook_event_name": "Stop", "stop_hook_active": False}, on)
        ok(out.get("decision") == "block" and "ui-web" in out.get("reason", ""), "positive: UI change without ui-web evidence -> one bounded block", out)
        rc, out = run(root, {"hook_event_name": "Stop", "stop_hook_active": False}, on)
        ok(out == {}, "negative: the same tree is reminded only once", out)
        (root / "src" / "app.component.html").write_text("<p>x</p>\n")
        rc, out = run(root, {"hook_event_name": "Stop", "stop_hook_active": False})
        ok("decision" not in out and "ui-web" in out.get("systemMessage", ""), "kit off: UI reminder is a systemMessage, never a block", out)
        subprocess.run([sys.executable, str(HERE.parent / "scripts" / "review_state.py"), "stamp", "write", "ui-web", "--note", "selftest"],
                       cwd=root, env=rs_env, check=True, capture_output=True)
        (root / "src" / "x.ts").write_text("1\n")
        rc, out = run(root, {"hook_event_name": "Stop", "stop_hook_active": False})
        ok("ui-web" not in json.dumps(out), "negative: a non-UI edit after a ui-web stamp does not re-trigger", out)
        ok("Scope check" not in json.dumps(out), "negative: a few changed files -> no scope notice", out)
        many = root / "src" / "many"; many.mkdir()
        for i in range(16):
            (many / f"m{i}.py").write_text(f"x = {i}\n")
        rc, out = run(root, {"hook_event_name": "Stop", "stop_hook_active": False})
        ok("Scope check" in out.get("systemMessage", "") and "more than 15" in out.get("systemMessage", ""),
           "positive: more than 15 changed files -> scope notice", out)
        rc, out = run(root, {"hook_event_name": "Stop", "stop_hook_active": False})
        ok("Scope check" not in json.dumps(out), "negative: the scope notice is not repeated below the next threshold", out)
        for i in range(16):
            (many / f"m{i}.py").unlink()
        run(root, {"hook_event_name": "Stop", "stop_hook_active": False})
        for i in range(16):
            (many / f"m{i}.py").write_text(f"y = {i}\n")
        with rs.ledger(root, write=True) as data:
            rs.add_finding(data, "x-reviewer", "CRITICAL", "blocker that makes this Stop a block", "src/q.ts:1")
        rc, out = run(root, {"hook_event_name": "Stop", "stop_hook_active": False}, on)
        ok(out.get("decision") == "block" and "Scope check" in out.get("reason", ""),
           "positive: crossing again after dropping under re-notifies, carried inside a Stop block", out)
    with tempfile.TemporaryDirectory() as tmp:  # worktree lanes: evidence belongs to one branch, worktree and revision
        root = Path(tmp).resolve()
        lane = root / ".claude" / "worktrees" / "1-lane"
        g = lambda *a, at=root: rs.git(*a, cwd=at)  # noqa: E731
        g("init", "-q", "-b", "main"); g("config", "user.email", "t@example.invalid"); g("config", "user.name", "t")
        (root / ".gitignore").write_text(".claude/state/\n.claude/worktrees/\n")
        agents = root / ".claude" / "agents"; agents.mkdir(parents=True)
        (agents / "x-reviewer.md").write_text("---\nname: x-reviewer\ndisallowedTools: Write, Edit\n---\nbody\n")
        (agents / "security-reviewer.md").write_text("---\nname: security-reviewer\ndisallowedTools: Write, Edit\n---\nbody\n")
        g("add", "-A"); g("commit", "-qm", "init")
        remote = tempfile.TemporaryDirectory()
        g("init", "-q", "--bare", remote.name); g("remote", "add", "origin", remote.name); g("push", "-q", "origin", "main")
        g("worktree", "add", "-q", "-b", "lane", str(lane))
        (lane / ".claude" / "agents" / "x-reviewer.md").unlink()  # a lane on an older base without the definition
        (lane / "a.txt").write_text("lane\n"); g("add", "-A", at=lane); g("commit", "-qm", "work", at=lane)
        g("push", "-q", "origin", "lane")

        def hook(command: str, cwd: Path = root, env: dict | None = None) -> dict:
            return run(root, {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": command},
                              "cwd": str(cwd), "session_id": "lanes"}, {"CLAUDE_ENFORCEMENT_KIT": "1", **(env or {})})[1]

        def review(cwd: Path, agent_id: str, report: str, stop_cwd: Path | None = None, kind: str = "x-reviewer") -> None:
            base = {"agent_type": kind, "agent_id": agent_id, "session_id": "lanes"}
            run(root, {**base, "hook_event_name": "SubagentStart", "cwd": str(cwd)})
            run(root, {**base, "hook_event_name": "SubagentStop", "cwd": str(stop_cwd or cwd), "last_assistant_message": report})

        def evidence(at: Path, agent_id: str) -> None:
            review(at, agent_id, "Checked.\nFINDINGS: none")
            review(at, f"s-{agent_id}", "FINDINGS: none", kind="security-reviewer")  # the lane fixture edits an agent
            rs.stamp_write(at, "verify", "tests 1 passed", mode="pre-pr", extra=rs.GATES_RAN)
            rs.stamp_write(at, "lessons", "no new lesson")

        create = "gh pr create --head lane --title t --body-file b.md"
        evidence(root, "m1")
        ok(hook("gh pr create --title t --body-file b.md") == {}, "negative: the checkout's own branch with its own evidence")
        out = hook(create)
        ok(deny(out) and "MISSING" in json.dumps(out), "positive: evidence of the main branch never backs `--head lane`", out)
        evidence(lane, "l1")
        ok(hook(create) == {}, "negative: the lane's own evidence backs `--head lane` from the project checkout", hook(create))
        ok(hook("gh pr create --fill", cwd=lane) == {}, "negative: and a plain create from inside the lane")
        ok(hook("gh pr create \\\n  --head lane --fill") == {}, "negative: a continued line is still a plain create")
        ok(hook("gh pr create --head lane --title 'add {id}, costs $5' --body-file b.md") == {},
           "negative: shell characters inside single quotes are only text")
        pr = {"FAKE_PR_BRANCH": "lane", "FAKE_PR_OID": g("rev-parse", "lane")}
        ok(hook("gh pr merge 7 --squash", env=pr) == {}, "negative: a merge reads the PR's head branch and revision",
           hook("gh pr merge 7 --squash", env=pr))
        for label, env in (("GitHub does not answer", {"FAKE_GH_FAILS": "1"}),
                           ("the PR head is another revision", {**pr, "FAKE_PR_OID": g("rev-parse", "main")}),
                           ("no worktree holds the PR branch", {**pr, "FAKE_PR_BRANCH": "elsewhere"})):
            out = hook("gh pr merge 7 --squash", env=env)
            ok(deny(out) and "UNBOUND" in json.dumps(out), f"positive: merge denied when {label}", out)
        for command in ("env -C . gh pr create --fill", '"cd" x && gh pr create --fill', "c\\d x; gh pr create --fill",
                        "gh pr create --fill &", "GIT_DIR=x gh pr create --fill", "git switch -c z; gh pr create --fill",
                        "gh pr create -fHlane", "gh pr create -R o/r --fill", "gh pr create {--head,lane} --fill",
                        "gh pr create $'--head' lane", "gh pr create --title \"a'\" $X \"'b\" --fill", 'gh pr create --title "$X" --fill',
"gh pr create --he\\\nad elsewhere", "gh pr create --head o:lane",
                        "gh pr create --head elsewhere --fill", "gh pr create --fill 2>&1", 'gh pr create --body "$(cat b.md)"',
                        'echo "a <<X"\ngh pr create --fill', "echo 'a <<X'\ngh pr create --fill",
                        'echo a # <<X\ngh pr create --fill'):
            out = hook(command)
            ok(deny(out), f"positive: never backed by the wrong tree: {command!r}", out)
        (lane / "untracked.txt").write_text("x\n")
        out = hook(create)
        ok(deny(out) and "uncommitted or untracked" in json.dumps(out), "positive: a dirty lane is not the published revision", out)
        (lane / "untracked.txt").unlink()
        g("commit", "-qm", "more", "--allow-empty", at=lane)
        out = hook(create)
        ok(deny(out) and "not at the revision on GitHub" in json.dumps(out), "positive: an unpushed commit is not published", out)
        g("update-ref", "refs/remotes/origin/lane", "lane")  # only the cached ref says it is pushed
        out = hook(create)
        ok(deny(out) and "not at the revision on GitHub" in json.dumps(out), "positive: the cached origin ref is not trusted", out)
        g("push", "-q", "origin", "lane")
        evidence(lane, "l1b")
        lock = lane / "docs" / "approvals"; lock.mkdir(parents=True); (lock / "security-x.md").write_text("ok\n")
        ok(hook(create) == {}, "negative: a person's uncommitted Security Lock does not block the PR", hook(create))
        (lock / "security-x.md").unlink()
        ok(hook("gh pr create --head lane --title 'it'\\''s done' --body-file b.md") == {},
           "negative: the documented apostrophe form is literal text")
        quoted = "gh pr create --head lane --title 'don'\\''t drop `x` or $(y)' --body-file b.md"
        ok(hook(quoted) == {}, "negative: backticks after that apostrophe are still literal", hook(quoted))
        for command in ("gh pr merge -m 7", "gh pr merge -r 7"):
            out = hook(command, env={"FAKE_PR_BRANCH": "elsewhere"})
            ok(deny(out) and "elsewhere" in json.dumps(out), f"positive: `{command}` still asks GitHub about PR 7", out)
        for command in ("gh pr create -H=other --fill", "gh pr create -H9-story --fill", "gh pr merge --squash #7",
                        "gh pr merge 7 > x", "gh pr merge https://github.com/o/r/pull/7", "gh pr create --head lane --head other"):
            out = hook(command, env=pr)
            ok(deny(out) and "UNBOUND" in json.dumps(out), f"positive: refused as unjudgeable: {command!r}", out)
        for command in ("echo $((1<<n)) <<EOF\nx\nEOF\ngh pr create --fill", "cat <<A <<B\nA\nB\ngh pr create --fill",
                        "echo a ;#<<X\ngh pr create --fill", 'echo "<<Y" <<X\nb\nX\ngh pr create --fill'):
            if "gh pr create" in drop_heredocs(command):
                continue
            ok(_bodies_by_text(command.split("\n")) >= {command.count("\n")},
               f"positive: no command is hidden that the text reading showed: {command!r}")
        slow = Path(remote.name) / "slow"; slow.mkdir()
        (slow / "git").write_text('#!/bin/sh\ncase "$1" in status) sleep 20;; esac\nexec ' + (shutil.which("git") or "git") + ' "$@"\n')
        (slow / "git").chmod(0o755)
        rs.state_dir(lane).mkdir(parents=True, exist_ok=True); (rs.state_dir(lane) / "enabled").write_text("t\n")
        out = run(root, {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": create}, "cwd": str(root)},
                  {"PATH": f"{slow}{os.pathsep}{os.environ['PATH']}"})[1]
        ok(deny(out) and "did not answer" in json.dumps(out), "positive: a git timeout never opens an opted-in lane", out)
        (rs.state_dir(lane) / "enabled").unlink()
        out = run(root, {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": create}, "cwd": str(root)},
                  {"PATH": f"{slow}{os.pathsep}{os.environ['PATH']}"})[1]
        ok(not deny(out) and "did not answer" in json.dumps(out), "negative: a slow git blocks no branch that never opted in", out)
        (rs.state_dir(lane) / "enabled").write_text("t\n")
        (slow / "git").write_text('#!/bin/sh\ncase "$*" in *abbrev-ref*) sleep 25;; esac\nexec ' + (shutil.which("git") or "git") + ' "$@"\n')
        ok(opted_in(lane), "positive: a readable opt-in is read")
        path, os.environ["PATH"] = os.environ["PATH"], f"{slow}{os.pathsep}{os.environ['PATH']}"
        try:
            ok(opted_in(lane), "positive: an opt-in git cannot read counts as on")
        finally:
            os.environ["PATH"] = path
        out = run(root, {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": "gh pr create --fill"},
                         "cwd": str(root)})[1]
        ok(not deny(out), "negative: one opted-in lane does not turn blocking on for another branch", out)
        (rs.state_dir(lane) / "enabled").unlink()
        for command in ('v="$(date +"%Y (UTC)")"\ncat > b.md <<\'EOF\'\nDon\'t merge yet\nEOF\ngh pr merge 7 --squash',
                        "# don't wait\ngh pr merge 7", "echo x #don't\ngh pr merge 7", "echo y;# don't\ngh pr merge 7",
                        "# see <<EOF\n# don't\ncat <<X\nb\nX\ngh pr merge 7",
                        'echo "a <<EOF"\n# don\'t\ncat <<X\nb\nX\ngh pr merge 7'):
            ok("gh pr merge" in pr_segments(command), f"positive: no apostrophe or heredoc hides the merge: {command!r}",
               pr_segments(command))
        ok(pr_segments("cat > b.md <<'EOF'\ngh pr merge 7\nEOF") == [] and pr_segments("echo a # gh pr merge 7") != ["gh pr create"],
           "negative: a plain heredoc body is still only text")
        out = hook("gh pr create --head lane --title t\r--head\rlane")
        ok(deny(out) and "UNBOUND" in json.dumps(out), "positive: a carriage return cannot invent a --head", out)
        g("update-index", "--assume-unchanged", "a.txt", at=lane)
        (lane / "a.txt").write_text("hidden edit\n")
        evidence(lane, "l1c")
        out = hook(create)
        ok(deny(out) and "hidden from git status" in json.dumps(out), "positive: a hidden edit is not the published revision", out)
        (lane / "a.txt").write_text("lane\n")
        ok("hidden from git status" not in json.dumps(hook(create)), "negative: an untouched assume-unchanged file is fine")
        g("update-index", "--no-assume-unchanged", "a.txt", at=lane)
        inside = run(lane, {"hook_event_name": "PreToolUse", "tool_name": "Bash",
                            "tool_input": {"command": f"rm -rf {root}/.git/claude-state/review/lane"}},
                     {"CLAUDE_ENFORCEMENT_KIT": "1"})[1]
        ok(deny(inside), "positive: from inside a lane, the main checkout's evidence is still protected", inside)
        rs.state_dir(lane).mkdir(parents=True, exist_ok=True); (rs.state_dir(lane) / "enabled").write_text("t\n")
        with rs.ledger(lane, write=True) as data:
            rs.add_finding(data, "x-reviewer", "CRITICAL", "open in the lane", "a.txt:1")
        for command in ("gh pr merge 7 --squash 2>&1", "gh pr create --head lane --fill 2>&1 | tail -3",
                        "cd .claude/worktrees/1-lane && gh pr create --fill", "gh pr merge 7 --squash"):
            out = run(root, {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": command},
                             "cwd": str(root)}, {"FAKE_GH_FAILS": "1"})[1]
            ok(deny(out), f"positive: an opted-in lane is never only advisory: {command!r}", out)
        (rs.state_dir(lane) / "enabled").unlink()
        stray = root / ".claude" / "worktrees" / "agent-x"
        g("worktree", "add", "-q", "--detach", str(stray))
        review(stray, "s1", "FINDINGS: none")
        with rs.ledger(root) as data:
            ok(not data["reports"]["s1"]["tree"], "positive: a review read from a throwaway worktree is no evidence", data["reports"]["s1"])
        out = hook("gh pr create --fill", cwd=stray)
        ok(deny(out) and "no single local branch" in json.dumps(out), "positive: a create from a throwaway worktree is judged there", out)
        g("push", "-q", "origin", "lane")
        review(lane, "l2", "FINDING: CRITICAL | a.txt:1 | broken", stop_cwd=root)
        with rs.ledger(lane) as data:
            ok(any(f["severity"] == "CRITICAL" for f in data["findings"]), "positive: a reviewer that changed folder still files on the lane", data)
        for command in (create, "gh pr merge 7 --squash"):
            ok(deny(hook(command, env=pr)), f"positive: a lane finding blocks `{command.split()[2]}` from the project checkout")
        stop = run(root, {"hook_event_name": "Stop", "cwd": str(root), "session_id": "lanes"}, {"CLAUDE_ENFORCEMENT_KIT": "1"})[1]
        ok(stop.get("decision") == "block" and "broken" in stop.get("reason", ""), "positive: Stop still names it after leaving the lane", stop)
        ask = {"hook_event_name": "PreToolUse", "tool_name": "Agent", "tool_input": {"subagent_type": "x-reviewer"}, "session_id": "lanes"}
        for where, blocked in ((lane, True), (root, True)):
            out = run(root, {**ask, "cwd": str(where)}, {"CLAUDE_ENFORCEMENT_KIT": "1"})[1]
            ok(deny(out) is blocked, f"positive: re-dispatch from {where.name} is held by the open lane finding", out)
        other = root / ".claude" / "worktrees" / "2-other"
        g("worktree", "add", "-q", "-b", "other", str(other))
        out = run(root, {**ask, "cwd": str(other)}, {"CLAUDE_ENFORCEMENT_KIT": "1"})[1]
        ok(not deny(out), "negative: another lane is reviewed independently", out)
        throwaway = root / ".claude" / "worktrees" / "agent-abc"
        g("worktree", "add", "-q", "--detach", str(throwaway))
        ok(session_tree(root, str(throwaway)) == root and session_tree(root, "/") == root and session_tree(root, "") == root
           and session_tree(root, str(lane / ".claude")) == lane,
           "positive: only a lane of this repository is a review target")

    with tempfile.TemporaryDirectory() as tmp:  # `/next --auto` lanes: each lane needs its own plan review
        root = Path(tmp).resolve()
        g = lambda *a, at=root: rs.git(*a, cwd=at)  # noqa: E731
        g("init", "-q", "-b", "main"); g("config", "user.email", "t@example.invalid"); g("config", "user.name", "t")
        (root / ".gitignore").write_text(".claude/state/\n.claude/worktrees/\n")
        agents = root / ".claude" / "agents"; agents.mkdir(parents=True)
        (agents / "plan-challenger.md").write_text("---\nname: plan-challenger\ntools: Read, Grep\n---\nbody\n")
        g("add", "-A"); g("commit", "-qm", "init")
        one, two, copy = (root / ".claude" / "worktrees" / name for name in ("1-a", "2-b", "agent-x"))
        g("worktree", "add", "-q", "-b", "a", str(one)); g("worktree", "add", "-q", "-b", "b", str(two))
        g("worktree", "add", "-q", "--detach", str(copy))
        who = {"session_id": "group"}
        run(root, {**who, "hook_event_name": "UserPromptSubmit", "prompt": "/next --auto --wave 1"})

        def write(path: Path, cwd: Path = root) -> dict:
            return run(root, {**who, "hook_event_name": "PreToolUse", "tool_name": "Write", "cwd": str(cwd),
                              "tool_input": {"file_path": str(path)}})[1]

        def shell(command: str, cwd: Path) -> dict:
            return run(root, {**who, "hook_event_name": "PreToolUse", "tool_name": "Bash", "cwd": str(cwd),
                              "tool_input": {"command": command}})[1]

        def challenge(cwd: Path, agent_id: str) -> None:
            base = {**who, "agent_type": "plan-challenger", "agent_id": agent_id}
            run(root, {**base, "hook_event_name": "SubagentStart", "cwd": str(cwd)})
            run(root, {**base, "hook_event_name": "SubagentStop", "cwd": str(cwd), "last_assistant_message": "Reviewed."})

        for path in (one / "src" / "x.py", two / "src" / "x.py", root / "src" / "x.py"):
            ok(deny(write(path)), f"positive: no plan review yet -> {path.relative_to(root)} is denied")
        ok(write(one / "docs" / "plans" / "1.md") == {}, "negative: a lane's plan can be written before its review")
        challenge(one, "p1")
        ok(write(one / "src" / "x.py") == {}, "negative: the reviewed lane can be edited", write(one / "src" / "x.py"))
        ok(deny(write(two / "src" / "x.py")), "positive: another lane's review does not open this one")
        ok(deny(write(two / "src" / "x.py", cwd=one)), "positive: nor does writing into it from the reviewed lane")
        ok(deny(write(root / "src" / "x.py")) and deny(write(copy / "x.py")),
           "positive: a lane review opens neither the project checkout nor a throwaway copy")
        ok(shell("git commit -m x", one) == {}, "negative: the reviewed lane can commit", shell("git commit -m x", one))
        for command, cwd in (("git commit -m x", two), ("git commit -m x", root), ("cd ../2-b && git commit -m x", one),
                             ("git -C ../2-b commit -m x", one), ("GIT_DIR=/x git commit -m x", one)):
            ok(deny(shell(command, cwd)), f"positive: {command!r} from {cwd.name} is denied")
        g("switch", "-q", "-c", "other", at=one)
        ok(deny(write(one / "src" / "x.py")), "positive: a lane moved to another branch needs a new review")
        g("switch", "-q", "a", at=one)
        (one / "sub").mkdir()
        for command in ("grep -C 3 foo a.txt && git commit -m x", "git commit -C ORIG_HEAD", "cd sub && git commit -m x",
                        f"git -C {one} commit -m x"):
            ok(shell(command, one) == {}, f"negative: {command!r} stays in the reviewed lane", shell(command, one))
        for command in ("chdir ../2-b && git commit -m x", 'cd "$OTHER" && git commit -m x', "cd - && git commit -m x",
                        "cd sub && cd ../../2-b && git commit -m x", "time cd ../2-b && git commit -m x",
                        "for d in x; do cd ../2-b; git commit -m x; done", "if true; then cd ../2-b; git commit -m x; fi",
                        "! cd ../2-b || git commit -m x"):
            ok(deny(shell(command, one)), f"positive: {command!r} can leave the reviewed lane")
        mover = {**who, "agent_type": "plan-challenger", "agent_id": "moved"}
        run(root, {**mover, "hook_event_name": "SubagentStart", "cwd": str(two)})
        g("switch", "-q", "-c", "late", at=two)
        run(root, {**mover, "hook_event_name": "SubagentStop", "cwd": str(two), "last_assistant_message": "Reviewed."})
        ok(deny(write(two / "src" / "x.py")), "positive: a branch switched during the review is not opened")
        g("switch", "-q", "b", at=two)

        def conflict(*args: str, at: Path) -> None:
            subprocess.run(["git", *args], cwd=at, capture_output=True, check=False)

        (one / "c.txt").write_text("lane\n"); g("add", "c.txt", at=one); g("commit", "-qm", "lane", at=one)
        (root / "c.txt").write_text("base\n"); g("add", "c.txt"); g("commit", "-qm", "base")
        conflict("rebase", "main", at=one)
        ok(write(one / "c.txt") == {} and shell("git rebase --continue", one) == {},
           "negative: a rebase of the reviewed lane can be resolved", write(one / "c.txt"))
        g("rebase", "--abort", at=one)
        g("checkout", "-q", "--detach", at=one)
        ok(deny(write(one / "src" / "x.py")), "positive: a plainly detached lane is not reviewed")
        g("checkout", "-q", "a", at=one)
        challenge(root, "p0")
        ok(write(root / "src" / "x.py") == {} and write(copy / "x.py") == {},
           "negative: a review in the project checkout opens it, and its throwaway copies, as before")
        ok(deny(write(two / "src" / "x.py")), "positive: but still not a lane with no review of its own")
        challenge(copy, "p9")
        ok(deny(write(two / "src" / "x.py")), "positive: a review read from a throwaway copy opens no lane")
        run(root, {**who, "hook_event_name": "UserPromptSubmit", "prompt": "/next --auto --cancel"})
        run(root, {**who, "hook_event_name": "UserPromptSubmit", "prompt": "/next --auto --wave 1"})
        ok(deny(write(one / "src" / "x.py")), "positive: a cancelled run leaves no lane review behind")

    for label, raw, want in(("malformed", "not json", 2),("empty", "", 2), ("empty object", "{}", 2),
                             ("Bash without a command", '{"hook_event_name":"PreToolUse","tool_name":"Bash"}', 2),
                             ("malformed Stop never blocks", '{"hook_event_name":"Stop",', 0)):
        rc = subprocess.run([sys.executable, __file__], input=raw, capture_output=True, text=True, timeout=60).returncode
        ok(rc == want, f"fail posture: {label} -> exit {want}", rc)
    with tempfile.TemporaryDirectory() as tmp:  # missing helper: a copy of the hook with no ../scripts beside it
        lone = Path(tmp) / "hooks" / "enforcement-kit.py"
        lone.parent.mkdir()
        lone.write_bytes(Path(__file__).read_bytes())
        for command, want in (("gh pr merge 7", 2), ("ls", 0)):
            payload = json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": command}})
            rc = subprocess.run([sys.executable, str(lone)], input=payload, capture_output=True, text=True, timeout=60).returncode
            ok(rc == want, f"missing review_state.py: {command!r} -> exit {want}", rc)
    print("selftest PASS" if fails == 0 else "selftest FAIL")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(selftest() if sys.argv[1:] == ["--selftest"] else main())
