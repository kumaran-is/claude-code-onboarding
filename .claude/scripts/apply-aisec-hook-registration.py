#!/usr/bin/env python3
"""Idempotent installer: register the security-enforcement hooks and merge a safe permission posture.

Run by a human from a terminal when onboarding or upgrading a project (the shell guard denies the
write mode to agents; in a running project an agent edits settings.json with Edit and a human approves
the prompt). Never writes ~/.claude or settings.local.json. Also merges the approval-tier ask/deny
rules from control_plane_paths.permission_rules() and disables bypass mode.

  --dry-run   preview material changes; write nothing
  --check     exit 1 when a required hook registration, onFailure=block or a safe posture is
              missing, or unsafe keys are present (bypassPermissions, unsafe allow rules,
              enableAllProjectMcpServers=true)
  --apply     merge hooks + permission posture (preserves stronger existing settings)
  --profile low-risk   optional allow rules for exact selftest commands; no wildcards
  --root DIR  project root (default: cwd)

Fresh onboarding leaves permissions.defaultMode unset, so the developer's own mode applies.
A project value of auto is ineffective (Claude Code ≥ 2.1.257) and is removed; default is
preserved. enableAllProjectMcpServers is set false. bypassPermissions, unsafe allow rules and
blanket MCP auto-start are conflicts: reported, not overwritten, nothing written. --check does
not claim secure installation readiness while those local keys remain.
Test: python3 .claude/scripts/apply-aisec-hook-registration.py --selftest
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from control_plane_paths import permission_rules  # noqa: E402 - one source for the tier rules


def _spec(matcher: str | None, suffix: str, *, event: str = "PreToolUse", timeout: int = 10) -> dict:
    prefix = 'python3 "$CLAUDE_PROJECT_DIR"/' if suffix.endswith(".py") else '"$CLAUDE_PROJECT_DIR"/'
    return {"event": event, "matcher": matcher, "command_suffix": suffix, "command": prefix + suffix, "timeout": timeout}


# Security-enforcement hooks (hook-and-gate-authoring.md): each must be registered with onFailure=block.
REQUIRED = [
    _spec("Write|Edit|MultiEdit|Delete|StrReplace", ".claude/scripts/check-control-plane-edit.py"),
    _spec("Bash|Shell", ".claude/scripts/check-control-plane-bash.py"),
    _spec("mcp__.*", ".claude/scripts/pre-mcp-failclosed.sh"),
    _spec("Bash|Agent|Task|Write|Edit|NotebookEdit", ".claude/hooks/enforcement-kit.py", timeout=30),
    _spec(None, ".claude/hooks/enforcement-kit.py", event="UserPromptSubmit", timeout=30),
    _spec("SubagentHandback", ".claude/hooks/enforcement-kit.py", event="PostToolUse", timeout=30),
    _spec("Bash", ".claude/hooks/pre-bash-guard.sh"),
    _spec("Bash", ".claude/hooks/pre-bash-destructive-restore-guard.sh"),
    _spec("Bash", ".claude/hooks/pre-bash-hardware-guard.py"),
    _spec("Write|Edit", ".claude/hooks/pre-edit-protect-sensitive.sh"),
    _spec("Edit|Write", ".claude/hooks/pre-unicode-injection.sh"),
    _spec("NotebookEdit", ".claude/hooks/pre-edit-protect-sensitive.sh"),
    _spec("NotebookEdit", ".claude/hooks/pre-unicode-injection.sh"),
    _spec("NotebookEdit", ".claude/scripts/check-control-plane-edit.py"),
    _spec(None, ".claude/hooks/prompt-secret-scan.sh", event="UserPromptSubmit", timeout=5),
]

FRESH_DENY = [
    "Bash(git * --output*)",
    "Read(./**/.env)",
    "Read(./**/.env.*)",
    "Read(./**/*.pem)",
    "Read(./**/*.key)",
    "Read(./**/credentials.json)",
    "Read(./**/credentials.*)",
    "Read(./**/id_rsa)",
    "Read(./**/id_ed25519)",
    "Read(./**/*.p12)",
    "Read(./**/*.p8)",
]
_TIER_ASK, _TIER_DENY = permission_rules()
REQUIRED_ASK = ["Bash(gh pr merge *)", "Bash(env gh pr merge *)", "Bash(gh api *merge*)", "Bash(gh api *git/refs*)",
                "Bash(python3 .claude/scripts/lifecycle.py recover *)", *_TIER_ASK]
REQUIRED_DENY = [*FRESH_DENY, *_TIER_DENY]
# No git allow rules: Claude Code already runs read-only git without a prompt, and a wildcard
# such as "git log *" also approves --output=<file>, which writes anywhere in the project.
FRESH_ALLOW: list[str] = []
LOW_RISK_ALLOW = [
    "Bash(python3 .claude/scripts/control_plane_paths.py --selftest)",
    "Bash(python3 .claude/scripts/check-control-plane-edit.py --selftest)",
    "Bash(python3 .claude/scripts/check-control-plane-bash.py --selftest)",
    "Bash(bash .claude/hooks/pre-bash-guard.sh --selftest)",
    "Bash(bash .claude/scripts/pre-mcp-failclosed.sh --selftest)",
]
UNSAFE_MODES = {"bypassPermissions"}
INEFFECTIVE_PROJECT_MODES = {"auto"}


def entry(spec: dict) -> dict:
    hook = {"type": "command", "command": spec["command"], "timeout": spec["timeout"], "onFailure": "block"}
    if spec["matcher"] is None:
        return {"hooks": [hook]}
    return {"matcher": spec["matcher"], "hooks": [hook]}


def tools_of(matcher: str | None) -> set[str] | None:
    """Tool names a matcher lists; None means every tool."""
    if matcher in (None, "", "*"):
        return None
    return set(str(matcher).split("|"))


def hooks_of(block: dict, suffix: str) -> list[dict]:
    return [h for h in block.get("hooks") or [] if isinstance(h, dict) and suffix in str(h.get("command") or "")]


def enforced(hook: dict) -> bool:
    return hook.get("onFailure") == "block" and int(hook.get("timeout") or 0) >= 1


def has_registration(settings: dict, spec: dict) -> bool:
    """Every tool the spec names is covered by an enforced hook; a wider existing matcher counts."""
    want = tools_of(spec["matcher"])
    have: set[str] = set()
    for block in (settings.get("hooks") or {}).get(spec["event"]) or []:
        if not any(enforced(h) for h in hooks_of(block, spec["command_suffix"])):
            continue
        got = tools_of(block.get("matcher"))
        if got is None:
            return True
        have |= got
    return want is not None and want <= have


def label_of(spec: dict) -> str:
    return f"{spec['command_suffix']} [{spec['matcher'] or spec['event']}]"


def missing_hooks(settings: dict) -> list[str]:
    return [label_of(s) for s in REQUIRED if not has_registration(settings, s)]


def enforce(block: dict, spec: dict) -> None:
    for hook in hooks_of(block, spec["command_suffix"]):
        hook["onFailure"] = "block"
        if int(hook.get("timeout") or 0) < 1:
            hook["timeout"] = spec["timeout"]


def apply_hooks(settings: dict) -> list[str]:
    added: list[str] = []
    for spec in REQUIRED:
        if has_registration(settings, spec):
            continue
        blocks = settings.setdefault("hooks", {}).setdefault(spec["event"], [])
        want = tools_of(spec["matcher"])
        same = narrower = None
        for block in blocks:
            if not hooks_of(block, spec["command_suffix"]):
                continue
            got = tools_of(block.get("matcher"))
            if got is None or (want is not None and want <= got):
                same = block
            elif want is not None and got < want and len(block.get("hooks") or []) == 1:
                narrower = block
        if same is not None:
            enforce(same, spec)
            added.append(label_of(spec) + " onFailure->block")
        elif narrower is not None:
            narrower["matcher"] = spec["matcher"]
            enforce(narrower, spec)
            added.append(label_of(spec) + " matcher widened")
        else:
            blocks.append(entry(spec))
            added.append(label_of(spec))
    return added


def merge_permissions(settings: dict, *, profile: str | None) -> tuple[list[dict], bool]:
    """Return (reports, conflict). Never removes existing deny/allow. Never writes user settings."""
    reports: list[dict] = []
    conflict = False
    perm = settings.setdefault("permissions", {})
    if not isinstance(perm, dict):
        reports.append({"severity": "conflict", "msg": "permissions is not an object; not overwritten"})
        return reports, True
    mode = perm.get("defaultMode")
    if mode in UNSAFE_MODES:
        reports.append({
            "severity": "conflict",
            "msg": "permissions.defaultMode is bypassPermissions: unsafe and not overwritten. "
                   "Remove it in a human-edited settings.json. Project-level "
                   "bypassPermissions does not take effect on Claude Code ≥ 2.1.257.",
        })
        conflict = True
    elif mode in INEFFECTIVE_PROJECT_MODES:
        reports.append({
            "severity": "change",
            "msg": f"defaultMode {mode!r} removed (no effect at project scope ≥ 2.1.257)",
        })
        del perm["defaultMode"]
    elif mode is None:
        reports.append({"severity": "keep", "msg": "defaultMode unset (the developer's own permission mode applies)"})
    else:
        reports.append({"severity": "keep", "msg": f"defaultMode {mode!r} preserved"})

    for kind, required in (("deny", REQUIRED_DENY), ("ask", REQUIRED_ASK)):
        rules = list(perm.get(kind) or [])
        for rule in required:
            if rule not in rules:
                reports.append({"severity": "add", "msg": f"{kind} {rule}"})
                rules.append(rule)
        perm[kind] = rules
    if perm.get("disableBypassPermissionsMode") != "disable":
        perm["disableBypassPermissionsMode"] = "disable"
        reports.append({"severity": "change", "msg": "permissions.disableBypassPermissionsMode set to disable"})

    allow = list(perm.get("allow") or [])
    for rule in allow:
        if unsafe_allow(str(rule)):
            reports.append({"severity": "conflict", "msg": f"unsafe allow {rule!r}: not removed; delete it by hand"})
            conflict = True
    migrating_fresh = (not allow) and (mode in INEFFECTIVE_PROJECT_MODES or mode is None)
    if migrating_fresh:
        for rule in FRESH_ALLOW:
            if rule not in allow:
                reports.append({"severity": "add", "msg": f"allow {rule}"})
                allow.append(rule)
    elif allow:
        reports.append({"severity": "keep", "msg": "existing allow list preserved (not expanded by default)"})
    else:
        reports.append({
            "severity": "keep",
            "msg": "empty allow list preserved (narrower than adding defaults; unmatched tools ask)",
        })
    if profile == "low-risk":
        for rule in LOW_RISK_ALLOW:
            if rule not in allow:
                reports.append({"severity": "add", "msg": f"allow {rule} (explicit low-risk profile)"})
                allow.append(rule)
    if allow:
        perm["allow"] = allow
    return reports, conflict


def merge_mcp_startup(settings: dict) -> tuple[list[dict], bool]:
    """Fresh default is false. True is a conflict and is never overwritten."""
    reports: list[dict] = []
    val = settings.get("enableAllProjectMcpServers")
    if val is True:
        reports.append({
            "severity": "conflict",
            "msg": "enableAllProjectMcpServers=true starts MCP processes before PreToolUse; "
                   "not overwritten. Set false in a human-edited settings.json.",
        })
        return reports, True
    if val is False:
        reports.append({"severity": "keep", "msg": "enableAllProjectMcpServers false preserved"})
        return reports, False
    settings["enableAllProjectMcpServers"] = False
    reports.append({
        "severity": "change",
        "msg": "enableAllProjectMcpServers → false (fresh default; no blanket project MCP auto-start)",
    })
    return reports, False


RUNS_ANY_CODE = {"bash", "sh", "zsh", "dash", "fish", "python", "python3", "node", "nodejs", "deno", "bun", "perl",
                 "ruby", "php", "npx", "uvx", "eval", "xargs", "sudo"}


def unsafe_allow(rule: str) -> bool:
    """Bare shell approval, a wildcard git rule (also behind env or a path), an interpreter followed
    only by a wildcard, or a wildcard kit-script rule."""
    text = rule.strip()
    if text.replace(" ", "") in {"Bash", "Bash(*)"}:
        return True
    if not (text.startswith("Bash(") and text.endswith(")")) or "*" not in text:
        return False
    inner = text[len("Bash("):-1]
    if ".claude/scripts/*" in inner or ".claude/hooks/*" in inner:
        return True
    words = inner.split()
    if words and os.path.basename(words[0]) == "env":
        words = words[1:]
        while words and (words[0].startswith("-") or "=" in words[0]):
            words = words[1:]
    if not words or not words[0].strip("*:"):
        return True  # the command itself is a wildcard: **, * *, *:*, env *
    head, _, tail = os.path.basename(words[0]).partition(":")
    name = head.split("*")[0]
    if name == "git":
        return True
    rest = ([tail] if tail else []) + words[1:]
    return name in RUNS_ANY_CODE and all(word.strip("*:") in {"", "-c", "-e"} for word in rest)


def check_posture(settings: dict) -> list[str]:
    fails: list[str] = []
    allow_rules = (settings.get("permissions") or {}).get("allow") or []
    fails.extend("unsafe allow " + rule for rule in allow_rules if unsafe_allow(str(rule)))
    fails.extend("missing " + m for m in missing_hooks(settings))
    perm = settings.get("permissions") or {}
    mode = perm.get("defaultMode")
    if mode in UNSAFE_MODES:
        fails.append("unsafe defaultMode bypassPermissions")
    if mode in INEFFECTIVE_PROJECT_MODES:
        fails.append("ineffective project defaultMode auto (remove it)")
    for kind, required in (("deny", REQUIRED_DENY), ("ask", REQUIRED_ASK)):
        have = perm.get(kind) or []
        fails.extend(f"missing {kind} {rule}" for rule in required if rule not in have)
    if perm.get("disableBypassPermissionsMode") != "disable":
        fails.append("missing permissions.disableBypassPermissionsMode=disable")
    if settings.get("enableAllProjectMcpServers") is True:
        fails.append("unsafe enableAllProjectMcpServers=true")
    return fails


def _load_local(root: Path) -> tuple[dict | None, str | None]:
    local = root / ".claude" / "settings.local.json"
    if not local.is_file():
        return None, None
    try:
        data = json.loads(local.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None, f"unreadable {local} (not overwritten)"
    if not isinstance(data, dict):
        return None, f"malformed {local} (not overwritten)"
    return data, None


def local_conflicts(root: Path) -> list[str]:
    """Blocking local issues. Never writes the local file."""
    data, err = _load_local(root)
    if err:
        return ["CONFLICT " + err]
    if data is None:
        return []
    out: list[str] = []
    perm = data.get("permissions") if isinstance(data.get("permissions"), dict) else {}
    mode = perm.get("defaultMode")
    out.extend(
        f"CONFLICT .claude/settings.local.json unsafe allow {rule}; not overwritten; remove it by hand"
        for rule in (perm.get("allow") or [])
        if unsafe_allow(str(rule))
    )
    if mode in UNSAFE_MODES:
        out.append(
            "CONFLICT .claude/settings.local.json defaultMode bypassPermissions; "
            "not overwritten; remove it before claiming secure installation"
        )
    if data.get("enableAllProjectMcpServers") is True:
        out.append(
            "CONFLICT .claude/settings.local.json enableAllProjectMcpServers=true "
            "starts MCP processes before PreToolUse; not overwritten; set false "
            "and keep only enabledMcpjsonServers before claiming secure installation"
        )
    return out


def local_warnings(root: Path) -> list[str]:
    """Non-blocking local notes; never write them."""
    data, err = _load_local(root)
    if err:
        return []
    if data is None:
        return []
    out: list[str] = []
    perm = data.get("permissions") if isinstance(data.get("permissions"), dict) else {}
    mode = perm.get("defaultMode")
    if mode in INEFFECTIVE_PROJECT_MODES:
        out.append(
            "WARN .claude/settings.local.json defaultMode auto was not overwritten; "
            "project-scope auto does not take effect on Claude Code ≥ 2.1.257"
        )
    return out


def load_settings(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def dump_settings(path: Path, settings: dict) -> None:
    path.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")


def preview(hook_adds: list[str], reports: list[dict], conflict: bool, *, written: bool = False) -> str:
    lines = [
        "AISEC installer result:" if written else "AISEC installer preview (no files written):",
    ]
    if hook_adds:
        lines.append("  hooks: " + ", ".join(hook_adds))
    else:
        lines.append("  hooks: already registered")
    for r in reports:
        lines.append(f"  {r['severity']}: {r['msg']}")
    lines.append("  never writes ~/.claude or .claude/settings.local.json")
    if conflict:
        lines.append("  CONFLICT: existing unsafe permission or MCP startup mode preserved; human remediation required")
    return "\n".join(lines)


def apply_to(settings: dict, *, profile: str | None) -> tuple[list[str], list[dict], bool]:
    hook_adds = apply_hooks(settings)
    reports, conflict = merge_permissions(settings, profile=profile)
    mcp_reports, mcp_conflict = merge_mcp_startup(settings)
    reports.extend(mcp_reports)
    return hook_adds, reports, conflict or mcp_conflict


def selftest() -> int:
    fail = 0
    tmp = Path("/tmp/aisec-hook-reg-selftest")
    tmp.mkdir(parents=True, exist_ok=True)

    def check(name: str, cond: bool, detail: str = "") -> None:
        nonlocal fail
        if cond:
            print(f"  ok   {name}")
        else:
            print(f"  FAIL {name} {detail}")
            fail += 1

    fixture = tmp / "settings.json"
    fixture.write_text(json.dumps({
        "permissions": {"defaultMode": "auto"},
        "hooks": {"PreToolUse": [
            {"matcher": "Write|Edit", "hooks": [{"type": "command", "command": "old.sh"}]},
        ]},
    }), encoding="utf-8")
    original = fixture.read_text(encoding="utf-8")
    dry = json.loads(original)
    apply_to(dry, profile=None)
    check("dry-run in-memory only until dump", fixture.read_text(encoding="utf-8") == original)

    live = json.loads(original)
    added, reports, conflict = apply_to(live, profile=None)
    dump_settings(fixture, live)
    data = load_settings(fixture)
    check("positive: apply registers every required hook", not missing_hooks(data), str(missing_hooks(data)))
    check("positive: ineffective project auto removed", "defaultMode" not in data["permissions"])
    for spec in REQUIRED:
        planted = json.loads(json.dumps(data))
        for block in planted["hooks"][spec["event"]]:
            if tools_of(block.get("matcher")) == tools_of(spec["matcher"]):
                for hook in hooks_of(block, spec["command_suffix"]):
                    del hook["onFailure"]
        check(f"check fails without onFailure on {label_of(spec)}", any(label_of(spec) in f for f in check_posture(planted)))
    check("positive: secret Read denies present", all(r in data["permissions"]["deny"] for r in FRESH_DENY))
    for kind, rule in (("ask", "Edit(/.claude/settings.json)"), ("ask", "Edit(/.claude/hooks/**)"),
                       ("ask", "Bash(gh pr merge *)"), ("deny", "Edit(/docs/approvals/**)")):
        planted = json.loads(json.dumps(data))
        planted["permissions"][kind].remove(rule)
        check(f"check fails without {kind} {rule}", f"missing {kind} {rule}" in check_posture(planted))
    planted = json.loads(json.dumps(data))
    del planted["permissions"]["disableBypassPermissionsMode"]
    check("check fails without bypass mode disabled", any("disableBypass" in f for f in check_posture(planted)))
    check("negative: fresh apply adds no allow rules", not data["permissions"].get("allow"))
    check("positive: git --output deny present", "Bash(git * --output*)" in data["permissions"]["deny"])
    for bad in ("Bash", "Bash(*)", "Bash(git log *)", "Bash(git diff *)", "Bash(git:*)", "Bash(git*)", "Bash(git log:*)",
                " Bash(git log *)", "Bash( git log *)", "Bash(env git log *)", "Bash(env GIT_PAGER=cat git log *)",
                "Bash(/usr/bin/git log *)", "Bash(bash .claude/scripts/* --selftest)",
                "Bash(**)", "Bash(* *)", "Bash(*:*)", "Bash(env *)", "Bash(python3 *)", "Bash(python3:*)",
                "Bash(python3 -c *)", "Bash(node *)", "Bash(bash:*)", "Bash(sudo *)"):
        planted = json.loads(json.dumps(data))
        planted["permissions"]["allow"] = [bad]
        check(f"check fails on allow {bad}", any(bad in f for f in check_posture(planted)), str(check_posture(planted)))
    clean = json.loads(json.dumps(data))
    clean["permissions"]["allow"] = ["Bash(git status)", "Bash(npm test)", "Bash(gitleaks detect *)",
                                     "Bash(python3 -m pytest *)", "Bash(npm run *)"]
    check("check accepts exact allow rules", check_posture(clean) == [], str(check_posture(clean)))
    check("positive: fresh apply sets enableAllProjectMcpServers false", data.get("enableAllProjectMcpServers") is False)
    check("no conflict on fresh auto", conflict is False)
    added2, _, _ = apply_to(data, profile=None)
    check("negative: second apply idempotent", added2 == [], str(added2))

    migrate = tmp / "migrate.json"
    migrate.write_text(json.dumps({"hooks": {"PreToolUse": [
        {"matcher": "Bash", "hooks": [{"type": "command", "command": "python3 x/.claude/scripts/check-control-plane-bash.py"}]},
        {"matcher": "Write|Edit|MultiEdit", "hooks": [{"type": "command", "command": "python3 x/.claude/scripts/check-control-plane-edit.py"}]},
        {"matcher": "mcp__.*", "hooks": [{"type": "command", "command": "x/.claude/scripts/pre-mcp-failclosed.sh"}]},
    ]}}), encoding="utf-8")
    mdata = load_settings(migrate)
    apply_to(mdata, profile=None)
    dump_settings(migrate, mdata)
    migrated = load_settings(migrate)
    check("migrate Bash→Bash|Shell and Write matcher to include Delete|StrReplace", not missing_hooks(migrated), str(missing_hooks(migrated)))
    check("onFailure block after migrate", all(has_registration(migrated, s) for s in REQUIRED))
    check(
        "migrate widens the old Bash registration instead of adding a second one",
        sum(1 for b in migrated["hooks"]["PreToolUse"] if hooks_of(b, "check-control-plane-bash.py")) == 1,
    )

    existing = tmp / "existing.json"
    existing.write_text(json.dumps({
        "permissions": {
            "defaultMode": "default",
            "deny": ["Read(./**/.env)", "Bash(rm -rf *)"],
            "allow": ["Bash(git status)"],
        },
        "hooks": {"PreToolUse": []},
    }), encoding="utf-8")
    edata = load_settings(existing)
    _, ereports, _ = apply_to(edata, profile=None)
    check("existing default preserved", edata["permissions"]["defaultMode"] == "default")
    check("existing default reported", any("'default' preserved" in r["msg"] for r in ereports), str(ereports))
    check("existing extra deny preserved", "Bash(rm -rf *)" in edata["permissions"]["deny"])
    check("existing allow not expanded", edata["permissions"]["allow"] == ["Bash(git status)"])

    unsafe = tmp / "unsafe.json"
    unsafe.write_text(json.dumps({
        "permissions": {"defaultMode": "bypassPermissions"},
        "hooks": {"PreToolUse": []},
    }), encoding="utf-8")
    udata = load_settings(unsafe)
    _, ureports, uconflict = apply_to(udata, profile=None)
    check("unsafe bypassPermissions not overwritten", udata["permissions"]["defaultMode"] == "bypassPermissions")
    check("unsafe reported as conflict", uconflict is True)
    ufails = check_posture(udata)
    check("check fails on bypassPermissions", any("bypassPermissions" in f for f in ufails), str(ufails))

    blanket = {
        "enableAllProjectMcpServers": True,
        "permissions": {"defaultMode": "default", "deny": list(FRESH_DENY), "allow": list(FRESH_ALLOW)},
        "hooks": {"PreToolUse": []},
    }
    bdata = json.loads(json.dumps(blanket))
    _, _, bconflict = apply_to(bdata, profile=None)
    check("committed enableAllProjectMcpServers=true not overwritten", bdata.get("enableAllProjectMcpServers") is True)
    check("committed blanket MCP auto-start is conflict", bconflict is True)
    bfails = check_posture(bdata)
    check("check fails on committed enableAllProjectMcpServers", any("enableAllProjectMcpServers" in f for f in bfails), str(bfails))

    home = tmp / "fake-home"
    home.mkdir(exist_ok=True)
    marker = home / ".claude"
    os.environ["HOME"] = str(home)
    apply_to(json.loads(original), profile=None)
    check("never creates ~/.claude", not marker.exists())

    profiled = json.loads(original)
    apply_to(profiled, profile="low-risk")
    added_rules = profiled["permissions"]["allow"]
    check("low-risk profile adds the exact selftest commands", added_rules == LOW_RISK_ALLOW, str(added_rules))
    check("low-risk rules hold no wildcard", not any("*" in r for r in added_rules))
    check("low-risk never sets bypassPermissions", profiled["permissions"].get("defaultMode") != "bypassPermissions")
    check("low-risk never sets auto", profiled["permissions"].get("defaultMode") != "auto")
    check("low-risk never sets enableAllProjectMcpServers true", profiled.get("enableAllProjectMcpServers") is not True)
    try:
        parse_args(["--check", "--apply"])
        check("parse_args rejects --check --apply", False)
    except SystemExit as exc:
        check("parse_args rejects --check --apply", exc.code == 2, str(exc.code))

    def invoke(args: list[str]) -> tuple[int, str]:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = main(args)
        return rc, buf.getvalue()

    def write_project(base: Path, committed: dict, local: dict | None = None) -> None:
        claude = base / ".claude"
        claude.mkdir(parents=True)
        dump_settings(claude / "settings.json", committed)
        if local is not None:
            dump_settings(claude / "settings.local.json", local)

    with tempfile.TemporaryDirectory(prefix="aisec-installer-") as raw:
        root = Path(raw)
        write_project(root, {
            "permissions": {"defaultMode": "auto"},
            "hooks": {"PreToolUse": []},
        })
        rc, out = invoke(["--apply", "--root", str(root)])
        applied = load_settings(root / ".claude" / "settings.json")
        check("fixture fresh --apply exit 0", rc == 0, out)
        check("fixture --apply removes project auto", "defaultMode" not in applied["permissions"])
        check("fixture fresh --apply writes enableAllProjectMcpServers false", applied.get("enableAllProjectMcpServers") is False)
        check("fixture fresh --apply registers hooks", not missing_hooks(applied), str(missing_hooks(applied)))
        before = (root / ".claude" / "settings.json").read_text(encoding="utf-8")
        rc2, out2 = invoke(["--apply", "--root", str(root)])
        after = (root / ".claude" / "settings.json").read_text(encoding="utf-8")
        check("fixture idempotent --apply does not rewrite", before == after and rc2 == 0, out2)
        rc3, out3 = invoke(["--check", "--root", str(root)])
        check("fixture --check passes after fresh apply", rc3 == 0, out3)

        unset_root = root / "unset"
        write_project(unset_root, {"hooks": {}})
        rc, out = invoke(["--apply", "--root", str(unset_root)])
        unset = load_settings(unset_root / ".claude" / "settings.json")
        check("fixture fresh --apply leaves defaultMode absent", rc == 0 and "defaultMode" not in unset["permissions"], out)
        rc, out = invoke(["--check", "--root", str(unset_root)])
        check("fixture --check accepts an absent defaultMode", rc == 0, out)

        allow_root = root / "conflict-allow"
        write_project(allow_root, {"permissions": {"allow": ["Bash(env git log *)"]}, "hooks": {}})
        original_allow = (allow_root / ".claude" / "settings.json").read_text(encoding="utf-8")
        rc, out = invoke(["--apply", "--root", str(allow_root)])
        check("fixture --apply unsafe allow exits 1", rc == 1 and "unsafe allow" in out, out)
        check("fixture --apply unsafe allow writes nothing",
              (allow_root / ".claude" / "settings.json").read_text(encoding="utf-8") == original_allow)

        merge_root = root / "merge"
        write_project(merge_root, {
            "permissions": {
                "defaultMode": "default",
                "deny": ["Read(./**/.env)", "Bash(rm -rf *)"],
                "allow": ["Bash(git status)"],
            },
            "enableAllProjectMcpServers": False,
            "hooks": {"PreToolUse": []},
        })
        rc, out = invoke(["--apply", "--root", str(merge_root)])
        merged = load_settings(merge_root / ".claude" / "settings.json")
        check("fixture merge extra deny preserved", "Bash(rm -rf *)" in merged["permissions"]["deny"], out)
        check("fixture merge allow not expanded", merged["permissions"]["allow"] == ["Bash(git status)"], out)
        check("fixture merge default preserved", merged["permissions"]["defaultMode"] == "default", out)
        check("fixture merge MCP false preserved", merged.get("enableAllProjectMcpServers") is False)

        conflict_root = root / "conflict-bypass"
        write_project(conflict_root, {
            "permissions": {"defaultMode": "bypassPermissions"},
            "hooks": {"PreToolUse": []},
        })
        original_conflict = (conflict_root / ".claude" / "settings.json").read_text(encoding="utf-8")
        rc, out = invoke(["--apply", "--root", str(conflict_root)])
        check("fixture --apply bypassPermissions does not write", (conflict_root / ".claude" / "settings.json").read_text(encoding="utf-8") == original_conflict)
        check("fixture --apply bypassPermissions exits 1", rc == 1, out)
        rc, out = invoke(["--check", "--root", str(conflict_root)])
        check("fixture --check bypassPermissions exits 1", rc == 1, out)

        mcp_root = root / "conflict-mcp"
        write_project(mcp_root, {
            "permissions": {"defaultMode": "default", "deny": list(FRESH_DENY), "allow": list(FRESH_ALLOW)},
            "enableAllProjectMcpServers": True,
            "hooks": {"PreToolUse": []},
        })
        original_mcp = (mcp_root / ".claude" / "settings.json").read_text(encoding="utf-8")
        rc, out = invoke(["--apply", "--root", str(mcp_root)])
        check("fixture --apply does not overwrite committed MCP auto-start", (mcp_root / ".claude" / "settings.json").read_text(encoding="utf-8") == original_mcp)
        check("fixture --apply committed MCP auto-start exits 1", rc == 1, out)
        rc, out = invoke(["--check", "--root", str(mcp_root)])
        check("fixture --check committed MCP auto-start exits 1", rc == 1, out)

        local_root = root / "local-mcp"
        write_project(
            local_root,
            applied,
            {
                "enableAllProjectMcpServers": True,
                "enabledMcpjsonServers": ["github"],
                "permissions": {"defaultMode": "default"},
            },
        )
        local_path = local_root / ".claude" / "settings.local.json"
        local_before = local_path.read_text(encoding="utf-8")
        committed_before = (local_root / ".claude" / "settings.json").read_text(encoding="utf-8")
        rc, out = invoke(["--check", "--root", str(local_root)])
        check("fixture --check local MCP auto-start exits 1", rc == 1 and "enableAllProjectMcpServers" in out, out)
        check("fixture --check does not write local MCP config", local_path.read_text(encoding="utf-8") == local_before)
        rc, out = invoke(["--apply", "--root", str(local_root)])
        check("fixture --apply does not write local MCP config", local_path.read_text(encoding="utf-8") == local_before)
        check("fixture --apply local MCP auto-start exits 1", rc == 1, out)
        check("fixture --apply preserves local enabledMcpjsonServers", json.loads(local_path.read_text(encoding="utf-8")).get("enabledMcpjsonServers") == ["github"])
        check("fixture --apply does not rewrite committed when only local is unsafe", (local_root / ".claude" / "settings.json").read_text(encoding="utf-8") == committed_before)

        local_bypass = root / "local-bypass"
        write_project(
            local_bypass,
            applied,
            {"permissions": {"defaultMode": "bypassPermissions"}},
        )
        local_bypass_before = (local_bypass / ".claude" / "settings.local.json").read_text(encoding="utf-8")
        rc, out = invoke(["--check", "--root", str(local_bypass)])
        check("fixture --check local bypassPermissions exits 1", rc == 1 and "bypassPermissions" in out, out)
        check("fixture --check does not write local bypassPermissions", (local_bypass / ".claude" / "settings.local.json").read_text(encoding="utf-8") == local_bypass_before)

        local_allow = root / "local-allow"
        write_project(local_allow, applied, {"permissions": {"allow": ["Bash(git log:*)"]}})
        rc, out = invoke(["--check", "--root", str(local_allow)])
        check("fixture --check local unsafe allow exits 1", rc == 1 and "unsafe allow" in out, out)

    print("selftest PASS" if fail == 0 else "selftest FAIL")
    return 1 if fail else 0


def parse_args(argv: list[str]) -> tuple[str, Path, str | None]:
    action = "--dry-run"
    root = Path(".").resolve()
    profile: str | None = None
    seen_action = False
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in {"--selftest", "--check", "--dry-run", "--apply"}:
            if seen_action:
                print("exactly one of --dry-run|--check|--apply|--selftest is allowed")
                raise SystemExit(2)
            action = a
            seen_action = True
            i += 1
        elif a == "--root" and i + 1 < len(argv):
            root = Path(argv[i + 1]).resolve()
            i += 2
        elif a == "--profile" and i + 1 < len(argv):
            profile = argv[i + 1]
            i += 2
        else:
            print("usage: apply-aisec-hook-registration.py [--root DIR] [--profile low-risk] [--dry-run|--check|--apply|--selftest]")
            raise SystemExit(2)
    if profile not in {None, "low-risk"}:
        print("unsupported --profile (supported: low-risk)")
        raise SystemExit(2)
    return action, root, profile


def main(argv: list[str]) -> int:
    if argv and argv[0] == "--selftest":
        return selftest()
    action, root, profile = parse_args(argv)
    path = root / ".claude" / "settings.json"
    if not path.is_file():
        print(f"FAIL missing {path}")
        return 1
    settings = load_settings(path)
    loc = local_conflicts(root)
    warns = local_warnings(root)
    if action == "--check":
        fails = check_posture(settings)
        if fails or loc:
            print("FAIL AISEC installer check: " + "; ".join(fails + loc))
            for w in warns:
                print(w)
            return 1
        print(
            "ok security hooks registered with onFailure=block; no bypassPermissions, project auto or "
            "unsafe allow; no blanket MCP auto-start in local or committed settings"
        )
        for w in warns:
            print(w)
        return 0
    preview_settings = json.loads(path.read_text(encoding="utf-8"))
    hook_adds, reports, conflict = apply_to(preview_settings, profile=profile)
    if action == "--dry-run":
        print(preview(hook_adds, reports, conflict, written=False))
        for c in loc:
            print(c)
        for w in warns:
            print(w)
        return 1 if conflict or loc else 0
    if conflict:
        print(preview(hook_adds, reports, conflict, written=False))
        print("BLOCKED: unsafe existing permission or MCP startup mode; not writing. Human remediation required.")
        for c in loc:
            print(c)
        for w in warns:
            print(w)
        return 1
    material = bool(hook_adds) or any(r["severity"] in {"add", "change"} for r in reports)
    if material:
        dump_settings(path, preview_settings)
        print(preview(hook_adds, reports, conflict, written=True))
        print(f"wrote {path}")
    else:
        print(preview(hook_adds, reports, conflict, written=False))
        print("already registered; no write")
    if loc:
        print("BLOCKED: local security configuration is unsafe and was not overwritten. Human remediation required.")
        for c in loc:
            print(c)
        for w in warns:
            print(w)
        return 1
    for w in warns:
        print(w)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
