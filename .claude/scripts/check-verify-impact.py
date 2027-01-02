#!/usr/bin/env python3
"""Select the smallest safe /verify gate set from a git diff.

Principles (optimized-verification-loop, not its Makefile):
  never skip a gate the diff can reach; unknown impact → FULL (broader);
  docs/comments-only with zero code files → app suites NOT APPLICABLE;
  shared path-deps fan out to consumers; OpenAPI fans out to generated clients.
  Iteration stage: cheap + tests of reached stacks. Frozen/pre-pr: those plus
  expensive E2E/security of reached stacks. Playwright never substitutes for
  native Flutter Android/iOS testing. Maestro is the primary deterministic
  Flutter E2E gate; Mobilewright Test runs only when that capability is selected.

Usage:
  check-verify-impact.py --stage iteration|frozen [--root DIR] [--base REF]
  check-verify-impact.py --files a,b --stage iteration [--root DIR]
  check-verify-impact.py --scan-docs
  check-verify-impact.py --benchmark
  check-verify-impact.py --selftest

Exit: 0 ok, 2 usage / broken selftest. Stdlib only. Never weakens a reached gate.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from typing import Any

KIT = Path(__file__).resolve().parent.parent
DOC_MARKERS = {
    KIT / "commands" / "verify.md": (
        "check-verify-impact.py",
        "--stage iteration",
        "--stage frozen",
        "never skip a gate the diff can reach",
        "maestro test",
        "BLOCKED",
        "NOT RUN",
        "Playwright",
        "apply-aisec-hook-registration.py",
        "check-aisec-traceability.py",
    ),
    KIT / "commands" / "next.md": (
        "/create-pr",
        "does not merge",
        "check-verify-impact.py",
    ),
    KIT / "commands" / "review-code.md": (
        "check-verify-impact.py",
        "rereview",
        "newly appearing",
        "security-reviewer",
    ),
    KIT / "commands" / "ship-check.md": (
        "readiness",
        "/create-pr",
        "does not merge",
        "--stage frozen",
        "Unavailable mandatory verification is NOT READY",
    ),
    KIT / "commands" / "create-pr.md": (
        "/verify pre-pr",
        "does not run `gh pr create`",
    ),
    KIT / "skills" / "next-issue" / "references" / "plan-and-handoff.md": (
        "check-verify-impact.py",
        "/create-pr",
        "does not merge",
        "--stage iteration",
        "--stage frozen",
    ),
    KIT / "skills" / "receiving-code-review" / "SKILL.md": (
        "check-verify-impact.py",
        "touched",
    ),
    KIT / "skills" / "verification-before-completion" / "reference" / "verification-loop.md": (
        "check-verify-impact.py",
        "--stage iteration",
        "--stage frozen",
    ),
}

CODE_SUFFIX = {
    ".dart": "flutter",
    ".java": "java",
    ".kt": "java",
    ".py": "python",
    ".sql": "sql",
}
DOC_SUFFIX = {".md", ".txt", ".rst"}
OPENAPI_NAMES = {"openapi.yaml", "openapi.yml", "openapi.json"}
MAESTRO_DIR_NAMES = {".maestro", "maestro"}
MOBILEWRIGHT_DIR_NAMES = {"mobilewright"}
AUTH_RE = re.compile(
    r"(?i)(auth|oauth|jwt|password|secret|encrypt|payment|stripe|pci|billing)",
)
AISEC_RE = re.compile(
    r"(aisec|ai-security|pre-mcp-failclosed|control.plane|mcp-allowlist|"
    r"mcp-config\.sha256|(^|/)\.mcp\.json$|(^|/)\.claude/settings\.json$)",
    re.I,
)
# Shared design surface: DESIGN.md, token/theme files, global stylesheets and shared UI libraries. A change here
# reaches every UI consumer, so it is never "docs only" and never limited to the app that happens to contain it.
DESIGN_SURFACE_RE = re.compile(
    r"(^|/)design\.md$|(^|/)(tokens?|themes?|design[_-]system|ui[_-]kit|typography|foundations)/"
    r"|(^|/)[\w.-]*(tokens?|themes?)[\w.-]*\.(css|scss|dart|json)$"
    r"|(^|/)([\w-]+[.-])?(tokens?|themes?)\.ts$"  # theme.ts, design-tokens.ts, app.theme.ts; never theme.service.ts
    r"|(^|/)(libs/ui|packages/ui|components/ui|shared/ui)/"
    r"|(^|/)(styles|index|tailwind|globals|app)\.(css|scss)$|tailwind\.config\.|(^|/)app_(theme|color_scheme|colors)\.dart$"
)
UI_STACKS = ("flutter", "angular", "react")
PATH_DEP_RE = re.compile(r"""path:\s*['\"]?([^'\"\s]+)['\"]?""")


def die(msg: str, code: int) -> None:
    print(msg, file=sys.stderr)
    raise SystemExit(code)


def git(args: list[str], cwd: Path, check: bool = False) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=cwd, check=check, capture_output=True, text=True)


def changed_files(root: Path, base: str | None) -> list[str]:
    names: set[str] = set()
    if git(["rev-parse", "--is-inside-work-tree"], root).returncode != 0:
        return []
    ranges = ["HEAD"]
    if base:
        ranges.insert(0, f"{base}...HEAD")
    for spec in ranges:
        r = git(["diff", "--name-only", "--no-renames", spec], root)  # a rename must keep the source path
        if r.returncode == 0:
            names.update(n.strip() for n in r.stdout.splitlines() if n.strip())
    extra = git(["ls-files", "--others", "--exclude-standard"], root)
    if extra.returncode == 0:
        names.update(n.strip() for n in extra.stdout.splitlines() if n.strip())
    return sorted(names)


def frozen_base(root: Path, stage: str) -> str | None:
    """A frozen tree is committed: without a base the diff is empty and nothing would be selected."""
    if stage != "frozen":
        return None
    import lifecycle  # noqa: PLC0415 - sibling script

    try:
        ref = f"origin/{lifecycle.integration_branch(root)}"
    except lifecycle.Refused:
        return None
    return ref if git(["rev-parse", "--verify", "--quiet", ref], root).returncode == 0 else None


def stage_files(root: Path, base: str | None, stage: str) -> list[str]:
    explicit = base is not None
    base = base or frozen_base(root, stage)
    if stage == "frozen" and (not base or git(["merge-base", base, "HEAD"], root).returncode != 0):
        # No baseline to compare with: every tracked file counts as changed, never none.
        return sorted({*git(["ls-files"], root).stdout.splitlines(), *changed_files(root, None)})
    files = set(changed_files(root, base))
    if stage == "frozen" and not explicit:
        # the configured branch comes from the tree under review: it may add to the default comparison, never replace it
        import lifecycle  # noqa: PLC0415 - sibling script

        try:
            default = f"origin/{lifecycle.integration_branch(root, {})}"
        except lifecycle.Refused:
            default = ""
        if default != base:
            if default and git(["merge-base", default, "HEAD"], root).returncode == 0:
                files.update(changed_files(root, default))
            else:  # nothing trustworthy to compare with: every tracked file counts
                files.update(git(["ls-files"], root).stdout.splitlines())
    # CI passes the pull request's own base (a release into main): it adds files to compare, never removes any
    extra = os.environ.get("VERIFY_BASE_SHA", "") if stage == "frozen" else ""
    if extra:
        if git(["merge-base", extra, "HEAD"], root).returncode == 0:
            files.update(changed_files(root, extra))
        else:
            files.update(git(["ls-files"], root).stdout.splitlines())
    return sorted(files)


def nearest_pubspec(root: Path, rel: str) -> Path | None:
    p = (root / rel).resolve()
    if p.is_file():
        p = p.parent
    root_r = root.resolve()
    while True:
        cand = p / "pubspec.yaml"
        if cand.is_file():
            return cand
        if p == root_r or p.parent == p:
            return None
        p = p.parent


def parse_path_deps(pubspec: Path, root: Path) -> list[Path] | None:
    """Return path-deps, or None when the file cannot be read (treat as unknown)."""
    try:
        text = pubspec.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    out: list[Path] = []
    root_r = root.resolve()
    for m in PATH_DEP_RE.finditer(text):
        dep = (pubspec.parent / m.group(1)).resolve()
        if not (dep.is_dir() and (dep / "pubspec.yaml").is_file()):
            continue
        try:
            dep.relative_to(root_r)
        except ValueError:
            continue  # outside the repo; cannot verify here
        out.append(dep)
    return out


def kept(dirpath: str, dirnames: list[str], skip: set[str]) -> list[str]:
    """Folders to walk into. `.claude/worktrees/` holds other checkouts of this repository, never part of this one."""
    inside = os.path.basename(dirpath) == ".claude"
    return [d for d in dirnames if d not in skip and not (inside and d == "worktrees")]


def flutter_packages(root: Path) -> list[Path]:
    found: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = kept(dirpath, dirnames, {".git", "node_modules", ".dart_tool", "build", ".venv"})
        if "pubspec.yaml" in filenames:
            pub = Path(dirpath, "pubspec.yaml")
            try:
                text = pub.read_text(encoding="utf-8", errors="replace")
            except OSError:
                found.append(Path(dirpath))  # unreadable → still a package; fan-out broadens
                continue
            if re.search(r"(?m)^flutter:\s*$", text) or "sdk: flutter" in text:
                found.append(Path(dirpath))
    return found


def dart_packages(root: Path) -> list[Path]:
    """Every package, plain Dart ones too. A workspace root only lists members, so it is not one."""
    found: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = kept(dirpath, dirnames, {".git", "node_modules", ".dart_tool", "build", ".venv"})
        if "pubspec.yaml" in filenames:
            text = Path(dirpath, "pubspec.yaml").read_text(encoding="utf-8", errors="replace")
            if not re.search(r"(?m)^workspace:", text):
                found.append(Path(dirpath))
    return found


def maestro_roots(root: Path, packages: list[Path]) -> list[Path]:
    hits: list[Path] = []
    search = packages or [root]
    for pkg in search:
        for name in MAESTRO_DIR_NAMES:
            d = pkg / name
            if d.is_dir() and (any(d.glob("*.yaml")) or any(d.glob("*.yml"))):
                hits.append(d)
        for pat in ("*.yaml", "*.yml"):
            for f in pkg.glob(pat):
                if "maestro" in f.name.lower():
                    hits.append(f.parent)
    return hits


def mobilewright_roots(root: Path, packages: list[Path]) -> list[Path]:
    hits: list[Path] = []
    search = packages or [root]
    for pkg in search:
        for name in MOBILEWRIGHT_DIR_NAMES:
            d = pkg / name
            if d.is_dir() and (
                (d / "package.json").is_file()
                or any((d / "tests").glob("*.ts"))
                or any(d.glob("*.spec.ts"))
            ):
                hits.append(d)
    return hits


def is_toolkit_file(rel: str) -> bool:
    """The agent toolkit itself: its checks are the kit's lints and selftests, never the application's suites."""
    low = rel.replace("\\", "/").casefold()
    # only the repository's own toolkit, or instruction prose: a `plugins/` or nested `.claude/` folder also holds code
    return (low.startswith((".claude/", "git-hooks/")) or low == ".mcp.json"
            or low.rsplit("/", 1)[-1] in INSTRUCTION_NAMES or (low.endswith(".md") and is_instruction_file(rel)))


def classify_file(rel: str) -> str:
    name = Path(rel).name.lower()
    low = rel.replace("\\", "/").lower()
    suf = Path(rel).suffix.lower()
    runtime_text = bool(RUNTIME_TEXT & set(low.split("/")[:-1]))
    if runtime_text and not low.startswith(".claude/"):
        return "unknown"  # runtime-consumed text wins over every folder that looks like toolkit
    if is_toolkit_file(rel):
        return "toolkit"
    if name in OPENAPI_NAMES or "openapi" in name:
        return "openapi"
    if any(h in name or h in low for h in (".g.dart", ".freezed.dart", ".mocks.dart", "schema.d.ts")):
        return "generated"
    if {"prompts", "golden"} & set(low.split("/")[:-1]):
        return "unknown"  # runtime-consumed text: eval and prompt changes are not documentation
    if BUILD_TXT_RE.search(name) or (suf == ".txt" and "/requirements/" in f"/{low}"):
        return "python"
    if name == "cmakelists.txt":
        return "unknown"  # a build file, not prose: unknown broadens to FULL
    if suf in DOC_SUFFIX or "/docs/" in f"/{low}" or low.startswith("docs/"):
        if suf in {".md", ".txt", ".rst"}:
            return "docs"
    if suf in CODE_SUFFIX:
        return CODE_SUFFIX[suf]
    if name == "pubspec.yaml" or suf == ".arb":
        return "flutter"
    if name in {"pyproject.toml", "requirements.txt"} or "alembic" in low:
        return "python"
    if name == "pom.xml":
        return "java"
    if name == "angular.json" or low.endswith(".component.ts") or low.endswith(".component.html"):
        return "angular"
    if suf in {".tsx", ".jsx"} or "vite.config" in name:
        return "react"
    if name in {"package.json", "package-lock.json"} and "nestjs" in low:
        return "nestjs"
    if name in {"package.json", "tsconfig.json"} or suf in {".ts", ".js"}:
        if "angular" in low:
            return "angular"
        if "react" in low or "/web/" in f"/{low}":
            return "react"
        return "node"
    if suf == ".tf" or "terraform" in low:
        return "terraform"
    if name in {"dockerfile", "docker-compose.yml", "docker-compose.yaml"}:
        return "infra"
    if ".github/workflows" in low:
        return "ci"
    if AISEC_RE.search(low) or AUTH_RE.search(low):
        return "security"
    return "unknown"


def fan_out_flutter(root: Path, touched_pkgs: set[Path]) -> tuple[set[Path], list[str]]:
    notes: list[str] = []
    root = root.resolve()
    consumers = {p.resolve() for p in touched_pkgs}
    # every Dart package, not only Flutter ones: a plain package can sit between a change and an app
    names: dict[str, set[Path]] = {}
    texts: dict[Path, str] = {}
    unreadable = False
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = kept(dirpath, dirnames, {".git", "node_modules", ".dart_tool", "build", ".venv"})
        if "pubspec.yaml" not in filenames:
            continue
        pkg = Path(dirpath)
        try:
            texts[pkg] = (pkg / "pubspec.yaml").read_text(encoding="utf-8", errors="replace")
        except OSError:
            unreadable = True
            notes.append(f"unreadable pubspec: {pkg.relative_to(root)} (fan-out unknown → all packages)")
            continue
        if found := re.search(r"""(?m)^name:[ \t]*["']?([A-Za-z0-9_]+)""", texts[pkg]):
            names.setdefault(found[1], set()).add(pkg)
    uses: dict[Path, set[Path]] = {}
    for pkg, text in texts.items():
        # by path, or by name as in a pub workspace; an indented key that matches a package name only over-selects
        listed = {d for n in re.findall(r"""(?m)^[ \t]+["']?([A-Za-z0-9_]+)["']?[ \t]*:""", text)
                  for d in names.get(n, ())}
        uses[pkg] = (listed | set(parse_path_deps(pkg / "pubspec.yaml", root) or [])) - {pkg}
    while grown := {p for p, deps in uses.items() if deps & consumers} - consumers:
        for pkg in sorted(grown):
            notes.extend(f"{d.relative_to(root)} -> {pkg.relative_to(root)}" for d in sorted(uses[pkg] & consumers))
        consumers |= grown
    if unreadable:
        consumers.update(flutter_packages(root))
    return consumers, notes


WEB_ASSETS = {".scss", ".sass", ".less", ".css", ".html", ".prisma"}
JS_LOCKS = {"package-lock.json", "npm-shrinkwrap.json", "pnpm-lock.yaml", "yarn.lock"}
PY_LOCKS = {"uv.lock", "poetry.lock"}
JVM_RESOURCE_RE = re.compile(r"(^|/)src/(main|test)/resources/")
OVERRIDE_STACKS = {"angular", "react", "node", "nestjs", "python", "java", "flutter"}  # each one has gates
RUNTIME_TEXT = {"prompts", "golden"}
STYLE_ONLY = {".scss", ".sass", ".less", ".css"}
INERT_SUFFIXES = DOC_SUFFIX | STYLE_ONLY | {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg"}


def owned_stacks(root: Path, rel: str) -> set[str]:
    """Stacks of a file type that only its owning package can read. Empty when no owner proves it: stays unknown."""
    path = root / rel
    name, suf = path.name.lower(), path.suffix.lower()
    parents = [p for p in path.parents if p == root or root in p.parents]
    if RUNTIME_TEXT & set(rel.lower().split("/")[:-1]):
        return set()
    if JVM_RESOURCE_RE.search(rel) and any((p / "pom.xml").is_file() for p in parents):
        return {"java"}
    if name in PY_LOCKS:
        return {"python"} if any((p / "pyproject.toml").is_file() for p in parents) else set()
    if name == "pubspec.lock":
        return {"flutter"} if any((p / "pubspec.yaml").is_file() for p in parents) else set()
    if name not in JS_LOCKS and suf not in WEB_ASSETS:
        return set()
    # a backend or Flutter app reads its own templates and stylesheets: never hand those to a JavaScript package
    if suf in WEB_ASSETS and any(
        (p / m).is_file() for p in parents for m in ("pom.xml", "pyproject.toml", "requirements.txt")
    ):
        return set()
    # a pub workspace root only lists members: it is not an app that could read the file
    pubs = [p / "pubspec.yaml" for p in parents if (p / "pubspec.yaml").is_file()]
    if suf in WEB_ASSETS and any(not re.search(r"(?m)^workspace:", p.read_text(encoding="utf-8", errors="replace"))
                                 for p in pubs):
        return set()
    stacks = {web_stack(p) for p in parents if (p / "package.json").is_file() or (p / "angular.json").is_file()}
    if stacks == {"node"} and suf in WEB_ASSETS - {".prisma"}:
        stacks |= set(detect_present_stacks(root)) & {"angular", "react"}  # nothing says which app imports it
    return stacks


def target_config(root: Path) -> dict[str, Any]:
    """The lifecycle config committed on the merge target, so a branch cannot narrow its own verification.
    Any doubt means empty: nothing is narrowed."""
    import lifecycle  # noqa: PLC0415 - sibling script

    try:
        base = lifecycle.integration_branch(root, {})
        text = lifecycle.run(root, "git", "--no-replace-objects", "show",
                             f"refs/remotes/origin/{base}:{lifecycle.CONFIG}", ok=(0, 128), timeout=10)
        data = json.loads(text or "{}")
        return data if isinstance(data, dict) else {}
    except (lifecycle.Refused, OSError, ValueError, subprocess.TimeoutExpired) as exc:
        print(f"check-verify-impact: no merge-target config ({type(exc).__name__})", file=sys.stderr)
        return {}


def impact_overrides(root: Path) -> dict[str, list[str]]:
    """`impact_paths` (glob -> stacks) from the merge target."""
    entries = target_config(root).get("impact_paths", {})
    if not isinstance(entries, dict):
        return {}
    return {glob: list(stacks) for glob, stacks in entries.items()
            if isinstance(stacks, list) and stacks and all(isinstance(s, str) for s in stacks)
            and set(stacks) <= OVERRIDE_STACKS}


def fan_out_openapi(root: Path, files: list[str]) -> list[str]:
    extra: list[str] = []
    if not any(classify_file(f) == "openapi" or "openapi" in f.lower() for f in files):
        return extra
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = kept(dirpath, dirnames, {".git", "node_modules", ".dart_tool", "build"})
        for fn in filenames:
            if fn in {"schema.d.ts", "api.ts", "openapi.ts"} or fn.endswith(".client.ts"):
                extra.append(str(Path(dirpath, fn).relative_to(root)))
    return extra


BACKENDS = {"pom.xml": "java", "pyproject.toml": "python", "requirements.txt": "python", "package.json": "node"}
SKIP_WALK = {".git", "node_modules", ".dart_tool", "build", ".venv", "target", "dist"}
BUILD_TXT_RE = re.compile(r"(^|[-_.])(requirements|constraints)([-_.].*)?\.txt$")
KIT_LINTS = ".claude/scripts/lint-skills.sh"
DOC_LINT = ".claude/scripts/check-doc-refs.sh"


def sql_backends(root: Path, rel: str) -> set[str]:
    """The backend that owns a SQL file: nearest manifest above it, else every backend present, else Python."""
    for parent in (root / rel).parents:
        if parent == root:
            break  # a root manifest is often only a workspace file: it never narrows the answer
        owned = {stack for name, stack in BACKENDS.items() if (parent / name).is_file()}
        if owned:
            return owned
    return (set(detect_present_stacks(root)) & set(BACKENDS.values())) or {"python"}


MANIFESTS = {"package.json": "node", "pyproject.toml": "python", "requirements.txt": "python", "pom.xml": "java"}
ROOT_WIDE = set(MANIFESTS) | {"package-lock.json", "npm-shrinkwrap.json", "pnpm-lock.yaml", "pnpm-workspace.yaml",
                              "yarn.lock", "uv.lock", "poetry.lock"}
REQUIREMENT_NAME = re.compile(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)")


def python_name(raw: str) -> str:
    return re.sub(r"[-_.]+", "-", raw).lower()


def read_manifest(path: Path) -> tuple[str, set[str], set[Path]]:
    """(name, names it depends on, folders it depends on by path). Raises when the file cannot be understood."""
    here = path.parent
    if path.name == "package.json":
        data = json.loads(path.read_text(encoding="utf-8"))
        keys = ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies")
        entries = {name: str(spec) for key in keys for name, spec in data.get(key, {}).items()}
        aliased = {s.removeprefix("npm:").rsplit("@", 1)[0] for s in entries.values() if s.startswith("npm:")}
        linked = {(here / s.split(":", 1)[1]).resolve() for s in entries.values()
                  if s.startswith(("file:", "link:", "portal:"))}
        return str(data.get("name", "")), set(entries) | aliased, linked
    if path.name == "pom.xml":
        import xml.etree.ElementTree as ET  # noqa: PLC0415

        tree = ET.fromstring(path.read_text(encoding="utf-8"))
        local = lambda e: e.tag.rsplit("}", 1)[-1]  # noqa: E731
        artifact = lambda e: next((c.text.strip() for c in e if local(c) == "artifactId" and c.text), "")  # noqa: E731
        # artifactId alone: a groupId may be a property, and matching too many modules only verifies more
        used = {artifact(e) for e in tree.iter() if local(e) in {"dependency", "parent", "plugin", "extension"}}
        if any("${" in name for name in used):
            raise ValueError("a dependency is named by a property")
        return artifact(tree), used, set()
    if path.name == "requirements.txt":
        lines = [ln.split("#")[0].strip() for ln in path.read_text(encoding="utf-8").splitlines()]
        if any(ln.startswith(("-r", "-c", "--requirement", "--constraint")) for ln in lines):
            raise ValueError("includes another requirements file")
        linked = {(here / re.sub(r"^(--editable[= ]|-e)", "", ln).strip()).resolve() for ln in lines
                  if ln.startswith(("-e", "--editable", ".")) and "://" not in ln}
        return "", {python_name(m[1]) for ln in lines if (m := REQUIREMENT_NAME.match(ln))}, linked
    import tomllib  # noqa: PLC0415 - Python 3.11+; without it the manifest counts as unreadable

    data = tomllib.loads(path.read_text(encoding="utf-8"))
    project, tool = data.get("project", {}), data.get("tool", {})
    if "dependencies" in project.get("dynamic", []):
        raise ValueError("dependencies are computed at build time")
    specs = list(project.get("dependencies", []))
    for groups in (project.get("optional-dependencies", {}), data.get("dependency-groups", {})):
        specs += [item for group in groups.values() for item in group if isinstance(item, str)]
    poetry = tool.get("poetry", {})
    tables = [poetry.get("dependencies", {}), poetry.get("dev-dependencies", {}), tool.get("uv", {}).get("sources", {}),
              *(group.get("dependencies", {}) for group in poetry.get("group", {}).values())]
    names = {python_name(m[1]) for spec in specs if (m := REQUIREMENT_NAME.match(spec))}
    names |= {python_name(key) for table in tables for key in table}
    linked = {(here / v["path"]).resolve() for table in tables for v in table.values()
              if isinstance(v, dict) and "path" in v}
    return python_name(str(project.get("name") or poetry.get("name") or "")), names, linked


def web_stack(folder: Path) -> str:
    if (folder / "angular.json").is_file():
        return "angular"
    if any(folder.glob("vite.config*")):
        return "react"
    try:
        _, deps, _ = read_manifest(folder / "package.json")
    except (OSError, ValueError, AttributeError, TypeError):
        return "node"  # the graph reports an unreadable manifest
    return "react" if deps & {"react", "next"} else "node"


def affected_components(root: Path, files: list[str]) -> tuple[list[dict[str, str]], set[str], list[str]]:
    """Node, Python and Maven components reached by `files`, directly or through any chain of dependencies.
    Returns (components, stacks reached beyond the changed files' own, notes). The component list is empty
    unless it is provably complete: an empty list means "run the whole stack"."""
    packages: dict[tuple[str, Path], tuple[str, set[str], set[Path]]] = {}
    broken: dict[str, list[str]] = {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = kept(dirpath, dirnames, SKIP_WALK | {".claude"})
        for manifest in sorted(set(filenames) & set(MANIFESTS)):
            here, eco = Path(dirpath), MANIFESTS[manifest]
            name, names, linked = packages.get((eco, here), ("", set(), set()))
            try:
                found = read_manifest(here / manifest)
                name, names, linked = name or found[0], names | found[1], linked | found[2]
            except Exception as exc:  # noqa: BLE001 - any unreadable manifest broadens, never narrows
                broken.setdefault(eco, []).append(
                    f"unreadable {manifest}: {here.relative_to(root)} ({type(exc).__name__})")
            packages[eco, here] = (name, names, linked)
        extra = {n for n in filenames if BUILD_TXT_RE.search(n.lower())} - {"requirements.txt"}
        if extra or {"setup.py", "setup.cfg"} & set(filenames) or "requirements" in dirnames:
            broken.setdefault("python", []).append(
                f"dependencies the graph does not read in {Path(dirpath).relative_to(root)}")
        for name in filenames:
            if name.startswith("tsconfig") and name.endswith(".json"):
                text = Path(dirpath, name).read_text(encoding="utf-8", errors="replace")
                if re.search(r'"(paths|references)"\s*:', text):
                    broken.setdefault("node", []).append(f"{name} links sources outside the package graph")

    folders = {here for _, here in packages}
    direct: set[tuple[str, Path]] = set()
    under: set[tuple[str, Path]] = set()  # members governed by a changed lockfile or manifest
    whole: set[str] = set()  # ecosystems whose every component is reached
    complete = True
    for rel in files:
        path = root / rel
        if path.name in MANIFESTS:  # a renamed or removed package: who depended on its old name is unknown
            whole.add(MANIFESTS[path.name])
            if not path.exists():
                broken.setdefault(MANIFESTS[path.name], []).append(f"removed {path.name}: {rel}")
        if path.name in ROOT_WIDE:
            complete = False
            under |= {key for key in packages if path.parent == key[1] or path.parent in key[1].parents}
        owner = next((p for p in path.parents if p in folders), None)
        if owner is None or owner == root:
            complete = False  # shared or unowned: other components may read it
        direct |= {key for key in packages if key[1] == owner}
    whole |= {eco for eco, _ in direct if eco in broken}

    reached = direct | under | {key for key in packages if key[0] in whole}
    while True:
        names = {(eco, packages[eco, here][0]) for eco, here in reached} - {(eco, "") for eco in MANIFESTS.values()}
        dirs = {(eco, here.resolve()) for eco, here in reached}
        grown = {
            (eco, here) for (eco, here), (_, deps, linked) in packages.items()
            if (eco, here) not in reached
            and (any((eco, d) in names for d in deps) or any((eco, d) in dirs for d in linked))
        }
        if not grown:
            break
        reached |= grown

    components: list[dict[str, str]] = []
    stacks: set[str] = set()
    notes: list[str] = []
    for eco, here in sorted(reached, key=lambda k: (str(k[1]), k[0])):
        stack = web_stack(here) if eco == "node" else eco
        rel = here.relative_to(root).as_posix()
        components.append({"path": rel, "stack": stack})
        if (eco, here) not in direct:
            stacks.add(stack)
            notes.append(f"{rel} depends on a changed component")
    ecosystems = {eco for eco, _ in direct | under} | whole
    for eco in sorted(ecosystems):
        notes += broken.get(eco, [])
    if "node" in whole and "node" in broken:
        stacks |= set(detect_present_stacks(root)) & {"angular", "react", "node"}
    return (components if complete and not ecosystems & set(broken) else []), stacks, notes


INSTRUCTION_NAMES = {"claude.md", "agents.md", "gemini.md", "copilot-instructions.md"}
KIT_DIRS = {"agents", "skills", "commands", "hooks", "rules"}


def is_instruction_file(rel: str) -> bool:
    """A file an agent obeys, at any depth and in any letter case: never plain prose."""
    parts = rel.replace("\\", "/").casefold().split("/")
    return parts[-1] in INSTRUCTION_NAMES or (bool({".claude", "plugins"} & set(parts)) and bool(KIT_DIRS & set(parts)))


def needs_security_audit(root: Path, rel: str) -> bool:
    from control_plane_paths import is_control_plane, is_routine

    return is_control_plane(rel, str(root)) and not is_routine(rel, str(root))


def is_flutter_ui(rel: str) -> bool:
    low = rel.replace("\\", "/")
    return low.endswith(".dart") and "/lib/" in f"/{low}" and not low.endswith("_test.dart")


def select(root: Path, files: list[str], stage: str) -> dict[str, Any]:
    root = root.resolve()
    # a symlink is whatever it points at, not what its name says
    kinds = {f: "unknown" if (root / f).is_symlink() else classify_file(f) for f in files}
    # file types only their owning package (or the project's override) can place
    placed: dict[str, set[str]] = {}
    unplaced = [f for f, k in kinds.items() if k == "unknown" and not (root / f).is_symlink()]
    overrides = impact_overrides(root) if unplaced else {}
    for f in unplaced:
        if RUNTIME_TEXT & set(f.lower().split("/")[:-1]):
            continue
        found = owned_stacks(root, f) or {s for glob, names in overrides.items() if fnmatch.fnmatchcase(f, glob)
                                          for s in names}
        if found:
            placed[f], kinds[f] = found, "owned"
    unknown = sorted(f for f, k in kinds.items() if k == "unknown")
    empty = not files
    app_files = [f for f, k in kinds.items() if k != "toolkit"]
    design_files = sorted(f for f in app_files if DESIGN_SURFACE_RE.search(f.replace("\\", "/").lower()))
    docs_only = bool(files) and all(k == "docs" for k in kinds.values()) and not design_files

    stacks: set[str] = set()
    for f, k in kinds.items():
        if k in {"docs", "unknown", "generated", "security", "ci", "infra", "toolkit"}:
            continue
        if k == "owned":
            stacks.update(placed[f])
            continue
        stacks.add("flutter" if k == "flutter" else k)
        if k == "openapi":
            stacks.add("openapi")
        if k == "sql":
            stacks.update(sql_backends(root, f))
            stacks.add("sql")
    code_files = [f for f, k in kinds.items() if k not in {"docs", "toolkit"}]
    components, consumer_stacks, consumer_notes = affected_components(root, code_files)
    stacks.update(consumer_stacks)

    flutter_touched: set[Path] = set()
    for f, k in kinds.items():
        if k != "toolkit" and (k in {"flutter", "generated"} or f.endswith(".dart") or "flutter" in placed.get(f, ())):
            ps = nearest_pubspec(root, f)
            if ps:
                flutter_touched.add(ps.parent)

    design_notes: list[str] = []
    if design_files:
        ui_present = [st for st in detect_present_stacks(root) if st in UI_STACKS]
        for st in ui_present:
            stacks.add(st)
        design_notes.append(f"design surface changed ({len(design_files)} file(s)): verifying every present UI stack {ui_present or 'none found'}")
        if "flutter" in ui_present:
            # DESIGN.md and tokens outside any Flutter package are shared by all Flutter apps; a token file inside a
            # package reaches its consumers through the path-dependency fan-out below.
            for f in design_files:
                if f.lower().endswith("design.md") or not nearest_pubspec(root, f):
                    flutter_touched.update(p.parent if p.name == "pubspec.yaml" else p for p in flutter_packages(root))
                    break

    fan_notes: list[str] = []
    flutter_all = set()
    if flutter_touched:
        flutter_all, fan_notes = fan_out_flutter(root, flutter_touched)
        if flutter_all:
            stacks.add("flutter")

    # a changed manifest can rename or remove a package its dependents still name: then every package is reached
    if any(Path(f).name in {"pubspec.yaml", "pubspec.lock"} for f in files) and (every := dart_packages(root)):
        flutter_all = set(flutter_all) | set(every)
        stacks.add("flutter")

    openapi_extra = fan_out_openapi(root, files)
    # Manifests cannot show undeclared imports between packages, so PR evidence covers the whole stack unless the
    # project, on its merge target, says its package boundaries can be trusted.
    if components and (design_files or unknown or openapi_extra
                       or (stage == "frozen" and target_config(root).get("component_scoping") is not True)):
        components = []
    if openapi_extra:
        stacks.add("openapi")
        for rel in openapi_extra:
            stacks.add(classify_file(rel) if classify_file(rel) not in {"docs", "unknown"} else "node")

    selection = "SCOPED"
    skip: list[dict[str, str]] = []
    if empty:
        selection = "EMPTY"
    elif docs_only:
        selection = "DOCS"
        skip.append({"stack": "app-suites", "reason": "docs/comments only; zero code files"})
        stacks.clear()
    elif unknown:
        selection = "FULL"
        skip.append({"stack": "*", "reason": f"unknown impact ({len(unknown)} unclassified file(s)); broaden to FULL"})

    present = detect_present_stacks(root)
    if selection == "FULL":
        for s in present:
            if s not in stacks:
                stacks.add(s)
                skip.append({"stack": s, "reason": "included because unknown impact broadens to present stacks"})
        if "flutter" in stacks:
            flutter_all = set(flutter_all or flutter_touched) | set(flutter_packages(root))
            skip.append({"stack": "flutter", "reason": "FULL: all nested Flutter packages (unknown impact)"})

    maestro_required = False
    maestro_flows: list[str] = []
    maestro_blocked = False
    mobilewright_required = False
    mobilewright_roots_found: list[str] = []
    mobilewright_blocked = False
    flutter_ui = any(is_flutter_ui(f) for f in files) or (
        selection == "FULL" and "flutter" in stacks and stage == "frozen"
    )
    pkgs_for_device = sorted(flutter_all or flutter_touched) or [root]
    if "flutter" in stacks and flutter_ui:
        roots = maestro_roots(root, pkgs_for_device)
        if roots:
            maestro_required = True
            for rdir in roots:
                maestro_flows.extend(str(p.resolve().relative_to(root)) for p in rdir.glob("*.y*ml"))
        elif stage == "frozen":
            maestro_required = True
        else:
            skip.append({"stack": "maestro", "reason": "no Maestro flows configured; iteration skips E2E"})
        mw_roots = mobilewright_roots(root, pkgs_for_device)
        if mw_roots:
            mobilewright_required = True
            mobilewright_roots_found = [str(p.resolve().relative_to(root)) for p in mw_roots]
        else:
            skip.append({"stack": "mobilewright", "reason": "capability not selected (no <app>/mobilewright/); skipped"})

    if maestro_required:
        maestro_blocked = shutil.which("maestro") is None
    if mobilewright_required:
        mobilewright_blocked = shutil.which("mobilewright") is None and not any(
            (root / p / "node_modules" / ".bin" / "mobilewright").exists() for p in mobilewright_roots_found
        )

    cheap_gates: list[str] = []
    test_gates: list[str] = []
    if design_files:
        cheap_gates.append("design-system gate (check-design-system.py)")
        test_gates.append("contrast and visual regression per UI stack (flutter test goldens/guidelines, playwright + axe)")
    if "flutter" in stacks:
        cheap_gates.extend(["dart format", "flutter analyze"])
        pkgs = sorted(flutter_all or flutter_touched)
        if pkgs:
            for pkg in pkgs:
                rel = str(pkg.relative_to(root)) if pkg != root else "."
                test_gates.append(f"flutter test ({rel})")
        else:
            test_gates.append("flutter test")
        if maestro_required and (stage == "frozen" or maestro_flows):
            test_gates.append("maestro test")
        if mobilewright_required and stage == "frozen":
            test_gates.append("mobilewright test")
    if "python" in stacks:
        cheap_gates.extend(["ruff", "mypy"])
        test_gates.append("pytest (touched)" if stage == "iteration" else "pytest")
    if "java" in stacks:
        cheap_gates.append("mvnw compile")
        if stage == "frozen":
            test_gates.append("mvnw test")
        else:
            test_gates.append("mvnw test (touched)")
    if "angular" in stacks or "react" in stacks:
        cheap_gates.extend(["tsc", "lint"])
        test_gates.append("unit tests")
        if stage == "frozen":
            test_gates.append("playwright test (web only)")
    if "nestjs" in stacks or "node" in stacks:
        cheap_gates.extend(["tsc", "lint"])
        test_gates.append("node unit tests")
    if "sql" in stacks and "python" in stacks and stage == "frozen":
        test_gates.append("alembic check")
    if "ci" in kinds.values():
        cheap_gates.extend(["actionlint", "action pin check (check-pins.sh)"])
    if "infra" in kinds.values():
        cheap_gates.append("docker config check")
    if "toolkit" in kinds.values() or any(is_instruction_file(f) for f in files):
        cheap_gates.append("kit lints and selftests (toolkit-lint.yml)" if (root / KIT_LINTS).is_file()
                           else "instruction review (code-reviewer and security-reviewer)")
    if "docs" in kinds.values() and (root / DOC_LINT).is_file():
        cheap_gates.append("doc reference check (check-doc-refs.sh)")
    if "openapi" in stacks:
        cheap_gates.append("openapi consumer check")
    if "terraform" in stacks:
        cheap_gates.append("terraform validate")
    if any(AISEC_RE.search(f.replace("\\", "/")) for f in files) or (
        selection == "FULL" and stage == "frozen"
    ):
        cheap_gates.append("AISEC hook registration (apply-aisec-hook-registration.py --check)")
        cheap_gates.append("AISEC traceability (check-aisec-traceability.py --check)")
    # lockfiles, packaged resources, markup and toolkit scripts carry supply-chain or runtime configuration
    sensitive = any(
        (kinds[f] == "owned" and Path(f).suffix.lower() not in STYLE_ONLY)
        or Path(f).name in JS_LOCKS | PY_LOCKS | {"pubspec.lock"}
        or (kinds[f] == "toolkit" and Path(f).suffix.lower() not in INERT_SUFFIXES)
        for f in files
    )
    if (sensitive or any(kinds.get(f) == "security" or AUTH_RE.search(f) or needs_security_audit(root, f) for f in files)
            or selection == "FULL") and stage == "frozen":
        test_gates.append("security audit (pre-pr)")

    def _uniq(items: list[str]) -> list[str]:
        seen: set[str] = set()
        out: list[str] = []
        for g in items:
            if g not in seen:
                seen.add(g)
                out.append(g)
        return out

    # Nx knows its own project graph: its affected run is added to the file-based gates, never used instead of them
    if (root / "nx.json").is_file() and selection in {"SCOPED", "FULL"}:
        test_gates.append("nx affected (targets the projects define, against the integration branch)")

    cheap_gates = _uniq(cheap_gates)
    test_gates = _uniq(test_gates)
    uniq_gates = _uniq(cheap_gates + (test_gates if stage in {"iteration", "frozen"} else []))

    if selection == "DOCS":
        scope = "docs"
    elif files and not design_files and all(k in {"docs", "toolkit"} for k in kinds.values()):
        scope = "toolkit"
    else:
        scope = "app"
    tools = [tool for tool, marker in (("nx", "nx.json"), ("melos", "melos.yaml"), ("maven", "pom.xml"),
                                       ("npm-workspaces", "package-lock.json"), ("pnpm", "pnpm-workspace.yaml"),
                                       ("uv", "uv.lock")) if (root / marker).is_file()]

    return {
        "stage": stage,
        "scope": scope,
        "components": components,
        "tools": tools,
        "selection": selection,
        "files": files,
        "kinds": kinds,
        "unknown_files": unknown,
        "stacks": sorted(stacks),
        "present_stacks": present,
        "flutter_packages": sorted(str(p.relative_to(root)) for p in (flutter_all or flutter_touched)),
        "fan_out": fan_notes + consumer_notes,
        "design_fan_out": design_notes,
        "openapi_consumers": openapi_extra,
        "cheap_gates": cheap_gates,
        "gates": uniq_gates,
        "skip": skip,
        "docs_only": docs_only,
        "maestro": {
            "required": maestro_required,
            "flows": maestro_flows,
            "blocked": maestro_blocked,
            "never_playwright_for_flutter_mobile": True,
            "primary_deterministic": True,
        },
        "mobilewright": {
            "required": mobilewright_required,
            "roots": mobilewright_roots_found,
            "blocked": mobilewright_blocked,
            "complementary": True,
            "never_playwright_for_flutter_mobile": True,
        },
        "stamp_mode": "pre-pr" if stage == "frozen" else "iteration",
        "note": "never skip a gate the diff can reach; unknown impact → FULL",
    }


def detect_present_stacks(root: Path) -> list[str]:
    found: set[str] = set()
    skip_dirs = {".git", "node_modules", ".dart_tool", "build", ".venv", "target", "dist"}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = kept(dirpath, dirnames, skip_dirs)
        names = set(filenames)
        if "pom.xml" in names:
            found.add("java")
        if "pyproject.toml" in names or "requirements.txt" in names:
            found.add("python")
        if "pubspec.yaml" in names:
            found.add("flutter")
        if "angular.json" in names:
            found.add("angular")
        if any(n.startswith("vite.config") for n in names) or any(n.endswith(".tsx") for n in names):
            found.add("react")
        if "package.json" in names:
            found.add("node")
    return sorted(found)


def scan_docs() -> list[str]:
    findings: list[str] = []
    for path, markers in DOC_MARKERS.items():
        if not path.is_file():
            findings.append(f"missing {path}")
            continue
        body = path.read_text(encoding="utf-8")
        for marker in markers:
            if marker not in body:
                findings.append(f"{path.name} missing {marker!r}")
    return findings


def build_fixture(tmp: Path) -> None:
    git(["init"], tmp)
    git(["config", "user.email", "t@t"], tmp)
    git(["config", "user.name", "t"], tmp)
    (tmp / "apps" / "tenant" / "lib").mkdir(parents=True)
    (tmp / "packages" / "shared_core").mkdir(parents=True)
    (tmp / "web" / "admin").mkdir(parents=True)
    (tmp / "services" / "api").mkdir(parents=True)
    (tmp / "docs").mkdir()
    (tmp / "packages" / "shared_core" / "pubspec.yaml").write_text(
        "name: shared_core\nflutter:\n  sdk: flutter\n", encoding="utf-8"
    )
    (tmp / "packages" / "shared_core" / "lib.dart").write_text("class A {}\n", encoding="utf-8")
    (tmp / "apps" / "tenant" / "pubspec.yaml").write_text(
        "name: tenant\nflutter:\n  sdk: flutter\ndependencies:\n  shared_core:\n    path: ../../packages/shared_core\n",
        encoding="utf-8",
    )
    (tmp / "apps" / "tenant" / "lib" / "main.dart").write_text("void main() {}\n", encoding="utf-8")
    (tmp / "apps" / "tenant" / ".maestro").mkdir()
    (tmp / "apps" / "tenant" / ".maestro" / "home.yaml").write_text("appId: x\n---\n- launchApp\n", encoding="utf-8")
    (tmp / "web" / "admin" / "angular.json").write_text("{}\n", encoding="utf-8")
    (tmp / "web" / "admin" / "app.component.ts").write_text("export class App {}\n", encoding="utf-8")
    (tmp / "services" / "api" / "pyproject.toml").write_text("[project]\nname='api'\n", encoding="utf-8")
    (tmp / "services" / "api" / "main.py").write_text("def f():\n    return 1\n", encoding="utf-8")
    (tmp / "docs" / "guide.md").write_text("# guide\n", encoding="utf-8")
    (tmp / "openapi.yaml").write_text("openapi: 3.0.0\n", encoding="utf-8")
    (tmp / "web" / "admin" / "schema.d.ts").write_text("export type T = string;\n", encoding="utf-8")
    git(["add", "."], tmp)
    git(["commit", "-m", "init"], tmp)


def selftest() -> int:
    os.environ.pop("VERIFY_BASE_SHA", None)  # a CI run exports it; the fixtures have their own history
    fail = 0

    def check(name: str, cond: bool, detail: str = "") -> None:
        nonlocal fail
        if cond:
            print(f"  ok   {name}")
        else:
            fail += 1
            print(f"  FAIL {name} {detail}")

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        lane = tmp / ".claude" / "worktrees" / "lane" / "app"
        lane.mkdir(parents=True)
        (lane / "pubspec.yaml").write_text("name: x\nflutter:\n  sdk: flutter\n", encoding="utf-8")
        (tmp / "pom.xml").write_text("<project/>\n", encoding="utf-8")
        check("negative-lane-worktree-adds-no-stack",
              detect_present_stacks(tmp) == ["java"] and flutter_packages(tmp) == [], str(detect_present_stacks(tmp)))
        check("positive-scan-from-inside-a-lane-sees-its-files", detect_present_stacks(lane.parent) == ["flutter"])

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        head = "flutter:\n  sdk: flutter\n"
        for name, body in (("core", head), ("mid", "dependencies:\n  core: ^1.0.0\n"),
                           ("app", head + "dependencies:\n  mid:\n    path: ../mid\n"), ("other", head)):
            (tmp / name).mkdir()
            (tmp / name / "pubspec.yaml").write_text(f"name: {name}\n{body}", encoding="utf-8")
        (tmp / "pubspec.yaml").write_text("name: root\nworkspace:\n  - core\n  - mid\n", encoding="utf-8")
        reached = select(tmp, ["core/lib/a.dart"], "iteration")["flutter_packages"]
        check("positive-dependents-by-name-and-path-are-transitive", reached == ["app", "core", "mid"], str(reached))
        (tmp / "core" / "pubspec.yaml").write_text(f"name: core2\n{head}", encoding="utf-8")
        renamed = select(tmp, ["core/pubspec.yaml"], "iteration")["flutter_packages"]
        check("positive-renamed-package-reaches-plain-dart-dependents", renamed == ["app", "core", "mid", "other"], str(renamed))
        full = select(tmp, ["core/lib/a.dart", "x.unknownkind"], "iteration")["flutter_packages"]
        check("positive-FULL-reaches-untouched-packages", "other" in full, str(full))
        (tmp / "core" / "pubspec.yaml").write_text(f'name: "core"\n{head}', encoding="utf-8")
        quoted = select(tmp, ["core/lib/a.dart"], "iteration")["flutter_packages"]
        check("positive-quoted-package-name-keeps-its-dependents", "app" in quoted, str(quoted))
        (tmp / "nx.json").write_text("{}\n", encoding="utf-8")
        nx = select(tmp, ["core/lib/a.dart"], "iteration")
        check("positive-nx-adds-an-affected-gate", any(g.startswith("nx affected") for g in nx["gates"])
              and "flutter analyze" in nx["gates"], str(nx["gates"]))
        check("negative-nx-docs-only-adds-nothing", not select(tmp, ["notes.md"], "iteration")["gates"])

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        build_fixture(tmp)

        def run(files: list[str], stage: str) -> dict[str, Any]:
            return select(tmp, files, stage)

        git(["init"], tmp / "docs")  # nested repo: a committed frozen tree must still be compared with its base
        nested = tmp / "docs"
        for args in (["config", "user.email", "t@t"], ["config", "user.name", "t"]):
            git(args, nested)
        (nested / "a.txt").write_text("a", encoding="utf-8")
        git(["add", "-A"], nested)
        git(["commit", "-qm", "base"], nested)
        git(["update-ref", "refs/remotes/origin/develop", "HEAD"], nested)
        (nested / "b.py").write_text("b = 1\n", encoding="utf-8")
        git(["add", "-A"], nested)
        git(["commit", "-qm", "work"], nested)
        check("positive-frozen-committed-tree-is-not-empty",
              changed_files(nested, frozen_base(nested, "frozen")) == ["b.py"], str(frozen_base(nested, "frozen")))
        check("negative-iteration-has-no-implicit-base", frozen_base(nested, "iteration") is None)
        git(["update-ref", "-d", "refs/remotes/origin/develop"], nested)
        check("negative-frozen-without-base-is-not-empty", {"a.txt", "b.py"} <= set(stage_files(nested, None, "frozen")))
        check("negative-frozen-with-bad-base-is-not-empty", {"a.txt", "b.py"} <= set(stage_files(nested, "origin/nope", "frozen")))
        shutil.rmtree(nested / ".git")
        (nested / "a.txt").unlink()
        (nested / "b.py").unlink()

        r = run(["docs/guide.md"], "iteration")
        check("positive-docs-only skips app suites", r["selection"] == "DOCS" and "flutter" not in r["stacks"], str(r["stacks"]))
        check("negative-docs-only has no flutter test gate", not any("flutter test" == g for g in r["gates"]), str(r["gates"]))

        r = run(["apps/tenant/lib/main.dart"], "iteration")
        check("positive-isolated-flutter-ui selects flutter", "flutter" in r["stacks"], str(r["stacks"]))
        check("negative-isolated-flutter does not select angular", "angular" not in r["stacks"], str(r["stacks"]))
        check("negative-isolated-flutter does not select python", "python" not in r["stacks"], str(r["stacks"]))
        check("maestro never playwright", r["maestro"]["never_playwright_for_flutter_mobile"] is True)
        check("maestro remains primary", r["maestro"]["primary_deterministic"] is True)
        check("negative-default-fixture-has-no-mobilewright", r["mobilewright"]["required"] is False, str(r["mobilewright"]))
        check("negative-no-generic-flutter-test-when-packages", "flutter test" not in r["gates"], str(r["gates"]))
        check("negative-flutter-iteration-has-no-playwright-gate", "playwright test (web only)" not in r["gates"], str(r["gates"]))
        check("empty-files-EMPTY", run([], "iteration")["selection"] == "EMPTY")

        # Shared design surface: tokens, shared UI and DESIGN.md reach every UI consumer (never docs-only).
        r = run(["DESIGN.md"], "iteration")
        check("positive-design-md is not docs-only", r["selection"] != "DOCS", str(r["selection"]))
        check("positive-design-md selects flutter and angular", {"flutter", "angular"} <= set(r["stacks"]), str(r["stacks"]))
        check("positive-design-md fans out to every Flutter package",
              {"apps/tenant", "packages/shared_core"} <= set(r["flutter_packages"]), str(r["flutter_packages"]))
        check("positive-design-md adds the design gate", "design-system gate (check-design-system.py)" in r["gates"], str(r["gates"]))
        check("positive-design-md records the fan-out", bool(r["design_fan_out"]), str(r["design_fan_out"]))
        r = run(["packages/shared_core/lib/tokens/color_tokens.dart"], "iteration")
        check("positive-flutter-token reaches path-dep consumer", any("tenant" in x for x in r["flutter_packages"]), str(r["flutter_packages"]))
        check("positive-flutter-token also verifies web consumers", "angular" in r["stacks"], str(r["stacks"]))
        r = run(["web/admin/src/styles.css"], "iteration")
        check("positive-web-stylesheet is not unknown and selects angular", r["selection"] != "DOCS" and "angular" in r["stacks"], str(r))
        check("mutation-web-stylesheet reaches flutter consumers of shared tokens", "flutter" in r["stacks"], str(r["stacks"]))
        for path in ("app/globals.css", "src/App.css", "lib/core/app_colors.dart", "packages/ui/src/button.tsx",
                     "src/theme.ts", "src/design-tokens.ts", "src/app/app.theme.ts", "src/styles/typography/scale.css",
                     "src/foundations/spacing.ts"):
            check(f"positive-design-surface {path}", bool(DESIGN_SURFACE_RE.search(path.lower())), path)
        for path in ("services/api/auth/tokens.py", "src/auth/token.service.ts", "src/app/theme.service.ts",
                     "docs/tokens.md", "src/app/app.component.css"):
            check(f"negative-not-design-surface {path}", not DESIGN_SURFACE_RE.search(path.lower()), path)
        r = run(["services/api/main.py"], "iteration")
        check("negative-backend change adds no design gate", not any("design-system" in g for g in r["gates"]) and not r["design_fan_out"], str(r["gates"]))
        r = run(["docs/guide.md"], "iteration")
        check("negative-plain-docs stays docs-only with no design fan-out", r["selection"] == "DOCS" and not r["design_fan_out"], str(r["selection"]))

        r = run(["packages/shared_core/lib.dart"], "iteration")
        check("positive-shared-package fans out to tenant", any("tenant" in p for p in r["flutter_packages"]), str(r["flutter_packages"]))
        check("positive-shared-package fan_out note", bool(r["fan_out"]), str(r["fan_out"]))
        check("mutation-shared-package-lists-consumer-test", any("tenant" in g for g in r["gates"]), str(r["gates"]))
        # Mutation: unreadable consumer pubspec must broaden to every Flutter package.
        tenant_pub = tmp / "apps" / "tenant" / "pubspec.yaml"
        saved = tenant_pub.read_text(encoding="utf-8")
        r_bad: dict[str, Any] = {"fan_out": []}
        try:
            tenant_pub.unlink()
            tenant_pub.symlink_to("/no/such/pubspec.yaml")
            r_bad = run(["packages/shared_core/lib.dart"], "iteration")
        finally:
            tenant_pub.unlink(missing_ok=True)
            tenant_pub.write_text(saved, encoding="utf-8")
        check(
            "mutation-unreadable-pubspec-fans-out-all",
            any("unreadable pubspec" in n for n in r_bad["fan_out"]),
            str(r_bad["fan_out"]),
        )

        r = run(["openapi.yaml"], "frozen")
        check("positive-openapi fans out to schema.d.ts", any("schema.d.ts" in x for x in r["openapi_consumers"]), str(r["openapi_consumers"]))
        check("positive-openapi gate listed", "openapi consumer check" in r["gates"], str(r["gates"]))

        r = run(["weird.unknownext"], "iteration")
        check("positive-unknown-impact is FULL", r["selection"] == "FULL", r["selection"])
        check("mutation-unknown includes present stacks", "flutter" in r["present_stacks"] or "python" in r.get("stacks", []), str(r))
        check("mutation-unknown-FULL-emits-gates", bool(r["gates"]), str(r["gates"]))
        check("negative-cheap-gates-omit-tests", "flutter test" not in r.get("cheap_gates", []) and not any("flutter test" in g for g in r.get("cheap_gates", [])), str(r.get("cheap_gates")))

        r_iter = run(["apps/tenant/lib/main.dart"], "iteration")
        r_frz = run(["apps/tenant/lib/main.dart"], "frozen")
        check(
            "positive-frozen-adds-maestro-when-ui",
            "maestro test" in r_frz["gates"] or r_frz["maestro"]["required"],
            str(r_frz["gates"]),
        )
        check("negative-quick-is-not-a-stage", r_iter["stamp_mode"] != "pre-pr", r_iter["stamp_mode"])
        check("positive-frozen-stamp-is-pre-pr", r_frz["stamp_mode"] == "pre-pr")

        # Stale evidence: docs-only vs previous flutter selection must not keep flutter gates.
        prev = run(["apps/tenant/lib/main.dart"], "frozen")
        now = run(["docs/guide.md"], "frozen")
        check(
            "positive-stale-flutter-gates-dropped-on-docs-only",
            "flutter" in prev["stacks"] and "flutter" not in now["stacks"],
            str(now),
        )

        # Baseline vs optimized gate counts on identical fixture.
        all_files = [
            "apps/tenant/lib/main.dart",
            "packages/shared_core/lib.dart",
            "web/admin/app.component.ts",
            "services/api/main.py",
            "docs/guide.md",
            "openapi.yaml",
        ]
        t0 = time.perf_counter()
        naive_gates = 0
        for _ in range(50):
            naive = select(tmp, all_files, "frozen")  # worst-case mixed diff
            naive_gates = len(naive["gates"])
        naive_ms = (time.perf_counter() - t0) * 1000
        t1 = time.perf_counter()
        scoped_gates = 0
        for _ in range(50):
            scoped = select(tmp, ["apps/tenant/lib/main.dart"], "iteration")
            scoped_gates = len(scoped["gates"])
        scoped_ms = (time.perf_counter() - t1) * 1000
        check("benchmark-scoped-fewer-gates-than-mixed-frozen", scoped_gates < naive_gates, f"{scoped_gates} vs {naive_gates}")
        print(f"  TIME naive-mixed-frozen x50: {naive_ms:.1f}ms gates={naive_gates}")
        print(f"  TIME scoped-flutter-iteration x50: {scoped_ms:.1f}ms gates={scoped_gates}")
        print(f"  TIME gate-count-delta: {naive_gates - scoped_gates} fewer gates on isolated Flutter UI iteration")

        r = run(["web/admin/app.component.ts"], "iteration")
        check("negative-angular-does-not-list-maestro", "maestro test" not in r["gates"], str(r["gates"]))
        check("negative-angular-does-not-list-mobilewright", "mobilewright test" not in r["gates"], str(r["gates"]))
        r = run(["services/api/main.py"], "iteration")
        check("negative-python-does-not-select-flutter", "flutter" not in r["stacks"], str(r["stacks"]))
        check("negative-python-does-not-require-mobilewright", r["mobilewright"]["required"] is False, str(r["mobilewright"]))
        mw_dir = tmp / "apps" / "tenant" / "mobilewright" / "tests"
        mw_dir.mkdir(parents=True)
        (tmp / "apps" / "tenant" / "mobilewright" / "package.json").write_text(
            '{"name":"tenant-mw","private":true}\n', encoding="utf-8"
        )
        (mw_dir / "login.spec.ts").write_text("test('login', async () => {})\n", encoding="utf-8")
        r_mw = run(["apps/tenant/lib/main.dart"], "frozen")
        check("positive-mobilewright-opt-in-on-flutter-ui", r_mw["mobilewright"]["required"] is True, str(r_mw["mobilewright"]))
        check("positive-frozen-adds-mobilewright-when-selected", "mobilewright test" in r_mw["gates"], str(r_mw["gates"]))
        check("positive-maestro-still-required-with-mobilewright", r_mw["maestro"]["required"] is True, str(r_mw["maestro"]))
        r_mw_py = run(["services/api/main.py"], "frozen")
        check("negative-backend-ignores-mobilewright-tree", r_mw_py["mobilewright"]["required"] is False, str(r_mw_py["mobilewright"]))
        check("negative-python does not add aisec gates", not any("AISEC" in g for g in r["gates"]), str(r["gates"]))
        r = run([".claude/scripts/check-aisec-traceability.py"], "iteration")
        check("positive-aisec-script adds aisec gates", any("AISEC hook registration" in g for g in r["gates"]), str(r["gates"]))
        check("aisec-script does not select flutter", "flutter" not in r["stacks"], str(r["stacks"]))

    with tempfile.TemporaryDirectory() as td:  # WO02 gaps: each case was a proven wrong route
        tmp = Path(td)
        files = {
            "api/pom.xml": "<project/>\n",
            "api/src/main/resources/db/migration/V1__init.sql": "select 1;\n",
            "packages/contracts/package.json": '{"name":"@x/contracts"}\n',
            "packages/contracts/src/dto.ts": "export type D = string;\n",
            "web/angular.json": "{}\n",
            "web/package.json": '{"name":"web","dependencies":{"@x/contracts":"workspace:*"}}\n',
            ".claude/scripts/lint-skills.sh": "#!/bin/bash\n",
            "svc/a.py": "A = 1\n",
        }
        for rel, body in files.items():
            (tmp / rel).parent.mkdir(parents=True, exist_ok=True)
            (tmp / rel).write_text(body, encoding="utf-8")
        for args in (["init", "-q"], ["config", "user.email", "t@t"], ["config", "user.name", "t"],
                     ["add", "-A"], ["commit", "-qm", "base"]):
            git(args, tmp)
        for rel in ("svc/requirements.txt", "svc/requirements-dev.txt", "svc/constraints.txt", "fw/CMakeLists.txt"):
            check(f"negative-build-file-is-not-docs {rel}", classify_file(rel) != "docs", classify_file(rel))
        r = select(tmp, ["api/src/main/resources/db/migration/V1__init.sql"], "frozen")
        check("positive-sql-routes-to-owning-java", "java" in r["stacks"] and "python" not in r["stacks"]
              and "mvnw test" in r["gates"] and "alembic check" not in r["gates"], str(r["gates"]))
        r = select(tmp, ["packages/contracts/src/dto.ts"], "frozen")
        check("positive-ts-contract-reaches-angular-consumer", "angular" in r["stacks"], str(r["stacks"]))
        r = select(tmp, [".github/workflows/x.yml"], "frozen")
        check("positive-workflow-change-has-gates", any("actionlint" in g for g in r["gates"]), str(r["gates"]))
        r = select(tmp, ["svc/Dockerfile"], "frozen")
        check("positive-docker-change-has-gates", any("docker" in g for g in r["gates"]), str(r["gates"]))
        for rel in (".claude/commands/verify.md", "CLAUDE.md"):
            r = select(tmp, [rel], "frozen")
            check(f"positive-kit-change-has-kit-gates {rel}", any("kit lints" in g for g in r["gates"]), str(r["gates"]))
        for rel in ("svc/dev-requirements.txt", "svc/requirements/base.txt"):
            check(f"negative-build-file-is-not-docs {rel}", classify_file(rel) == "python", classify_file(rel))
        (tmp / "package.json").write_text('{"name":"root"}\n', encoding="utf-8")
        (tmp / "svc" / "pyproject.toml").write_text("[project]\nname='s'\n", encoding="utf-8")
        r = select(tmp, ["db/1.sql"], "frozen")
        check("positive-sql-under-root-manifest-keeps-python", "alembic check" in r["gates"], str(r["gates"]))
        (tmp / "web" / "package.json").write_text('{"name":"web",}\n', encoding="utf-8")
        r = select(tmp, ["packages/contracts/src/dto.ts"], "frozen")
        check("mutation-unreadable-package-json-broadens", "angular" in r["stacks"], str(r["stacks"]))
        for bad in ("", "nope"):
            check(f"negative-unresolvable-base-is-refused {bad!r}",
                  main(["--root", str(tmp), "--base", bad]) == 2)
        for rel in ("svc/CLAUDE.md", "claude.md", ".Claude/rules/a.md", "svc/.claude/skills/x/SKILL.md", "AGENTS.md",
                    "GEMINI.md", ".github/copilot-instructions.md", "plugins/p/agents/a.md"):
            r = select(tmp, [rel], "frozen")
            check(f"positive-instruction-file-has-gates {rel}", bool(r["gates"]) and r["selection"] != "DOCS", str(r))
        r = select(tmp, ["docs/guide.md"], "frozen")
        check("negative-plain-docs-has-no-gates", r["selection"] == "DOCS" and not r["gates"], str(r["gates"]))
        for rel in (".claude/scripts/review_state.py", "CLAUDE.md"):
            r = select(tmp, [rel], "frozen")
            check(f"positive-enforcement-change-is-audited {rel}", "security audit (pre-pr)" in r["gates"], str(r["gates"]))
        for rel in ("svc/prompts/system.md", "prompts/agent.txt", "svc/evals/golden/a.md"):
            check(f"negative-prompt-or-golden-is-not-docs {rel}", select(tmp, [rel], "frozen")["selection"] == "FULL", rel)
        (tmp / "notes.md").symlink_to("svc/a.py")
        check("negative-symlinked-md-is-not-docs", select(tmp, ["notes.md"], "frozen")["selection"] == "FULL")
        r = select(tmp, ["packages/gone/package.json", "packages/gone/src/d.ts"], "frozen")
        check("mutation-deleted-package-json-broadens", "angular" in r["stacks"], str(r["stacks"]))
        (tmp / "docs").mkdir()
        git(["mv", "svc/a.py", "docs/a.md"], tmp)
        git(["commit", "-qm", "rename"], tmp)
        check("positive-rename-keeps-the-source", "svc/a.py" in changed_files(tmp, "HEAD~1"),
              str(changed_files(tmp, "HEAD~1")))

    with tempfile.TemporaryDirectory() as td:  # impact matrix: docs, toolkit, component, contract, mixed, unknown
        tmp = Path(td)
        pom = "<project><groupId>g</groupId><artifactId>{}</artifactId>{}</project>\n"
        dep = "<dependencies><dependency><groupId>g</groupId><artifactId>{}</artifactId></dependency></dependencies>"
        files = {
            "java/core/pom.xml": pom.format("core", ""),
            "java/core/src/A.java": "class A {}\n",
            "java/mid/pom.xml": pom.format("mid", dep.format("core")),
            "java/app/pom.xml": pom.format("app", dep.format("mid")),
            "java/other/pom.xml": pom.format("other", ""),
            "java/core/src/main/resources/application.properties": "a=1\n",
            "py/lib/pyproject.toml": "[project]\nname = 'shared_lib'\n",
            "py/lib/m.py": "A = 1\n",
            "py/svc/pyproject.toml": "[project]\nname = 'svc'\ndependencies = ['shared-lib>=1']\n",
            "py/solo/pyproject.toml": "[project]\nname = 'solo'\n",
            "web/angular.json": "{}\n",
            "web/package.json": '{"name":"web"}\n',
            "web/src/a.scss": "a {}\n",
            "web/package-lock.json": "{}\n",
            "api/package.json": '{"name":"api","dependencies":{"@nestjs/core":"1"}}\n',
            "api/prisma/schema.prisma": "model A {}\n",
            "go/main.go": "package main\n",
            ".claude/scripts/lint-skills.sh": "#!/bin/bash\n",
            ".claude/scripts/check-doc-refs.sh": "#!/bin/bash\n",
            ".claude/hooks/x.py": "X = 1\n",
            ".claude/settings.json": "{}\n",
            ".mcp.json": "{}\n",
            "docs/guide.md": "# g\n",
        }
        for rel, body in files.items():
            (tmp / rel).parent.mkdir(parents=True, exist_ok=True)
            (tmp / rel).write_text(body, encoding="utf-8")
        app_gates = ("ruff", "mypy", "pytest", "mvnw test", "unit tests", "node unit tests", "flutter analyze", "tsc")

        def sel(*changed: str, stage: str = "") -> dict[str, Any]:
            # toolkit cases need the frozen gates; component cases are the development loop unless they say otherwise
            component_case = changed[0].startswith(("java/", "py/", "web/")) and not stage
            return select(tmp, list(changed), stage or ("iteration" if component_case else "frozen"))

        def paths(r: dict[str, Any]) -> list[str]:
            return [c["path"] for c in r.get("components", [])]

        r = sel("docs/guide.md")
        check("matrix-docs-only-runs-only-doc-checks",
              r.get("scope") == "docs" and r["gates"] == ["doc reference check (check-doc-refs.sh)"], str(r["gates"]))
        for rel in (".claude/hooks/x.py", ".claude/settings.json", ".mcp.json"):
            r = sel(rel)
            check(f"matrix-toolkit-only-runs-no-application-gate {rel}",
                  r.get("scope") == "toolkit" and not set(r["gates"]) & set(app_gates) and not r["stacks"]
                  and "kit lints and selftests (toolkit-lint.yml)" in r["gates"], str(r["gates"]))
        check("matrix-toolkit-enforcement-keeps-security-audit",
              "security audit (pre-pr)" in sel(".claude/hooks/x.py")["gates"])
        r = sel("web/src/a.scss")
        check("matrix-stylesheet-selects-its-app-only",
              r["selection"] == "SCOPED" and r["stacks"] == ["angular"] and paths(r) == ["web"], str(r["stacks"]))
        r = sel("web/package-lock.json")
        check("matrix-lockfile-selects-its-package", r["selection"] == "SCOPED" and r["stacks"] == ["angular"],
              str(r["stacks"]))
        r = sel("api/prisma/schema.prisma")
        check("matrix-prisma-selects-its-node-package", r["selection"] == "SCOPED" and r["stacks"] == ["node"],
              str(r["stacks"]))
        r = sel("java/core/src/main/resources/application.properties")
        check("matrix-java-resource-selects-java", r["selection"] == "SCOPED" and r["stacks"] == ["java"], str(r["stacks"]))
        r = sel("java/core/src/A.java")
        check("matrix-maven-dependents-are-transitive",
              paths(r) == ["java/app", "java/core", "java/mid"], str(paths(r)))
        r = sel("py/lib/m.py")
        check("matrix-python-dependents-found", paths(r) == ["py/lib", "py/svc"], str(paths(r)))
        r = sel("py/lib/m.py", "web/src/a.scss", "docs/guide.md")
        check("matrix-mixed-and-cross-layer", r.get("scope") == "app" and r["stacks"] == ["angular", "python"]
              and "web" in paths(r) and "py/svc" in paths(r), str((r["stacks"], paths(r))))
        r = sel("go/main.go")
        check("matrix-unsupported-file-is-FULL", r["selection"] == "FULL" and r.get("scope") == "app", r["selection"])
        (tmp / "java" / "mid" / "pom.xml").write_text("<project>", encoding="utf-8")
        r = sel("java/core/src/A.java")
        check("mutation-unreadable-pom-runs-the-whole-stack", "java" in r["stacks"] and not paths(r), str(paths(r)))
        (tmp / "java" / "mid" / "pom.xml").write_text(pom.format("mid", dep.format("core")), encoding="utf-8")

        # project settings: only the copy committed on the merge target counts
        (tmp / ".claude" / "lifecycle.json").write_text('{"impact_paths":{"go/**":["node"]}}\n', encoding="utf-8")
        for args in (["init", "-q"], ["config", "user.email", "t@t"], ["config", "user.name", "t"],
                     ["add", "-A"], ["commit", "-qm", "base"]):
            git(args, tmp)
        check("negative-working-tree-override-is-ignored", sel("go/main.go")["selection"] == "FULL")
        git(["update-ref", "refs/remotes/origin/develop", "HEAD"], tmp)
        r = sel("go/main.go")
        check("positive-override-on-merge-target-scopes-unknown-file",
              r["selection"] == "SCOPED" and r["stacks"] == ["node"], str(r["stacks"]))
        check("negative-component-evidence-needs-the-opt-in", not paths(sel("py/lib/m.py", stage="frozen")))
        (tmp / ".claude" / "lifecycle.json").write_text('{"component_scoping":true}\n', encoding="utf-8")
        git(["commit", "-aqm", "opt in"], tmp)
        git(["update-ref", "refs/remotes/origin/develop", "HEAD"], tmp)
        opted = paths(sel("py/lib/m.py", stage="frozen"))
        check("positive-opted-in-project-narrows-pr-evidence", opted == ["py/lib", "py/svc"], str(opted))

    with tempfile.TemporaryDirectory() as td:  # review findings: every case here narrowed a run on partial knowledge
        tmp = Path(td)

        def put(rel: str, body: str = "x\n") -> None:
            (tmp / rel).parent.mkdir(parents=True, exist_ok=True)
            (tmp / rel).write_text(body, encoding="utf-8")

        def sel(*changed: str, stage: str = "iteration") -> dict[str, Any]:
            return select(tmp, list(changed), "frozen" if stage == "frozen" or changed[0] in audited else stage)

        audited = {"j/src/main/resources/application.yml", "frontend/apps/web/src/index.html",
                   "frontend/package-lock.json", "api/uv.lock"} | {
            f".claude/skills/x/{n}" for n in ("scripts/run.sh", "scripts/run", "scripts/run.bash", "hooks.json", "c.yaml")}

        for rel in ("api/pyproject.toml", "be/pyproject.toml", "be/m/pyproject.toml", "lib/pyproject.toml"):
            put(rel, f"[project]\nname = '{Path(rel).parent.name}'\n")
        put("svc/pyproject.toml", "[project]\nname='svc'\n[tool.poetry.group.test.dependencies]\nlib={path='../lib'}\n")
        put("frontend/package.json", '{"name":"fe"}\n')
        put("frontend/apps/web/angular.json", "{}\n")
        put("frontend/apps/web/package.json", '{"name":"web","optionalDependencies":{"s":"file:../../../shared-ui"}}\n')
        put("shared-ui/package.json", '{"name":"@x/s"}\n')
        put("site/package.json", '{"name":"site","dependencies":{"next":"1"}}\n')
        put("dj/pyproject.toml", "[project]\nname='dj'\n")
        put("dj/theme/package.json", '{"name":"theme"}\n')
        put("j/pom.xml", "<project><artifactId>j</artifactId></project>\n")
        put("pubspec.yaml", "name: root\nworkspace:\n  - apps/a\n")
        put("apps/a/pubspec.yaml", "name: a\nflutter:\n  sdk: flutter\n")

        for rel in ("api/app/plugins/orders/hooks/submit.py", "api/src/plugins/commands/create.ts",
                    "api/.claude/impl.py"):
            r = sel(rel)
            check(f"review-app-code-is-not-toolkit {rel}", r["scope"] == "app" and bool(r["stacks"]), str(r["stacks"]))
        check("review-unowned-file-drops-the-component-list", not sel("scripts/u.py", "lib/m.py")["components"])
        check("review-FULL-has-no-component-list", not sel("x.go", "lib/m.py")["components"])
        check("review-changed-manifest-drops-the-component-list", not sel("lib/pyproject.toml")["components"])
        check("review-poetry-group-dependent-is-found",
              "svc" in [c["path"] for c in sel("lib/m.py")["components"]], str(sel("lib/m.py")["components"]))
        put("svc/requirements.txt", "-r ../lib/requirements.txt\n")
        check("review-requirements-include-is-unresolved", not sel("lib/m.py")["components"])
        (tmp / "svc" / "requirements.txt").unlink()
        r = sel("frontend/pnpm-lock.yaml")
        check("review-nested-workspace-lockfile-reaches-members", "angular" in r["stacks"], str(r["stacks"]))
        r = sel("shared-ui/a.scss")
        check("review-aliased-file-dependency-is-found", "angular" in r["stacks"], str(r["stacks"]))
        r = sel("site/app/card.scss")
        check("review-next-app-stylesheet-selects-react", "react" in r["stacks"], str(r["stacks"]))
        check("review-nested-theme-under-a-backend-is-FULL", sel("dj/theme/t/base.html")["selection"] == "FULL")
        r = sel("pubspec.lock")
        check("review-pub-workspace-lockfile-reaches-members", "apps/a" in r["flutter_packages"], str(r["flutter_packages"]))
        for rel in ("j/src/main/resources/application.yml", "frontend/apps/web/src/index.html",
                    "frontend/package-lock.json", "api/uv.lock",
                    *sorted(a for a in audited if a.startswith(".claude/"))):
            r = sel(rel)
            check(f"review-security-audit-kept {rel}", "security audit (pre-pr)" in r["gates"], str(r["gates"]))
        for rel in ("j/src/main/resources/prompts/s.st", "api/app/plugins/agents/prompts/system.md",
                    "api/plugins/skills/golden/a.md"):
            check(f"review-prompt-resource-is-never-narrowed {rel}", sel(rel)["selection"] == "FULL", sel(rel)["scope"])
        for name, body in (("svc/setup.py", "setup()\n"), ("svc/requirements/base.txt", "lib\n"),
                           ("svc/requirements-dev.txt", "lib\n")):
            put("svc/package.json", '{"name":"svc-js"}\n')
            put(name, body)
            check(f"review-unparsed-python-dependencies-drop-the-list {name}", not sel("lib/m.py")["components"])
            (tmp / name).unlink()
        (tmp / "svc" / "package.json").unlink()
        put("frontend/apps/web/tsconfig.json", '{"compilerOptions":{"paths":{"@c/*":["../../../c/*"]}}}\n')
        check("review-tsconfig-paths-drop-the-list", not sel("shared-ui/x.ts")["components"])
        (tmp / "frontend" / "apps" / "web" / "tsconfig.json").unlink()
        check("review-pr-evidence-runs-the-whole-stack", not sel("lib/m.py", stage="frozen")["components"])

        for args in (["init", "-q"], ["config", "user.email", "t@t"], ["config", "user.name", "t"],
                     ["add", "-A"], ["commit", "-qm", "base"]):
            git(args, tmp)
        git(["update-ref", "refs/remotes/origin/develop", "HEAD"], tmp)
        put("api/auth.py")
        put(".claude/lifecycle.json", '{"integration_branch":"mine"}\n')
        git(["add", "-A"], tmp)
        git(["commit", "-qm", "work"], tmp)
        git(["update-ref", "refs/remotes/origin/mine", "HEAD"], tmp)
        check("review-branch-cannot-pick-an-empty-base", "api/auth.py" in stage_files(tmp, None, "frozen"),
              str(stage_files(tmp, None, "frozen")))
        git(["update-ref", "-d", "refs/remotes/origin/develop"], tmp)
        check("review-unresolvable-default-base-is-not-empty", "api/auth.py" in stage_files(tmp, None, "frozen"),
              str(stage_files(tmp, None, "frozen")))
        git(["update-ref", "refs/remotes/origin/develop", "HEAD"], tmp)  # a release: nothing differs from develop
        check("release-without-pr-base-is-empty", "api/auth.py" not in stage_files(tmp, None, "frozen"))
        for sha, label in (("HEAD~1", "release-pr-base-adds-its-changes"), ("no-such", "unknown-pr-base-selects-all")):
            os.environ["VERIFY_BASE_SHA"] = sha
            check(label, "api/auth.py" in stage_files(tmp, None, "frozen"), str(stage_files(tmp, None, "frozen")))
        os.environ.pop("VERIFY_BASE_SHA")

    docs = scan_docs()
    check("scan-docs clean", docs == [], str(docs))
    print("selftest PASS" if fail == 0 else f"selftest FAIL {fail}")
    return 0 if fail == 0 else 2


def benchmark() -> int:
    """Public --benchmark: same fixture, print executed selector timings."""
    rc = selftest()
    return rc


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    p.add_argument("--root", type=Path, default=None)
    p.add_argument("--base", default=None, help="git merge-base ref (e.g. origin/develop)")
    p.add_argument("--files", default=None, help="comma-separated relative paths (skip git)")
    p.add_argument("--stage", choices=("iteration", "frozen"), default="iteration")
    p.add_argument("--scan-docs", action="store_true")
    p.add_argument("--selftest", action="store_true")
    p.add_argument("--benchmark", action="store_true")
    args = p.parse_args(argv)

    if args.selftest or args.benchmark:
        return selftest()
    if args.scan_docs:
        findings = scan_docs()
        for f in findings:
            print(f)
        return 0 if not findings else 1

    root = (args.root or Path.cwd()).resolve()
    if args.base is not None and not args.files and (
            not args.base or git(["rev-parse", "--verify", "--quiet", f"{args.base}^{{commit}}"], root).returncode != 0):
        print(f"check-verify-impact: --base {args.base!r} is not a commit; an empty diff would select nothing", file=sys.stderr)
        return 2
    if args.files:
        files = [x.strip() for x in args.files.split(",") if x.strip()]
    else:
        files = stage_files(root, args.base, args.stage)
    result = select(root, files, args.stage)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
