#!/usr/bin/env python3
"""Optional papercut intake for /promote-lessons (GAP-06).

Does not write lessons.md. Does not open GitHub issues. Deduplicates by
affected + category + expected. Sanitizes secrets and home paths.

Enable writes: CC_PAPERCUTS=1 or .claude/papercuts.enabled
Store: .claude/papercuts.jsonl (gitignored)

Usage:
  python3 check-papercuts.py --add --affected next-issue --category wrong_skill \\
      --expected "Maestro for Flutter E2E" --actual "Playwright suggested" \\
      --severity medium --repro "Flutter screen change" --suggested "load flutter-mobile"
  python3 check-papercuts.py --report
  python3 check-papercuts.py --to-eval [--id HASH]
  python3 check-papercuts.py --selftest
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

CATEGORIES = (
    "wrong_skill",
    "stale_cli",
    "missing_prereq",
    "mcp",
    "test_instruction",
    "conflict",
    "retries",
    "recovery",
    "other",
)
SEVERITIES = ("low", "medium", "high")
SECRET_RE = re.compile(
    r"(?i)("
    r"(?:api[_-]?key|token|password|secret)[^\s=:]{0,40}\s*[:=]\s*\S+"
    r"|bearer\s+\S+"
    r"|sk-[A-Za-z0-9_-]{8,}"
    r"|sk_live_[A-Za-z0-9]+"
    r"|sk_test_[A-Za-z0-9]+"
    r"|rk_live_[A-Za-z0-9]+"
    r"|whsec_[A-Za-z0-9+/=]+"
    r"|gh[pousr]_[A-Za-z0-9]{20,}"
    r"|github_pat_[A-Za-z0-9_]{20,}"
    r"|AKIA[0-9A-Z]{16}"
    r"|ASIA[0-9A-Z]{16}"
    r"|eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*"
    r"|\"(?:api[_-]?key|token|password|secret)\"\s*:\s*\"[^\"]+\""
    r")"
)
URL_USERINFO_RE = re.compile(r"(?i)(://[^/\s:]+:)[^@\s]+@")
HOME_RE = re.compile(
    r"/Users/[^/\s]+|/home/[^/\s]+|[A-Za-z]:\\Users\\[^\\\s]+"
)
EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
MAX_FIELD = 240
MAX_BYTES = 1_500_000
MAX_AGE_DAYS = 90
MAX_ROWS = 200


def _root() -> Path:
    env = os.environ.get("CLAUDE_PROJECT_DIR")
    if env:
        return Path(env)
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "--show-toplevel"], stderr=subprocess.DEVNULL, text=True
        )
        return Path(out.strip())
    except (OSError, subprocess.CalledProcessError):
        return Path.cwd()


def enabled(root: Path) -> bool:
    flag = os.environ.get("CC_PAPERCUTS", "").strip().lower()
    if flag in {"1", "true", "yes", "on"}:
        return True
    return (root / ".claude" / "papercuts.enabled").is_file()


def _confined_log(root: Path, name: str) -> Path | None:
    try:
        base = Path(root).expanduser().resolve()
        claude_dir = base / ".claude"
        if claude_dir.is_symlink() or not claude_dir.is_dir():
            return None
        if claude_dir.resolve() != (base / ".claude").resolve():
            return None
        dest = claude_dir / name
        if dest.is_symlink():
            return None
        if dest.name != name:
            return None
        return dest
    except OSError:
        return None


def store_path(root: Path) -> Path | None:
    return _confined_log(root, "papercuts.jsonl")


def sanitize(text: str) -> str:
    cleaned = SECRET_RE.sub("<redacted>", text or "")
    cleaned = re.sub(
        r"(?i)-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*",
        "<redacted>",
        cleaned,
    )
    cleaned = URL_USERINFO_RE.sub(r"\1<redacted>@", cleaned)
    cleaned = HOME_RE.sub("<home>", cleaned)
    cleaned = EMAIL_RE.sub("<email>", cleaned)
    cleaned = " ".join(cleaned.split())
    return cleaned[:MAX_FIELD]


def fingerprint(affected: str, category: str, expected: str) -> str:
    raw = f"{affected.strip().lower()}|{category}|{expected.strip().lower()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def load_rows(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    rows: list[dict[str, Any]] = []
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(obj, dict):
                rows.append(obj)
    except OSError:
        return []
    return rows


def add_papercut(root: Path, fields: dict[str, str]) -> dict[str, Any]:
    category = fields.get("category") or "other"
    if category not in CATEGORIES:
        category = "other"
    severity = fields.get("severity") or "low"
    if severity not in SEVERITIES:
        severity = "low"
    affected = sanitize(fields.get("affected") or "UNKNOWN")
    expected = sanitize(fields.get("expected") or "UNKNOWN")
    actual = sanitize(fields.get("actual") or "UNKNOWN")
    fp = fingerprint(affected, category, expected)
    path = _confined_log(root, "papercuts.jsonl")
    if path is None:
        return {"id": "UNKNOWN", "count": 0, "skipped": "unconfined"}
    rows = load_rows(path)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    for row in rows:
        if row.get("id") == fp:
            row["count"] = int(row.get("count") or 1) + 1
            row["last_ts"] = now
            if not _rewrite(path, rows):
                return {"id": "UNKNOWN", "count": 0, "skipped": "write-failed"}
            return row
    row = {
        "id": fp,
        "ts": now,
        "last_ts": now,
        "count": 1,
        "affected": affected,
        "category": category,
        "severity": severity,
        "repro": sanitize(fields.get("repro") or ""),
        "expected": expected,
        "actual": actual,
        "suggested": sanitize(fields.get("suggested") or ""),
        "evidence": sanitize(fields.get("evidence") or ""),
    }
    rows.append(row)
    if not _rewrite(path, rows):
        return {"id": "UNKNOWN", "count": 0, "skipped": "write-failed"}
    return row


def _parse_ts(raw: object) -> datetime | None:
    try:
        return datetime.strptime(str(raw or ""), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except (ValueError, TypeError):
        return None


def _prune_rows(rows: list[dict[str, Any]], now: datetime | None = None) -> list[dict[str, Any]]:
    clock = now or datetime.now(timezone.utc)
    cutoff = clock.timestamp() - MAX_AGE_DAYS * 86400
    kept: list[dict[str, Any]] = []
    for row in rows:
        ts = _parse_ts(row.get("last_ts") or row.get("ts"))
        if ts is None or ts.timestamp() < cutoff:
            continue
        kept.append(row)
    def _ts_key(row: dict[str, Any]) -> float:
        parsed = _parse_ts(row.get("last_ts") or row.get("ts"))
        return parsed.timestamp() if parsed else 0.0

    kept.sort(key=_ts_key)
    while len(kept) > MAX_ROWS:
        kept.pop(0)
    blob = "".join(json.dumps(r, separators=(",", ":")) + "\n" for r in kept)
    while len(blob.encode("utf-8")) > MAX_BYTES and kept:
        kept.pop(0)
        blob = "".join(json.dumps(r, separators=(",", ":")) + "\n" for r in kept)
    return kept


def _rewrite(path: Path, rows: list[dict[str, Any]]) -> bool:
    if path.is_symlink():
        return False
    pruned = _prune_rows(rows)
    text = "".join(json.dumps(r, separators=(",", ":")) + "\n" for r in pruned)
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(path, flags, 0o600)
        try:
            os.fchmod(fd, 0o600)
        except OSError:
            pass
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
    except OSError:
        return False
    return True


def report(root: Path) -> int:
    path = store_path(root)
    if path is None:
        print("enabled: {0}".format(enabled(root)))
        print("papercuts: unconfined")
        return 0
    rows = load_rows(path)
    print(f"enabled: {enabled(root)}")
    print(f"papercuts: {len(rows)}")
    for row in sorted(rows, key=lambda r: (-int(r.get("count") or 1), str(r.get("ts")))):
        print(
            f"  [{row.get('count')}] {row.get('severity')} {row.get('category')} "
            f"{sanitize(str(row.get('affected')))}: expected {sanitize(str(row.get('expected')))} "
            f"/ actual {sanitize(str(row.get('actual')))}"
        )
        print("Route through /promote-lessons. Do not auto-edit rules or open GitHub issues.")
    return 0


def to_eval_stub(row: dict[str, Any]) -> dict[str, Any]:
    """Review-required activation case. Never writes CASES or rules."""
    affected = str(row.get("affected") or "UNKNOWN")
    category = str(row.get("category") or "other")
    return {
        "id": f"pc-{row.get('id')}",
        "prompt": "REVIEW-REQUIRED: write a sanitized prompt (never paste secrets or source)",
        "must": [affected] if category == "wrong_skill" else [],
        "must_not": [],
        "from_papercut": row.get("id"),
        "expected": sanitize(str(row.get("expected") or "")),
        "actual": sanitize(str(row.get("actual") or "")),
        "review": (
            "Human must edit prompt/must/must_not, then add to "
            "check-skill-spec.py CASES. Do not auto-insert. Do not edit "
            "security, approval, or /verify rules from this stub."
        ),
    }


def to_eval(root: Path, fields: dict[str, str]) -> int:
    path = store_path(root)
    if path is None:
        print("papercuts: unconfined")
        return 0
    rows = load_rows(path)
    target = (fields.get("id") or "").strip()
    row: dict[str, Any] | None = None
    if target:
        for item in rows:
            if item.get("id") == target:
                row = item
                break
    elif rows:
        wrong = [item for item in rows if item.get("category") == "wrong_skill"]
        row = (wrong or rows)[0]
    if row is None:
        print("no papercuts to convert")
        return 0
    stub = to_eval_stub(row)
    print(json.dumps(stub, indent=2))
    print("NOT WRITTEN to CASES. Review required.")
    return 0


def selftest() -> int:
    fail = 0

    def check(name: str, pred: bool, detail: str = "") -> None:
        nonlocal fail
        if pred:
            print(f"  ok   {name}")
        else:
            print(f"  FAIL {name}" + (f": {detail}" if detail else ""))
            fail = 1

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / ".claude").mkdir()
        os.environ["CC_PAPERCUTS"] = "1"
        try:
            a = add_papercut(
                root,
                {
                    "affected": "next-issue",
                    "category": "wrong_skill",
                    "expected": "Maestro",
                    "actual": "Playwright",
                    "severity": "high",
                    "repro": "token=abc123 /Users/alice/proj",
                    "suggested": "load flutter-mobile",
                },
            )
            check("positive: first record count 1", a.get("count") == 1)
            b = add_papercut(
                root,
                {
                    "affected": "next-issue",
                    "category": "wrong_skill",
                    "expected": "Maestro",
                    "actual": "Playwright again",
                    "severity": "high",
                },
            )
            check("positive: duplicate increments count", b.get("count") == 2 and b.get("id") == a.get("id"))
            stored = store_path(root)
            check("positive: confined store exists", stored is not None and stored.is_file())
            text = stored.read_text(encoding="utf-8") if stored else ""
            check("negative: token redacted", "abc123" not in text)
            check("negative: home path redacted", "/Users/alice" not in text)
            leak_row = add_papercut(
                root,
                {
                    "affected": "telemetry",
                    "category": "other",
                    "expected": "no secrets",
                    "actual": (
                        'Bearer sk-ant-secretvalue ghp_abcdefghijklmnopqrstuvwxyz123456 '
                        'AKIAIOSFODNN7EXAMPLE "api_key": "supersecret" alice@example.com '
                        "AWS_SECRET_ACCESS_KEY=wJalrXUtnFEMI/K7MDENG gho_abcdefghijklmnopqrstuvwxyz123456 "
                        "sk_live_examplelivekey sk_test_51HexampleSecretKey ASIAIOSFODNN7EXAMPLE "
                        "whsec_examplewebhook whsec_abc+def/ghi=jklMN "
                        + "postgres://" + "appuser:" + "s3cretpass" + "@localhost/app "
                        + "-----BEGIN " + "PRIVATE KEY----- " + ("A" * 400) + " -----END " + "PRIVATE KEY-----"
                    ),
                    "severity": "low",
                },
            )
            leak_text = json.dumps(leak_row)
            leftover = [
                s
                for s in (
                    "sk-ant-secretvalue",
                    "ghp_abcdefghijklmnopqrstuvwxyz123456",
                    "AKIAIOSFODNN7EXAMPLE",
                    "supersecret",
                    "alice@example.com",
                    "wJalrXUtnFEMI/K7MDENG",
                    "gho_abcdefghijklmnopqrstuvwxyz123456",
                    "sk_live_examplelivekey",
                    "sk_test_51HexampleSecretKey",
                    "whsec_examplewebhook",
                    "whsec_abc+def/ghi=jklMN",
                    "s3cretpass",
                    "MIIEvQIBADANBgkqhkiG9w",
                    "ASIAIOSFODNN7EXAMPLE",
                    "BEGIN " + "PRIVATE KEY",
                    "A" * 80,
                )
                if s in leak_text
            ]
            check(
                "negative: bearer/sk/ghp/AKIA/json/email redacted",
                leftover == [],
                str(leftover),
            )
            c = add_papercut(
                root,
                {
                    "affected": "aws-aidlc-integration",
                    "category": "conflict",
                    "expected": "not start /next from /aidlc",
                    "actual": "chained",
                    "severity": "medium",
                },
            )
            check("positive: different fingerprint is new row", c.get("id") != a.get("id"))
            stored_rows = load_rows(stored) if stored is not None else []
            check("positive: three ids in store", len(stored_rows) == 3)
            pem_only = add_papercut(
                root,
                {
                    "affected": "pem",
                    "category": "other",
                    "expected": "no key material",
                    "actual": "-----BEGIN " + "PRIVATE KEY----- " + ("A" * 400) + " -----END " + "PRIVATE KEY-----",
                    "severity": "low",
                },
            )
            pem_text = json.dumps(pem_only)
            check(
                "negative: PEM-only body not stored",
                "BEGIN" not in pem_text and ("A" * 20) not in pem_text,
                pem_text,
            )
            stub = to_eval_stub(a)
            check("positive: to-eval id prefixes pc-", str(stub.get("id", "")).startswith("pc-"))
            check("positive: to-eval requires review", "Do not auto-insert" in str(stub.get("review")))
            check("negative: to-eval does not copy repro secrets", "abc123" not in json.dumps(stub))
            spec_path = Path(__file__).resolve().parents[1] / "skills/writing-skills/scripts/check-skill-spec.py"
            before = spec_path.read_bytes() if spec_path.is_file() else b""
            to_eval(root, {})
            after = spec_path.read_bytes() if spec_path.is_file() else b""
            check("negative: to-eval does not mutate CASES file", before == after)
            dangling = Path(tmp) / "dangle"
            dangling.mkdir()
            (dangling / ".claude").mkdir()
            target = Path(tmp) / "victim-missing.txt"
            (dangling / ".claude" / "papercuts.jsonl").symlink_to(target)
            skipped = add_papercut(
                dangling,
                {
                    "affected": "x",
                    "category": "other",
                    "expected": "y",
                    "actual": "z",
                },
            )
            check("negative: dangling symlink skipped", skipped.get("skipped") == "unconfined")
            check("negative: dangling symlink did not create target", not target.exists())
            ro = Path(tmp) / "readonly"
            (ro / ".claude").mkdir(parents=True)
            os.chmod(ro / ".claude", 0o500)
            try:
                failed_write = add_papercut(
                    ro,
                    {
                        "affected": "gate",
                        "category": "other",
                        "expected": "persist",
                        "actual": "denied",
                    },
                )
                check(
                    "negative: unwritable .claude is write-failed",
                    failed_write.get("skipped") == "write-failed",
                    str(failed_write),
                )
                check(
                    "negative: unwritable did not create jsonl",
                    not (ro / ".claude" / "papercuts.jsonl").exists(),
                )
            finally:
                os.chmod(ro / ".claude", 0o700)
        finally:
            os.environ.pop("CC_PAPERCUTS", None)
    print("selftest PASS" if fail == 0 else "selftest FAIL")
    return fail


def _parse_add(argv: list[str]) -> dict[str, str]:
    fields: dict[str, str] = {}
    i = 0
    while i < len(argv):
        a = argv[i]
        if a.startswith("--") and i + 1 < len(argv) and not argv[i + 1].startswith("--"):
            fields[a[2:].replace("-", "_")] = argv[i + 1]
            i += 2
            continue
        i += 1
    return fields


def main(argv: list[str]) -> int:
    if argv == ["--selftest"]:
        return selftest()
    if argv and argv[0] == "--to-eval":
        return to_eval(_root(), _parse_add(argv[1:]))
    try:
        root = _root()
        if argv == ["--report"]:
            return report(root)
        if argv and argv[0] == "--add":
            if not enabled(root):
                print("papercuts disabled (set CC_PAPERCUTS=1 or .claude/papercuts.enabled); not written")
                return 0
            row = add_papercut(root, _parse_add(argv[1:]))
            if row.get("skipped"):
                print(json.dumps({"skipped": row["skipped"]}, separators=(",", ":")))
                return 0
            print(json.dumps({"id": row["id"], "count": row["count"]}, separators=(",", ":")))
            return 0
        print("usage: check-papercuts.py --add ... | --report | --to-eval [--id HASH] | --selftest", file=sys.stderr)
        return 2
    except Exception:
        return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
