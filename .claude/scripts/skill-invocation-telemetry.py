#!/usr/bin/env python3
"""Opt-in, fail-open skill invocation telemetry (GAP-04).

Enable: CC_SKILL_TELEMETRY=1 or .claude/skill-telemetry.enabled
Log:    .claude/skill-telemetry.jsonl (gitignored, capped)

Records only fields Claude Code hooks actually expose. Never logs prompts,
tool args, source, API keys, or identities. Failures never block the action.

Usage:
  python3 skill-invocation-telemetry.py --hook     # stdin = hook JSON
  python3 skill-invocation-telemetry.py --report
  python3 skill-invocation-telemetry.py --selftest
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

MAX_BYTES = 1_500_000
MAX_AGE_DAYS = 90
UNKNOWN = "UNKNOWN"
SKILL_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9:_-]{0,127}$")


def _root() -> Path:
    env = os.environ.get("CLAUDE_PROJECT_DIR")
    if env:
        return Path(env)
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "--show-toplevel"],
            stderr=subprocess.DEVNULL,
            text=True,
        )
        return Path(out.strip())
    except (OSError, subprocess.CalledProcessError):
        return Path.cwd()


def _confined_log(root: Path, name: str) -> Path | None:
    """Write only to <resolved-root>/.claude/<name>. Skip symlinks and path escape."""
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


def enabled(root: Path) -> bool:
    flag = os.environ.get("CC_SKILL_TELEMETRY", "").strip().lower()
    if flag in {"1", "true", "yes", "on"}:
        return True
    return (root / ".claude" / "skill-telemetry.enabled").is_file()


def log_path(root: Path) -> Path | None:
    return _confined_log(root, "skill-telemetry.jsonl")


def repo_rev(root: Path) -> str:
    try:
        out = subprocess.check_output(
            ["git", "-C", str(root), "rev-parse", "--short", "HEAD"],
            stderr=subprocess.DEVNULL,
            text=True,
        )
        rev = out.strip()
        return rev or UNKNOWN
    except (OSError, subprocess.CalledProcessError):
        return UNKNOWN


def _hash_id(*parts: str) -> str:
    h = hashlib.sha256()
    for p in parts:
        h.update(p.encode("utf-8", "replace"))
        h.update(b"\0")
    return h.hexdigest()[:16]


def _skill_from_payload(data: dict[str, Any]) -> str:
    event = str(data.get("hook_event_name") or "")
    if event == "UserPromptExpansion":
        name = str(data.get("command_name") or "").strip()
        return name if SKILL_NAME_RE.match(name) else UNKNOWN
    if str(data.get("tool_name") or "") != "Skill":
        return UNKNOWN
    raw = data.get("tool_input")
    if not isinstance(raw, dict):
        return UNKNOWN
    name = str(raw.get("skill") or "").strip()
    return name if SKILL_NAME_RE.match(name) else UNKNOWN


def _invocation_kind(data: dict[str, Any]) -> str:
    event = str(data.get("hook_event_name") or "")
    if event == "UserPromptExpansion":
        return "slash"
    if str(data.get("tool_name") or "") == "Skill":
        return "tool"
    return UNKNOWN


def _error_class(data: dict[str, Any]) -> str:
    err = data.get("error")
    if not isinstance(err, str) or not err.strip():
        return UNKNOWN
    first = err.splitlines()[0].strip()[:80]
    m = re.match(r"Exit code (\d+)", first)
    if m:
        return f"exit_{m.group(1)}"
    if "timed out" in first.lower():
        return "timeout"
    return "error"


def record_from_payload(data: dict[str, Any], root: Path, now: datetime | None = None) -> dict[str, Any] | None:
    event = str(data.get("hook_event_name") or UNKNOWN)
    skill = _skill_from_payload(data)
    kind = _invocation_kind(data)
    if kind == UNKNOWN:
        return None
    ts = now or datetime.now(timezone.utc)
    duration = data.get("duration_ms")
    if isinstance(duration, (int, float)) and duration >= 0:
        duration_out: Any = int(duration)
    else:
        duration_out = UNKNOWN
    outcome = UNKNOWN
    if event == "PreToolUse":
        outcome = "started"
    elif event == "PostToolUse":
        outcome = "ok"
    elif event == "PostToolUseFailure":
        outcome = "error"
    elif event == "UserPromptExpansion":
        outcome = "started"
    exec_id = _hash_id(str(data.get("session_id") or ""), str(data.get("tool_use_id") or data.get("command_name") or ""))
    row = {
        "v": 1,
        "ts": ts.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "ts_source": "hook_wall",
        "event": event,
        "skill": skill,
        "skill_version": UNKNOWN,
        "repo_rev": repo_rev(root),
        "invocation": kind,
        "duration_ms": duration_out,
        "outcome": outcome,
        "error_class": _error_class(data) if outcome == "error" else UNKNOWN,
        "exec_id": exec_id or UNKNOWN,
    }
    return row


def _prune(path: Path, now: datetime) -> None:
    if not path.is_file():
        return
    try:
        size = path.stat().st_size
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    kept: list[str] = []
    cutoff = now.timestamp() - MAX_AGE_DAYS * 86400
    for line in lines:
        try:
            obj = json.loads(line)
            ts = datetime.strptime(str(obj.get("ts") or ""), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
            if ts.timestamp() >= cutoff:
                kept.append(line)
        except (ValueError, TypeError, json.JSONDecodeError):
            continue
    blob = "\n".join(kept)
    while len(blob.encode("utf-8")) > MAX_BYTES and kept:
        kept.pop(0)
        blob = "\n".join(kept)
    if size > MAX_BYTES or len(kept) != len(lines):
        flags = os.O_WRONLY | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0)
        try:
            fd = os.open(path, flags, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write((blob + "\n") if blob else "")
        except OSError:
            return


def append_row(root: Path, row: dict[str, Any], now: datetime | None = None) -> None:
    path = _confined_log(root, "skill-telemetry.jsonl")
    if path is None:
        return
    try:
        flags = os.O_APPEND | os.O_CREAT | os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(path, flags, 0o600)
        try:
            os.fchmod(fd, 0o600)
        except OSError:
            pass
        with os.fdopen(fd, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, separators=(",", ":")) + "\n")
    except OSError:
        return
    _prune(path, now or datetime.now(timezone.utc))


def hook_main(stdin: str, root: Path) -> int:
    try:
        data = json.loads(stdin) if stdin.strip() else {}
    except json.JSONDecodeError:
        return 0
    if not isinstance(data, dict):
        return 0
    if not enabled(root):
        return 0
    row = record_from_payload(data, root)
    if row:
        append_row(root, row)
    return 0


def report(root: Path) -> int:
    path = log_path(root)
    print(f"enabled: {enabled(root)}")
    if path is None:
        print("log: unconfined")
        print("rows: 0")
        print("Status: unconfined (symlink or missing .claude); not read")
        return 0
    print(f"log: {path}")
    if not path.is_file():
        print("rows: 0")
        print("Status: no log (opt-in off or no Skill-tool / slash skill events yet)")
        return 0
    counts: dict[str, int] = {}
    n = 0
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            n += 1
            key = f"{obj.get('skill', UNKNOWN)}|{obj.get('invocation', UNKNOWN)}|{obj.get('outcome', UNKNOWN)}"
            counts[key] = counts.get(key, 0) + 1
    except OSError as exc:
        print(f"Status: UNMEASURED ({type(exc).__name__})")
        return 0
    print(f"rows: {n}")
    for key, c in sorted(counts.items()):
        print(f"  {c}\t{key}")
    print("Fields skill_version, tokenizer tokens, cost: UNKNOWN (hooks do not expose them).")
    print("Slash-invoked skills: UserPromptExpansion.command_name only; prompt/args not stored.")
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
        payload = {
            "hook_event_name": "PreToolUse",
            "tool_name": "Skill",
            "tool_input": {"skill": "next-issue", "args": "secret-token"},
            "session_id": "sess-1",
            "tool_use_id": "toolu_1",
        }
        confined = log_path(root)
        check(
            "negative: disabled writes nothing",
            hook_main(json.dumps(payload), root) == 0 and confined is not None and not confined.exists(),
        )
        os.environ["CC_SKILL_TELEMETRY"] = "1"
        try:
            check("negative: malformed JSON exits 0", hook_main("not-json", root) == 0)
            check("positive: Skill PreToolUse records skill", hook_main(json.dumps(payload), root) == 0)
            log = log_path(root)
            check("positive: confined log", log is not None and log.is_file())
            text = log.read_text(encoding="utf-8") if log else ""
            check("negative: args not stored", "secret-token" not in text and "args" not in text)
            row = json.loads(text.splitlines()[0])
            check("positive: skill name", row.get("skill") == "next-issue")
            check("positive: invocation tool", row.get("invocation") == "tool")
            check("positive: outcome started", row.get("outcome") == "started")
            check("positive: version UNKNOWN", row.get("skill_version") == UNKNOWN)
            post = {
                "hook_event_name": "PostToolUse",
                "tool_name": "Skill",
                "tool_input": {"skill": "next-issue"},
                "session_id": "sess-1",
                "tool_use_id": "toolu_1",
                "duration_ms": 12,
            }
            hook_main(json.dumps(post), root)
            fail_p = {
                "hook_event_name": "PostToolUseFailure",
                "tool_name": "Skill",
                "tool_input": {"skill": "next-issue"},
                "error": "Exit code 1\ntraceback with /Users/me/secret",
                "duration_ms": 9,
            }
            hook_main(json.dumps(fail_p), root)
            lines = [json.loads(x) for x in log_path(root).read_text(encoding="utf-8").splitlines()]
            check("positive: duration from payload", lines[1].get("duration_ms") == 12)
            check("positive: error_class exit_1", lines[2].get("error_class") == "exit_1")
            check("negative: error body not stored", "/Users/me/secret" not in log_path(root).read_text(encoding="utf-8"))
            slash = {
                "hook_event_name": "UserPromptExpansion",
                "command_name": "flutter-mobile",
                "command_args": "--secret",
                "prompt": "/flutter-mobile do the thing with a key",
                "expansion_type": "slash_command",
            }
            hook_main(json.dumps(slash), root)
            blob = log_path(root).read_text(encoding="utf-8")
            check("negative: prompt/args not stored", "do the thing" not in blob and "--secret" not in blob)
            check("positive: slash invocation", any(json.loads(x).get("invocation") == "slash" for x in blob.splitlines()))
            bash = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": "ls"}}
            before = len(blob.splitlines())
            hook_main(json.dumps(bash), root)
            after = len(log_path(root).read_text(encoding="utf-8").splitlines())
            check("negative: non-Skill tool ignored", after == before)
            check(
                "negative: missing .claude is unconfined skip",
                _confined_log(Path(tmp) / "outside", "skill-telemetry.jsonl") is None,
            )
            hop = Path(tmp) / "hop"
            hop.mkdir()
            (hop / ".claude").mkdir()
            target = Path(tmp) / "victim.txt"
            target.write_text("ORIGINAL\n", encoding="utf-8")
            (hop / ".claude" / "skill-telemetry.jsonl").symlink_to(target)
            hook_main(json.dumps(payload), hop)
            check("negative: symlink target not overwritten", target.read_text(encoding="utf-8") == "ORIGINAL\n")
            dang = Path(tmp) / "dang"
            dang.mkdir()
            (dang / ".claude").mkdir()
            missing = Path(tmp) / "no-such-victim.txt"
            (dang / ".claude" / "skill-telemetry.jsonl").symlink_to(missing)
            hook_main(json.dumps(payload), dang)
            check("negative: dangling symlink not created", not missing.exists())
        finally:
            os.environ.pop("CC_SKILL_TELEMETRY", None)
    print("selftest PASS" if fail == 0 else "selftest FAIL")
    return fail


def main(argv: list[str]) -> int:
    if argv == ["--selftest"]:
        return selftest()
    try:
        root = _root()
        if argv == ["--report"]:
            return report(root)
        if argv == ["--hook"] or argv == []:
            return hook_main(sys.stdin.read(), root)
        print("usage: skill-invocation-telemetry.py --hook | --report | --selftest", file=sys.stderr)
        return 2
    except Exception:
        return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
