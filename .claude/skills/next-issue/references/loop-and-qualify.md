# `/next --fix-loop` — opt-in bounded fix/retest (not a new harness)

Loaded by `next-issue`. Used by `--fix-loop` and by the `fix` phase of `/next --auto`.
Does **not** start the next issue after this one. The loop itself does **not** commit, push, or merge.

## When it runs

Default `/next` still stops after a failing `/verify` and reports. Classify the
failure first (`plan-and-handoff.md` E2E quality contract; Flutter traps §8).
Playwright Healer is not this loop (test/selector/timing defect only, after
diagnosis). Maestro has no healer agent: TEST_DEFECT is a flow edit then the
same `maestro test` command; SETUP_FAIL / INFRA_FAIL are **NO-GO** (fix the
environment, do not loop). Application FAIL stays here after GO. This is the
only unattended inner retry. `--plan` and merge remain human gates in HITL `/next`.
`/next --auto` (exact flag only) is a separate outer coordinator in `auto-loop.md`.

## Qualification (GO / NO-GO)

Before the first iteration, write a payload and run:

```bash
python3 .claude/skills/next-issue/scripts/check-next-issue.py --qualify /tmp/next-qualify.json
python3 .claude/skills/next-issue/scripts/check-next-issue.py --validate-verify-cmd "$CMD"
```

Exit 0 = **GO**. Exit 1 = **NO-GO** — stop, show `reasons`, and wait for a human.
Do not start the loop on NO-GO.

NO-GO when any of: missing or ambiguous acceptance criteria; `/verify` (or any slash
command) as `--verify-cmd`; no-op (`true`, `:`, `exit 0`); auth/payments/secrets/production
data; destructive git/merge/reset; permission bypass; `max_iterations` > 5; not machine-testable.

`--verify-cmd-for flutter|angular|react|python|java|spring|nestjs` prints a **template**
from `verify.md`. Prefer the exact stack command you just ran. Never pass `/verify`.

## Contract snapshot (test integrity)

After GO, snapshot the approved acceptance criteria, the exact verifier, named tests,
and any quality-config files (coverage thresholds, lint floors). Keep the JSON outside
the repository (`$TMPDIR`); never edit it after this step.

```bash
python3 .claude/skills/next-issue/scripts/check-next-issue.py \
  --snapshot-contract /tmp/next-qualify.json --root "$(git rev-parse --show-toplevel)" \
  > "${TMPDIR:-/tmp}/next-<N>-contract.json"
```

Record the file's `shasum -a 256` in the story's implementation notes and re-compare it
before trusting the check. A model-written PASS in the transcript is not evidence.

Before reporting green, run
`check-next-issue.py --check-contract <that file> --root "$(git rev-parse --show-toplevel)"`.
`WEAKENED` (skipped tests, deleted assertions, swapped verifier, dropped coverage floor,
altered AC) means the loop failed and is **ESCALATED**. Extra `expect()` / `assert` from
TDD is OK (`tdd_added`) but `human_required` stays true — independent review decides.
Quality-config edits are also gated live by `check-quality-config-weakening.py`
(pre-edit); a floor drop is `WEAKENED` even if the edit landed.

## Inner loop (only after GO and a failing `/verify`)

Run it in this session; it writes nothing under `.claude/`:

1. fix the diagnosed cause (`systematic-debugging`);
2. run the **same shell command** that failed (`--verify-cmd`) and print its own exit code;
3. exit 0 → run `--check-contract`, then continue the pipeline;
4. otherwise repeat. **Maximum 5 iterations; 3 identical failures stop earlier.** Then report
   **ESCALATED** with one line per attempt. Never claim green without the exit code.

A user who wants the Stop hook to enforce completion (`require_verify`) can start
`/ralph-loop` themselves (`.claude/commands/ralph-loop.md`). It is optional and is not
used by `--auto`.

Then independent review (`.claude/commands/review-code.md`; scoped re-review) and the
"Frozen order" in `plan-and-handoff.md` → **stop**. The human merges.
Do not start the next issue. Do not invoke `/next` again on your own.
