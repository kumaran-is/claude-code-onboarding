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
    base = base or frozen_base(root, stage)
    if stage == "frozen" and (not base or git(["merge-base", base, "HEAD"], root).returncode != 0):
        # No baseline to compare with: every tracked file counts as changed, never none.
        return sorted({*git(["ls-files"], root).stdout.splitlines(), *changed_files(root, None)})
    return changed_files(root, base)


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


def classify_file(rel: str) -> str:
    name = Path(rel).name.lower()
    low = rel.replace("\\", "/").lower()
    suf = Path(rel).suffix.lower()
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


def sql_backends(root: Path, rel: str) -> set[str]:
    """The backend that owns a SQL file: nearest manifest above it, else every backend present, else Python."""
    for parent in (root / rel).parents:
        if parent == root:
            break  # a root manifest is often only a workspace file: it never narrows the answer
        owned = {stack for name, stack in BACKENDS.items() if (parent / name).is_file()}
        if owned:
            return owned
    return (set(detect_present_stacks(root)) & set(BACKENDS.values())) or {"python"}


def ts_consumers(root: Path, files: list[str]) -> tuple[set[str], list[str]]:
    """Stacks of every package.json package that depends, directly or not, on a package with a changed file."""
    packages: dict[Path, tuple[str, set[str]]] = {}
    unreadable: list[str] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = kept(dirpath, dirnames, SKIP_WALK)
        if "package.json" not in filenames:
            continue
        here = Path(dirpath)
        try:
            data = json.loads((here / "package.json").read_text(encoding="utf-8"))
            deps = {d for key in ("dependencies", "devDependencies", "peerDependencies") for d in data.get(key, {})}
            packages[here] = (str(data.get("name", "")), deps)
        except (OSError, ValueError, AttributeError, TypeError) as exc:
            unreadable.append(f"unreadable package.json: {here.relative_to(root)} ({type(exc).__name__})")
            packages[here] = ("", set())
    changed: set[str] = set()
    for rel in files:
        if Path(rel).suffix.lower() in {".ts", ".tsx", ".js", ".json"}:
            owner = next((p for p in (root / rel).parents if p in packages), None)
            if owner and owner != root:
                # an unreadable manifest has no name: keep a marker so its unknown consumers still broaden
                changed.add(packages[owner][0] or str(owner))
    changed.discard("")
    # a removed package.json takes the package's name with it: its consumers are as unknown as with an unreadable one
    gone = [f for f in files if Path(f).name == "package.json" and not (root / f).exists()]
    unreadable += [f"removed package.json: {f}" for f in gone]
    changed.update(gone)
    stacks: set[str] = set()
    notes: list[str] = []
    seen: set[Path] = set()
    grew = True
    while grew:
        grew = False
        for pkg, (name, deps) in packages.items():
            if pkg in seen or not deps & changed:
                continue
            seen.add(pkg)
            grew = True
            changed.add(name)
            if (pkg / "angular.json").is_file():
                stacks.add("angular")
            elif any(pkg.glob("vite.config*")):
                stacks.add("react")
            else:
                stacks.add("node")
            notes.append(f"{name or pkg.name} depends on a changed package")
    if unreadable and changed:  # who depends on the change is unknown: every present web stack
        stacks |= set(detect_present_stacks(root)) & {"angular", "react", "node"}
    return stacks, notes + (unreadable if changed else [])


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
    instructions = [f for f in files if is_instruction_file(f)]
    unknown = sorted(f for f, k in kinds.items() if k == "unknown")
    docs_only = bool(files) and all(k == "docs" for k in kinds.values())
    empty = not files
    design_files = sorted(f for f in files if DESIGN_SURFACE_RE.search(f.replace("\\", "/").lower()))
    docs_only = docs_only and not design_files and not instructions

    stacks: set[str] = set()
    for f, k in kinds.items():
        if k in {"docs", "unknown", "generated", "security", "ci", "infra"}:
            continue
        stacks.add("flutter" if k == "flutter" else k)
        if k == "openapi":
            stacks.add("openapi")
        if k == "sql":
            stacks.update(sql_backends(root, f))
            stacks.add("sql")
    consumer_stacks, consumer_notes = ts_consumers(root, files)
    stacks.update(consumer_stacks)

    flutter_touched: set[Path] = set()
    for f, k in kinds.items():
        if k in {"flutter", "generated"} or f.endswith(".dart"):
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
    if any(Path(f).name == "pubspec.yaml" for f in files) and (every := dart_packages(root)):
        flutter_all = set(flutter_all) | set(every)
        stacks.add("flutter")

    openapi_extra = fan_out_openapi(root, files)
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
    if (root / KIT_LINTS).is_file() and any(f == "CLAUDE.md" or f.startswith(".claude/") for f in files):
        cheap_gates.append("kit lints and selftests (toolkit-lint.yml)")
    elif instructions:
        cheap_gates.append("instruction review (code-reviewer and security-reviewer)")
    if instructions and "kit lints and selftests (toolkit-lint.yml)" not in cheap_gates and (root / KIT_LINTS).is_file():
        cheap_gates.append("kit lints and selftests (toolkit-lint.yml)")
    if "openapi" in stacks:
        cheap_gates.append("openapi consumer check")
    if "terraform" in stacks:
        cheap_gates.append("terraform validate")
    if any(AISEC_RE.search(f.replace("\\", "/")) for f in files) or (
        selection == "FULL" and stage == "frozen"
    ):
        cheap_gates.append("AISEC hook registration (apply-aisec-hook-registration.py --check)")
        cheap_gates.append("AISEC traceability (check-aisec-traceability.py --check)")
    if (any(kinds.get(f) == "security" or AUTH_RE.search(f) or needs_security_audit(root, f) for f in files)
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

    return {
        "stage": stage,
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
