#!/usr/bin/env python3
"""Golden harness-workflow evals (GAP-09). Static / fixture-based only.

Reuses check-next-issue.py, check-aidlc-setup.py, check-verify-impact.py.
Does not run an agent. A PASS here is not live /next or /aidlc success.

Usage:
  python3 .claude/scripts/check-workflow-evals.py
  python3 .claude/scripts/check-workflow-evals.py --selftest
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
NEXT = ROOT / ".claude/skills/next-issue/scripts/check-next-issue.py"
AIDLC = ROOT / ".claude/skills/aws-aidlc-integration/scripts/check-aidlc-setup.py"
AIDLC_SKILL = ROOT / ".claude/skills/aws-aidlc-integration/SKILL.md"
VERIFY = ROOT / ".claude/scripts/check-verify-impact.py"
STARTUP = ROOT / ".claude/skills/startup-design-to-code/SKILL.md"

# kind: selftest → require "ok   <name>" in that script's --selftest output
# kind: scan → require substring in --scan-skill / --scan-docs output
# kind: file → require substring in a skill file
CASES = (
    {
        "id": "W2-01-next-lowest-wave",
        "kind": "selftest",
        "script": NEXT,
        "needle": "ok   positive-lowest-wave",
        "claim": "STATIC: pick_next prefers the lowest wave with todos",
    },
    {
        "id": "W2-02-next-skip-blocked",
        "kind": "selftest",
        "script": NEXT,
        "needle": "ok   negative-open-blocker-skipped",
        "claim": "STATIC: open blocked_by_open is not picked",
    },
    {
        "id": "W2-03-next-skip-epic",
        "kind": "selftest",
        "script": NEXT,
        "needle": "ok   negative-epic-skipped",
        "claim": "STATIC: [EPIC] titles are not implementation stories",
    },
    {
        "id": "W2-04-next-preserve-ac",
        "kind": "selftest",
        "script": NEXT,
        "needle": "ok   negative-ac-hash-changed",
        "claim": "STATIC: changing acceptance criteria hashes as WEAKENED",
    },
    {
        "id": "W2-05-next-no-merge",
        "kind": "selftest",
        "script": NEXT,
        "needle": "ok   skill scan clean",
        "claim": "STATIC: /next skill still forbids merge and requires /ship-check readiness",
    },
    {
        "id": "W2-06-flutter-maestro-not-playwright",
        "kind": "selftest",
        "script": VERIFY,
        "needle": "ok   negative-flutter-iteration-has-no-playwright-gate",
        "claim": "STATIC: Flutter-only iteration gates do not include Playwright",
    },
    {
        "id": "W2-07-verify-iteration-not-pre-pr",
        "kind": "selftest",
        "script": VERIFY,
        "needle": "ok   positive-frozen-stamp-is-pre-pr",
        "claim": "STATIC: frozen stamp_mode is pre-pr; iteration is a different stage",
    },
    {
        "id": "W2-08-aidlc-preserve-next",
        "kind": "selftest",
        "script": AIDLC,
        "needle": "ok   conflict-overwrite-next",
        "claim": "STATIC: /setup-aidlc plan that overwrites next.md is BLOCKED",
    },
    {
        "id": "W2-09-aidlc-independence",
        "kind": "file",
        "script": AIDLC_SKILL,
        "needle": "Do not invoke `/next` or `/aidlc` from the other workflow.",
        "claim": "STATIC: /setup-aidlc skill forbids invoking /next from /aidlc and vice versa",
    },
    {
        "id": "W2-10-aidlc-no-construction-from-startup-design",
        "kind": "file",
        "script": STARTUP,
        "needle": "never write Construction",
        "claim": "STATIC: startup-design AI-DLC mode hands back before Construction / 3.5",
    },
)


def _run(script: Path) -> str:
    out = subprocess.check_output(
        [sys.executable, str(script), "--selftest"],
        cwd=str(ROOT),
        text=True,
        stderr=subprocess.STDOUT,
    )
    return out


def evaluate(cases: tuple[dict[str, object], ...] = CASES, *, quiet: bool = False) -> int:
    n = len(cases)
    if n < 5 or n > 10:
        if not quiet:
            print(f"FAIL catalog size {n} (want 5–10)")
            print("Live /next /aidlc /verify agent trajectories: NOT RUN")
        return 1
    cache: dict[Path, str] = {}
    failed = 0
    if not quiet:
        print("Harness workflow evals (STATIC fixtures — not live agent runs)")
    for case in cases:
        kind = case["kind"]
        needle = str(case["needle"])
        path = Path(case["script"])
        if kind == "selftest":
            if path not in cache:
                try:
                    cache[path] = _run(path)
                except (OSError, subprocess.CalledProcessError) as exc:
                    cache[path] = f"ERROR {exc}"
            blob = cache[path]
            ok = needle in blob and "selftest PASS" in blob
        elif kind == "file":
            try:
                blob = path.read_text(encoding="utf-8")
            except OSError as exc:
                blob = f"ERROR {exc}"
            ok = needle in blob
        else:
            ok = False
            blob = ""
        status = "PASS" if ok else "FAIL"
        if not ok:
            failed += 1
        if not quiet:
            print(f"  {status} {case['id']}: {case['claim']}")
            if not ok:
                print(f"         missing {needle!r} in {path}")
    if not quiet:
        print(f"RESULT: {n - failed}/{n} static cases PASS")
        print("Live /next /aidlc /verify agent trajectories: NOT RUN")
    return 0 if failed == 0 else 1


def selftest() -> int:
    fail = 0
    if evaluate() != 0:
        fail = 1
        print("  FAIL catalog cases")
    else:
        print("  ok   catalog cases")
    if 5 <= len(CASES) <= 10:
        print("  ok   case count")
    else:
        print("  FAIL case count")
        fail = 1
    planted = (
        {
            "id": "W2-NEG-missing-needle",
            "kind": "file",
            "script": STARTUP,
            "needle": "THIS_NEEDLE_DOES_NOT_EXIST_W2",
            "claim": "STATIC: planted miss must FAIL",
        },
        *CASES[:5],
    )
    if evaluate(planted, quiet=True) != 0:
        print("  ok   negative: missing needle fails closed")
    else:
        print("  FAIL planted missing needle still passed")
        fail = 1
    print("selftest PASS" if fail == 0 else "selftest FAIL")
    return fail


def main(argv: list[str]) -> int:
    if argv == ["--selftest"]:
        return selftest()
    return evaluate()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
