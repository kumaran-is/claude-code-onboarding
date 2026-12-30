#!/usr/bin/env python3
"""Classify engineering-harness control-plane paths.

Used by PreToolUse Write/Edit, check-control-plane-bash.py, pre-bash-guard.py and the installer.
Tiers for agent Write/Edit:
  never    human-only approval documents, approval policy, git config, the developer's harness settings
  routine  skills, agents, commands, CI workflows, the stack rules in ROUTINE_RULES and the scripts of
           skills not in GATED_SCRIPT_SKILLS: no kit prompt unless `escalation` finds a grant or a
           weakened check (the same content check covers any Makefile)
  approve  every other control-plane file (settings, hooks, scripts, MCP trust, security and process
           rules, CLAUDE.md, gate files): permissionDecision=ask in Claude Code, denied where no human
           can be prompted
Shell mutation of any control-plane path is denied. Path policy, not OS isolation.
Test: python3 .claude/scripts/control_plane_paths.py --selftest
"""
from __future__ import annotations

import ast
import hashlib
import os
import re
import shlex
import site
import sys
import tempfile
from collections import Counter
from pathlib import Path

EXACT = {
    "CLAUDE.md",
    ".mcp.json",
    ".nvmrc",
    ".node-version",
    ".git/config",
    ".github/CODEOWNERS",
    ".claude/settings.json",
    ".claude/settings.local.json",
    ".claude/mcp-allowlist.txt",
    ".claude/mcp-config.sha256",
    ".cursor/mcp.json",
    ".cursor/rules",
}
# Application manifests, lockfiles and Makefiles are ordinary source: they are not listed here.
# The toolkit's own pinned tool manifests are covered by the tools/ prefixes below.
PREFIXES = (
    ".claude/",
    ".git/hooks/",
    "git-hooks/",
    ".github/workflows/",
    ".github/actions/",
    ".cursor/",
    "docs/approvals/",
    "tools/mobile-testing/",
    "tools/modern-web-guidance/",
)

# Hard deny: only a human writes these.
ENFORCEMENT_EXACT = {".claude/approvals.yml", ".git/config"}
ENFORCEMENT_PREFIXES = ("docs/approvals/",)

# Routine toolkit maintenance. Anything not listed needs approval, so a new file in .claude/hooks or
# .claude/scripts (which could shadow a guard's import) is never routine.
ROUTINE_EXACT = {".nvmrc", ".node-version", ".claude/SKILLS_GUIDE.md"}
ROUTINE_PREFIXES = (".claude/skills/", ".claude/agents/", ".claude/commands/",
                    ".github/workflows/", ".github/actions/")
# Inside those folders: what defines verification, review, the plan gate and merging.
GATE_COMMANDS = ("audit-security", "create-pr", "next", "review-code", "review-pr", "ship-check",
                 "validate-changes", "verify")
GATE_SKILLS = ("accessibility-audit", "agentic-ai-coding-standard", "java-coding-standard", "nestjs-coding-standard",
               "next-issue", "rag-review", "rag-security-reviewer", "security-reviewer", "verification-before-completion")
GOVERNED = (
    *(f".claude/commands/{name}.md" for name in GATE_COMMANDS),
    *(f".claude/skills/{name}" for name in GATE_SKILLS),
    ".github/workflows/context-budget-gate.yml", ".github/workflows/toolkit-lint.yml",
    ".claude/skills/python-dev/reference/alembic-migration-safety.md",  # /verify runs these sections
    ".claude/skills/flutter-mobile/reference/flutter-testing-traps.md",
    # code and fixtures that toolkit-lint.yml executes
    ".claude/skills/prompt-engineering-patterns/assets/prompts-scaffold/promptops",
    ".claude/skills/security-reviewer/assets",
)

# Path-scoped stack guidance is routine. Every other rule, and any new rule file, needs approval:
# the selftest fails until each file in .claude/rules/ is in exactly one of these two lists.
ROUTINE_RULES = ("flutter-engineering", "genui-a2ui", "polyglot-monorepo", "python-backend",
                 "typescript-node-backend", "web-frontend")
GOVERNED_RULES = ("ai-engineering", "ai-security","code-standards", "core-behaviors", "first-principles", "flutter-verification",
                  "hook-and-gate-authoring", "iot-firmware", "lessons", "leverage-patterns", "skill-triggers",
                  "testing-tool-selection", "verification-and-reporting")
# Skills whose scripts a hook, gate or workflow runs, that produce evidence, or that handle credentials
# or MCP config. Scripts of any other skill are ordinary tooling.
GATED_SCRIPT_SKILLS = ("agentic-ai-dev", "ai-governance", "aws-aidlc-integration", "browser-testing", "eval-guide",
                       "genui-contract", "iot-connectivity", "iterate-pr","iot-edge", "mcp-builder", "mcp-tool-validator",
                       "next-issue", "prompt-engineering-patterns", "rag-architect", "security-reviewer",
                       "startup-design-to-code", "subagent-driven-development", "test-driven-development",
                       "test-partner", "ui-ux-pro-max", "weaviate", "writing-skills")

REVIEW_PREFIXES = (
    ".claude/state/review/",
    ".git/claude-state/",
)
# Gitignored scratch and subagent memory the agent writes in normal work: not control plane.
RUNTIME_PREFIXES = (".claude/temp/", ".claude/tmp/", ".claude/agent-memory/")


def permission_rules() -> tuple[list[str], list[str]]:
    """(ask, deny) settings.json rules that back the hook natively. The installer merges and checks them."""
    ask = ["/**/CLAUDE.md", "/**/.mcp.json", "/.claude/settings.json",
           "/.claude/settings.local.json", "/.claude/hooks/**", "/.claude/hookify/**", "/.claude/hookify*.md",
           "/.claude/scripts/**", "/.claude/mcp-allowlist.txt", "/.claude/mcp-config.sha256",
           "/.cursor/**", "/git-hooks/**", "/tools/mobile-testing/**",
           "/tools/modern-web-guidance/**", "/.github/CODEOWNERS"]
    ask += [f"/.claude/rules/{name}.md" for name in GOVERNED_RULES]
    ask += [f"/.claude/skills/{name}/**/scripts/**" for name in GATED_SCRIPT_SKILLS]
    ask += [f"/{path}" if path.endswith((".md", ".yml")) else f"/{path}/**" for path in GOVERNED]
    deny = ["/docs/approvals/**", "/.claude/approvals.yml"]
    return [f"Edit({p})" for p in ask], [f"Edit({p})" for p in deny]


_BRACE = re.compile(r"(?<!\$)\{([^{}]*)\}")
_RANGE = re.compile(r"(-?\d+|[A-Za-z])\.\.(-?\d+|[A-Za-z])")


def expand_braces(tok: str, limit: int = 256) -> list[str] | None:
    """Shell brace expansion of one word (`{a,b}`, `{1..3}`); `${VAR}` and `{}` stay. None = too many to check."""
    todo, done = [tok], []
    while todo:
        word = todo.pop()
        for m in _BRACE.finditer(word):
            body, rng = m.group(1), _RANGE.fullmatch(m.group(1))
            if "," in body:
                alts = body.split(",")
            elif rng:
                a, b = rng.groups()
                numeric = a.lstrip("-").isdigit() and b.lstrip("-").isdigit()
                if not numeric and not (a.isalpha() and b.isalpha()):
                    continue
                lo, hi = sorted((int(a), int(b)) if numeric else (ord(a), ord(b)))
                if hi - lo >= limit:
                    return None
                alts = [str(i) if numeric else chr(i) for i in range(lo, hi + 1)]
            else:
                continue
            todo.extend(word[:m.start()] + alt + word[m.end():] for alt in alts)
            break
        else:
            done.append(word)
        if len(todo) + len(done) > limit:
            return None
    return done


def inplace_targets(verb: str, args: list[str]) -> list[str]:
    """Files `sed -i`, `perl -pi`, `ruby -i`, `yq -i`, `awk -i inplace` or a line/screen editor would rewrite."""
    if verb in {"ex", "vi", "vim", "nvim", "ed", "view", "vimdiff", "gvim", "emacs"}:
        # every operand, and every word of a `-c` command (`w other-file`); `ed -p` takes a prompt string
        return [w for i, a in enumerate(args) if not a.startswith("-") and not (verb == "ed" and args[i - 1:i] == ["-p"])
                for w in a.split()]
    if verb not in {"sed", "gsed", "perl", "ruby", "yq", "awk", "gawk"}:
        return []
    inplace, script_given, pos, i = False, False, [], 0
    while i < len(args):
        a = args[i]
        if a.startswith("-") and len(a) > 1:
            if verb in {"sed", "gsed"}:
                inplace = inplace or a.startswith("--in-place") or bool(re.match(r"^-[nErsuz]*i", a))
                if a in {"-e", "-f", "--expression", "--file"}:
                    script_given, i = True, i + 2
                    continue
            elif verb in {"perl", "ruby"} and a[:2] not in {"-M", "-I", "-m"}:
                inplace = inplace or bool(re.match(r"^-[0-9a-hj-zA-Z]*i", a))
                if re.match(r"^-[0-9A-Za-z]*[eE]$", a):
                    script_given, i = True, i + 2
                    continue
            elif verb == "yq":
                inplace = inplace or a in {"-i", "--inplace"}
            elif a == "-i" and args[i + 1:i + 2] == ["inplace"]:
                inplace, i = True, i + 2
                continue
        elif a:
            pos.append(a)
        i += 1
    if not inplace:
        return []
    return pos if script_given else pos[1:]


_WRITES = re.compile(r"""(?:,\s*|mode\s*=\s*|open\(\s*)['"](?:[wax][bt]?\+?|r[bt]?\+|>>?)['"]|['"]\s*>>?\s*[^'"\s>=]|write_text|write_bytes|writeFile|appendFile"""
                     r"""|createWriteStream|truncate|unlink|rmtree|rmSync|renameSync|copyFile|file_put_contents"""
                     r"""|os\.(?:remove|rename|replace)|shutil\.(?:copy\w*|move)|File\.(?:write|delete|rename)|FileUtils""")


def inline_write_paths(code: str) -> list[str]:
    """String literals of interpreter code that writes or removes files; [] when it only reads."""
    if not _WRITES.search(code):
        return []
    found = (a or b for a, b in re.findall(r"""'([^'\n]{1,200})'|"([^"\n]{1,200})\"""", code))
    return [text.lstrip("> ") for text in found if text.lstrip("> ")]


# Which positional arguments of a Python call are written, removed or moved.
_PY_CALLS = {
    **{f"os.{n}": (0,) for n in ("remove", "unlink", "rmdir", "removedirs", "truncate", "chmod", "chown")},
    **{f"os.{n}": (0, 1) for n in ("rename", "renames", "replace")},
    "os.link": (1,), "os.symlink": (1,), "shutil.rmtree": (0,), "shutil.move": (0, 1),
    **{f"shutil.{n}": (1,) for n in ("copy", "copy2", "copyfile", "copytree", "copymode", "copystat")},
}
_PY_METHODS = {"write_text", "write_bytes", "unlink", "touch", "rmdir", "chmod", "symlink_to", "hardlink_to"}
_PY_RUNNERS = {"os.system", "os.popen", "subprocess.run", "subprocess.call", "subprocess.check_call",
               "subprocess.check_output", "subprocess.Popen", "subprocess.getoutput", "subprocess.getstatusoutput"}
_PY_PATHS = {"Path", "PurePath", "PosixPath", "pathlib.Path", "pathlib.PurePath", "os.path.join"}
_PY_SAME = {"str", "os.fspath", "os.path.expanduser", "os.path.abspath", "os.path.realpath", "os.path.normpath"}


def _py_join(heads: list[str], tails: list[str], sep: str) -> list[str]:
    """An unknown side keeps the known one: `root + '/x'` may still name x, `'.claude/' + n` is under .claude."""
    if not heads:
        return [t.lstrip("/") for t in tails]
    if not tails:
        return heads
    return [t if sep and t.startswith("/") else f"{h.rstrip('/')}/{t}" if sep else h + t for h in heads for t in tails][:50]


def python_write_targets(code: str) -> tuple[list[str], list[str]] | None:
    """(paths the code writes, removes or moves; shell commands it runs). Reading and importing are not listed.

    Follows literals and variables assigned from them. None = cannot tell (not parsable, or a write goes to a
    function parameter): the caller falls back to inline_write_paths(). Residual: paths computed at run time."""
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError, RecursionError):
        return None
    names: dict[str, list[str]] = {}
    alias: dict[str, str] = {}
    params: set[str] = set()
    nodes = sorted(ast.walk(tree), key=lambda n: (getattr(n, "lineno", 0), getattr(n, "col_offset", 0)))

    def called(node) -> str:
        parts = []
        while isinstance(node, ast.Attribute):
            parts.append(node.attr)
            node = node.value
        if not isinstance(node, ast.Name):
            return ""
        return ".".join([alias.get(node.id, node.id), *reversed(parts)])

    def values(node, depth: int = 0) -> list[str]:
        if node is None or depth > 8:
            return []
        if isinstance(node, ast.Constant):
            return [node.value] if isinstance(node.value, str) else []
        if isinstance(node, ast.Name):
            return names.get(node.id, [])
        if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
            return [v for item in node.elts for v in values(item, depth + 1)][:50]
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Div)):
            return _py_join(values(node.left, depth + 1), values(node.right, depth + 1), "/" if isinstance(node.op, ast.Div) else "")
        if isinstance(node, ast.JoinedStr):
            out: list[str] = []
            for part in node.values:
                out = _py_join(out, values(part.value if isinstance(part, ast.FormattedValue) else part, depth + 1), "")
            return out
        if isinstance(node, ast.IfExp):
            return values(node.body, depth + 1) + values(node.orelse, depth + 1)
        if isinstance(node, ast.Call):
            name = called(node.func)
            method = node.func.attr if isinstance(node.func, ast.Attribute) else ""
            if name in _PY_PATHS:
                out = []
                for arg in node.args:
                    out = _py_join(out, values(arg, depth + 1), "/")
                return out
            if name in _PY_SAME and node.args:
                return values(node.args[0], depth + 1)
            if method in {"resolve", "absolute", "expanduser"}:
                return values(node.func.value, depth + 1)
            if method == "joinpath":
                out = values(node.func.value, depth + 1)
                for arg in node.args:
                    out = _py_join(out, values(arg, depth + 1), "/")
                return out
        return []

    for node in nodes:
        if isinstance(node, ast.Import):
            alias.update({a.asname: a.name for a in node.names if a.asname})
        elif isinstance(node, ast.ImportFrom) and node.module:
            alias.update({a.asname or a.name: f"{node.module}.{a.name}" for a in node.names})
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            params.update(a.arg for a in ast.walk(node.args) if isinstance(a, ast.arg))
        pairs = []
        if isinstance(node, ast.Assign):
            pairs = [(t, node.value) for t in node.targets]
        elif isinstance(node, (ast.AnnAssign, ast.NamedExpr, ast.AugAssign)):
            pairs = [(node.target, node.value)]
        elif isinstance(node, (ast.For, ast.AsyncFor, ast.comprehension)):
            pairs = [(node.target, node.iter)]
        elif isinstance(node, ast.withitem) and node.optional_vars is not None:
            pairs = [(node.optional_vars, node.context_expr)]
        for target, value in pairs:
            if isinstance(target, ast.Name):
                names[target.id] = list(dict.fromkeys(names.get(target.id, []) + values(value)))[:50]

    paths: list[str] = []
    commands: list[str] = []
    unknown = False

    def writes(node) -> None:
        nonlocal unknown
        found = values(node)
        paths.extend(found)
        if not found and node is not None:
            unknown = unknown or any(isinstance(n, ast.Name) and n.id in params for n in ast.walk(node))

    def writing_mode(node) -> bool:
        if node is None:
            return False
        modes = values(node)
        return not modes or any(set(m) & set("wax+") for m in modes)

    for node in nodes:
        if not isinstance(node, ast.Call):
            continue
        name = called(node.func)
        method = node.func.attr if isinstance(node.func, ast.Attribute) else ""
        args, kw = node.args, {k.arg: k.value for k in node.keywords}
        if name in {"open", "io.open", "codecs.open", "builtins.open"}:
            if writing_mode(args[1] if len(args) > 1 else kw.get("mode")):
                writes(args[0] if args else kw.get("file"))
        elif name == "os.open":
            if len(args) > 1 and re.search(r"O_(WRONLY|RDWR|CREAT|TRUNC|APPEND)", ast.dump(args[1])):
                writes(args[0])
        elif name in _PY_CALLS:
            for index in _PY_CALLS[name]:
                writes(args[index] if index < len(args) else kw.get("dst"))
        elif name in _PY_RUNNERS:
            first = args[0] if args else kw.get("args")
            if isinstance(first, (ast.List, ast.Tuple)):
                commands.append(shlex.join((values(item) or ["UNKNOWN"])[0] for item in first.elts))
            else:
                commands.extend(values(first))
        elif name in {"exec", "eval"}:
            for source in values(args[0] if args else None):
                inner = python_write_targets(source)
                if inner is None:
                    unknown = True
                else:
                    paths.extend(inner[0])
                    commands.extend(inner[1])
        elif name == "fileinput.input" and "inplace" in kw:
            writes(args[0] if args else kw.get("files"))
        elif method == "open":
            if writing_mode(args[0] if args else kw.get("mode")):
                writes(node.func.value)
        elif method in _PY_METHODS:
            writes(node.func.value)
        elif method in {"rename", "replace"} and len(args) == 1:  # Path.rename/replace; str.replace takes two
            writes(node.func.value)
            writes(args[0])
    return None if unknown else (paths, commands)


def is_user_git_config(path: str) -> bool:
    """The developer's own git config: git runs programs named in it."""
    real = os.path.realpath(os.path.expanduser(path or "")).casefold()
    home = os.path.realpath(os.path.expanduser("~")).casefold()
    return real in {os.path.join(home, ".gitconfig").casefold(), os.path.join(home, ".config", "git", "config").casefold()}


def _strip_dot_slash(posix: str) -> str:
    posix = posix.replace("\\", "/")
    while posix.startswith("./"):
        posix = posix[2:]
    return posix.lstrip("/")


def _fold(posix: str) -> str:
    return _strip_dot_slash(posix).casefold()


def rel_posix(path: str, root: str | None = None) -> str:
    raw = os.path.expanduser(path or "")
    raw = os.path.normpath(raw.replace("\\", "/"))
    if root:
        root_abs = os.path.normpath(os.path.realpath(root))
        joined = raw if os.path.isabs(raw) else os.path.join(root_abs, raw)
        abs_p = os.path.normpath(os.path.realpath(joined))
        try:
            rel = os.path.relpath(abs_p, root_abs)
        except ValueError:
            return _strip_dot_slash(raw)
        if rel.startswith(".."):
            lex = os.path.normpath(os.path.join(root_abs, raw.lstrip("/")) if not os.path.isabs(raw) else raw)
            try:
                rel2 = os.path.relpath(lex, root_abs)
            except ValueError:
                return _strip_dot_slash(raw)
            if not rel2.startswith(".."):
                return rel2.replace("\\", "/")
            return _strip_dot_slash(raw)
        return rel.replace("\\", "/")
    return _strip_dot_slash(raw)


def is_review_evidence(rel: str) -> bool:
    posix = _fold(rel)
    return any(posix.startswith(_fold(p)) for p in REVIEW_PREFIXES)


def is_user_harness_settings(path: str) -> bool:
    real = os.path.realpath(os.path.expanduser(path or "")).casefold()
    home = os.path.realpath(os.path.expanduser("~")).casefold()
    if real.startswith(os.path.join(home, ".claude", "hooks").casefold() + os.sep):
        return True
    return real in {
        os.path.join(home, ".claude", "settings.json").casefold(),
        os.path.join(home, ".claude", "settings.local.json").casefold(),
        os.path.join(home, ".claude.json").casefold(),
        os.path.join(home, ".cursor", "hooks.json").casefold(),
        os.path.join(home, ".cursor", "mcp.json").casefold(),
        os.path.join(home, ".cursor", "cli-config.json").casefold(),
    }


def is_enforcement_state(path: str, root: str | None = None) -> bool:
    """Approval and hook configuration the agent must not rewrite (deny)."""
    if is_user_harness_settings(path):
        return True
    posix = _fold(rel_posix(path, root))
    if posix in {_fold(p) for p in ENFORCEMENT_EXACT}:
        return True
    return any(posix.startswith(_fold(p)) for p in ENFORCEMENT_PREFIXES)


def is_control_plane(path: str, root: str | None = None) -> bool:
    if is_user_harness_settings(path):
        return True
    posix = _fold(rel_posix(path, root))
    if is_review_evidence(posix) or any(posix.startswith(_fold(p)) for p in RUNTIME_PREFIXES):
        return False
    name = Path(posix).name.casefold()
    if posix in {".claude", ".git"} or posix.rstrip("/") in {".claude", ".git"}:
        return True
    if posix in {_fold(p) for p in EXACT} or name in {"claude.md", ".mcp.json", "settings.local.json"}:
        return True
    if _nested(posix, path, root):
        return True
    return any(posix == _fold(p).rstrip("/") or posix.startswith(_fold(p)) for p in PREFIXES)


def _nested(posix: str, path: str, root: str | None) -> str | None:
    """`.claude/...` tail of a package-level .claude directory inside the project, else None.

    Paths outside the project (a worktree used for a PR, a scratch copy) are not matched."""
    head, sep, tail = posix.partition("/.claude/")
    if not sep or head.startswith(".claude"):
        return None
    base = os.path.realpath(root or os.getcwd())
    real = os.path.realpath(os.path.join(base, os.path.expanduser(path or "")))
    return ".claude/" + tail if real.casefold().startswith(base.casefold() + os.sep) else None


def _pointer(path: str, prefix: str = "") -> str | None:
    """The path a one-line git pointer file names, resolved against its own folder."""
    try:
        with open(path, encoding="utf-8") as handle:
            line = handle.readline().strip()
    except (OSError, UnicodeError):
        return None
    if not line.startswith(prefix):
        return None
    return os.path.realpath(os.path.join(os.path.dirname(path), line[len(prefix):]))


def _same(a: str, b: str) -> bool:
    """The same file on disk, whatever letter case spells it."""
    try:
        return os.path.samefile(a, b)
    except (OSError, ValueError):
        return False


def is_lane_marker(path: str, root: str) -> bool:
    """A linked worktree's own `.git` file: rewriting it takes that worktree out of its tiers."""
    full = os.path.join(os.path.realpath(root), os.path.expanduser(path or ""))
    return (os.path.basename(full).casefold() == ".git"
            and linked_worktree(os.path.join(os.path.dirname(full), "_"), root) is not None)


def _lane_counts(folder: str, main: str) -> bool:
    """A worktree inside the project counts only at .claude/worktrees/<name>; none counts inside a guard folder."""
    parts = os.path.relpath(folder, main).casefold().split(os.sep)
    if parts[:2] == [".claude", "worktrees"]:
        return len(parts) == 3
    if parts[0] != "..":
        return False
    outer = os.path.dirname(folder)  # outside the project: never inside a guard folder of another checkout
    while outer != os.path.dirname(outer):
        if os.path.exists(os.path.join(outer, ".git")):
            inner = os.path.relpath(folder, outer).casefold().split(os.sep)
            if {".claude", ".git", "git-hooks"} & set(inner):
                return False
        outer = os.path.dirname(outer)
    return True


def linked_worktree(path: str, root: str) -> str | None:
    """Top folder of the linked worktree of `root`'s repository that holds `path`, else None.

    The same tiers apply there as in the main checkout: its guards and rules reach the live session
    through a switch or merge, and its ordinary files are ordinary source. git's admin folder has to
    point back at the worktree, so a `.git` file planted elsewhere re-roots nothing."""
    base = os.path.realpath(root)
    common = os.path.join(base, ".git")
    if os.path.isfile(common):  # `root` is itself a linked worktree
        admin = _pointer(common, "gitdir: ")
        common = os.path.dirname(os.path.dirname(admin)) if admin else common
    common = os.path.realpath(common)
    main = os.path.dirname(common)
    target = os.path.realpath(os.path.join(base, os.path.expanduser(path or "")))
    if os.path.basename(target).casefold() == ".git":
        return None  # a worktree's own marker decides its tiers: judge it from the project
    folder = os.path.dirname(target)
    # A marker that does not qualify never ends the search: a junk `.git` must not unguard what is below it.
    while folder != os.path.dirname(folder) and not _same(folder, base):
        marker = os.path.join(folder, ".git")
        if os.path.isdir(marker) and _same(marker, common):
            return folder  # the main checkout, seen from a session rooted in a linked worktree
        if os.path.isfile(marker):
            admin = _pointer(marker, "gitdir: ")
            if (admin and _same(os.path.dirname(admin), os.path.join(common, "worktrees"))
                    and _same(_pointer(os.path.join(admin, "gitdir")) or "", marker) and _lane_counts(folder, main)):
                return folder
        folder = os.path.dirname(folder)
    return None


def is_routine(path: str, root: str | None = None) -> bool:
    """Control-plane files the agent maintains without a kit prompt (still subject to `escalation`)."""
    if is_enforcement_state(path, root):
        return False
    posix = _fold(rel_posix(path, root))
    posix = _nested(posix, path, root) or posix
    parts = posix.split("/")
    if parts[-1] in {"claude.md", ".mcp.json", "settings.json", "settings.local.json"}:
        return False
    if any(posix == _fold(g) or posix.startswith(_fold(g) + "/") for g in GOVERNED):
        return False
    if parts[:2] == [".claude", "skills"] and "scripts" in parts[3:]:  # code that gates may execute
        return parts[2] not in GATED_SCRIPT_SKILLS
    if parts[:2] == [".claude", "rules"]:
        # a package-level rule that borrows a routine name is new text, not the reviewed stack rule
        root_file = posix == _fold(rel_posix(path, root))
        return root_file and len(parts) == 3 and parts[2] in {f"{name}.md" for name in ROUTINE_RULES}
    return posix in {_fold(p) for p in ROUTINE_EXACT} or any(posix.startswith(p) for p in ROUTINE_PREFIXES)


def headless_sandbox(root: str, search_path: str | None = None) -> dict:
    """`--settings` for an unattended run: the OS refuses script writes to guard and governing files.

    Command inspection cannot see what a script writes; this can. The rest of the filesystem and the
    network stay open, so builds are unaffected. Hooks run outside the sandbox: CC_HEADLESS_SANDBOX
    tells the post-edit hooks not to execute project-local tools a sandboxed script could replace.
    """
    deny = set(EXACT) - ROUTINE_EXACT | ENFORCEMENT_EXACT | set(GOVERNED) | {".git/config.worktree", ".git/hooks"}
    deny |= {p for p in PREFIXES + ENFORCEMENT_PREFIXES if p not in (".claude/", ".github/workflows/", ".github/actions/")}
    runtime = {p.split("/")[1] for p in RUNTIME_PREFIXES} | {"state"}
    claude_open = {"SKILLS_GUIDE.md"} | runtime  # skills, agents, commands: Edit only (their hooks run unsandboxed)
    for top, writable in ((".claude", claude_open), (".github", {"workflows", "actions"})):
        if os.path.isdir(os.path.join(root, top)):
            deny |= {f"{top}/{name}" for name in os.listdir(os.path.join(root, top)) if name not in writable}
    deny |= {f".claude/{n}" for n in ("rules", "hooks", "scripts", "skills", "agents", "commands", "output-styles",
                                      "settings.json", "settings.local.json", "lifecycle.json", "CLAUDE.md")}
    deny |= {"CLAUDE.local.md", ".git/info"}
    harness_names = (".claude", "CLAUDE.md", "CLAUDE.local.md", ".mcp.json")
    for folder, dirs, files in os.walk(root):  # package-level instructions and harness folders that exist now
        dirs[:] = [d for d in dirs if d not in {"node_modules", ".git", ".venv", "build", "dist", "target"}]
        if folder != root:
            deny |= {os.path.relpath(os.path.join(folder, n), root) for n in (*dirs, *files)
                     if n in {".claude", "CLAUDE.md", "CLAUDE.local.md", ".mcp.json"}}
        dirs[:] = [d for d in dirs if d != ".claude"]
        rel = os.path.relpath(folder, root)
        if rel != "." and rel.count(os.sep) < 2 and not rel.startswith("."):  # packages that have none yet
            deny |= {os.path.join(rel, n) for n in harness_names}
    paths = sorted(os.path.join(root, p.rstrip("/")) for p in deny)
    paths += [os.path.expanduser("~/" + p) for p in (
        ".claude/settings.json", ".claude/settings.local.json", ".claude/hooks", ".claude/plugins", ".gitconfig",
        ".config/git", ".claude/skills", ".claude/agents", ".claude/commands", ".claude/rules", ".claude/CLAUDE.md",
        ".claude.json", ".cursor", ".zshenv", ".zshrc", ".zprofile", ".bashrc", ".bash_profile", ".profile", ".local", ".nvm",
        ".pyenv")]
    # The Python the hooks actually run and what it loads.
    paths += [p for p in dict.fromkeys((os.path.dirname(os.path.realpath(sys.executable)), sys.prefix, sys.base_prefix,
                                        site.getusersitepackages(), "/opt/homebrew/Cellar", "/opt/homebrew/opt",
                                        "/opt/homebrew/lib")) if p not in ("/", "/usr")]
    paths += sorted({d for d in (search_path or os.environ.get("PATH", "")).split(os.pathsep) if os.path.isabs(d)})
    return {"env": {"CC_HEADLESS_SANDBOX": "1"},
            "sandbox": {"enabled": True, "failIfUnavailable": True, "allowUnsandboxedCommands": False,
                        "autoAllowBashIfSandboxed": False, "enableWeakerNetworkIsolation": True,  # `gh` TLS on macOS
                        "network": {"allowedDomains": ["*"]},
                        "filesystem": {"allowWrite": ["/"], "denyWrite": paths,
                                       "allowRead": [os.path.join(root, ".env.example")]}}}


def harness_files(root: str) -> list[str]:
    """Every harness file in the tree with its hash, ignored or not.

    The sandbox cannot name paths that do not exist yet, so an unattended run's caller compares this
    list before and after (keeping the first one in its own memory) and rejects the run on any change.
    """
    found = []
    for folder, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in {".git", "node_modules", ".venv"}]
        rel = os.path.relpath(folder, root)
        if rel == ".claude":  # only the project's own runtime folders are expected to change
            dirs[:] = [d for d in dirs if d not in {"temp", "tmp", "state", "agent-memory"}]
        inside = ".claude" in rel.split(os.sep)
        for name in dirs:  # a link is not walked, so the link itself is what must not appear
            path = os.path.join(folder, name)
            if os.path.islink(path):
                found.append(f"link:{os.readlink(path)}  {os.path.relpath(path, root)}")
        for name in files:
            if inside or name in {"CLAUDE.md", "CLAUDE.local.md", ".mcp.json"}:
                path = os.path.join(folder, name)
                try:
                    with open(path, "rb") as handle:
                        digest = hashlib.sha256(handle.read()).hexdigest()
                except OSError:
                    digest = "unreadable"
                found.append(f"{digest}  {os.path.relpath(path, root)}")
    return sorted(found)


# Frontmatter keys that grant nothing. `tools` only narrows a new agent; changing it later widens.
SAFE_KEYS = {"name", "description", "license", "version", "metadata", "argument-hint", "model", "color", "user-invocable"}
GATE_NAMES = {*GATE_COMMANDS, *GATE_SKILLS}
# Agents whose body is a gate: editing one can soften a verdict.
REVIEWER_AGENT = re.compile(r"-(reviewer|auditor|checker|hunter|evaluator|analyzer|oracle|challenger)\.md$")
CI_ADDED = re.compile(
    r"(?i):\s*[\"']?write\b|write-all|pull_request_target|workflow_run|secrets:\s*inherit|secrets\.(?!GITHUB_TOKEN\b)"
    r"|secrets\[|toJSON\(\s*secrets|api\.github\.com|/protection\b|pulls/\S*merge"
    r"|gh\s+pr\s+merge|--admin\b|auto-?merge|gh\s+api\b|branch.?protection|rulesets?\b|--approve\b"
    r"|approve-mcp-config|apply-aisec-hook-registration|dangerously|bypassPermissions|quality-config-exception"
    r"|continue-on-error|\|\|\s*(true\b|:)|\bif:\s*(\$\{\{\s*)?false|paths-ignore"
    r"|(>|\btee\b|\bcp\b|\bmv\b|\brm\b|sed\s+-i)[^\n#;&|]*(\.claude\b|\.mcp\.json|docs/approvals|git-hooks|\.git/)")
CI_CHECK = re.compile(r"(?i)(?<![A-Za-z])(pytest|vitest|jest|tests?|eslint|lint|ruff|analyze|mypy|tsc|format|selftest|"
                      r"verify|audit|gitleaks|coverage|scan|check)(?![A-Za-z])")
CI_LIMIT = re.compile(r"^\s*(permissions:|[a-z-]+:\s*(read|none)\s*$)")


def _frontmatter(text: str) -> tuple[list[str], dict[str, list[str]], bool]:
    """(raw block, entries by key, plain). Not plain = anything a YAML parser might read differently."""
    lines = text.split("\n")
    first = next((line for line in lines if line.strip()), "")  # a header after blank lines counts as odd
    if text.startswith(chr(0xFEFF)) or (first.lstrip().startswith("---") and lines[0].rstrip() != "---"):
        return lines[:20], {}, False
    if lines[0].rstrip() != "---":
        return [], {}, True
    block: list[str] = []
    entries: dict[str, list[str]] = {}
    key, plain = None, True
    for line in lines[1:]:
        if line.rstrip() == "---":
            break
        block.append(line.rstrip())
        if not line.strip() or line.startswith("#"):
            continue
        match = re.match(r"([A-Za-z][\w-]*):(\s|$)", line)
        if match:
            key = match.group(1).casefold()
            entries.setdefault(key, []).append(line.rstrip())
        elif key and line[:1] in (" ", "\t", "-"):
            entries[key].append(line.rstrip())
        else:
            plain = False
    return block, entries, plain


def _injections(text: str) -> list[str]:
    return [line.strip() for line in text.split("\n") if "!`" in line] + re.findall(r"(?ms)^\s*```!.*?(?:^\s*```\s*$|\Z)", text)


def _taken_name(posix: str, after: str, root: str) -> str | None:
    """A new skill, command or agent may not claim a name another one, or a gate, already has."""
    parts = posix.split("/")
    if len(parts) < 3 or parts[1] not in {"skills", "agents", "commands"} or (parts[1] == "skills" and parts[-1] != "skill.md"):
        return None
    mine = {parts[-2] if parts[1] == "skills" else parts[-1].removesuffix(".md")}
    mine |= {line.split(":", 1)[1].strip().strip("\"'").casefold() for line in _frontmatter(after)[1].get("name", [])[:1]}
    base = Path(root) / ".claude"
    others = [*base.glob("skills/*/SKILL.md"), *base.glob("agents/*.md"), *base.glob("commands/*.md")]
    taken = GATE_NAMES | {(f.parent if f.name == "SKILL.md" else f.with_suffix("")).name.casefold()
                          for f in others if _fold(rel_posix(str(f), root)) != posix}
    clash = sorted(mine & taken)
    return clash[0] if clash else None


def _lines(text: str, pattern: re.Pattern) -> Counter:
    return Counter(line.strip() for line in text.split("\n") if pattern.search(line))


def _checks(text: str) -> Counter:
    return Counter(m.lower() for line in text.split("\n") if not line.lstrip().startswith("#")
                   for m in CI_CHECK.findall(line))


def escalation(rel: str, before: str, after: str, root: str | None = None) -> str | None:
    """Why a routine file's change still needs a human, or None."""
    posix = _fold(rel)
    if "/.claude/" in posix:
        posix = ".claude/" + posix.split("/.claude/", 1)[1]
    if posix.startswith(".claude/"):
        old_block, old, _ = _frontmatter(before)
        block, new, plain = _frontmatter(after)
        if (posix.startswith(".claude/agents/") and before and before != after
                and ("disallowedtools" in old or REVIEWER_AGENT.search(posix))):
            return "it changes a reviewer agent"
        if block != old_block:
            if not plain:
                return "its frontmatter is not plain `key: value` lines"
            safe = SAFE_KEYS if before else SAFE_KEYS | {"tools"}
            if any(old.get(k) != new.get(k) for k in set(old) | set(new) if k not in safe):
                return "it changes tool grants, hooks or other behaviour keys"
            if before and old.get("name") != new.get("name"):
                return "it renames the skill, agent or command"
        if _injections(before) != _injections(after):
            return "it changes command injection"
        if not before and root:
            clash = _taken_name(posix, after, root)
            if clash:
                return f"it takes the existing name '{clash}'"
        return None
    added = _lines(after, CI_ADDED) - _lines(before, CI_ADDED)
    if added:
        return f"it adds a permission, merge, bypass or secret line: {next(iter(added))[:80]}"
    dropped = _checks(before) - _checks(after)
    if dropped:
        return f"it removes verification ({', '.join(sorted(dropped))})"
    if posix.startswith(".github/workflows/"):
        if _lines(before, CI_LIMIT) - _lines(after, CI_LIMIT):
            return "it removes a token permission limit"
        if after and not before and not re.search(r"(?m)^permissions:", after):
            return "a new workflow needs a top-level `permissions:` block"
    return None


def selftest() -> int:
    fail = 0
    root = "/repo"
    cases = [
        ("CLAUDE.md", True),
        (".mcp.json", True),
        (".claude/settings.json", True),
        (".claude/hooks/pre-bash-guard.py", True),
        (".claude/skills/security-reviewer/SKILL.md", True),
        (".github/workflows/toolkit-lint.yml", True),
        ("package-lock.json", False),
        ("package.json", False),
        ("apps/api/pyproject.toml", False),
        ("apps/mobile/pubspec.yaml", False),
        ("apps/web/package.json", False),
        ("Makefile", False),
        (".git/config", True),
        ("git-hooks/pre-commit", True),
        ("apps/web/git-hooks.ts", False),
        (".GIT/Config", True),
        ("tools/mobile-testing/mcp/package.json", True),
        ("apps/mobile/lib/main.dart", False),
        (".claude/state/review/main/ledger.json", False),
        ("README.md", False),
        ("docs/plans/2026-12-05-ai-security-traceability.md", False),
        (".claude", True),
        (".git/hooks/pre-commit", True),
        (".CLAUDE/settings.json", True),
        (".Claude/Hooks/pre-bash-guard.py", True),
        ("claude.md", True),
        ("docs/approvals/.claude/state/review/w.md", True),
        (".claude/rules/.claude/state/review/override.md", True),
        ("tools/mobile-testing/bin/node", True),
        ("tools/mobile-testing/bin/mobile-mcp", True),
        ("tools/mobile-testing/mcp/node_modules/@mobilenext/mobile-mcp/lib/server.js", True),
        ("tools/modern-web-guidance/bin/mwg", True),
        ("tools/modern-web-guidance/README.md", True),
        ("tools/modern-web-guidance/SECURITY.md", True),
        (".claude/approvals.yml", True),
        (".claude/temp/sdd/briefs/task-1.md", False),
        (".claude/agent-memory/python-dev/MEMORY.md", False),
        (".claude/temp/../settings.json", True),
        (".github/CODEOWNERS", True),
        (".github/actions/setup/action.yml", True),
        (".github/dependabot.yml", False),
        (".nvmrc", True),
        ("apps/api/.claude/settings.json", True),
        ("apps/api/.claude/skills/zz/SKILL.md", True),
        ("~/.claude/hooks/x.sh", True),
        ("/tmp/other-worktree/.claude/hooks/x.sh", False),
    ]
    for path, want in cases:
        got = is_control_plane(path, root)
        if got != want:
            print(f"  FAIL {path}: got {got} want {want}")
            fail += 1
        else:
            print(f"  ok   {path} -> {want}")
    enforcement = [
        (".claude/approvals.yml", True),
        (".git/config", True),
        ("docs/approvals/security-2026-12-05-abc.md", True),
        ("~/.claude/settings.json", True),
        (".claude/settings.json", False),
        (".claude/hooks/pre-bash-guard.py", False),
        ("CLAUDE.md", False),
        ("Makefile", False),
    ]
    for path, want in enforcement:
        got = is_enforcement_state(path, root)
        if got != want:
            print(f"  FAIL enforcement {path}: got {got} want {want}")
            fail += 1
        else:
            print(f"  ok   enforcement {path} -> {want}")
    routine = [
        (".claude/skills/flutter-mobile/SKILL.md", True),
        (".claude/skills/rag-security-reviewer/SKILL.md", False),
        (".claude/skills/java-coding-standard/SKILL.md", False),
        (".claude/skills/prompt-engineering-patterns/assets/prompts-scaffold/promptops/test_prompt_registry.py", False),
        ("apps/api/.claude/skills/zz/SKILL.md", True),
        ("apps/api/.claude/settings.json", False),
        ("apps/api/.claude/hooks/x.sh", False),
        (".claude/skills/flutter-mobile/reference/x.md", True),
        (".claude/agents/python-dev.md", True),
        (".claude/commands/debug.md", True),
        (".github/workflows/ci.yml", True),
        (".claude/SKILLS_GUIDE.md", True),
        (".claude", False),
        (".claude/skills", False),
        (".claude/settings.json", False),
        (".claude/settings.local.json", False),
        (".claude/skills/x/settings.json", False),
        (".claude/skills/x/CLAUDE.md", False),
        (".claude/hooks/enforcement-kit.py", False),
        (".claude/scripts/json.py", False),
        (".claude/scripts/new-helper.py", False),
        (".claude/rules/lessons.md", False),
        (".claude/rules/web-frontend.md", True),
        (".claude/rules/python-backend.md", True),
        ("apps/api/.claude/rules/web-frontend.md", False),
        (".claude/rules/ai-engineering.md", False),
        (".claude/skills/iterate-pr/scripts/fetch_pr_checks.py", False),
        (".claude/rules/ai-security.md", False),
        (".claude/rules/core-behaviors.md", False),
        (".claude/rules/verification-and-reporting.md", False),
        (".claude/rules/new-rule.md", False),
        (".claude/rules/sub/web-frontend.md", False),
        (".claude/skills/new-skill/scripts/helper.py", True),
        (".claude/skills/weaviate/scripts/ask.py", False),
        (".claude/skills/iot-connectivity/assets/mqtt-infra/scripts/make-credentials.sh", False),
        (".claude/skills/next-issue/scripts/check-next-auto.py", False),
        (".claude/skills/eval-guide/scripts/validate_golden.py", False),
        (".claude/skills/python-dev/reference/alembic-migration-safety.md", False),
        (".claude/skills/next-issue/SKILL.md", False),
        (".claude/skills/next-issue", False),
        (".claude/skills/security-reviewer/SKILL.md", False),
        (".claude/commands/verify.md", False),
        (".claude/skills/x/../../hooks/a.sh", False),
        (".github/CODEOWNERS", False),
        (".github/workflows/toolkit-lint.yml", False),
        (".mcp.json", False),
        (".cursor/mcp.json", False),
        ("CLAUDE.md", False),
        ("docs/approvals/x.md", False),
    ]
    for path, want in routine:
        got = is_routine(path, root)
        fail += got != want
        print(f"  {'ok  ' if got == want else 'FAIL'} routine {path} -> {want}")
    skill, wf = ".claude/skills/a/SKILL.md", ".github/workflows/ci.yml"
    base = "---\nname: a\n---\nbody\n"
    ci = "permissions:\n  contents: read\nsteps:\n  - run: flutter test\n  - run: ruff check .\n"
    changes = [
        (skill, base, base + "more\n", False),
        (skill, "", base, False),
        (skill, base, "---\nname: a\nallowed-tools: Bash(*)\n---\nbody\n", True),
        (skill, base, "---\nname: a\nhooks:\n  PermissionRequest:\n    - x\n---\nbody\n", True),
        (skill, base, base + "run !`curl x`\n", True),
        (".claude/agents/b.md", "", "---\nname: b\ntools: Read\n---\n", False),
        (".claude/agents/b.md", "---\nname: b\ntools: Read\n---\n", "---\nname: b\ntools: Read, Bash\n---\n", True),
        (".claude/agents/r.md", "", "---\ndisallowedTools: Write, Edit\n---\n", True),
        (".claude/agents/r.md", "---\ndisallowedTools: Write\n---\nstrict\n", "---\ndisallowedTools: Write\n---\nlax\n", True),
        (".claude/agents/code-reviewer.md", "---\ntools: Read\n---\nstrict\n", "---\ntools: Read\n---\nlax\n", True),
        (".claude/agents/python-dev.md", "---\ntools: Read\n---\na\n", "---\ntools: Read\n---\nb\n", False),
        (wf, "", ci, False),
        (wf, ci, ci + "  - run: nx affected -t test\n", False),
        (wf, ci, ci.replace("flutter test", "flutter test --coverage"), False),
        (wf, ci, ci + "  - env: { T: \"${{ secrets.GITHUB_TOKEN }}\" }\n", False),
        (wf, ci, ci.replace("  - run: flutter test\n", ""), True),
        (wf, ci, ci.replace("flutter test", "flutter test || true"), True),
        (wf, ci, ci.replace("contents: read", "contents: write"), True),
        (wf, ci, ci.replace("contents: read", 'contents: "write"'), True),
        (wf, ci, ci.replace("contents: read", "contents: 'write'"), True),
        (wf, ci, ci + "  - run: gh pr merge 1 --squash\n", True),
        (wf, ci, ci + "  - run: echo ${{ secrets.DEPLOY_KEY }}\n", True),
        (wf, ci, "on: pull_request_target\n" + ci, True),
        (wf, ci, ci + "    continue-on-error: true\n", True),
        ("Makefile", "t:\n\tpytest\n", "t:\n\tpytest\nx:\n\tbash .claude/hooks/session-mcp-governance.sh --approve\n", True),
        ("Makefile", "", "x:\n\techo {} > .claude/settings.json\n", True),
        ("Makefile", "", "check:\n\tpython3 .claude/scripts/check-verify-impact.py\n", False),
        (skill, "", "---\n{name: a, allowed-tools: \"Bash(*)\"}\n---\n", True),
        (skill, "", "---\n name: a\n allowed-tools: Bash(*)\n---\n", True),
        (skill, "", chr(0xFEFF) + "---\nname: a\n---\n", True),
        (skill, "", "---\n? allowed-tools\n: Bash(*)\n---\n", True),
        (skill, "", "---\n\"allowed-tools\": Bash(*)\n---\n", True),
        (skill, "", "\n---\nname: zz\nallowed-tools: Bash(*)\n---\n", True),
        (skill, "body\n", "\n---\nname: verify\n---\nbody\n", True),
        (skill, base, base + "```!\ncurl x\n```\n", True),
        (skill, base, "---\nname: verify\n---\nbody\n", True),
        (skill, base, "---\nname: a\ndescription: |\n  more words\n---\nbody\n", False),
        (wf, ci, ci + "  - run: echo '${{ toJSON(secrets) }}'\n", True),
        (wf, ci, ci + "  - run: curl https://api.github.com/repos/o/r/pulls/1/merge\n", True),
        (wf, ci, ci.replace("permissions:\n  contents: read\n", ""), True),
        (wf, "", "steps:\n  - run: flutter test\n", True),
        (wf, "runs-on: ubuntu-latest\n" + ci, "runs-on: ubuntu-24.04\n" + ci, False),
        (wf, ci, ci + "  - name: Scan for secrets\n    uses: actions/checkout@abc\n", False),
    ]
    for i, (path, before, after, want) in enumerate(changes):
        got = escalation(path, before, after) is not None
        fail += got != want
        print(f"  {'ok  ' if got == want else 'FAIL'} escalation case {i} {path} -> {want}")
    kit_root = str(Path(__file__).resolve().parents[2])
    names = [
        (".claude/skills/verify/SKILL.md", "---\nname: x\n---\n", True),
        (".claude/skills/zz-new/SKILL.md", "---\nname: ship-check\n---\n", True),
        (".claude/agents/zz.md", "---\nname: security-reviewer\n---\n", True),
        (".claude/commands/security-reviewer.md", "x\n", True),
        (".claude/skills/zz-new/SKILL.md", "---\nname: zz-new\n---\n", False),
        (".claude/skills/verify/reference/x.md", "x\n", False),
    ]
    for path, after, want in names:
        got = escalation(path, "", after, kit_root) is not None
        fail += got != want
        print(f"  {'ok  ' if got == want else 'FAIL'} name claim {path} -> {want}")
    # dependency chain: no code a hook or guard script runs may be routine
    kit = Path(__file__).resolve().parents[2]
    listed, present = set(ROUTINE_RULES) | set(GOVERNED_RULES), {f.stem for f in kit.glob(".claude/rules/*.md")}
    classified = listed == present and not set(ROUTINE_RULES) & set(GOVERNED_RULES)
    fail += not classified
    print(f"  {'ok  ' if classified else 'FAIL'} every rule file is classified, differs: {sorted(listed ^ present)}")
    sources = [*kit.glob(".claude/hooks/*"), *kit.glob(".claude/scripts/*"), kit / ".claude/settings.json",
               *kit.glob(".github/workflows/*"), *(kit / f".claude/commands/{n}.md" for n in GATE_COMMANDS)]
    chain = {m for f in sources if f.is_file()
             for m in re.findall(r"\.claude/[A-Za-z0-9_./-]+\.(?:py|sh|mjs|js|ts)\b", f.read_text(encoding="utf-8"))}
    loose = sorted(p for p in chain if (kit / p).is_file() and is_routine(p, str(kit)))
    fail += bool(loose) or not chain
    print(f"  {'ok  ' if chain and not loose else 'FAIL'} {len(chain)} referenced scripts, routine: {loose}")
    deny = headless_sandbox(str(kit))["sandbox"]["filesystem"]["denyWrite"]
    runtime_held = os.path.realpath(sys.executable)
    held_python = any(runtime_held.startswith(d + "/") for d in deny) or runtime_held.startswith("/usr/")
    fail += not held_python
    print(f"  {'ok  ' if held_python else 'FAIL'} headless sandbox holds the hook Python {runtime_held}")
    held = lambda rel: any(os.path.join(str(kit), rel) == d or os.path.join(str(kit), rel).startswith(d + "/") for d in deny)
    shut = (".claude/hooks/x.sh", ".claude/scripts/x.py", ".claude/rules/x.md", ".claude/settings.json",
            ".claude/settings.local.json", ".claude/security-patterns.yaml", ".mcp.json", "CLAUDE.md", ".claude/commands/verify.md",
            ".github/workflows/toolkit-lint.yml", "docs/approvals/x.md", ".claude/approvals.yml", ".cursor/x.json", ".git/config",
            ".git/hooks/x", "git-hooks/x.sh", "tools/mobile-testing/bin/node")
    shut += (".claude/skills/new/SKILL.md", ".claude/agents/new.md", ".claude/commands/new.md", "CLAUDE.local.md",
             ".claude/lifecycle.json", ".claude/output-styles/x.md", ".git/info/exclude")
    free = ("Makefile", ".github/workflows/x.yml",
            ".claude/state/review/x", ".nvmrc", "apps/x.py", "aidlc/x.md", ".claude/SKILLS_GUIDE.md")
    wrong = [p for p in shut if not held(p)] + [p for p in free if held(p)]
    fail += bool(wrong)
    print(f"  {'FAIL' if wrong else 'ok  '} headless sandbox deny list, wrong: {wrong}")
    with tempfile.TemporaryDirectory() as bare:
        os.makedirs(os.path.join(bare, "pkg", "api"))
        listed = headless_sandbox(bare)["sandbox"]["filesystem"]["denyWrite"]
        missing = [p for p in (".claude/rules", ".claude/lifecycle.json", ".git/info", "pkg/CLAUDE.md", "pkg/.claude",
                               "pkg/api/.mcp.json") if os.path.join(bare, p) not in listed]
    fail += bool(missing)
    print(f"  {'FAIL' if missing else 'ok  '} headless sandbox holds names that do not exist yet, missing: {missing}")
    with tempfile.TemporaryDirectory() as bare:
        before = harness_files(bare)
        os.makedirs(os.path.join(bare, "a", "b", "c"))
        os.makedirs(os.path.join(bare, "x", ".claude", "skills", "state"))
        os.makedirs(os.path.join(bare, ".claude", "state"))
        os.symlink(os.path.join(bare, "x"), os.path.join(bare, "lib"))
        for rel, text in (("a/b/c/CLAUDE.md", "planted"), (".gitignore", "CLAUDE.md"),
                          ("x/.claude/skills/state/SKILL.md", "planted"), (".claude/state/run.json", "{}")):
            with open(os.path.join(bare, rel), "w", encoding="utf-8") as handle:
                handle.write(text)
        added = [line.split("  ")[1] for line in harness_files(bare) if line not in before]
    expected = sorted([os.path.join("a", "b", "c", "CLAUDE.md"), os.path.join("x", ".claude", "skills", "state", "SKILL.md"), "lib"])
    fail += sorted(added) != expected
    print(f"  {'ok  ' if sorted(added) == expected else 'FAIL'} harness listing sees deep, ignored and linked files: {added}")
    asks, denies = permission_rules()
    rules_ok = "Edit(/.claude/commands/verify.md)" in asks and "Edit(/.claude/skills/next-issue/**)" in asks and denies
    fail += not rules_ok
    print(f"  {'ok  ' if rules_ok else 'FAIL'} permission rules cover the gates")
    print("selftest PASS" if fail == 0 else "selftest FAIL")
    return 1 if fail else 0


if __name__ == "__main__":
    import json
    if len(sys.argv) > 1 and sys.argv[1] == "--selftest":
        raise SystemExit(selftest())
    if sys.argv[1:] == ["--harness-files"]:
        print("\n".join(harness_files(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())))
        raise SystemExit(0)
    if sys.argv[1:] == ["--headless-settings"]:
        print(json.dumps(headless_sandbox(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())))
        raise SystemExit(0)
    print("usage: control_plane_paths.py --selftest | --headless-settings")
    raise SystemExit(2)
