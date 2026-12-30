# Brownfield assessment and incremental migration

Working firmware holds behavior nobody wrote down. Assess before proposing a rewrite.

## 1. Assess (read-only)

- Inventory per repository: commit, framework and versions (pinned where, or only in comments), board, tests,
  CI, third-party code, licenses.
- Trace each capability to file and line: inputs, control, safety, storage, network, update, diagnostics.
- Label every claim:

| Label | Meaning |
|---|---|
| Source | read in code |
| Executed | run during this assessment (say where: host or target) |
| Reported | recorded by someone else, not reproduced |
| Documented | designed, not found in code |
| Not found / Unverified | searched and absent / not checked |

- Run the existing host tests in a scratch copy if they write files. Do not flash.
- Verify assumptions in any design document against the code. Documents about "current firmware" go stale.
- Note what must be measured before a platform decision: memory headroom, timing, power, license obligations.

## 2. Decide per component

| Decision | Use when | Condition |
|---|---|---|
| **KEEP** | works, tested, no requirement forces a change | protect it with tests |
| **REUSE** | a proven upstream or existing module covers the need | version and license recorded |
| **WRAP** | behavior is good, interface does not fit | adapter only; no behavior change |
| **REFACTOR** | structure blocks a required change | golden traces pass before and after |
| **REPLACE** | evidence shows it cannot meet a requirement | parity criteria and rollback defined first |
| **DEFER** | no current requirement or second consumer | record the trigger that reopens it |

Each row names the evidence, effort, risk and owner. Safety and actuation code defaults to KEEP.

## 3. Capture golden traces before changing behavior

1. Record inputs with timestamps and the resulting outputs, state changes and reports from the current
   firmware, or derive them from its host tests. A human captures from hardware.
2. Include normal cycles, faults, missing sensors, resets, power loss and clock jumps.
3. Store them as versioned fixtures with the source commit and board revision. Remove secrets and personal data.
4. Replay them on the host against the new code. State tolerances for timing and numbers up front.
5. An intended difference updates the trace in its own reviewed change. Never regenerate traces just to pass.

A trace shows what the old firmware did, including its bugs. List known bugs and decide each one explicitly.
Synthetic traces are labeled synthetic and are not field evidence.

## 4. Migrate in small steps

1. Make the current build reproducible: pinned versions, host tests and target compile in CI.
2. Extract pure logic behind interfaces, with no behavior change.
3. Move one adapter or subsystem at a time. The image builds and tests pass after each step.
4. Shadow mode where possible: the new logic observes and reports, the old logic keeps control. Exactly one
   owner drives an output, samples an input and acknowledges a data stream.
5. Keep a rollback a human has actually tried: previous image, and compatibility of stored data and
   configuration with it.

Stop conditions: a golden trace differs without an explanation, resource headroom is below the agreed budget,
or a safety behavior cannot be tested. Changing the SDK, adding features and restructuring are separate steps.
