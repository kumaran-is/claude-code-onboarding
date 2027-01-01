#!/usr/bin/env python3
"""UI/UX traceability matrix: generate it, or prove it is current, from the INSTALLED toolkit only.

Every row names the installed file that owns a requirement and a phrase that file must contain, so
"instructional coverage" is checked against the files rather than asserted. No source document is read:
the requirement list below is the toolkit's own and the script works on a bare clone.

Modes
  --write PATH     regenerate the matrix to PATH (exit 1 when any owner file or phrase is missing)
  --check PATH     exit 1 when any owner phrase is missing OR PATH differs from the regenerated matrix
  --selftest       positive, negative and mutation controls on a synthetic toolkit (exit 0, or 1 on failure)
Options: --root DIR (default: the repository containing this script)
Exit: 0 clean, 1 coverage gap or stale matrix, 2 bad usage.

Status meaning in the output: Instructional PASS = the owner file contains the phrase (the guidance is
installed; it does not prove a product follows it). Deterministic = the gate rule or hook that fails on a
violation ("-" = reviewer-judged). Executed = `selftest-backed` only when every named control has fixtures
in this toolkit; `NOT RUN (CI)` / `PARTIAL (CI named, not executed here)` when the row cites GitHub Actions;
`NOT RUN (needs a product)` when there is no gate. Product-level runtime evidence is never claimed here.
"""

from __future__ import annotations

import re
import shutil
import sys
import tempfile
from pathlib import Path

SK = ".claude/skills/"
DS = SK + "design-system/reference/"
CORE, TRUST, IC, TG, GOV = (DS + "ux-principles-core.md", DS + "trust-safety-ai.md", DS + "interaction-contracts.md",
                            DS + "token-governance.md", DS + "design-md-governance.md")
ATOM, I18N, MOBILE = DS + "atomic-decision-tree.md", DS + "i18n-rtl-intl.md", DS + "mobile-ux-principles.md"
POLISH = SK + "flutter-mobile/reference/flutter-design-polish.md"
UI, DSR, A11Y, SEC, CODE = "ui-standards-expert", "design-system-reviewer", "accessibility-auditor", "security-reviewer", "code-reviewer"

# (id, title, owner file, phrase the owner must contain, deterministic control or "-", reviewer)
PRINCIPLES = [
    (1, "Visual hierarchy", CORE, "**01 Hierarchy", "-", UI),
    (2, "Restraint", CORE, "**02 Restraint", "-", UI),
    (3, "Affordance", CORE, "**03 Affordance", "-", A11Y),
    (4, "Micro-interaction", CORE, "**04 Micro-interaction", "-", UI),
    (5, "Skeleton screen", CORE, "05–06 Skeleton", "-", UI),
    (6, "Empty state", CORE, "05–06 Skeleton, empty", "-", UI),
    (7, "Optical alignment", CORE, "**07 Optical", "-", UI),
    (8, "Contrast ratio", CORE, "**08 Contrast", "DS-CONTRAST, DS-DESIGN-MD-FORMAT, DS-MUTED-TEXT", A11Y),
    (9, "One accent colour", CORE, "**09 One accent", "DS-COLOR", UI),
    (10, "Type scale", CORE, "**10 Type scale", "DS-TYPE", UI),
    (11, "8-point grid", CORE, "**11 Grid.**", "DS-SPACING", UI),
    (12, "Whitespace and density", CORE, "**12 Whitespace", "DS-SPACING", UI),
    (13, "Design tokens", TG, "One authority per token family", "DS-COLOR, DS-SHAPE, DS-SPACING, DS-TYPE, DS-SCALE, DS-AUTHORITY, hookify design-no-*", UI),
    (14, "Component consistency", CORE, "14 consistency", "DS-TIER", DSR),
    (15, "Progressive disclosure", CORE, "**15 Progressive", "-", UI),
    (16, "Cognitive load", CORE, "**16 Cognitive", "-", UI),
    (17, "Adaptive layouts", CORE, "**17 Adaptive", "-", UI),
    (18, "Complete UI states", IC, "Async-State Contract", "-", UI),
    (19, "Error prevention and recovery", CORE, "**19 Error prevention", "-", UI),
    (20, "Immediate feedback", CORE, "20 Immediate feedback", "-", UI),
    (21, "Context preservation", CORE, "21 context, 22 navigation", "-", UI),
    (22, "Navigation predictability", CORE, "22 navigation", "route parity (check-design-route-parity.py)", UI),
    (23, "Accessible interaction", CORE, "23 Accessible interaction", "-", A11Y),
    (24, "Touch target sizing", CORE, "24 target size", "-", A11Y),
    (25, "Theme awareness", CORE, "24 target size, 25 themes", "DS-COLOR", UI),
    (26, "Human-centred microcopy", CORE, "**26 Microcopy", "-", UI),
    (27, "Frictionless onboarding", CORE, "**27 Onboarding", "-", UI),
    (28, "Perceived performance", CORE, "**28 Perceived performance", "-", UI),
    (29, "Meaningful personalization", CORE, "**29 Personalization", "-", UI),
    (30, "Internationalization", I18N, "generated pseudo-locale", "-", A11Y),
    (31, "Thumb-friendly design", CORE, "**31 Thumb reach.", "-", UI),
    (32, "Platform-adaptive experience", CORE, "**32 Platform-adaptive", "-", UI),
    (33, "Gesture-first interaction", CORE, "**33 Gestures", "-", A11Y),
    (34, "Purposeful haptic feedback", CORE, "**34 Haptics", "-", UI),
    (35, "Edge-to-edge experience", CORE, "**35 Edge-to-edge", "-", UI),
    (36, "Offline resilience", CORE, "**36 Offline resilience", "-", UI),
    (37, "Responsive composition", CORE, "**37 Responsive composition", "-", UI),
    (38, "Keyboard-first usability", CORE, "**38 Keyboard-first", "-", A11Y),
    (39, "Performance-first rendering", CORE, "**39 Performance-first", "-", UI),
    (40, "Responsive information density", CORE, "**40 Responsive density", "-", UI),
    (41, "Atomic Design", ATOM, "wrap one primitive", "DS-TIER", DSR),
    (42, "Smart containers, dumb presentation", ATOM, "Dumb (presentational, every governed library file)", "DS-PRESENTATIONAL, hookify design-presentational-imports", DSR),
    (43, "Semantic component APIs", ATOM, "tone/variant enums", "-", DSR),
    (44, "Semantic icon system", TG, "Provider isolation", "DS-ICON-ISOLATION, DS-ICON-FAMILY", UI),
    (45, "Shape, radius and elevation", TG, "Shape / radius", "DS-SHAPE", UI),
    (46, "Brand identity vs functional colours", TG, "keeps its brand role", "-", UI),
    (47, "UI library and component ownership", GOV, "one owner each", "-", DSR),
    (48, "Design authority and token drift", GOV, "drift finding", "DS-AUTHORITY, DS-SCALE, DS-TOKEN-DRIFT, DS-DESIGN-MD-FORMAT", UI),
    (49, "Purpose-driven animation engines", TG, "DS-ANIM-DECISION", "DS-ANIM, DS-ANIM-DECISION, DS-REDUCED-MOTION", UI),
    (50, "Truthful and authoritative state", IC, "Async-State Contract", "-", UI),
    (51, "Cache-first content preservation", IC, "Cache limits.", "-", UI),
    (52, "Screen-specific refresh and freshness", IC, "Refresh Strategy Decision Record", "DS-REFRESH", UI),
    (53, "Anti-flicker loading", IC, "a skeleton on refresh, retry, next page or reconnect", "-", UI),
    (54, "Request ownership and race safety", IC, "**Request ownership.**", "-", CODE),
    (55, "Risk-based optimistic updates", TRUST, "**Optimism (55):**", "-", CODE),
    (56, "Realtime reconciliation", IC, "**Realtime and reconnect.**", "-", CODE),
    (57, "Bounded loading and retry", IC, "**Retry continuity.**", "-", CODE),
    (58, "Interruptibility and lifecycle recovery", IC, "**Lifecycle recovery.**", "-", CODE),
    (59, "Role-aware UX", TRUST, "**Role-aware (59):**", "-", SEC),
    (60, "Context-aware input", TRUST, "**Context-aware input (60):**", "-", UI),
    (61, "Risk-proportional friction", TRUST, "Risk-proportional interaction (61", "-", SEC),
    (62, "Glanceable status and transparent waiting", TRUST, "**Status (62):**", "-", UI),
    (63, "No false urgency or manipulation", TRUST, "**No false urgency (63):**", "-", UI),
    (64, "Privacy-aware UI", TRUST, "**Privacy (64):**", "-", SEC),
    (65, "Secure low-friction reauthentication", TRUST, "**Step-up (65):**", "-", SEC),
    (66, "Authorized deep links, current truth", TRUST, "**Deep links (66):**", "-", SEC),
    (67, "Transparent AI and generative UI", TRUST, "AI and generative UI (67)", "-", SEC),
    (68, "Recoverability and truthful undo", TRUST, "**Undo (68):**", "-", UI),
    (69, "Provenance and auditability", TRUST, "**Provenance (69):**", "-", SEC),
    (70, "Consistent bulk selection and batch actions", TRUST, "**Bulk (70):**", "-", UI),
]

ENTERPRISE = [
    ("E01", "Approved DESIGN.md exists with version/owner and token authority", GOV, "Authority and platforms", "DS-DESIGN-MD (--require-design-md), DS-DESIGN-MD-FORMAT", UI),
    ("E02", "Branding, colour, type, spacing, shape, icons, motion documented", GOV, "Minimum decisions to record", "DS-DESIGN-MD-FORMAT", UI),
    ("E03", "Atomic tier boundaries defined and used", ATOM, "wrap one primitive", "DS-TIER", DSR),
    ("E04", "Pages/workflows stay outside reusable atomic UI packages", ATOM, "Otherwise STOP: it is a template or page", "DS-PRESENTATIONAL", DSR),
    ("E05", "Smart/dumb boundary enforced by dependency direction", ATOM, "Dumb (presentational, every governed library file)", "DS-PRESENTATIONAL", DSR),
    ("E06", "Components expose semantic variants and typed intents", ATOM, "tone/variant enums", "-", DSR),
    ("E07", "One library owns each interaction pattern in hybrid stacks", GOV, "**Hybrid stacks**", "-", DSR),
    ("E08", "Read surfaces distinguish cold load, content, refresh, empty, error, offline", IC, "Async-State Contract", "-", UI),
    ("E09", "Cached data stays visible through refresh/recoverable failure", IC, "cached refresh", "-", UI),
    ("E10", "Skeletons structural and only for genuine no-content waits", IC, "a skeleton on refresh, retry, next page or reconnect", "-", UI),
    ("E11", "Fast responses avoid skeleton flashes (configurable guard)", IC, "cold + fast (no flas", "-", UI),
    ("E12", "Pagination errors remain local to their section", IC, "**Refresh vs pagination.**", "-", UI),
    ("E13", "Offline with cache differs from offline without cache", IC, "cached-offline", "-", UI),
    ("E14", "Pending local work differs from server-confirmed completion", IC, "**Optimism and truth.**", "-", CODE),
    ("E15", "High-risk mutations cannot display false success", TRUST, "Risk-proportional interaction (61", "-", SEC),
    ("E16", "Realtime reconnect and stale-response races tested", IC, "**Realtime and reconnect.**", "-", CODE),
    ("E17", "Retry, timeout, duplicate submission, cancellation semantics", IC, "**Retry continuity.**", "-", CODE),
    ("E18", "Brand-vs-functional colour roles separated", TG, "keeps its brand role", "-", UI),
    ("E19", "Light/dark contrast pairs computed and tested", TG, "in BOTH themes from the live token values", "DS-CONTRAST, DS-DESIGN-MD-FORMAT (design pairs only)", A11Y),
    ("E20", "Colour is never the only carrier of meaning", TG, "Status is never colour alone", "-", A11Y),
    ("E21", "Typography meets readability/reflow requirements", CORE, "**10 Type scale", "DS-TYPE", A11Y),
    ("E22", "Numeric and localized text formatting validated", I18N, "generated pseudo-locale", "-", A11Y),
    ("E23", "Spacing, density, shape and layout resolve from approved tokens", TG, "One scale per family", "DS-SPACING, DS-SHAPE, DS-SCALE", UI),
    ("E24", "Safe areas, keyboard, dynamic type, zoom, responsive layouts", POLISH, "Mobile platform UX", "-", A11Y),
    ("E25", "Icon provider, semantic registry, size/touch rules", TG, "Provider isolation", "DS-ICON-ISOLATION, DS-ICON-FAMILY", UI),
    ("E26", "Icon-only labels, decorative semantics, RTL icons", TG, "directional glyphs", "-", A11Y),
    ("E27", "Motion engine justified; reduced motion works", TG, "DS-ANIM-DECISION", "DS-ANIM, DS-ANIM-DECISION, DS-REDUCED-MOTION", UI),
    ("E28", "Forms preserve data and provide safe recoverability", IC, "Every input has a visible label", "-", UI),
    ("E29", "Flutter reference features compile/render/pass semantics tests", POLISH, "Mobile platform UX", "-", "riverpod-reviewer"),
    ("E30", "Angular selected UI mode builds and passes theme/overlay/a11y tests", SK + "angular-spa/reference/accessibility-checklist.md", "Keyboard-first (UIUX-38)", "-", A11Y),
    ("E31", "React primitives build and pass form/router/a11y tests", SK + "react-spa/reference/testing.md", "Playwright + axe", "-", A11Y),
    ("E32", "Library versions verified compatible", ".claude/rules/code-standards.md", "Dependency version selection", "-", CODE),
    ("E33", "Static design guards and hooks have positive/negative fixtures", ".claude/rules/hook-and-gate-authoring.md", "Every hook has `--selftest`", "check-design-system.py, design_md_checks.py, route-parity, verify-impact and hookify selftests", CODE),
    ("E34", "CI runs required quality gates on protected changes", ".github/workflows/toolkit-lint.yml", "clean-install", "toolkit-lint.yml (selftests, clean-install job)", "deployment-engineer"),
    ("E35", "Critical E2E and race/negative tests pass", ".claude/rules/testing-tool-selection.md", "No Playwright MCP server", "-", "reality-checker"),
    ("E36", "Accessibility includes manual keyboard/AT evidence", SK + "accessibility-audit/reference/wcag22-checklist.md", "Keyboard-only walk of every changed flow", "-", A11Y),
    ("E37", "Visual tests cover light/dark, narrow/large, text scale, RTL", DS + "visual-audit-and-slop.md", "**Dark mode**", "-", UI),
    ("E38", "Build/production budgets measured on representative devices", SK + "clean-code/reference/reuse-logging-performance.md", "Budgets before building", "-", "performance-oracle"),
    ("E39", "Exceptions and deferrals have owners and follow-up triggers", GOV, "Exceptions register", "DS-EXCEPTION", UI),
    ("E40", "Independent review confirmed requirement -> implementation -> test evidence", SK + "verification-before-completion/reference/quality-gates.md", "Spec conformance", "-", "reality-checker"),
    ("E41", "Form/search/checkout, data presentation, density and AI journeys verified", CORE, "Which principles to load", "-", UI),
    ("E42", "Journey usability evidence and experiment guardrails recorded", TRUST, "Usability evidence", "-", UI),
    ("E43", "Source-independent fresh installation with substantive rules and working gates", ".claude/scripts/check-doc-refs.sh", "Source independence", "check-doc-refs.sh S2, toolkit-lint.yml clean-install", CODE),
]

CONTROLS = [
    ("`.claude/scripts/check-design-system.py` + `design_md_checks.py`", "DS-ANIM-DECISION, DS-EXCEPTION, DS-CONTRAST, DS-TOKEN-DRIFT, DS-DESIGN-MD-FORMAT (CLI adapter: PARTIAL exit 3 when absent, BLOCKED with `--require-designmd-cli`) plus the DS-* rules", "positive, negative and mutation fixtures per rule"),
    ("`.claude/scripts/check-design-route-parity.py`", "route parity for legacy `## Screens`, canonical `### Screens`, inventory table, json map", "includes sibling-section and legacy-section-end mutations"),
    ("`.claude/scripts/check-verify-impact.py`", "token, DESIGN.md and shared-UI fan-out to every present UI stack; never docs-only", "positive and negative path fixtures"),
    ("`.claude/scripts/check-doc-refs.sh`", "S2 source independence plus L1/L2/T1/S1", "installed-file, shipped-file, gitignored-file and docs/plans-allowed fixtures"),
    ("`.github/workflows/toolkit-lint.yml` `clean-install` job", "empty-project install, pinned CLI, gate with `--require-designmd-cli`, drift mutation must fail", "inside the job"),
    (".claude/hookify design rules (registered in `settings.json`)", "advisory write-time rules", "`.claude/hookify/tests/test_rules.py`"),
    ("`.claude/scripts/check-ux-traceability.py`", "this matrix: every owner file contains its phrase; matrix is current", "synthetic-toolkit positive, negative and mutation controls"),
]


MIN_PHRASE = 12
SELFTEST_MARKERS = (
    "DS-CONTRAST", "DS-DESIGN-MD-FORMAT", "DS-TOKEN-DRIFT", "DS-ANIM-DECISION", "DS-EXCEPTION",
    "DS-ANIM", "DS-COLOR", "DS-SHAPE", "DS-SPACING", "DS-TYPE", "DS-SCALE", "DS-AUTHORITY",
    "DS-TIER", "DS-PRESENTATIONAL", "DS-MUTED-TEXT", "DS-ICON-ISOLATION", "DS-ICON-FAMILY",
    "DS-REFRESH", "DS-REDUCED-MOTION", "DS-DAISYUI4", "DS-INLINE-STYLE", "DS-DESIGN-MD",
    "check-design-route-parity.py", "route parity", "route-parity",
    "check-design-system.py", "design_md_checks.py", "check-doc-refs.sh", "S2",
    "hookify", "design-no-", "design-presentational", "verify-impact",
)


def present(root: Path, rel: str, phrase: str) -> bool:
    p = root / rel
    return p.is_file() and phrase.lower() in p.read_text(encoding="utf-8", errors="ignore").lower()


def _marker_in(chunk: str, marker: str) -> bool:
    if marker.startswith("DS-"):
        return re.search(rf"(?i)(?<![A-Z0-9-]){re.escape(marker)}(?![A-Z0-9-])", chunk) is not None
    if marker == "S2":
        return re.search(r"(?<![A-Za-z0-9])S2(?![A-Za-z0-9])", chunk) is not None
    return marker.lower() in chunk.lower()


def executed_status(det: str) -> str:
    """Honest Executed cell: selftest-backed only when every named control has fixtures here."""
    if det.strip() == "-":
        return "NOT RUN (needs a product)"
    chunks = [c.strip() for c in re.split(r"[,;]|\sand\s", det, flags=re.I) if c.strip()]
    ci = lambda c: "clean-install" in c.lower() or "toolkit-lint.yml" in c.lower()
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
    return "selftest-backed"


def mobile_rows(root: Path) -> tuple[int, list[str]]:
    """The preserved mobile table: row count and the rows whose owner (file, agent or skill) does not resolve."""
    path = root / MOBILE
    if not path.is_file():
        return 0, ["table file missing"]
    names: dict[str, Path] = {}
    for f in (root / ".claude").rglob("*"):
        if f.is_file() and f.relative_to(root / ".claude").parts[0] != "worktrees":  # a lane copy owns nothing
            names.setdefault(f.name, f)
    rows = [ln for ln in path.read_text(encoding="utf-8").splitlines() if re.match(r"^\| \d+ \|", ln)]
    bad: list[str] = []
    for ln in rows:
        cells = [c.strip() for c in ln.strip().strip("|").split("|")]
        if cells[-1].startswith("**here**"):
            continue
        toks = re.findall(r"`([^`]+)`", cells[-1])
        ok = bool(toks) and all((t.endswith(".md") and Path(t).name in names) or (root / ".claude/agents" / f"{t}.md").is_file()
                                or (root / ".claude/skills" / t).is_dir() for t in toks)
        if not ok:
            bad.append(cells[0])
    return len(rows), bad


def build(root: Path) -> tuple[str, list[str]]:
    gaps: list[str] = []
    ids = [p[0] for p in PRINCIPLES]
    if ids != list(range(1, 71)):
        gaps.append("principle ids are not exactly 1..70 once each")
    eids = [e[0] for e in ENTERPRISE]
    if len(set(eids)) != len(eids):
        gaps.append("duplicate enterprise ids")
    if len(eids) != 43:
        gaps.append(f"enterprise table has {len(eids)} rows, expected 43")

    def row(i, title, owner, phrase, det, rev) -> str:
        if len(phrase) < MIN_PHRASE:
            gaps.append(f"{i}: owner phrase `{phrase}` is shorter than {MIN_PHRASE} characters")
        ok = present(root, owner, phrase)
        if not ok:
            gaps.append(f"{i}: `{owner}` lacks `{phrase}`")
        executed = executed_status(det) if ok else "NOT RUN (needs a product)"
        return f"| {i} | {title} | `{owner}` | {'PASS' if ok else 'FAIL'} | {det} | {rev} | {executed} |"

    head = "| # | Principle | Installed owner | Instructional | Deterministic | Reviewer | Executed |\n|---|---|---|---|---|---|---|"
    out = ["# UI/UX principles and enterprise standard: traceability matrix", "",
           "Generated by `.claude/scripts/check-ux-traceability.py --write`; do not edit by hand. Provenance: the 70-principle playbook "
           "and the enterprise engineering standard were temporary, source-only imports. This is the only installed file that mentions "
           "them, and the toolkit needs neither to operate (`check-doc-refs.sh` rule S2). Status words: PASS, FAIL, PARTIAL, BLOCKED, "
           "NOT RUN, NOT APPLICABLE.", "",
           "- **Instructional** PASS: the owner file contains the cited phrase (guidance is installed; it does not prove a product follows it).",
           "- **Deterministic**: the gate rule or hook that fails on a violation; `-` means reviewer-judged.",
           "- **Executed**: `selftest-backed` only when every named deterministic control has fixtures in this toolkit; "
           "`NOT RUN (CI)` / `PARTIAL (CI named, not executed here)` when the row cites GitHub Actions; "
           "`NOT RUN (needs a product)` when there is no gate. Runtime evidence is never claimed here.", "",
           "## A. The 70 principles", "", head]
    out += [row(*p) for p in PRINCIPLES]
    out += ["", "## B. Enterprise requirements", "", head.replace("| # | Principle", "| ID | Requirement")]
    out += [row(*e) for e in ENTERPRISE]
    n, bad = mobile_rows(root)
    if n != 55 or bad:
        gaps.append(f"mobile table: {n} rows (expected 55), unresolved owners: {bad}")
    out += ["", "## C. Existing mobile UX principles (55, preserved)", "",
            f"`{MOBILE}` keeps {n} rows; each names an installed owner (file, agent or skill); unresolved: {', '.join(bad) or 'none'}.", "",
            "## D. Deterministic controls", "", "| Control | Rules | Fixtures |", "|---|---|---|"]
    out += [f"| {c} | {r} | {f} |" for c, r, f in CONTROLS]
    out += ["", "## E. Not established by this matrix", "",
            "- A green gate proves only what its rules detect; it is not evidence of usability, WCAG conformance or design approval.",
            "- Product-level runtime evidence is recorded per product (Playwright and axe for web, Maestro for Flutter Android/iOS), not here.", ""]
    return "\n".join(out), gaps


def selftest() -> int:
    fails: list[str] = []
    tmp = Path(tempfile.mkdtemp(prefix="uxtrace-")).resolve()
    try:
        for _, _, owner, phrase, _, _ in PRINCIPLES + ENTERPRISE:  # a synthetic toolkit that satisfies every row
            f = tmp / owner
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text((f.read_text(encoding="utf-8") if f.exists() else "") + f"\n{phrase}\n", encoding="utf-8")
        table = tmp / MOBILE
        table.write_text("\n".join(f"| {i} | rule | `{Path(CORE).name}` |" for i in range(1, 56)) + "\n", encoding="utf-8")
        text, gaps = build(tmp)
        if gaps:
            fails.append(f"positive: a complete toolkit must have no gaps, got {gaps[:2]}")
        if text.count("| PASS |") != len(PRINCIPLES) + len(ENTERPRISE):
            fails.append("positive: every row must read PASS")
        if build(tmp)[0] != text:
            fails.append("generation must be deterministic")
        def _exec(ln: str) -> str:
            cells = [c.strip() for c in ln.split("|")]
            return cells[7] if len(cells) > 7 else ""
        for ln in text.splitlines():
            if ln.startswith("| E34 |") and _exec(ln) != "NOT RUN (CI)":
                fails.append(f"E34 cites clean-install and must not claim selftest-backed, got {_exec(ln)}")
            if ln.startswith("| E43 |") and "PARTIAL (CI named" not in _exec(ln):
                fails.append(f"E43 mixes S2 selftest with CI and must be PARTIAL, got {_exec(ln)}")
            if ln.startswith("| 1 |") and "Visual hierarchy" in ln and _exec(ln) != "NOT RUN (needs a product)":
                fails.append(f"principle 1 is reviewer-judged and must be NOT RUN, got {_exec(ln)}")
            if ln.startswith("| 48 |") and _exec(ln) != "selftest-backed":
                fails.append(f"principle 48 names DS-TOKEN-DRIFT fixtures and must be selftest-backed, got {_exec(ln)}")
        # mutation 1: drop one owner phrase -> exactly that row fails
        owner = tmp / TRUST
        owner.write_text(owner.read_text(encoding="utf-8").replace("**Bulk (70):**", ""), encoding="utf-8")
        _, gaps = build(tmp)
        if not any(g.startswith("70:") for g in gaps):
            fails.append("mutation: removing the principle-70 phrase must report a gap")
        # mutation 2: delete an owner file
        (tmp / ATOM).unlink()
        _, gaps = build(tmp)
        if not any(g.startswith("41:") for g in gaps) or len(gaps) < 3:
            fails.append("mutation: a missing owner file must fail every row that cites it")
        # mutation 3: the mobile table loses a row
        table.write_text("\n".join(f"| {i} | rule | `{Path(CORE).name}` |" for i in range(1, 55)) + "\n", encoding="utf-8")
        if not any(g.startswith("mobile table") for g in build(tmp)[1]):
            fails.append("mutation: 54 mobile rows must be reported")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    # the data itself: 70 distinct principles, unique enterprise ids, no source-document names in this file
    if [p[0] for p in PRINCIPLES] != list(range(1, 71)):
        fails.append("principle table must cover 1..70 exactly once")
    if len(ENTERPRISE) != 43:
        fails.append("enterprise table must have 43 rows")
    short = [p[3] for p in PRINCIPLES + ENTERPRISE if len(p[3]) < MIN_PHRASE]
    if short:
        fails.append(f"owner phrases must be ≥{MIN_PHRASE} chars, got {short[:5]}")
    # mutation: claiming selftest-backed for a CI-only det must not happen
    if executed_status("toolkit-lint.yml (selftests, clean-install job)") != "NOT RUN (CI)":
        fails.append("mutation: a clean-install det must be NOT RUN (CI)")
    if executed_status("DS-TOKEN-DRIFT") != "selftest-backed":
        fails.append("negative: a selftested rule id must be selftest-backed")
    if executed_status("-") != "NOT RUN (needs a product)":
        fails.append("negative: reviewer-judged rows stay NOT RUN")
    if executed_status("Basic CSS2 check") == "selftest-backed":
        fails.append("mutation: CSS2 must not match the S2 marker")
    if executed_status("DS-ANIMATION-X") == "selftest-backed":
        fails.append("mutation: DS-ANIMATION-X must not match DS-ANIM")
    if executed_status("DS-ANIM-FOO") == "selftest-backed":
        fails.append("mutation: DS-ANIM-FOO must not match DS-ANIM")
    if executed_status("DS-COLOR and axe-core run") == "selftest-backed":
        fails.append("mutation: an unbacked conjunct must not be selftest-backed")
    if fails:
        for f in fails:
            print(f"  FAIL {f}")
        print(f"check-ux-traceability selftest FAIL ({len(fails)})")
        return 1
    print("check-ux-traceability selftest PASS")
    return 0


def main(argv: list[str]) -> int:
    args = list(argv)
    root = Path(__file__).resolve().parents[2]
    if "--root" in args:
        i = args.index("--root")
        if i + 1 >= len(args):
            print("usage: --root needs a directory", file=sys.stderr)
            return 2
        root = Path(args[i + 1]).resolve()
        del args[i : i + 2]
    if args == ["--selftest"]:
        return selftest()
    if len(args) == 2 and args[0] in ("--write", "--check"):
        text, gaps = build(root)
        target = Path(args[1])
        for g in gaps:
            print(f"GAP {g}")
        if args[0] == "--write":
            target.write_text(text, encoding="utf-8")
            print(f"wrote {target} ({len(PRINCIPLES)} principles, {len(ENTERPRISE)} enterprise rows); {len(gaps)} gap(s)")
            return 1 if gaps else 0
        if not target.is_file() or target.read_text(encoding="utf-8") != text:
            print(f"STALE {target}: regenerate with --write")
            return 1
        print(f"matrix current; {len(gaps)} gap(s)")
        return 1 if gaps else 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
