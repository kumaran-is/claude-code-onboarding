#!/usr/bin/env python3
"""AISEC-01–50 traceability matrix: generate it, or prove it is current, from the INSTALLED toolkit only.

No import of the original security standard. Instructional PASS requires the owner phrase plus nearby
guidance. Phrase checks are integrity, not semantic compliance (reviewer + executed evidence).
A passing checker is not verified runtime security and is not certification.
"""
from __future__ import annotations

import hashlib
import re
import sys
import tempfile
from pathlib import Path

HOME = ".claude/skills/security-reviewer/reference/aisec-harness-controls.md"
MCP = ".claude/skills/security-reviewer/reference/mcp-security.md"
CFG = ".claude/skills/security-reviewer/reference/claude-config-security.md"
GOV = ".claude/skills/ai-governance/reference/risk-autonomy-oversight.md"
HOOK_MCP = ".claude/hooks/session-mcp-governance.sh"
HOOK_EDIT = ".claude/hooks/pre-edit-protect-sensitive.sh"
HOOK_BASH = ".claude/hooks/pre-bash-guard.py"
HOOK_INJ = ".claude/hooks/pre-prompt-injection.sh"
S2 = ".claude/scripts/check-doc-refs.sh"
NEXT = ".claude/skills/next-issue/references/plan-and-handoff.md"
VERIFY = ".claude/commands/verify.md"
SHIP = ".claude/commands/ship-check.md"
AUDIT = ".claude/commands/audit-security.md"
FP = ".claude/rules/first-principles.md"
AISEC_R = ".claude/rules/ai-security.md"
AC = ".claude/skills/security-reviewer/reference/ai-threat-model-attack-classes.md"

# id, title, owner, phrase, deterministic, reviewer, harness (Y/N/conditional), product, control (P/D/R)
PRINCIPLES = [
    ("AISEC-01", "Trust boundaries", HOME, "**AISEC-01 Trust boundaries**", "-", "ai-security-reviewer", "Y", "Y", "P"),
    ("AISEC-02", "Threat modeling", NEXT, "Security applicability", "-", "threat-modeling-expert", "Y", "Y", "P"),
    ("AISEC-03", "Direct prompt injection", HOME, "**AISEC-03 Direct prompt injection**", HOOK_INJ, "ai-security-reviewer", "Y", "N*", "D"),
    ("AISEC-04", "Indirect / retrieved injection", HOME, "**AISEC-04 Indirect", "-", "ai-security-reviewer", "Y", "N*", "P"),
    ("AISEC-05", "Jailbreak / policy override", HOME, "**AISEC-05 Jailbreak", "-", "ai-security-reviewer", "Y", "N*", "P"),
    ("AISEC-06", "Output validation", HOME, "**AISEC-06 Output validation**", "-", "python-reviewer", "Y", "Y", "P"),
    ("AISEC-07", "Secrets in prompts and logs", FP, "Committing `.env`, `*.pem`, `*.key`", "prompt-secret-scan.sh, output-secrets-scanner.sh", "security-reviewer", "Y", "Y", "P"),
    ("AISEC-08", "Data classification", HOME, "**AISEC-08 Data classification**", "-", "security-reviewer", "Y", "Y", "P"),
    ("AISEC-09", "Retrieval authorization", HOME, "**AISEC-09 Retrieval authorization**", "conditional: rag-security-reviewer when RAG exists", "ai-security-reviewer", "Y", "conditional", "P"),
    ("AISEC-10", "Tenant / session isolation", HOME, "**AISEC-10 Tenant", "-", "security-reviewer", "Y", "Y", "P"),
    ("AISEC-11", "Document ingestion", S2, "a source document must not be shipped", "check-doc-refs.sh S2", "security-reviewer", "Y", "Y", "P"),
    ("AISEC-12", "Model / dataset integrity", HOME, "**AISEC-12 Model", "conditional: eval-guide when training exists", "ai-security-reviewer", "conditional", "conditional", "P"),
    ("AISEC-13", "Embedding protection", HOME, "**AISEC-13 Embedding", "conditional: vector-database / rag-security-reviewer when embeddings exist", "ai-security-reviewer", "conditional", "conditional", "P"),
    ("AISEC-14", "Least-privilege agents", HOME, "**AISEC-14 Least-privilege", MCP, "ai-security-reviewer", "Y", "N*", "P"),
    ("AISEC-15", "Scoped credentials", FP, "Use environment variables", "check-env-sync, session-mcp-governance.sh --hygiene", "security-reviewer", "Y", "Y", "P"),
    ("AISEC-16", "Human approval", SHIP, "Lock Document", "docs/approvals/security-*-<commit>.md", "security-reviewer", "Y", "Y", "P"),
    ("AISEC-17", "Sandbox / egress", HOOK_BASH, "piping a download into a shell is blocked", HOOK_BASH, "security-reviewer", "Y", "Y", "P"),
    ("AISEC-18", "Execution budgets", FP, "3-attempt hard stop", "-", "ai-security-reviewer", "Y", "N*", "P"),
    ("AISEC-19", "MCP server trust", ".claude/scripts/pre-mcp-failclosed.sh", "FAIL-CLOSED MCP", ".claude/scripts/pre-mcp-failclosed.sh", "security-reviewer", "Y", "N", "P"),
    ("AISEC-20", "Tool poisoning / schema", HOOK_MCP, "unpinned packages", HOOK_MCP + " --hygiene", "security-reviewer", "Y", "N", "D"),
    ("AISEC-21", "Dangerous combination", FP, "Private or restricted data + untrusted content + outbound communication", "-", "ai-security-reviewer", "Y", "N*", "P"),
    ("AISEC-22", "Defense in depth", HOME, "**AISEC-22 Defense in depth**", "-", "security-reviewer", "Y", "Y", "P"),
    ("AISEC-23", "Rate limiting", HOME, "**AISEC-23 Rate limiting**", "-", "security-reviewer", "Y", "Y", "P"),
    ("AISEC-24", "Privacy-aware audit", HOOK_MCP, "NEVER the value", HOOK_MCP, "security-reviewer", "Y", "Y", "D"),
    ("AISEC-25", "Monitoring / IR", HOME, "**AISEC-25 Monitoring", "-", "security-reviewer", "Y", "Y", "D"),
    ("AISEC-26", "Red teaming", AC, "| AC-01 | Direct prompt injection |", "ai-attack-class-fixture", "ai-security-reviewer", "Y", "Y", "D"),
    ("AISEC-27", "Governance / exceptions", HOME, "**AISEC-27 Governance", "docs/approvals/", "security-reviewer", "Y", "Y", "P"),
    ("AISEC-28", "AI-assisted engineering", AISEC_R, "Control-plane", "check-control-plane-edit.py, check-control-plane-bash.py", "security-reviewer", "Y", "—", "P"),
    ("AISEC-29", "Goal / instruction integrity", HOME, "**AISEC-29 Goal", "session-claudemd-scan.sh", "security-reviewer", "Y", "N*", "P"),
    ("AISEC-30", "Agent memory", HOME, "**AISEC-30 Agent memory**", "-", "ai-security-reviewer", "Y", "N", "P"),
    ("AISEC-31", "Multi-agent communication", HOME, "**AISEC-31 Multi-agent", "-", "ai-security-reviewer", "Y", "N", "P"),
    ("AISEC-32", "Cascading failure", HOME, "**AISEC-32 Cascading failure**", "-", "silent-failure-hunter", "Y", "N*", "R"),
    ("AISEC-33", "Rogue agent", HOME, "**AISEC-33 Rogue agent**", "-", "ai-security-reviewer", "Y", "N", "P"),
    ("AISEC-34", "Human-agent trust", HOME, "**AISEC-34 Human-agent trust**", "-", "ai-security-reviewer", "Y", "—", "P"),
    ("AISEC-35", "Autonomy A0–A4", GOV, "| A0 | AI provides information |", "-", "ai-security-reviewer", "Y", "N*", "P"),
    ("AISEC-36", "Hidden context exposure", HOME, "**AISEC-36 Model extraction", "-", "ai-security-reviewer", "Y", "conditional", "P"),
    ("AISEC-37", "Supply chain", HOME, "**AISEC-37 Supply chain**", "npm audit, pip-audit, check-aisec-traceability.py inventory", "security-reviewer", "Y", "Y", "P"),
    ("AISEC-38", "Model registry", HOME, "**AISEC-38 Model registry**", "conditional: validate_model_registry.py when a registry exists", "ai-security-reviewer", "conditional", "conditional", "P"),
    ("AISEC-39", "AI gateway", HOME, "**AISEC-39 AI gateway**", "conditional: do not add a gateway; apply existing transport rules if one exists", "ai-security-reviewer", "conditional", "conditional", "P"),
    ("AISEC-40", "Eval / release gates", SHIP, "Unavailable mandatory verification is NOT READY", SHIP, "security-reviewer", "Y", "Y", "P"),
    ("AISEC-41", "Workload identity", HOME, "**AISEC-41 Workload identity**", "-", "security-reviewer", "Y", "Y", "P"),
    ("AISEC-42", "MCP protocol / transport", MCP, "MCP specification **2026-07-28**", "mcp__.* PreToolUse matcher in settings.json", "security-reviewer", "Y", "N", "P"),
    ("AISEC-43", "Data lifecycle", HOME, "**AISEC-43 Data lifecycle**", "-", "security-reviewer", "Y", "Y", "P"),
    ("AISEC-44", "Multimodal injection", HOME, "**AISEC-44 Multimodal", "pre-unicode-injection.sh", "ai-security-reviewer", "Y", "N", "D"),
    ("AISEC-45", "Content integrity", HOME, "**AISEC-45 Content integrity**", "-", "security-reviewer", "Y", "Y", "P"),
    ("AISEC-46", "SSDLC", NEXT, "Security applicability", "-", "threat-modeling-expert", "Y", "Y", "P"),
    ("AISEC-47", "Config drift", HOOK_MCP, "CHANGED since last approval", HOOK_MCP, "security-reviewer", "Y", "Y", "D"),
    ("AISEC-48", "Security metrics", HOME, "**AISEC-48 Security metrics**", "-", "security-reviewer", "Y", "Y", "D"),
    ("AISEC-49", "Secure coding harness", CFG, "Claude Code Configuration Security Audit", HOOK_EDIT, "security-reviewer", "Y", "—", "P"),
    ("AISEC-50", "Safe degradation", HOME, "**AISEC-50 Safe degradation**", "-", "silent-failure-hunter", "Y", "Y", "R"),
]

MIN_PHRASE = 12
MIN_GUIDANCE = 40
GUIDANCE_PAD = (
    " This installed section states the requirement, the harness default, and the residual risk.\n"
)
SELFTEST_MARKERS = (
    "check-doc-refs.sh", "session-mcp-governance.sh", "pre-bash-guard.py",
    "pre-edit-protect-sensitive.sh", "pre-prompt-injection.sh", "check-aisec-traceability.py",
    "prompt-secret-scan.sh", "output-secrets-scanner.sh", "session-claudemd-scan.sh",
    "pre-unicode-injection.sh", "pre-mcp-failclosed.sh", "check-control-plane",
    "apply-aisec-hook-registration.py",
)


def present(root: Path, rel: str, phrase: str) -> bool:
    p = root / rel
    return p.is_file() and phrase.lower() in p.read_text(encoding="utf-8", errors="ignore").lower()


def instructional_ok(root: Path, rel: str, phrase: str) -> bool:
    p = root / rel
    if not p.is_file():
        return False
    text = p.read_text(encoding="utf-8", errors="ignore")
    idx = text.lower().find(phrase.lower())
    if idx < 0:
        return False
    after = text[idx + len(phrase): idx + len(phrase) + 600]
    compact = re.sub(r"\s+", "", after)
    return len(compact) >= MIN_GUIDANCE


def _marker_in(chunk: str, marker: str) -> bool:
    return marker.lower() in chunk.lower()


def executed_status(det: str) -> str:
    if det.strip().lower().startswith("conditional"):
        return "NOT RUN (capability-gated)"
    if det.strip().upper().startswith("NOT APPLICABLE"):
        return "NOT APPLICABLE"
    if det.strip() == "-":
        return "NOT RUN (needs a product)"
    chunks = [c.strip() for c in re.split(r"[,;]", det) if c.strip()]
    ci = lambda c: "harness-evals.yml" in c.lower() or "github actions" in c.lower()
    backed = lambda c: any(_marker_in(c, m) for m in SELFTEST_MARKERS)
    has_ci = any(ci(c) for c in chunks)
    has_backed = any(backed(c) for c in chunks)
    has_unbacked = any(not backed(c) and not ci(c) for c in chunks)
    if has_ci and has_backed:
        return "PARTIAL (CI named, not executed here)"
    if has_ci:
        return "NOT RUN (CI)"
    if has_unbacked or not has_backed:
        return "NOT RUN (named control has no selftest)"
    return "PARTIAL (selftest named, not executed in this check)"


def sha256_file(path: Path) -> str:
    if not path.is_file():
        return "missing"
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inventory(root: Path) -> dict:
    claude = root / ".claude"
    def count(glob: str) -> int:
        return sum(1 for p in claude.glob(glob) if p.is_file())
    return {
        "agents": count("agents/*.md"),
        "skills": sum(1 for p in (claude / "skills").glob("*/SKILL.md")),
        "commands": count("commands/*.md"),
        "hooks": count("hooks/*"),
        "mcp_sha256": sha256_file(root / ".mcp.json"),
        "allowlist_sha256": sha256_file(claude / "mcp-allowlist.txt"),
        "settings_sha256": sha256_file(claude / "settings.json"),
        "controls_sha256": sha256_file(root / HOME),
    }


def build(root: Path) -> tuple[str, list[str]]:
    gaps: list[str] = []
    ids = [p[0] for p in PRINCIPLES]
    if ids != [f"AISEC-{i:02d}" for i in range(1, 51)]:
        gaps.append("principle ids are not exactly AISEC-01..50 once each")

    def row(item) -> str:
        i, title, owner, phrase, det, rev, h, p, kind = item
        if len(phrase) < MIN_PHRASE:
            gaps.append(f"{i}: owner phrase `{phrase}` is shorter than {MIN_PHRASE} characters")
        phrase_ok = present(root, owner, phrase)
        body_ok = instructional_ok(root, owner, phrase)
        if not phrase_ok:
            gaps.append(f"{i}: `{owner}` lacks `{phrase}`")
        elif not body_ok:
            gaps.append(f"{i}: `{owner}` names `{phrase}` without substantive guidance")
        ok = phrase_ok and body_ok
        na = det.strip().upper().startswith("NOT APPLICABLE")
        instructional = "NOT APPLICABLE" if ok and na else ("PASS" if ok else "FAIL")
        executed = executed_status(det) if ok else "NOT RUN (needs a product)"
        return (f"| {i} | {title} | {h} | {p} | `{owner}` | {instructional} | {det} | "
                f"{rev} | {executed} | {kind} | security-reviewer / quarterly |")

    head = ("| ID | Principle | H | P | Installed owner | Instructional | Deterministic | "
            "Reviewer | Executed | Control | Owner / cadence |\n"
            "|---|---|---|---|---|---|---|---|---|---|---|")
    inv = inventory(root)
    out = [
        "# Toolkit AI security traceability (AISEC-01–50)",
        "",
        "Generated by `.claude/scripts/check-aisec-traceability.py --write`; do not edit by hand. "
        "Provenance: AISEC standard v1.2.0 (AISEC-01–50) was a temporary import. Installed "
        "`.claude/` files must not depend on that file at runtime (`check-doc-refs.sh` S2; no "
        "`docs/security/` exemption). Status words: PASS, FAIL, PARTIAL, BLOCKED, NOT RUN, NOT APPLICABLE.",
        "",
        "- **H** = engineering-harness applicability. **P** = application-runtime (Y / N / N* engineering-agent-only / conditional / — harness-only).",
        "- **Instructional** PASS: owner contains the cited phrase and nearby guidance. Integrity, not semantic compliance.",
        "- **Control:** P preventive, D detective, R recovery.",
        "- **Executed:** `PARTIAL (selftest named, not executed in this check)` when the named "
        "control has a `--selftest` in this kit; this checker does not run those tests. "
        "Native Claude Code hook lifecycle and remote GitHub Actions stay NOT RUN until observed.",
        "- A passing matrix is not verified runtime security and is not certification.",
        "",
        "## A. The 50 principles",
        "",
        head,
    ]
    out += [row(p) for p in PRINCIPLES]
    out += [
        "",
        "## B. Always-on rules",
        "",
        "Installed in `first-principles.md` (always-loaded) and restated in `aisec-harness-controls.md`: "
        "untrusted I/O, policy outside the model, fail-closed evidence, dangerous combination, "
        "MCP PreToolUse deny on drift, control-plane human approval, supplementary detectors never PASS.",
        "",
        "## C. Industry mappings (crosswalk, not certification)",
        "",
        "OWASP LLM Top 10, OWASP Agentic Top 10, OWASP Agent Control, NIST AI RMF, NIST AI 600-1, "
        "NIST SP 800-218A, MITRE ATLAS, ISO/IEC 42001, ISO/IEC 23894, MCP authorization (RFC 8707, RFC 9728, "
        "no token passthrough), OAuth, OpenTelemetry GenAI, OCSF — see `aisec-harness-controls.md`.",
        "",
        "## D. Harness inventory (AgBOM-lite, not a dependency SBOM)",
        "",
        f"- agents: {inv['agents']}",
        f"- skills with SKILL.md: {inv['skills']}",
        f"- commands: {inv['commands']}",
        f"- hooks: {inv['hooks']}",
        f"- `.mcp.json` sha256: `{inv['mcp_sha256']}`",
        f"- mcp-allowlist sha256: `{inv['allowlist_sha256']}`",
        f"- settings.json sha256: `{inv['settings_sha256']}`",
        f"- aisec-harness-controls.md sha256: `{inv['controls_sha256']}`",
        "",
        "A matching SHA is configuration integrity, not complete supply-chain assurance.",
        "",
        "## E. Not established by this matrix",
        "",
        "- Tool-descriptor cryptographic fingerprints and live `tools/list` drift: NOT IMPLEMENTED.",
        "- Full taint tracking / egress policy engine: NOT IMPLEMENTED.",
        "- OS isolation and secret-store protection: required externally.",
        "- Product NFR tenant isolation and data-lifecycle runtime: consuming-project follow-up.",
        "- Claude Code-native PreToolUse on `mcp__.*`: NOT RUN until observed in Claude Code.",
        "- Remote GitHub Actions: NOT RUN until the workflow actually executed.",
        "",
    ]
    return "\n".join(out), gaps


def selftest() -> int:
    fails: list[str] = []
    tmp = Path(tempfile.mkdtemp(prefix="aisectrace-")).resolve()
    try:
        for _, _, owner, phrase, _, _, _, _, _ in PRINCIPLES:
            f = tmp / owner
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text((f.read_text(encoding="utf-8") if f.exists() else "") + f"\n{phrase}{GUIDANCE_PAD}", encoding="utf-8")
        text, gaps = build(tmp)
        if gaps:
            fails.append(f"positive: a complete toolkit must have no gaps, got {gaps[:3]}")
        if text.count("| PASS |") != len(PRINCIPLES):
            fails.append(f"positive: expected {len(PRINCIPLES)} instructional PASS rows")
        if "| NOT APPLICABLE |" in text:
            fails.append("principles must not be globally NOT APPLICABLE")
        if build(tmp)[0] != text:
            fails.append("generation must be deterministic")
        victim = tmp / HOME
        victim.write_text(victim.read_text(encoding="utf-8").replace("**AISEC-01 Trust boundaries**", "missing-01"), encoding="utf-8")
        _, gaps2 = build(tmp)
        if not any("AISEC-01" in g for g in gaps2):
            fails.append("negative: missing AISEC-01 phrase must gap")
        other = ""
        for _, _, owner, phrase, _, _, _, _, _ in PRINCIPLES:
            if owner == HOME and phrase != "**AISEC-01 Trust boundaries**":
                other += f"\n{phrase}{GUIDANCE_PAD}"
        victim.write_text(other + "\n**AISEC-01 Trust boundaries**\n", encoding="utf-8")
        _, gaps3 = build(tmp)
        if not any("without substantive guidance" in g for g in gaps3):
            fails.append("mutation: phrase-only AISEC-01 must fail instructional")
    finally:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)
    if fails:
        for f in fails:
            print(f"  FAIL {f}")
        print("selftest FAIL")
        return 1
    print("  ok   positive: complete synthetic toolkit")
    print("  ok   negative: missing phrase gaps")
    print("  ok   mutation: phrase-only fails instructional")
    print("selftest PASS")
    return 0


def main(argv: list[str]) -> int:
    root = Path(".").resolve()
    write_path = None
    check_path = None
    i = 0
    while i < len(argv):
        if argv[i] == "--root" and i + 1 < len(argv):
            root = Path(argv[i + 1]).resolve()
            i += 2
        elif argv[i] == "--write" and i + 1 < len(argv):
            write_path = Path(argv[i + 1])
            i += 2
        elif argv[i] == "--check" and i + 1 < len(argv):
            check_path = Path(argv[i + 1])
            i += 2
        elif argv[i] == "--selftest":
            return selftest()
        else:
            print("usage: check-aisec-traceability.py [--root DIR] [--write PATH | --check PATH | --selftest]")
            return 2
    text, gaps = build(root)
    if write_path:
        write_path.parent.mkdir(parents=True, exist_ok=True)
        write_path.write_text(text + "\n", encoding="utf-8")
        if gaps:
            for g in gaps:
                print(g)
            return 1
        print(f"wrote {write_path}")
        return 0
    if check_path:
        existing = check_path.read_text(encoding="utf-8") if check_path.is_file() else ""
        if gaps:
            for g in gaps:
                print(g)
            return 1
        if existing != text + "\n" and existing != text:
            print(f"stale matrix: {check_path} differs from regenerated content")
            return 1
        print(f"ok {check_path}")
        return 0
    print(text)
    return 1 if gaps else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
