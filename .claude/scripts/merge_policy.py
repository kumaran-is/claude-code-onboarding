#!/usr/bin/env python3
"""Which changes a person must merge. `lifecycle.py auto-merge` runs the copy committed on the TARGET branch, so a
pull request cannot change the rules that judge it.

Ordinary is the exception and is listed: the trees in ORDINARY (a project replaces them with `auto_merge_paths` in
`.claude/lifecycle.json` on the target branch) plus README and CHANGELOG. Everything else is a person's merge, and
so is anything below even inside an ordinary tree. Reviewers hold the rest with `MERGE-MANUAL:`.
Everything that cannot be read is a reason, never a pass.

Usage: merge_policy.py --selftest
"""

from __future__ import annotations

import fnmatch
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ORDINARY = ("src/", "app/", "apps/", "lib/", "packages/", "test/", "tests/", "e2e/", "integration_test/", "docs/")
ORDINARY_FILES = ("readme.md", "changelog.md")
# Inside those trees only known source, style, text and image types are ordinary: an unknown file type is held.
ORDINARY_SUFFIXES = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".py", ".dart", ".java", ".kt", ".swift", ".go",
                     ".rs", ".html", ".css", ".scss", ".md", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".arb")
# Dependencies, build, test and gate configuration, in lower case. Dot files and dot folders are held too.
MANUAL_NAMES = (
    "makefile", "*.mk", "claude.md", "claude.local.md", "agents.md", "security.md", "codeowners", "design.md",
    "conftest.py", "pytest.ini", "tox.ini", "setup.cfg", "setup.py", "pyproject.toml", "uv.lock", "requirements*.txt",
    "ruff.toml", "mypy.ini", "package.json", "package-lock.json", "pnpm-lock.yaml", "pnpm-workspace.yaml",
    "yarn.lock", "angular.json", "nx.json", "project.json", "tsconfig*.json", "vite.config.*", "vitest.config.*",
    "jest.config.*", "playwright.config.*", "eslint.config.*", "pubspec*.yaml", "pubspec.lock", "melos.yaml",
    "analysis_options.yaml", "pom.xml", "*.gradle*", "gradlew*", "go.mod", "go.sum", "cargo.toml", "cargo.lock",
    "gemfile*", "*.sh", "dockerfile*", "*compose*.yml", "*compose*.yaml", "*.tf", "*.tfvars", "firebase.json",
    "*.rules", "*.entitlements", "info.plist", "androidmanifest.xml", "*.config.*", "*.lock", "*.lockb", "*.yml",
    "*.yaml", "*.toml", "*.ini", "*.conf", "*.properties", "*.env", "*.plist", "podfile*", "npm-shrinkwrap.json",
    "build.rs", "vercel.json", "package.swift", "gulpfile.*", "webpack.*", "karma.*", "noxfile.py", "*.setup.*",
)
SENSITIVE = (
    ("an approval record", re.compile(r"(^|/)approvals?/")),
    ("dependency list", re.compile(r"(^|/)requirements/")),
    ("data model", re.compile(r"(^|[/_.-])models?($|[/_.-])|entit(y|ies)")),
    ("configuration", re.compile(r"(^|[/_.-])(config|settings)($|[/_.-])")),
    ("database or migration", re.compile(r"alembic|migrat|schema|(^|/)db/|database|\.sql$|\.prisma$")),
    ("security control", re.compile(
        r"auth|secur|identity|token|credential|secret|crypt|permission|authz|rbac|tenant|certif|keychain|keystore|"
        r"privacy|consent|payment|billing|login|signin|sign_in|session|password|passwd|oauth|csrf|guard|middleware|"
        r"polic|sanitiz|stripe|subscription|checkout|invoice|webhook|admin|cookie|impersonat|refund|payout|wallet|"
        r"access[_-]?control|api[_-]?key|(^|[/_.-])(mfa|otp|sso|saml|hmac|csp)($|[/_.-])|(^|[/_.-])(tls|jwt|cors|acl|roles?)($|[/_.-])")),
    ("infrastructure, deployment or release", re.compile(r"(^|/)(infra|infrastructure|deploy|terraform|k8s|helm)/")),
    ("hardware or firmware", re.compile(r"firmware|esp32|(^|[/_.-])ota($|[/_.-])|actuat|efuse|gpio|relay|provision")),
    ("a script a gate or build may run", re.compile(r"(^|/)scripts/")),
)
TEST_PATH = re.compile(r"(^|/)(tests?|e2e|integration_test)/|(^|/)test_[^/]+\.py$|_test\.(dart|py|go)$|"
                       r"\.(spec|test)\.[cm]?[jt]sx?$|Tests?\.(java|kt|swift)$")


def path_reason(path: str, trees: tuple[str, ...] = ORDINARY) -> str:
    """Why a person merges a change to `path`; "" when the path alone does not require one."""
    low = path.casefold()
    name = low.rsplit("/", 1)[-1]
    if not (path.startswith(tuple(trees)) or ("/" not in path and name in ORDINARY_FILES)):
        return "outside the trees that may merge on their own"
    if any(part.startswith(".") for part in path.split("/")):
        return "hidden file or folder (tool, agent or environment configuration)"
    if any(fnmatch.fnmatchcase(name, pattern) for pattern in MANUAL_NAMES):
        return "dependency, build, test or gate configuration"
    words = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", path).casefold()  # JwtService -> jwt_service
    sensitive = next((why for why, pattern in SENSITIVE if pattern.search(low) or pattern.search(words)), "")
    if sensitive:
        return sensitive
    return "" if name.endswith(ORDINARY_SUFFIXES) else "a file type that is not known to be plain source or text"


def changes(root: Path, base: str, head: str) -> list[tuple[str, str, str, str]]:
    """(status, old mode, new mode, path) for every file that differs; a rename is a delete plus an add."""
    env = {**os.environ, "GIT_GRAFT_FILE": os.devnull}
    out = subprocess.run(
        ["git", "--no-replace-objects", "diff", "--raw", "-z", "--no-renames", "--ignore-submodules=none",
         "--no-ext-diff", f"{base}...{head}"],
        cwd=root, capture_output=True, check=True, timeout=60, env=env).stdout
    parts = out.split(b"\0")
    found = []
    for meta, raw in zip(parts[::2], parts[1::2]):
        old_mode, new_mode, _, _, status = meta.decode().lstrip(":").split(" ")
        found.append((status[0], old_mode, new_mode, os.fsdecode(raw)))
    return found


def manual_changes(root: Path, base: str, head: str, trees: tuple[str, ...] = ORDINARY) -> list[str]:
    """Why a person merges this range; [] when nothing in it requires one."""
    try:
        found = changes(root, base, head)
    except (subprocess.SubprocessError, OSError, ValueError) as exc:
        return [f"the changed files cannot be read ({type(exc).__name__})"]
    if not found:
        return ["no changed file was found"]
    held = []
    for status, old_mode, new_mode, path in found:
        why = path_reason(path, trees)
        if {old_mode, new_mode} - {"000000", "100644"}:
            why = why or "executable, symlink, submodule or mode change"
        if not why and status == "D" and TEST_PATH.search(path):
            why = "a test file was removed"
        if why:
            held.append(f"{path}: {why}")
    return held


def selftest() -> int:
    failed = []

    def ok(condition: bool, name: str) -> None:
        print(f"  {'ok  ' if condition else 'FAIL'} {name}")
        if not condition:
            failed.append(name)

    for path in (".claude/hooks/x.sh", "CLAUDE.md", "Makefile", "src/package.json", "apps/api/pyproject.toml",
                 "src/auth/login.py", "apps/api/alembic/versions/1.py", "src/db/model.py", "apps/web/Dockerfile",
                 "apps/x/.env.example", "packages/a/scripts/build.js", "firmware/main.c", "scripts/x.py",
                 "src/billing/charge.ts", "src/login/session.ts", "src/users/password_reset.py", "src/jwt.ts",
                 "src/middleware/cors.ts", "src/guards/roles.guard.ts", "src/acl/policy.py", "src/stripe/webhook.ts",
                 "src/subscriptions/charge.ts", "src/models/user.py", "src/orders/order.entity.ts",
                 "apps/api/requirements/base.txt", "apps/ios/Podfile", "apps/api/poetry.lock", "packages/a/bun.lock",
                 "packages/a/npm-shrinkwrap.json", "packages/a/build.rs", "apps/web/next.config.ts",
                 "apps/web/webpack.config.js", "apps/web/nginx.conf", "apps/web/vercel.json", "src/core/config.py",
                 "docs/approvals/lock.md", "packages/a/Pipfile", "apps/api/requirements.in", "apps/api/constraints.txt",
                 "apps/api/dev-requirements.txt", "apps/ios/Package.swift", "apps/ios/Package.resolved", "app/composer.json",
                 "apps/x/deno.json", "apps/x/App.csproj", "packages/go.work", "app/Runner.xcodeproj/project.pbxproj",
                 "apps/web/karma.conf.js", "apps/web/jest.setup.ts", "apps/web/gulpfile.js", "apps/web/webpack.prod.js",
                 "apps/turbo.json", "apps/x/Jenkinsfile", "apps/x/Procfile", "src/noxfile.py", "src/mfa.ts", "src/otp.ts",
                 "src/sso.ts", "src/saml.py", "src/api-key.ts", "src/access_control.py", "src/admin/users.ts",
                 "src/cookies.ts", "src/hmac.py", "src/csp.ts", "src/impersonate.ts", "src/JwtService.java",
                 "src/jwtVerifier.ts", "src/corsFilter.ts", "src/refund.ts", "src/payouts.ts", "src/wallet.ts",
                 "src/users/user.model.ts", "src/user_model.py", "tools/x.py", "docs/.hidden/x.md", "app/android/AndroidManifest.xml"):
        ok(path_reason(path) != "", f"a person merges: {path}")
    for path in ("src/home/page.ts", "apps/web/src/app.ts", "lib/widgets/chart.dart", "docs/notes.md",
                 "tests/test_home.py", "README.md", "CHANGELOG.md"):
        ok(path_reason(path) == "", f"ordinary: {path}")
    ok(path_reason("src/a.py", ("web/",)) != "", "a project's own trees replace the defaults")
    ok(path_reason("web/.env", ("web/",)) != "", "a wider tree does not unlock a hidden file")

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        root = Path(tmp)

        def git(*args: str) -> str:
            return subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "-c", "core.hooksPath=/dev/null",
                                   *args], cwd=root, capture_output=True, check=True, text=True).stdout.strip()

        def commit(files: dict[str, str]) -> str:
            for path, text in files.items():
                (root / path).parent.mkdir(parents=True, exist_ok=True)
                (root / path).write_text(text, encoding="utf-8")
            git("add", "-A")
            git("commit", "-qm", "x", "--allow-empty")
            return git("rev-parse", "HEAD")

        git("init", "-q")
        base = commit({"src/a.ts": "1\n", "tests/test_a.py": "def test_a():\n    assert 1\n"})
        head = commit({"src/a.ts": "2\n"})
        ok(manual_changes(root, base, head) == [], "a source change is ordinary")
        ok(manual_changes(root, head, head) == ["no changed file was found"], "an empty range is not a pass")
        (root / "src/a.ts").chmod(0o755)
        ok(any("mode change" in r for r in manual_changes(root, base, commit({}))), "a mode change is manual")
        (root / "src/a.ts").chmod(0o644)
        git("rm", "-q", "tests/test_a.py")
        ok(any("test file was removed" in r for r in manual_changes(root, base, commit({}))), "a removed test is manual")
        head = commit({".claude/x.py": "x\n"})
        git("mv", ".claude/x.py", "src/x.py")
        ok(any(".claude/x.py" in r for r in manual_changes(root, head, commit({}))), "a rename keeps its old side")
        ok(manual_changes(root, "nope", head)[0].startswith("the changed files cannot be read"), "unreadable holds")
    print("selftest PASS" if not failed else "selftest FAIL")
    return 1 if failed else 0


if __name__ == "__main__":
    if sys.argv[1:] != ["--selftest"]:
        print(__doc__, file=sys.stderr)
        raise SystemExit(2)
    raise SystemExit(selftest())
