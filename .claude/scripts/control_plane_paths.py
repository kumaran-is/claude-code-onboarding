#!/usr/bin/env python3
"""Classify engineering-harness control-plane paths.

Used by PreToolUse Write/Edit (deny) and check-control-plane-bash.py.
Path policy, not OS isolation. Agent Write/Edit of these paths is denied because
Cursor auto-approves permissionDecision=ask; humans edit in the IDE.
Test: python3 .claude/scripts/control_plane_paths.py --selftest
"""
from __future__ import annotations

import ast
import os
import re
import shlex
from pathlib import Path

EXACT = {
    "CLAUDE.md",
    ".mcp.json",
    ".nvmrc",
    ".node-version",
    ".git/config",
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
    ".cursor/",
    "docs/approvals/",
    "tools/mobile-testing/",
    "tools/modern-web-guidance/",
)

ENFORCEMENT_EXACT = {
    ".claude/settings.json",
    ".claude/settings.local.json",
    ".claude/mcp-allowlist.txt",
    ".claude/mcp-config.sha256",
    ".mcp.json",
    ".cursor/mcp.json",
}
ENFORCEMENT_PREFIXES = (".claude/hooks/", ".claude/hookify/", ".claude/scripts/")

REVIEW_PREFIXES = (
    ".claude/state/review/",
    ".git/claude-state/",
)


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
    if is_review_evidence(posix):
        return False
    name = Path(posix).name.casefold()
    if posix in {".claude", ".git"} or posix.rstrip("/") in {".claude", ".git"}:
        return True
    if posix in {_fold(p) for p in EXACT} or name in {"claude.md", ".mcp.json", "settings.local.json"}:
        return True
    return any(posix == _fold(p).rstrip("/") or posix.startswith(_fold(p)) for p in PREFIXES)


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
        (".nvmrc", True),
    ]
    for path, want in cases:
        got = is_control_plane(path, root)
        if got != want:
            print(f"  FAIL {path}: got {got} want {want}")
            fail += 1
        else:
            print(f"  ok   {path} -> {want}")
    enforcement = [
        (".claude/settings.json", True),
        (".claude/hooks/pre-bash-guard.py", True),
        (".claude/scripts/pre-mcp-failclosed.sh", True),
        (".mcp.json", True),
        ("CLAUDE.md", False),
        (".claude/skills/security-reviewer/SKILL.md", False),
    ]
    for path, want in enforcement:
        got = is_enforcement_state(path, root)
        if got != want:
            print(f"  FAIL enforcement {path}: got {got} want {want}")
            fail += 1
        else:
            print(f"  ok   enforcement {path} -> {want}")
    print("selftest PASS" if fail == 0 else "selftest FAIL")
    return 1 if fail else 0


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "--selftest":
        raise SystemExit(selftest())
    print("usage: control_plane_paths.py --selftest")
    raise SystemExit(2)
