#!/usr/bin/env python3
"""Validate the staged wireframe site and publish it. Claude runs `prepare`; a person runs `publish`.

  publish-wireframes.py prepare                 validate wireframes-site/, print every file with its hash and a digest
  publish-wireframes.py publish --digest HEX    (your own terminal) re-validate, confirm by typing the project id, deploy
  publish-wireframes.py --selftest

Allowlist: wireframes-site/ may hold index.html plus byte-identical copies of wireframes/**/*.html and
<project>/*-dual-theme.html or <project>/*-wireframe.html. Anything else (other types, dot files, symlinks,
edited copies) fails. `publish` refuses without an interactive terminal, and pre-bash-guard.py blocks Claude
from running it or any Firebase Hosting deploy. Neither is operating-system isolation.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

SITE = "wireframes-site"
HOSTING_KEYS = {"public", "ignore", "cleanUrls", "trailingSlash", "headers"}  # no predeploy, rewrites or functions
NEVER_SOURCES = {".git", ".github", ".claude", "node_modules", "sample", SITE}


class Refused(Exception):
    pass


def read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise Refused(f"{path.name} is missing or unreadable: {exc}") from exc
    if not isinstance(data, dict):
        raise Refused(f"{path.name} is not a JSON object")
    return data


def source_allowed(relative: Path) -> bool:
    parts = relative.parts
    if relative.suffix != ".html" or any(p.startswith(".") for p in parts):
        return False
    if parts[0] == "wireframes" and len(parts) > 1:
        return True
    return len(parts) == 2 and parts[0] not in NEVER_SOURCES and parts[1].endswith(("-dual-theme.html", "-wireframe.html"))


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def prepare(root: Path) -> tuple[str, list[tuple[str, str]], str]:
    """-> (project id, [(hash, path)], digest). Raises Refused on anything outside the allowlist."""
    hosting = read_json(root / "firebase.json").get("hosting")
    if not isinstance(hosting, dict) or hosting.get("public") != SITE:
        raise Refused(f'firebase.json must hold one hosting object with "public": "{SITE}"')
    extra = sorted(set(hosting) - HOSTING_KEYS)
    if extra:
        raise Refused(f"firebase.json hosting has keys outside the allowlist: {', '.join(extra)}")
    project = (read_json(root / ".firebaserc").get("projects") or {}).get("default", "")
    if not re.fullmatch(r"[a-z][a-z0-9-]{4,29}", str(project)):
        raise Refused(".firebaserc has no valid projects.default")
    site = root / SITE
    if site.is_symlink() or not (site / "index.html").is_file():
        raise Refused(f"{SITE}/index.html is missing, or {SITE} is a symlink")
    files: list[tuple[str, str]] = []
    for path in sorted(site.rglob("*")):
        relative = path.relative_to(site)
        if path.is_symlink():
            raise Refused(f"symlink in {SITE}: {relative}")
        if path.is_dir():
            continue
        if relative.as_posix() != "index.html":
            if not source_allowed(relative):
                raise Refused(f"not an allowed wireframe: {relative}")
            source = root / relative
            if source.is_symlink() or not source.is_file() or source.resolve() != root.resolve() / relative:
                raise Refused(f"no real source file for {relative}")
            if sha256(source) != sha256(path):
                raise Refused(f"staged copy differs from its source: {relative}")
        files.append((sha256(path), relative.as_posix()))
    digest = hashlib.sha256((project + "\n" + "".join(f"{h}  {p}\n" for h, p in files)).encode()).hexdigest()
    return project, files, digest


def describe(path: Path) -> str:
    """Size and <title> of a page. Non-printable characters are dropped so a page cannot rewrite the terminal."""
    text = path.read_text(encoding="utf-8", errors="replace")
    found = re.search(r"<title[^>]*>(.*?)</title>", text, re.I | re.S)
    title = "".join(c for c in " ".join(found.group(1).split()) if c.isprintable())[:80] if found else "(no title)"
    return f"{path.stat().st_size:>8} bytes  {title}"


def report(root: Path, project: str, files: list[tuple[str, str]], digest: str) -> None:
    print(f"Destination Firebase project: {project}  (https://{project}.web.app, PUBLIC)")
    print(f"Files to publish ({len(files)}):")
    for file_hash, name in files:
        print(f"  {file_hash}  {name}")
        print(f"      {describe(root / SITE / name)}")
    print(f"Digest: {digest}")


def publish(root: Path, digest: str) -> int:
    project, files, current = prepare(root)
    if digest != current:
        raise Refused("the files or the project changed since the list you reviewed; run prepare again")
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise Refused("publish needs your own interactive terminal")
    report(root, project, files, current)
    print(f"Hashes and titles do not show content: open {SITE}/index.html and each page before confirming.")
    if input("Type the project id to publish these files publicly: ").strip() != project:
        raise Refused("not confirmed; nothing was published")
    if prepare(root)[2] != digest:
        raise Refused("the files changed while waiting; nothing was published")
    return subprocess.run(["firebase", "deploy", "--only", "hosting", "--project", project, "--config", "firebase.json"],
                          cwd=root).returncode


def selftest() -> int:
    import contextlib
    import io
    import os
    import shutil
    import tempfile
    failures = 0

    def check(label: str, condition: bool) -> None:
        nonlocal failures
        print(f"  {'ok  ' if condition else 'FAIL'} {label}")
        failures += 0 if condition else 1

    def refused(root: Path, needle: str, digest: str | None = None) -> bool:
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                publish(root, digest) if digest else prepare(root)
        except Refused as exc:
            return needle in str(exc)
        return False

    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp) / "base"
        for name, text in {
            "firebase.json": json.dumps({"hosting": {"public": SITE, "ignore": ["**/.*"]}}),
            ".firebaserc": json.dumps({"projects": {"default": "demo-wireframes"}}),
            "wireframes/login.html": "<p>login</p>", "shop/shop-dual-theme.html": "<p>shop</p>",
            f"{SITE}/index.html": "<title>Index\x1b[2J</title><p>index</p>", f"{SITE}/wireframes/login.html": "<p>login</p>",
            f"{SITE}/shop/shop-dual-theme.html": "<p>shop</p>",
        }.items():
            (base / name).parent.mkdir(parents=True, exist_ok=True)
            (base / name).write_text(text)
        project, files, digest = prepare(base)
        write_title = base / SITE / "index.html"
        check("titles lose control characters", "\x1b" not in describe(write_title))
        check("positive: a clean site validates", project == "demo-wireframes" and len(files) == 3 and len(digest) == 64)

        def variant(name: str) -> Path:
            target = Path(tmp) / name
            shutil.copytree(base, target)
            return target

        def write(root: Path, name: str, text: str) -> Path:
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_text(text)
            return root

        check("rejects a non-wireframe file", refused(write(variant("a"), f"{SITE}/.env", "x"), "allowed wireframe"))
        check("rejects other HTML", refused(write(write(variant("b"), "coverage/index.html", "x"), f"{SITE}/coverage/index.html", "x"), "allowed wireframe"))
        check("rejects an edited copy", refused(write(variant("c"), f"{SITE}/wireframes/login.html", "<p>other</p>"), "differs"))
        linked = variant("d")
        os.symlink(linked / ".firebaserc", linked / SITE / "link.html")
        check("rejects a symlink", refused(linked, "symlink"))
        check("rejects predeploy hooks", refused(write(variant("e"), "firebase.json", json.dumps({"hosting": {"public": SITE, "predeploy": "x"}})), "predeploy"))
        check("rejects another public folder", refused(write(variant("f"), "firebase.json", json.dumps({"hosting": {"public": "."}})), "public"))
        check("rejects a stale digest", refused(base, "changed since", "0" * 64))
        check("rejects publishing without a terminal", refused(base, "interactive terminal", digest) or sys.stdin.isatty())
    print("selftest PASS" if not failures else f"selftest FAIL: {failures} failure(s)")
    return 1 if failures else 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", nargs="?", choices=["prepare", "publish"])
    parser.add_argument("--digest", default="")
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args(argv)
    if args.selftest:
        return selftest()
    root = Path.cwd()
    try:
        if args.step == "prepare":
            project, files, digest = prepare(root)
            report(root, project, files, digest)
            print(f"\nNothing has been published. To publish, run in your own terminal from {root}:")
            print(f"  python3 .claude/scripts/publish-wireframes.py publish --digest {digest}")
            return 0
        if args.step == "publish":
            return publish(root, args.digest)
    except Refused as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2
    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
