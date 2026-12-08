#!/usr/bin/env bash
# PreToolUse -> Bash: ask for confirmation before a git command that DISCARDS uncommitted work.
#
# Why: uncommitted changes live in no commit, stash or reflog. `git checkout -- <path>`,
# `git restore <path>`, `git reset --hard` and `git clean -f` destroy them irrecoverably, as do
# `checkout -f`, `switch -f/--discard-changes`, `checkout-index -f` and `read-tree -u --reset`
# (also run through `$g`, xargs or find -exec).
#
# Behavior:
#   - Fires when one of those shapes (behind `git -C <dir>`, `cd`, `bash -c`) would touch uncommitted
#     (for clean: untracked) changes in the repository the command targets, or when a whole directory
#     is replaced from another commit (`git checkout HEAD~3 -- .`, `git restore --source=<ref> .`).
#   - Emits a permission decision of "ask" (the user confirms or denies), exit 0. Claude Code only:
#     Cursor ignores "ask".
#   - Safe shapes stay silent: `git checkout <branch>`, `checkout -b`, `restore --staged <path>`,
#     `reset --soft/--mixed`, `clean -n`, anything that changes nothing.
#   - Failure posture: security enforcement, fails CLOSED. Unreadable payload, missing python3 or
#     parser, or an internal error on a checkout/restore/reset/clean command -> exit 2.
#
# Test: bash .claude/hooks/pre-bash-destructive-restore-guard.sh --selftest
set -uo pipefail

# Parsing is shared with pre-bash-guard.py (quote-, substitution- and heredoc-aware).
# `read -d ''` instead of $(cat <<...): bash 3.2 mis-parses quotes in a heredoc inside $().
IFS= read -r -d '' GUARD_PY <<'PY' || true
import importlib.util, json, os, re, subprocess, sys

VERBS = re.compile(r"(?i)git[\s\S]*\b(checkout|restore|reset|clean|switch|read-tree)\b")
DISCARDING = ("reset", "clean", "checkout", "restore", "switch", "checkout-index", "read-tree")


def block(why):
    print(f"BLOCKED: destructive-restore-guard {why}; it fails closed. Fix the cause or run the git command yourself.", file=sys.stderr)
    sys.exit(2)


try:
    data = json.load(sys.stdin)
    CMD = data["tool_input"]["command"]
    assert isinstance(CMD, str)
except Exception:
    block("cannot read the hook payload")
if not VERBS.search(CMD):
    sys.exit(0)
try:
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location("bash_guard", os.path.join(sys.argv[1], "pre-bash-guard.py"))
    g = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(g)
except Exception as exc:
    block(f"cannot load pre-bash-guard.py ({type(exc).__name__})")


def git(repo, *args):
    return subprocess.run(["git", *repo, "-c", "core.fsmonitor=false", *args], capture_output=True, text=True, timeout=5)


def changes(repo, paths, untracked="no"):
    out = git(repo, "status", "--porcelain", f"--untracked-files={untracked}", "--", *paths)
    if out.returncode:
        return []  # not a work tree (or not there yet): git itself will refuse
    return [line for line in out.stdout.splitlines() if line]


def ask(reason):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "ask",
          "permissionDecisionReason": reason + "\nUncommitted work is unrecoverable. Commit or stash first, or undo your own edit directly."}}))
    sys.exit(0)


def listing(lines):
    return "\n".join(lines[:5])


def assess(args, cwd):
    repo, i, unforced = [], 0, False
    while i < len(args) and args[i].startswith("-"):
        a = args[i]
        if a == "-c" and i + 1 < len(args):
            unforced = unforced or args[i + 1].lower() in ("clean.requireforce=false", "clean.requireforce=0",
                                                           "clean.requireforce=no", "clean.requireforce=off")
        if a == "-C" and i + 1 < len(args):
            cwd = None if "$" in args[i + 1] or "SUBST" in args[i + 1] else g.resolve_target(args[i + 1], cwd)[0]
            i += 2
        elif a in ("--git-dir", "--work-tree") and i + 1 < len(args):
            repo += [a, args[i + 1]]
            i += 2
        elif a.startswith(("--git-dir=", "--work-tree=")):
            repo.append(a)
            i += 1
        else:
            i += 2 if a == "-c" else 1
    if i >= len(args) or args[i] not in DISCARDING:
        return
    sub, rest = args[i], args[i + 1:]
    short = "".join(a[1:] for a in rest if re.match(r"^-[A-Za-z]+$", a))
    forced = "f" in short or "--force" in rest
    if sub == "switch" and not (forced or "--discard-changes" in rest):
        return
    if sub == "checkout-index" and (not forced or any(a.startswith("--prefix") for a in rest)):
        return
    if sub == "read-tree" and not ("--reset" in rest and "-u" in rest):
        return
    if cwd is None:
        if sub not in ("reset",) or "--hard" in rest:
            ask(f"git {sub} runs in a directory that cannot be determined from the command.")
        return
    repo = ["-C", cwd, *repo]
    if sub == "reset":
        dirty = changes(repo, []) if "--hard" in rest else []
        if dirty:
            ask(f"git reset --hard will discard uncommitted changes in {len(dirty)} file(s), e.g.:\n{listing(dirty)}")
        return
    if sub == "clean":
        if not (forced or unforced):
            unforced = git(repo, "config", "--type=bool", "--get", "clean.requireForce").stdout.strip() == "false"
        if (forced or unforced) and "n" not in short and "--dry-run" not in rest:
            # let git list what would go, including ignored files such as .env when -x / -X is given
            paths = [a for k, a in enumerate(rest) if not a.startswith("-") and rest[k - 1:k] != ["-e"]]
            flags = ["-" + c for c in "dxX" if c in short]
            would = git(repo, "clean", "-n", *flags, "--", *[p for p in paths if "SUBST" not in p and "$" not in p])
            files = would.stdout.splitlines()
            if files:
                ask(f"git clean will permanently delete files, e.g.:\n{listing(files)}")
        return
    if sub in ("switch", "checkout-index", "read-tree") or (sub == "checkout" and forced):
        dirty = changes(repo, [])
        if dirty:
            ask(f"git {sub} discards uncommitted changes in {len(dirty)} file(s), e.g.:\n{listing(dirty)}")
        return
    source, pos, after, flags, dashdash, j = "", [], [], set(), False, 0
    while j < len(rest):
        a = rest[j]
        if dashdash:
            after.append(a)
        elif a == "--":
            dashdash = True
        elif sub == "restore" and a in ("-s", "--source") and j + 1 < len(rest):
            source = rest[j + 1]
            j += 1
        elif sub == "restore" and a.startswith("--source="):
            source = a.split("=", 1)[1]
        elif a.startswith("-"):
            flags.add(a)
        else:
            pos.append(a)
        j += 1
    if sub == "restore":
        if flags & {"--staged", "-S"} and not flags & {"--worktree", "-W"}:
            return
        paths = pos + after
    else:
        if flags & {"-b", "-B", "--orphan"}:
            return
        if dashdash:
            source, paths = (pos[0] if pos else ""), after
        elif pos in (["."], [":/"]):
            paths = pos
        elif len(pos) > 1:
            is_ref = git(repo, "rev-parse", "--verify", "--quiet", pos[0] + "^{tree}").returncode == 0
            source, paths = (pos[0], pos[1:]) if is_ref else ("", pos)
        else:
            return
    if not paths:
        return
    unknown = any("$" in p or "SUBST" in p for p in paths)
    dirty = changes(repo, [] if unknown else paths)
    if dirty:
        ask(f"git {sub} will overwrite uncommitted changes in:\n{listing(dirty)}")
    broad = any(p in (".", ":/", "*") or p.endswith("/") or any(c in p for c in "*?[") or os.path.isdir(os.path.join(cwd, p))
                for p in paths)
    if source not in ("", "HEAD", "@") and broad:
        diff = git(repo, "diff", "--name-only", source, "--", *paths)
        if diff.returncode == 0 and diff.stdout.strip():
            files = diff.stdout.splitlines()
            ask(f"git {sub} replaces {len(files)} file(s) with their content at {source}, e.g.:\n{listing(files)}")


def walk(cmd, cwd, depth=0):
    if depth > 6:
        block("found command nesting too deep to analyse")
    body_cmd, shell_bodies, _ = g.strip_heredocs(g.mark_lookups(cmd))
    segments, nested = g.scan(body_cmd)
    shell_vars = {}
    for text, op in segments:
        tokens = g.shlex_safe(text)
        if tokens is None:
            if VERBS.search(text):
                block("could not parse a git checkout/restore/reset/clean command")
            continue
        g.track_assignments(tokens, op, shell_vars)
        t = g.expand_command_word(g.strip_prefix(tokens), shell_vars)
        if not t:
            continue
        word, args = os.path.basename(t[0]).replace(g.LOOKUP, "", 1), t[1:]
        if t[0].startswith("$") and args[:1] and args[0] in DISCARDING:
            word = "git"  # an unknown variable used with a git verb
        if word == "xargs":
            run = g.xargs_command(args)
            if run and os.path.basename(run[0]) == "git":
                extra = ["--", "SUBST"] if {"checkout", "restore"} & set(run) else []
                assess(run[1:] + extra, cwd)
        if word == "find":
            for _flag, argv in g.split_find(args)[1]:
                run = g.strip_prefix(argv)
                if run and os.path.basename(run[0]) == "git":
                    assess([a.replace("{}", "SUBST") for a in run[1:]], cwd)
        if word in ("cd", "pushd"):
            known = args and args[-1] != "-" and "$" not in args[-1] and "SUBST" not in args[-1]
            cwd = g.resolve_target(args[-1], cwd)[0] if known else None
        elif word == "git":
            assess(args, cwd)
        elif word in g.SHELLS:
            for k, a in enumerate(args[:-1]):
                if re.match(r"^-[A-Za-z]*c$", a):
                    walk(args[k + 1], cwd, depth + 1)
                    break
        elif word == "eval":
            walk(" ".join(args), cwd, depth + 1)
    for body in nested + shell_bodies:
        walk(body, cwd, depth + 1)


try:
    walk(CMD, os.path.realpath(data.get("cwd") or os.getcwd()))
except SystemExit:
    raise
except Exception as exc:
    block(f"hit an internal error ({type(exc).__name__})")
PY

run_hook() {
  local input="" here
  if ! command -v python3 >/dev/null 2>&1; then
    # Without a parser, deny only what could discard work; other commands are not this guard's concern.
    IFS= read -r -d '' input || true
    case "$input" in
      ""|*git*checkout*|*git*restore*|*git*reset*|*git*clean*|*git*switch*|*git*read-tree*)
        echo "BLOCKED: destructive-restore-guard needs python3 and will not fail open. Install python3." >&2
        return 2 ;;
    esac
    return 0
  fi
  here="${BASH_SOURCE[0]%/*}"
  [ "$here" = "${BASH_SOURCE[0]}" ] && here=.
  python3 -c "$GUARD_PY" "$here"
}

selftest() {
  local self fail=0 tmp out rc
  self="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/$(basename "${BASH_SOURCE[0]}")"
  # Control 0: the script must parse.
  if bash -n "$self" 2>/dev/null; then echo "  ok   parses (bash -n)"; else echo "  FAIL does not parse"; return 1; fi
  command -v jq >/dev/null 2>&1 || { echo "  FAIL jq required for selftest"; return 1; }
  tmp=$(mktemp -d) || return 1
  ( cd "$tmp" && git init -q . && git config user.email t@t && git config user.name t \
    && echo a > f.txt && echo b > g.txt && git add . && git commit -qm init \
    && echo changed >> f.txt && echo new > u.txt ) >/dev/null 2>&1
  probe() { # $1 label, $2 command, $3 expect ask|silent
    out=$(cd "$tmp" && printf '{"tool_input":{"command":%s}}' "$(printf '%s' "$2" | jq -Rs .)" | bash "$self" 2>&1)
    case "$3" in
      ask)    printf '%s' "$out" | grep -q '"permissionDecision": *"ask"' && echo "  ok   $1" || { echo "  FAIL $1 (expected ask, got: $out)"; fail=1; } ;;
      silent) [ -z "$out" ] && echo "  ok   $1" || { echo "  FAIL $1 (expected silent, got: $out)"; fail=1; } ;;
    esac
  }
  probe "positive: checkout -- dirty file"        'git checkout -- f.txt'       ask
  probe "positive: restore dirty file"            'git restore f.txt'           ask
  probe "positive: reset --hard on dirty tree"    'git reset --hard'            ask
  probe "positive: clean -fd with untracked"      'git clean -fd'               ask
  probe "positive: chained command"               'echo hi && git checkout -- f.txt' ask
  probe "positive: git -C . reset --hard"         'git -C . reset --hard'       ask
  probe "positive: git -C <abs> from elsewhere"   "cd / && git -C $tmp reset --hard" ask
  probe "positive: cd into repo then reset"       "cd $tmp && git reset --hard" ask
  probe "positive: bash -c reset --hard"          "bash -c 'git reset --hard'"  ask
  probe "positive: checkout . on dirty tree"      'git checkout .'              ask
  probe "positive: checkout <ref> <path> dirty"   'git checkout HEAD f.txt'     ask
  probe "positive: restore -s ref of dirty file"  'git restore -s HEAD f.txt'   ask
  probe "positive: unknown path variable"         'git checkout -- "$F"'        ask
  probe "negative: checkout -- clean file"        'git checkout -- g.txt'       silent
  probe "negative: restore clean file"            'git restore g.txt'           silent
  probe "negative: restore --staged"              'git restore --staged f.txt'  silent
  probe "negative: branch switch"                 'git checkout main'           silent
  probe "negative: checkout -b"                   'git checkout -b feature/y'   silent
  probe "negative: clean dry-run"                 'git clean -n'                silent
  probe "negative: reset --soft"                  'git reset --soft HEAD~1'     silent
  probe "negative: unrelated command"             'ls -la'                      silent
  probe "negative: quoted text is not a command"  'git commit -m "undo git reset --hard"' silent
  probe "negative: grep for the command"          'grep -rn "git clean -fd" docs' silent
  probe "negative: -C a directory without a repo" 'git -C /nonexistent reset --hard' silent
  probe "positive: clean.requireForce=false -dx"  'git -c clean.requireForce=false clean -dx' ask
  probe "positive: checkout -f"                   'git checkout -f HEAD'        ask
  probe "positive: switch -f"                     'git switch -f main'          ask
  probe "positive: switch --discard-changes"      'git switch --discard-changes main' ask
  probe "positive: checkout-index -f -a"          'git checkout-index -f -a'    ask
  probe "positive: read-tree -u --reset"          'git read-tree -u --reset HEAD' ask
  probe "positive: command in a variable"         'g=git; $g reset --hard'      ask
  probe "positive: unknown variable command"      '$GIT reset --hard'           ask
  probe "positive: command -v git reset --hard"   '"$(command -v git)" reset --hard' ask
  probe "positive: which git reset --hard"        '$(which git) reset --hard'   ask
  probe "negative: command -v git status"         '"$(command -v git)" status'  silent
  probe "positive: xargs git reset --hard"        'echo HEAD | xargs git reset --hard' ask
  probe "positive: xargs git checkout --"         'echo f.txt | xargs git checkout --' ask
  probe "positive: find -exec git checkout"       'find . -name f.txt -exec git checkout -- {} \;' ask
  probe "negative: plain switch"                  'git switch develop'          silent
  probe "negative: switch -c"                     'git switch -c feature/y'     silent
  probe "negative: -c unrelated option"           'git -c core.quotePath=false diff' silent
  probe "negative: clean without force"           'git clean -d'                silent
  probe "negative: checkout-index to a prefix"    'git checkout-index -f -a --prefix=/tmp/x/' silent
  ( cd "$tmp" && git checkout -q -- f.txt && rm -f u.txt ) >/dev/null 2>&1
  probe "negative: reset --hard on clean tree"    'git reset --hard'            silent
  probe "negative: switch -f on clean tree"       'git switch -f main'          silent
  printf 'secret.local\n' >> "$tmp/.git/info/exclude" && echo 1 > "$tmp/secret.local"
  probe "positive: clean -fdx deletes ignored"    'git clean -fdx'              ask
  probe "negative: clean -fd keeps ignored"       'git clean -fd'               silent
  rm -f "$tmp/secret.local"
  ( cd "$tmp" && mkdir -p src && echo 1 > src/a && git add . && git commit -qm two && echo 2 > src/a && git commit -qam three ) >/dev/null 2>&1
  probe "positive: checkout HEAD~1 -- . (clean)"  'git checkout HEAD~1 -- .'    ask
  probe "positive: checkout HEAD~1 . (no --)"     'git checkout HEAD~1 .'       ask
  probe "positive: restore --source of a dir"     'git restore --source=HEAD~1 src' ask
  probe "negative: one file from another ref"     'git checkout HEAD~1 -- src/a' silent
  probe "negative: restore one clean file"        'git restore src/a'           silent
  probe "negative: checkout HEAD -- . (clean)"    'git checkout HEAD -- .'      silent
  deny_probe() { # $1 label, $2 payload, $3 PATH
    out=$(printf '%s' "$2" | PATH="$3" /bin/bash "$self" 2>&1); rc=$?
    if [ "$rc" -eq 2 ] && printf '%s' "$out" | grep -q 'BLOCKED'; then echo "  ok   $1"; else echo "  FAIL $1 (rc=$rc $out)"; fail=1; fi
  }
  deny_probe "fail closed: empty payload"         ''                            "$PATH"
  deny_probe "fail closed: malformed payload"     'not json'                    "$PATH"
  deny_probe "fail closed: missing python3"       '{"tool_input":{"command":"git reset --hard"}}' /nonexistent
  out=$(printf '%s' '{"tool_input":{"command":"ls"}}' | PATH=/nonexistent /bin/bash "$self" 2>&1); rc=$?
  if [ "$rc" -eq 0 ]; then echo "  ok   negative: missing python3 leaves other commands alone"; else echo "  FAIL ls without python3 (rc=$rc $out)"; fail=1; fi
  rm -rf "$tmp"
  [ "$fail" -eq 0 ] && echo "selftest PASS" || echo "selftest FAIL"
  return "$fail"
}

if [ "${1:-}" = "--selftest" ]; then selftest; exit $?; fi
run_hook
exit $?
