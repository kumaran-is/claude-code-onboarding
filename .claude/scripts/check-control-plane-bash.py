#!/usr/bin/env python3
"""PreToolUse Bash|Shell: deny shell mutation of control-plane paths.

Splits on && || ; and inspects bash -c payloads. Covers cp/mv/tee/ln, redirects,
rm/chmod, git checkout/restore of those paths, session-mcp-governance.sh --approve,
and apply-aisec-hook-registration.py without --check/--selftest/--dry-run.
Destinations are realpath-resolved (symlink / alternate path).

Brace words are expanded and globs matched on disk. git checkout / restore / rm of a
directory (`.`, `:/`) is denied only when it would change a control-plane file, and asked
when the affected files cannot be listed.

In-place editors (sed -i, perl -pi, ruby -i, yq -i, awk -i inplace), dd of=, and inline
interpreter code that writes to a protected path are denied, as are ex/vi/vim/nvim/ed on a
protected path and shell writes to ~/.gitconfig. Python (-c, heredocs) is parsed, so only
write/delete/move targets count; other interpreters are denied when code that writes names
a protected path. `$VAR` is filled in from literal assignments made by the same command.

Not a shell AST. Residual: variables set elsewhere or computed, paths built at run time inside interpreter code, script files
and sourced scripts, other writing programs (patch, tar, unzip, jq | sponge), eval,
xargs, git checkout <branch> with no path.
Failure posture: security enforcement, fails CLOSED.
Path hooks are not OS isolation. Exit 2 = deny.
Test: python3 .claude/scripts/check-control-plane-bash.py --selftest
"""
from __future__ import annotations

import glob
import importlib.util
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))


def _policy():
    from control_plane_paths import is_control_plane  # noqa: PLC0415
    return is_control_plane

REDIR = re.compile(r'(?:^|[\s;|&]|[^>\s;|&])(?:\d*)(?:>>|>\||>)\s*([^\s|&;<>]+)')
COPY_DEST_VERBS = {"cp", "install", "ln", "link", "rsync"}
MOVE_VERBS = {"mv"}
MUTATE_VERBS = {"rm", "chmod", "chown", "truncate"}
WRAPPERS = {"env", "command", "nice", "nohup", "time", "timeout", "sudo", "exec"}
SPLIT = re.compile(r"(?:&&|\|\||;|\n|(?<!&)&(?!&)|(?<![>|])\|(?!\|))")
INNER = re.compile(r"""(?:ba)?sh\s+-c\s+(['\"])(.*?)\1""", re.S)
CURL_OUT = re.compile(r'(?:^|\s)(?:-o|--output|-O|--output-document)\s+([^\s|&;<>]+)')
# One echo/printf/grep/rg/git commit with no unquoted operator and no expansion outside single quotes:
# its quoted text is data, so a `>` inside it is not a redirect. Anything else is scanned as before.
TEXT_ONLY = re.compile(r"""^[ \t]*(?:echo|printf|grep|rg|git[ \t]+commit)"""
                       r"""(?:[ \t]+(?:'[^']*'|"[^"\\$`]*"|[^\s'"\\$`|;&<>()]+))*[ \t]*$""")


def resolve(tok: str, cwd: str, root: str) -> str:
    t = tok.strip("'\"")
    t = t.replace("$CLAUDE_PROJECT_DIR", root).replace("${CLAUDE_PROJECT_DIR}", root)
    t = t.replace("$HOME", os.path.expanduser("~")).replace("${HOME}", os.path.expanduser("~"))
    if t.startswith("~/"):
        t = os.path.expanduser(t)
    if os.path.isabs(t):
        return os.path.realpath(t)
    return os.path.realpath(os.path.join(cwd or root, t))


def tokens(cmd: str) -> list[str]:
    try:
        return shlex.split(cmd, posix=True)
    except ValueError:
        return cmd.split()


def unwrap(parts: list[str]) -> list[str]:
    i = 0
    while i < len(parts):
        base = os.path.basename(parts[i])
        if base in WRAPPERS:
            i += 1
            while i < len(parts) and "=" in parts[i] and not parts[i].startswith("-"):
                i += 1
            while i < len(parts) and parts[i].startswith("-"):
                i += 1
            continue
        return parts[i:]
    return parts


def resolve_all(tok: str, cwd: str, root: str) -> list[str]:
    """Every path a word can name: brace expansion, then globs matched on disk."""
    from control_plane_paths import expand_braces  # noqa: PLC0415 - missing helper fails closed
    words = expand_braces(tok.strip("'\""))
    if words is None:
        raise ValueError("brace expansion too large")
    found: list[str] = []
    for word in words:
        path = resolve(word, cwd, root)
        found.append(path)
        if any(c in word for c in "*?["):
            found.extend(os.path.realpath(hit) for hit in glob.glob(path))
    return found


def git_out(repo: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", repo, "-c", "core.fsmonitor=false", *args], capture_output=True, text=True, timeout=5)


def git_destinations(args: list[str], cwd: str, root: str, asks: list[str]) -> list[str]:
    """Paths `git checkout|restore|rm|mv` would write in the working tree."""
    i = 0
    while i < len(args) and args[i].startswith("-"):
        if args[i] == "-C" and i + 1 < len(args):
            cwd = resolve(args[i + 1], cwd, root)
        i += 2 if args[i] in ("-C", "-c", "--git-dir", "--work-tree") else 1
    if i >= len(args) or args[i] not in {"checkout", "restore", "rm", "mv"}:
        return []
    sub, rest = args[i], args[i + 1:]
    flags, pos, source, dashdash, j = set(), [], "", -1, 0
    while j < len(rest):
        a = rest[j]
        if a == "--" and dashdash < 0:
            dashdash = len(pos)
        elif sub == "restore" and a in ("-s", "--source") and j + 1 < len(rest):
            source = rest[j + 1]
            j += 1
        elif sub == "restore" and a.startswith("--source="):
            source = a.split("=", 1)[1]
        elif a.startswith("-") and dashdash < 0:
            flags.add(a)
        else:
            pos.append(a)
        j += 1
    paths = pos
    if sub == "checkout":
        if dashdash >= 0:
            source, paths = (pos[0] if dashdash else ""), pos[dashdash:]
        elif len(pos) > 1 and not flags & {"-b", "-B", "--orphan"} and os.path.isdir(cwd) \
                and git_out(cwd, "rev-parse", "--verify", "--quiet", pos[0] + "^{tree}").returncode == 0:
            source, paths = pos[0], pos[1:]
    index_only = (sub == "restore" and flags & {"--staged", "-S"} and not flags & {"--worktree", "-W"}) \
        or (sub == "rm" and "--cached" in flags)
    found: list[str] = []
    for spec in paths:
        targets = [cwd] if spec.startswith(":/") else resolve_all(spec, cwd, root)
        for target in targets:
            broad = spec.startswith(":/") or (sub != "mv" and os.path.isdir(target))
            if not broad:
                found.append(target)
                continue
            if is_protected_dir(target, root):
                found.append(target)  # a protected directory named outright stays a direct mutation
                continue
            if index_only or not os.path.isdir(cwd):
                continue
            top = git_out(cwd, "rev-parse", "--show-toplevel")
            if top.returncode:
                continue  # not a repository: git itself will refuse
            where = spec if spec.startswith(":/") else target
            if sub == "rm":
                listed = git_out(cwd, "ls-files", "--full-name", "-z", "--", where)
            else:  # checkout never deletes files the source lacks, so leave those out
                overlay = ["--diff-filter=a"] if sub == "checkout" and source else []
                listed = git_out(cwd, "diff", "--name-only", "-z", *overlay, *([source] if source else []), "--", where)
            if listed.returncode:
                asks.append(f"git {sub} of '{spec}' could overwrite control-plane files; the affected files cannot be listed.")
                continue
            base = os.path.realpath(top.stdout.strip())
            found.extend(os.path.join(base, name) for name in listed.stdout.split("\0") if name)
    return found


def is_protected_dir(path: str, root: str) -> bool:
    return _policy()(path, root)


def destinations(cmd: str, cwd: str, root: str, asks: list[str] | None = None) -> list[str]:
    found: list[str] = []
    for m in REDIR.finditer(cmd):
        # also cut at `)` / backtick, which close a substitution around the redirect
        for word in dict.fromkeys((m.group(1), re.split(r"[)`]", m.group(1))[0])):
            if word:
                found.extend(resolve_all(word, cwd, root))
    for m in CURL_OUT.finditer(cmd):
        found.extend(resolve_all(m.group(1), cwd, root))
    return found + verb_destinations(tokens(cmd), cwd, root, asks)


def verb_destinations(argv: list[str], cwd: str, root: str, asks: list[str] | None = None) -> list[str]:
    """Paths a writing command word would change."""
    found: list[str] = []
    parts = unwrap(argv)
    if not parts:
        return found
    verb = os.path.basename(parts[0])
    args = [a for a in parts[1:] if not a.startswith("-") or a in {"--", "-"}]
    words: list[str] = []
    if verb in COPY_DEST_VERBS and args:
        words.append(args[-1])
        if verb in {"cp", "install", "ln"}:  # not rsync, where -t means --times
            words.extend(parts[i + 1] for i, a in enumerate(parts[:-1]) if a in {"-t", "--target-directory"})
            words.extend(a.split("=", 1)[1] for a in parts if a.startswith("--target-directory="))
    if verb in MOVE_VERBS | MUTATE_VERBS:
        words.extend(args)
    if verb == "tee":
        words.extend(a for a in parts[1:] if not a.startswith("-"))
    for word in words:
        found.extend(resolve_all(word, cwd, root))
    if verb == "git" and len(parts) >= 2:
        found.extend(git_destinations(parts[1:], cwd, root, asks if asks is not None else []))
    return found


INTERPRETER = re.compile(r"^(python[\d.]*|node|nodejs|deno|bun|perl|ruby|php)$")
_PARSER = None


def parser():
    """The quote- and heredoc-aware splitter of pre-bash-guard.py (a missing file fails closed)."""
    global _PARSER
    if _PARSER is None:
        sys.dont_write_bytecode = True
        spec = importlib.util.spec_from_file_location("bash_guard", Path(__file__).resolve().parent.parent / "hooks" / "pre-bash-guard.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _PARSER = module
    return _PARSER


def shell_destinations(cmd: str, cwd: str, root: str, asks: list[str] | None = None) -> list[str]:
    """destinations() of every piece of `cmd`, following `cd`."""
    out: list[str] = []
    for piece in pieces(cmd):
        toks = tokens(piece)
        if toks and os.path.basename(toks[0]) in {"cd", "pushd"} and len(toks) >= 2:
            cwd = resolve(toks[-1], cwd, root)
        out.extend(destinations(piece, cwd, root, asks))
    return out


HEREDOC_BODY = re.compile(r"""^([^\n]*?)<<-?[ \t]*(['"]?)([A-Za-z_]\w*)\2[^\n]*\n(.*?)^\t*\3[ \t]*(?=\n|\)|\Z)""", re.M | re.S)
ASSIGNMENT = r"""[A-Za-z_]\w*=(?:'[^']*'|"[^"`]*"|[^\s;&|<>()'"`])*"""
ASSIGN_STATEMENT = re.compile(rf"""(?:(?:export|readonly|local|declare|typeset)[ \t]+(?:-\w+[ \t]+)*)?"""
                              rf"""{ASSIGNMENT}(?:[ \t]+{ASSIGNMENT})*(?=[ \t]*(?:\Z|;|\n|&&|\|\|))""")
VARIABLE = re.compile(r"\$(?:\{([A-Za-z_]\w*)\}|([A-Za-z_]\w*))")
KEPT_VARS = {"HOME", "CLAUDE_PROJECT_DIR"}  # resolve() expands these itself


def python_heredocs(cmd: str) -> list[str]:
    """Bodies of the heredocs fed to a python interpreter."""
    return [m.group(4) for m in HEREDOC_BODY.finditer(cmd) if re.search(r"\bpython[\d.]*\b", m.group(1))]


def expand_assignments(cmd: str) -> str:
    """`D=.claude; echo > $D/x` -> the same command with `$D` filled in from its own literal assignments.

    Only statements that are assignments count (not `D=x cmd` prefixes). A value with any other expansion
    makes the name unknown, so `> "$LOG"` and `> "$TMPDIR/x"` stay as written."""
    known: dict[str, str] = {}

    def fill(text: str) -> str:
        return VARIABLE.sub(lambda m: known.get(m.group(1) or m.group(2), m.group(0)), text)

    def literal(raw: str) -> str | None:
        out = ""
        for part in re.findall(r"""'[^']*'|"[^"]*"|[^'"]+""", raw):
            if part.startswith("'"):
                out += part[1:-1]
                continue
            text = fill(part.strip('"'))
            if "`" in text or any((m.group(1) or m.group(2)) not in KEPT_VARS for m in VARIABLE.finditer(text)) \
                    or "$" in VARIABLE.sub("", text):
                return None
            out += text
        return out

    out, i, quote, start = [], 0, "", True
    while i < len(cmd):
        ch = cmd[i]
        if start and not quote:
            m = ASSIGN_STATEMENT.match(cmd, i)
            if m:
                for word in re.findall(ASSIGNMENT, m.group(0)):
                    name, raw = word.split("=", 1)
                    value = literal(raw)
                    if value is None:
                        known.pop(name, None)
                    else:
                        known[name] = value
                out.append(m.group(0))
                i, start = m.end(), False
                continue
            other = re.compile(r"([A-Za-z_]\w*)\+?=").match(cmd, i)
            if other:
                known.pop(other.group(1), None)  # `D=$(...)`, `D+=x`: no longer the literal we saw
        if quote != "'" and ch == "$":
            m = VARIABLE.match(cmd, i)
            if m:
                out.append(known.get(m.group(1) or m.group(2), m.group(0)))
                i, start = m.end(), False
                continue
        if ch == "\\" and quote != "'":
            out.append(cmd[i:i + 2])
            i, start = i + 2, False
            continue
        if quote:
            quote = "" if ch == quote else quote
        elif ch in "'\"":
            quote = ch
        elif ch == "#" and (i == 0 or cmd[i - 1] in " \t\n;"):
            end = cmd.find("\n", i)
            end = len(cmd) if end < 0 else end
            out.append(cmd[i:end])
            i = end
            continue
        if not quote:
            if ch in ";&|\n({":
                start = True
            elif ch not in " \t":
                start = bool(re.search(r"(?:^|[\s;&|])(then|do|else)$", cmd[max(0, i - 5):i + 1]))
        out.append(ch)
        i += 1
    return "".join(out)


def scripted_destinations(cmd: str, cwd: str, root: str, depth: int = 0, asks: list[str] | None = None) -> list[str]:
    """Paths rewritten by in-place editors, dd, and inline interpreter code."""
    from control_plane_paths import inline_write_paths, inplace_targets, python_write_targets  # noqa: PLC0415 - missing helper fails closed
    if depth > 4:
        return []
    g = parser()
    body, shell_bodies, _ = g.strip_heredocs(cmd)
    segments, nested = g.scan(body)
    found: list[str] = []
    start = cwd
    for text, _op in segments:
        parts = g.strip_prefix(g.shlex_safe(text) or [])
        if not parts:
            continue
        verb, args = os.path.basename(parts[0]), parts[1:]
        if verb in {"cd", "pushd"} and args:
            cwd = resolve(args[-1], cwd, root)
        commands = [(verb, args)]
        if verb == "find":
            starts = []
            for a in args:
                if a.startswith("-"):
                    break
                starts.append(a)
            expr, execs = g.split_find(args)
            for i, a in enumerate(expr[:-1]):
                if a in {"-fprint", "-fprint0", "-fprintf", "-fls"}:
                    found.extend(resolve_all(expr[i + 1], cwd, root))
            for flag, argv in execs:
                if argv:
                    filled = [x for a in argv for x in (starts if a == "{}" else [a])]
                    # -execdir runs inside the matches, so relative names are also tried from each start
                    for where in [cwd] + ([resolve(s, cwd, root) for s in starts] if flag.endswith("dir") else []):
                        found.extend(verb_destinations(filled, where, root, asks))
                    commands.append((os.path.basename(argv[0]), [x for a in argv[1:] for x in (starts if a == "{}" else [a])]))
        for name, rest in commands:
            for word in inplace_targets(name, rest):
                found.extend(resolve_all(word, cwd, root))
            if name == "dd":
                found.extend(resolve(a[3:], cwd, root) for a in rest if a.startswith("of="))
            if INTERPRETER.match(name):
                code = [rest[i + 1] for i, a in enumerate(rest[:-1])
                        if a in {"-c", "-p", "-r", "--eval", "--print"} or re.match(r"^-[A-Za-z]*[eE]$", a)]
                python = name.startswith("python")
                if "<<" in text:
                    code.extend((python and python_heredocs(cmd)) or [cmd])
                for source in code:
                    analysed = python_write_targets(source) if python else None
                    if analysed is None:
                        found.extend(resolve(p, cwd, root) for p in inline_write_paths(source))
                        continue
                    found.extend(resolve(p, cwd, root) for p in analysed[0] if p)
                    for run in analysed[1]:
                        found.extend(shell_destinations(run, cwd, root, asks))
                        found.extend(scripted_destinations(run, cwd, root, depth + 1, asks))
            if name in g.SHELLS:
                for i, a in enumerate(rest[:-1]):
                    if re.match(r"^-[A-Za-z]*c$", a):
                        found.extend(scripted_destinations(rest[i + 1], cwd, root, depth + 1, asks))
    for inner in nested + shell_bodies:
        for where in dict.fromkeys((start, cwd)):  # before or after any `cd` of the outer command
            found.extend(shell_destinations(inner, where, root, asks))
        found.extend(scripted_destinations(inner, cwd, root, depth + 1, asks))
    return found


def pieces(cmd: str) -> list[str]:
    out = [cmd]
    for inner in INNER.findall(cmd):
        out.append(inner[1] if isinstance(inner, tuple) else inner)
    split: list[str] = []
    for chunk in out:
        split.extend(p for p in SPLIT.split(chunk) if p.strip())
    return split or [cmd]


def collapsed(s: str) -> str:
    return s.replace("'", "").replace('"', "")


def is_approve(cmd: str) -> bool:
    c = collapsed(cmd)
    if "session-mcp-governance.sh" in c and "--approve" in c:
        return True
    if "apply-aisec-hook-registration.py" in c:
        if "--apply" in c:
            return True
        if "--check" in c or "--selftest" in c or "--dry-run" in c:
            return False
        return True
    return False


def check(cmd: str, cwd: str, root: str, asks: list[str] | None = None) -> str | None:
    """Return the deny message, or None. Undecidable cases are appended to `asks`."""
    root = os.path.realpath(root)
    if is_approve(cmd):
        return (
            "BLOCKED: agent cannot approve MCP config or apply hook registration. "
            "A human must run that from their own terminal after review. "
            "Residual: globbed or generated script names; require a human TTY outside the agent."
        )
    try:
        is_control_plane = _policy()
        from control_plane_paths import is_enforcement_state, is_lane_marker, is_user_git_config, linked_worktree  # noqa: PLC0415
    except Exception:
        return "BLOCKED: control-plane bash hook error (fail-closed)."

    def found(text: str) -> list[str]:
        out: list[str] = []
        running = cwd
        for piece in [] if TEXT_ONLY.match(text) else pieces(text):
            toks = tokens(piece)
            if toks and os.path.basename(toks[0]) in {"cd", "pushd"} and len(toks) >= 2:
                running = resolve(toks[-1], running, root)
            out.extend(destinations(piece, running, root, asks))
        return out + scripted_destinations(text, cwd, root, asks=asks)

    # The command as written, plus the same command with its own literal assignments filled in.
    for dest in (d for text in dict.fromkeys((cmd, expand_assignments(cmd))) for d in found(text)):
        tree = linked_worktree(dest, root)
        marker = is_lane_marker(dest, root)
        lane = tree or (os.path.dirname(dest) if marker else "")
        if marker or is_control_plane(dest, tree or root) or is_user_git_config(dest):
            # Edit cannot delete, rename or chmod: in a lane outside the project a person may approve those.
            separate = lane and os.path.isfile(os.path.join(lane, ".git"))  # never the main checkout
            if asks is not None and separate and not lane.startswith(root + os.sep) and not is_enforcement_state(dest, lane):
                asks.append(f"shell change of guard file {dest} in a separate worktree. Confirm.")
                continue
            return (
                f"BLOCKED: shell mutation of control-plane path {dest}. "
                "Use Edit/Write, which applies the approval tiers (git config keys: use `git config`). "
                "Residual: script files and paths built at run time."
            )
    return None


def selftest() -> int:
    fail = 0
    root = "/repo"
    blocked = [
        "cp a .claude/settings.json",
        "mv x CLAUDE.md",
        "echo hi > .mcp.json",
        "tee .claude/hooks/pre-bash-guard.py",
        "true && cp a .claude/settings.json",
        'bash -c "cp a .claude/settings.json"',
        "bash .claude/hooks/session-mcp-governance.sh --approve",
        "git checkout HEAD -- .claude/settings.json",
        "bash .claude/hooks/session-mcp-governance.sh --appr''ove",
        "cd .claude && echo x > settings.json",
        "python3 .claude/scripts/apply-aisec-hook-registration.py",
        "python3 .claude/scripts/apply-aisec-hook-registration.py --apply",
        "python3 .claude/scripts/apply-aisec-hook-registration.py --check --apply",
        "python3 .claude/scripts/apply-aisec-hook-registration.py --check --profile low-risk --apply",
        "cp a .CLAUDE/settings.json",
        "echo x>.mcp.json",
        "mv .claude/settings.json /tmp/x",
        "rm -rf .claude",
        "true\ncp a .claude/settings.json",
        "true & cp a .claude/settings.json",
        "env cp a .claude/settings.json",
        "curl -o .claude/settings.json http://example.test/x",
        "git rm .claude/settings.json",
        "git -C . rm .claude/settings.json",
        "sudo rm .claude/settings.json",
        "cp a $HOME/.claude/settings.json",
        "sed -i '' 's/a/b/' .claude/settings.json",
        "sed -i 's/a/b/' .git/config",
        "sed -E -i.bak -e 's/a/b/' CLAUDE.md",
        "perl -pi -e 's/a/b/' .claude/settings.json",
        "perl -i -pe 's/a/b/' .git/config",
        "ruby -i -pe '$_' .mcp.json",
        "yq -i '.a=1' .github/workflows/ci.yml",
        "cd .claude && sed -i s/a/b/ settings.json",
        "bash -c \"sed -i s/a/b/ .claude/settings.json\"",
        "find .claude -name '*.json' -exec sed -i s/a/b/ {} \\;",
        "python3 -c \"open('.claude/settings.json','w').write('{}')\"",
        "python3 -c \"from pathlib import Path; Path('.git/config').write_text('x')\"",
        "node -e \"require('fs').writeFileSync('.claude/settings.json', '{}')\"",
        "perl -e 'open(F, \">.git/config\"); print F 1'",
        "python3 - <<'EOF'\nopen('.claude/settings.json', 'w').write('x')\nEOF",
        "dd if=a of=.claude/settings.json",
        "echo '[alias]' >> ~/.gitconfig",
        "printf 'x' | tee -a $HOME/.config/git/config",
        # quoted text stays scanned whenever something could execute or redirect it
        'echo "a > .mcp.json" | bash',
        "eval 'echo x > .mcp.json'",
        'echo "$HOME > .mcp.json"',
        "grep x 'a' > .mcp.json",
        'git commit -m "x" > CLAUDE.md',
        'git commit -m "x" && echo y > CLAUDE.md',
        "sh -c 'echo x > .mcp.json'",
        'echo "$(echo x > .mcp.json)"',
        'echo "`echo x > .mcp.json`"',
        "echo `echo x > .mcp.json`",
        "cat <(echo x > .mcp.json)",
        "true > >(cat > .mcp.json)",
        'echo "$(cp a .claude/settings.json)"',
        'echo "$(cd .claude && cp a settings.json)"',
        'cd .claude && echo "$(echo x > settings.json)"',
        "find /tmp -name x -exec cp /tmp/x .claude/settings.json \\;",
        "find . -name x -execdir tee .mcp.json \\;",
        "find .claude -name x -execdir cp /tmp/x settings.json \\;",
        "find . -fprint .mcp.json",
        "find . -fprint0 CLAUDE.md",
        "find . -fprintf .claude/settings.json '%p'",
        "find . -fls .mcp.json",
        "ex -sc wq .mcp.json",
        "vi .claude/settings.json",
        "vim -es -c '%s/a/b/' -c wq CLAUDE.md",
        "vim -es -c 'w! .mcp.json' -c q src/app.ts",
        "nvim --headless +wq .mcp.json",
        "printf 'w\\nq\\n' | ed -s .mcp.json",
        "view -es -c 'w!' -c q .mcp.json",
        "emacs --batch .mcp.json -f save-buffer",
        "install -t .claude/hooks x.sh",
        "find . -name x.sh -exec install -t .claude/hooks {} +",
        "ln --target-directory=.claude/hooks x.sh",
        # paths held in variables the command assigns itself
        "D=.claude; echo x > $D/settings.json",
        'D=.claude && cp a "$D/settings.json"',
        "export D=.claude\ntee ${D}/settings.json",
        "A=.cla; B=\"${A}ude\"; rm -rf $B",
        "F=.mcp.json; if true; then echo x > \"$F\"; fi",
        'D="$CLAUDE_PROJECT_DIR/.github/workflows"; curl -o $D/x.yml http://example.test/x',
        "D=.claude; bash -c \"echo x > $D/settings.json\"",
        # inline code whose write, delete or move target is protected
        "python3 -c \"p='.claude/settings.json'; open(p,'w').write('x')\"",
        "python3 - <<'EOF'\np = '.claude/settings.json'\nwith open(p, mode='w') as f:\n    f.write('x')\nEOF",
        "python3 -c \"from pathlib import Path; p = Path('.claude') / 'settings.json'; p.unlink()\"",
        "python3 -c \"import pathlib; pathlib.Path('CLAUDE.md').write_text('x')\"",
        "python3 -c \"import os; os.remove('.mcp.json')\"",
        "python3 -c \"from os import remove as r; r('.mcp.json')\"",
        "python3 -c \"import shutil; shutil.copy('/tmp/a', '.claude/settings.json')\"",
        "python3 -c \"import shutil; shutil.move('/tmp/a', '.claude/hooks/x.sh')\"",
        "python3 -c \"import json; json.dump({}, open('.mcp.json','w'))\"",
        "python3 -c \"import os; os.system('echo x > .mcp.json')\"",
        "python3 -c \"import subprocess; subprocess.run(['rm', '.claude/settings.json'])\"",
        "python3 -c \"def w(p): open(p,'w').write('x')\nw('.mcp.json')\"",
        "python3 -c \"for p in ['.mcp.json']: open(p,'w').write('x')\"",
        "node -e \"const fs=require('fs'); const p='.claude/settings.json'; fs.writeFileSync(p,'{}')\"",
    ]
    allowed = [
        "echo x > \"$LOG\"",
        'make > "$TMPDIR/x" 2>&1',
        'LOG=$(mktemp); make > "$LOG"',
        "LOG=/tmp/x.log; make > $LOG",
        "D=.claude; D=build; echo x > $D/settings.json",
        "D=.claude; D=$(mktemp -d); echo x > \"$D/settings.json\"",
        "D=.claude; ls $D; echo '> $D/settings.json'",
        "D=.claude; cat $D/settings.json > build/copy.json",
        "python3 - \"$D\" <<'EOF'\nimport importlib.util, json, sys\nd = sys.argv[1]\n"
        "spec = importlib.util.spec_from_file_location('a', '.claude/skills/next-issue/scripts/check-next-auto.py')\n"
        "mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)\nitems = []\n"
        "json.dump(items, open(d + '/items.json', 'w'))\nEOF",
        "python3 -c \"import json; s=json.load(open('.claude/settings.json')); json.dump(s, open('build/out.json','w'))\"",
        "python3 -c \"import subprocess; subprocess.run(['python3', '.claude/scripts/review_state.py'], stdout=open('build/o','w'))\"",
        "python3 -c \"import shutil; shutil.copy('.claude/settings.json', 'build/settings.json')\"",
        "python3 -c \"t=open('.mcp.json').read().replace('a','b'); open('build/m.json','w').write(t)\"",
        "echo hi > /tmp/x",
        "cp a build/out",
        "git add .claude/settings.json",
        "grep CLAUDE.md",
        "python3 .claude/scripts/apply-aisec-hook-registration.py --check",
        "python3 .claude/scripts/apply-aisec-hook-registration.py --dry-run",
        "python3 .claude/scripts/apply-aisec-hook-registration.py --selftest",
        "bash .claude/hooks/session-mcp-governance.sh --selftest",
        "sed -i '' 's/a/b/' src/app.ts",
        "sed -i 's/x/CLAUDE.md/' README.md",
        "sed -n '1,5p' .claude/settings.json",
        "perl -pe 's/a/b/' .claude/settings.json",
        "yq '.a' .github/workflows/ci.yml",
        "python3 -c \"print(1)\"",
        "python3 -c \"import json; print(json.load(open('.claude/settings.json'))['model'])\"",
        "python3 -c \"open('/tmp/out.txt','w').write('x')\"",
        "node -e \"console.log(require('./.claude/settings.json').model)\"",
        "git config user.email x@invalid",
        "cat ~/.gitconfig",
        'echo "a > .mcp.json"',
        'echo "$(date)" > build.log',
        'echo "$(cat .mcp.json)"',
        "cat <(sort .mcp.json)",
        "find . -name '*.ts' -exec cp {} /tmp/backup \\;",
        "find .claude -name '*.md' -exec grep -n x {} \\;",
        "find . -name '*.ts' -fprint build/list.txt",
        "vim -es -c '%s/a/b/' -c wq src/app.ts",
        "ed -s -p '*' src/app.ts",
        'git commit -m "fix: redirect > CLAUDE.md"',
        "grep -n '> .claude/settings.json' docs/x.md",
        "python3 -c \"import json; d=json.load(open('.claude/settings.json')); print(d['x'])\"",
    ]
    for c in blocked:
        msg = check(c, root, root)
        if not msg:
            print(f"  FAIL should BLOCK: {c!r}")
            fail += 1
        else:
            print(f"  ok   block {c!r}")
    for c in allowed:
        msg = check(c, root, root)
        if msg:
            print(f"  FAIL should ALLOW: {c!r} ({msg})")
            fail += 1
        else:
            print(f"  ok   allow {c!r}")
    fail += selftest_fixture()
    print("selftest PASS" if fail == 0 else "selftest FAIL")
    return 1 if fail else 0


def selftest_fixture() -> int:
    """Broad paths and globs need a real repository."""
    import shutil
    import tempfile
    fail = 0
    root = os.path.realpath(tempfile.mkdtemp(prefix="cp-fixture-"))

    def git(*a: str) -> None:
        subprocess.run(["git", "-C", root, "-c", "user.email=t@t", "-c", "user.name=t", *a], capture_output=True, check=True)

    def write(name: str, text: str) -> None:
        os.makedirs(os.path.dirname(os.path.join(root, name)), exist_ok=True)
        with open(os.path.join(root, name), "w", encoding="utf-8") as handle:
            handle.write(text)

    def expect(cases: list[tuple[str, str]]) -> None:
        nonlocal fail
        for cmd, want in cases:
            asks: list[str] = []
            got = "deny" if check(cmd, root, root, asks) else "ask" if asks else "allow"
            print(f"  {'ok  ' if got == want else 'FAIL'} fixture {want} {cmd!r}" + ("" if got == want else f" got {got}"))
            fail += got != want

    try:
        git("init", "-q")
        for name in (".claude/settings.json", "docs/approvals/a.md", "docs/b.md", "src/app.ts", "CLAUDE.md", "app.log"):
            write(name, "1\n")
        git("add", "-A")
        git("commit", "-qm", "one")
        write("src/app.ts", "2\n")
        git("commit", "-qam", "two")
        write("src/app.ts", "3\n")
        expect([  # only application files differ: ordinary restores pass
            ("git checkout .", "allow"), ("git restore .", "allow"), ("git checkout HEAD~1 -- .", "allow"),
            ("git restore src/app.ts", "allow"), ("git checkout -- src", "allow"), ("git checkout -b feature/x", "allow"),
            ("git restore --staged .", "allow"), ("git rm -r --cached .", "allow"), ("git rm -r src", "allow"),
            ("rm -f *.log", "allow"), ("rm -rf dist build", "allow"), ("cp src/app.ts{,.bak}", "allow"),
            ("git rm -r .", "deny"), ("rm -rf .cl*", "deny"), ("rm -rf .{claude,cache}", "deny"),
            ("echo x > .claude/settings.jso?", "deny"), ("rm -f *.md", "deny"), ("cp a .cl{aud,}e/settings.json", "deny"),
            ("git checkout nosuchref -- .", "ask"),
        ])
        write(".claude/settings.json", "2\n")
        expect([("git checkout .", "deny"), ("git restore .", "deny"), ("git checkout -- :/", "deny"),
                ("cd src && git checkout -- ..", "deny"), ("git -C . restore .", "deny"), ("git checkout HEAD .", "deny"),
                ("git checkout -- src", "allow"), ("git restore --staged .", "allow")])
        git("commit", "-qam", "three")
        expect([("git checkout HEAD~1 -- .", "deny"), ("git checkout HEAD~1 .", "deny"),
                ("git restore --source=HEAD~1 .", "deny"), ("git checkout .", "allow"), ("git checkout HEAD~1 -- src", "allow")])
        # linked worktrees carry the same tiers for shell writes as for Edit
        lane = root + "-lane"
        git("worktree", "add", "-q", "-b", "lane-out", lane)
        git("worktree", "add", "-q", "-b", "lane-in", ".claude/worktrees/in")
        expect([  # outside the project the delete/rename/chmod procedure in ai-security.md stays possible: ask
            (f"echo x > {lane}/.claude/hooks/x.sh", "ask"), (f"echo x > {lane}/CLAUDE.md", "ask"),
            (f"chmod +x {lane}/.claude/hooks/x.sh", "ask"), (f"rm {lane}/.claude/hooks/x.sh", "ask"),
            (f"echo x > {lane}/docs/approvals/a.md", "deny"), (f"echo junk > {lane}/.git", "ask"),
            ("echo junk > .claude/worktrees/in/.git", "deny"),
            (f"echo x > {lane}/src/app.ts", "allow"), ("echo x > .claude/worktrees/in/src/app.ts", "allow"),
            ("echo x > .claude/worktrees/in/.claude/settings.json", "deny"), ("rm -rf .claude/worktrees/in", "deny"),
            (f"rm -rf {lane}/.claude", "ask"),
        ])
        shutil.rmtree(lane, ignore_errors=True)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    script = os.path.realpath(__file__)
    for label, payload in (("empty payload", ""), ("no command", '{"tool_input":{}}')):
        rc = subprocess.run([sys.executable, script], input=payload, capture_output=True, text=True, timeout=30).returncode
        print(f"  {'ok  ' if rc == 2 else 'FAIL'} fail closed: {label}")
        fail += rc != 2
    return fail


def main() -> int:
    if len(sys.argv) > 1 and sys.argv[1] == "--selftest":
        return selftest()
    try:
        data = json.load(sys.stdin)
        if not isinstance(data, dict):
            print("BLOCKED: malformed PreToolUse payload (fail-closed).", file=sys.stderr)
            return 2
        inp = data.get("tool_input") or {}
        if not isinstance(inp, dict):
            print("BLOCKED: malformed PreToolUse payload (fail-closed).", file=sys.stderr)
            return 2
        cmd = inp.get("command", inp.get("cmd"))
        if not isinstance(cmd, str):
            print("BLOCKED: PreToolUse payload has no command (fail-closed).", file=sys.stderr)
            return 2
        root = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
        cwd = data.get("cwd") or root
        asks: list[str] = []
        msg = check(cmd, cwd, root, asks)
        if msg:
            print(msg, file=sys.stderr)
            return 2
        if asks:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "ask",
                                                     "permissionDecisionReason": " ".join(dict.fromkeys(asks))}}))
        return 0
    except Exception:
        print("BLOCKED: control-plane bash hook error (fail-closed).", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
