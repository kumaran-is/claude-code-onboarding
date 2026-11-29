#!/usr/bin/env python3
"""Opt-in skill ablation protocol (Wave 3). Fixture / activation only.

Compares the same prompt with a candidate skill present vs omitted in an
isolated in-memory skill map. Deterministic evaluate_case assertions decide.
Does not run a live agent. Does not disable /verify, security, or approval
skills. Does not delete or archive skills.

Usage:
  python3 .claude/scripts/check-skill-ablation.py
  python3 .claude/scripts/check-skill-ablation.py --selftest

Live trajectories, latency, and cost: NOT RUN / UNKNOWN unless a later
session records opt-in telemetry.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
SPEC = ROOT / ".claude/skills/writing-skills/scripts/check-skill-spec.py"
SKILLS = ROOT / ".claude/skills"

# Never omit these from the product tree. Ablation is in-memory only.
PROTECTED = frozenset(
    {
        "security-reviewer",
        "verification-before-completion",
        "test-driven-development",
        "aws-aidlc-integration",
    }
)

# Representative Wave 3 pairs: skill under test, activation case id.
# must_not pairs stay PASS when blanked (negative constraint removed).
PAIRS = (
    ("flutter-mobile", "flutter-maestro-not-playwright"),
    ("browser-testing", "flutter-maestro-not-playwright"),
    ("python-dev", "python-positive"),
    ("next-issue", "next-issue-not-setup-aidlc"),
)
MUST_NOT_PAIRS = frozenset({("browser-testing", "flutter-maestro-not-playwright")})


def _spec():
    spec = importlib.util.spec_from_file_location("check_skill_spec", SPEC)
    if spec is None or spec.loader is None:
        raise SystemExit("missing check-skill-spec.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _blank(skill: dict[str, str]) -> dict[str, str]:
    """Remove activation haystack in memory. Name stays as the by_name key."""
    out = dict(skill)
    # haystack() tokenizes name + description + triggers; blank all three so
    # skills whose name tokens overlap the prompt (e.g. next-issue) actually omit.
    out["name"] = ""
    out["description"] = ""
    out["triggers"] = ""
    return out


def evaluate_pairs(mod: Any, skills_dir: Path) -> list[dict[str, Any]]:
    skills = mod.load_skills(skills_dir)
    by_name = {s["name"]: s for s in skills if s.get("name")}
    cases = {str(c["id"]): c for c in mod.CASES}
    rows: list[dict[str, Any]] = []
    for skill_name, case_id in PAIRS:
        case = cases.get(case_id)
        if case is None or skill_name not in by_name:
            rows.append(
                {
                    "skill": skill_name,
                    "case": case_id,
                    "with": "SKIP",
                    "without": "SKIP",
                    "detail": "skill or case missing",
                }
            )
            continue
        with_r = mod.evaluate_case(case, by_name)
        omitted = dict(by_name)
        omitted[skill_name] = _blank(by_name[skill_name])
        without_r = mod.evaluate_case(case, omitted)
        rows.append(
            {
                "skill": skill_name,
                "case": case_id,
                "with": with_r["status"],
                "without": without_r["status"],
                "with_detail": with_r["detail"],
                "without_detail": without_r["detail"],
            }
        )
    return rows


def report(rows: list[dict[str, Any]]) -> int:
    print("Skill ablation (STATIC fixtures — not live agent runs)")
    print("Protected skills are never deleted; omission is in-memory description blanking.")
    if not rows:
        print("RESULT: 0/0 NOT RUN (no pairs scored)")
        print("Live ablation trajectories, tokens, cost: NOT RUN / UNKNOWN")
        return 1
    failed = 0
    for row in rows:
        print(
            f"  {row['skill']} / {row['case']}: with={row['with']} without={row['without']}"
        )
        if row["with"] != "PASS":
            failed += 1
            print(f"         with {row.get('with_detail')}")
        pair = (str(row["skill"]), str(row["case"]))
        if pair not in MUST_NOT_PAIRS and row["without"] == "PASS":
            failed += 1
            print("         FAIL: must-skill ablation did not change the case")
        if row["skill"] in PROTECTED:
            failed += 1
            print("         FAIL: attempted ablation of a protected skill")
    print(f"RESULT: {len(rows) - failed}/{len(rows)} with-skill PASS")
    print("Live ablation trajectories, tokens, cost: NOT RUN / UNKNOWN")
    return 0 if failed == 0 else 1


def selftest() -> int:
    fail = 0

    def check(name: str, pred: bool, detail: str = "") -> None:
        nonlocal fail
        if pred:
            print(f"  ok   {name}")
        else:
            print(f"  FAIL {name}" + (f": {detail}" if detail else ""))
            fail = 1

    if not SPEC.is_file():
        print("  FAIL missing check-skill-spec.py")
        print("selftest FAIL")
        return 1
    mod = _spec()
    rows = evaluate_pairs(mod, SKILLS)
    check("positive: four representative pairs", len(rows) == 4)
    by_skill = {r["skill"]: r for r in rows}
    flutter = by_skill.get("flutter-mobile", {})
    check("positive: flutter-mobile with-skill PASS", flutter.get("with") == "PASS", str(flutter))
    check(
        "positive: flutter-mobile without-skill is not PASS",
        flutter.get("without") != "PASS",
        str(flutter),
    )
    py = by_skill.get("python-dev", {})
    check("positive: python-dev with-skill PASS", py.get("with") == "PASS", str(py))
    check("positive: python-dev without-skill is not PASS", py.get("without") != "PASS", str(py))
    nxt = by_skill.get("next-issue", {})
    check("positive: next-issue with-skill PASS", nxt.get("with") == "PASS", str(nxt))
    check(
        "positive: next-issue without-skill is not PASS",
        nxt.get("without") != "PASS",
        str(nxt),
    )
    bt = by_skill.get("browser-testing", {})
    check(
        "negative: browser-testing must_not ablation stays PASS",
        bt.get("with") == "PASS" and bt.get("without") == "PASS",
        str(bt),
    )
    check("negative: no protected skill is a pair target", not (PROTECTED & set(by_skill)))
    if report(rows) != 0:
        fail = 1
        print("  FAIL catalog with-skill")
    else:
        print("  ok   catalog with-skill")
    print("selftest PASS" if fail == 0 else "selftest FAIL")
    return fail


def main(argv: list[str]) -> int:
    if argv == ["--selftest"]:
        return selftest()
    if argv:
        print("usage: check-skill-ablation.py [--selftest]", file=sys.stderr)
        return 2
    return report(evaluate_pairs(_spec(), SKILLS))


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
