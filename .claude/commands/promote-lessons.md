---
description: Learning lifecycle — intake corrections, reviewer findings, successes and post-ship outcomes, classify each (lesson, rule, deterministic control, skill reference, implementation note), promote recurrences, consolidate agent memory, enforce the lessons cap. Run periodically, after a merge or at session end.
argument-hint: "[scope]"
---

# Promote Lessons

Run the learning lifecycle: intake, classify, promote, consolidate, prune. Nothing here commits or auto-applies. Write `.claude/` files directly with Edit/Write: routine files need no prompt, and the rest (rules, hooks, scripts, settings, gate files) raise a native approval prompt for the human (`core-behaviors.md` §5). Refused with nobody to answer: report it. This covers `lessons.md`, rules, skills, agents, Hookify rules and agent memory.

## Step 0: Intake

Collect candidates from every source, not only corrections:

| Source | How |
|---|---|
| Corrections | `lessons.md` entries (the CLAUDE.md Self-Improvement Loop writes them) |
| Reviewer findings | Closed and dismissed findings in `.git/claude-state/review/*/ledger.json` (enforcement kit). The same root-cause class closed on 2 or more branches is a recurrence |
| Successes | An approach that worked first time on something that usually fails (a debugging route, a test seam, a release step), noted by the user or in the PR's lessons step |
| Post-ship | Since the last run: reverted PRs (`git log --oneline --grep='^Revert' --since=<date>`), fix commits that touch code merged in the window, incidents or bug reports the user names. Each one **must** run Step 0b. |
| Agent memory | `.claude/agent-memory/**` (Step 2) |
| Papercuts | Opt-in `.claude/papercuts.jsonl` via `python3 .claude/scripts/check-papercuts.py --report` (GAP-06). Deduped engineering friction; never auto-edit rules or open GitHub issues. |
| Papercut → golden stub | `python3 .claude/scripts/check-papercuts.py --to-eval [--id HASH]` prints a review-required activation case. A human adds it to `check-skill-spec.py` CASES after editing the prompt. Never auto-insert. Never edit security, approval, or `/verify` rules from this path. |

## Step 0b: Escaped defect (mandatory when post-ship intake is non-empty)

Do **not** add a second command. This is the post-ship path. A prose lesson with no gate change is an incomplete review.

1. **Evidence or stop.** Reproduce, or cite a concrete artifact (log excerpt, metric, monitor, failing command, user-report link). No evidence → record `unverified` in the Step 4 report and **STOP**. Never invent a root cause.
2. **Name the miss.** Which existing test, `/verify` arm, check script, Hookify rule or CI job should have caught it? If none exists, say `no gate` (that is still a named miss).
3. **Why it missed.** One of: check absent · assertion too weak · not in CI · skipped / exit 2 treated as PASS · wrong target (browser for Flutter, unit for E2E) · flaky and ignored.
4. **Strengthen now** with evidence: add or tighten a regression test **or** a `check-*` / Hookify guardrail. Prove it with a positive control (known-bad input is flagged) and a negative control (clean input is silent). Cite the command output. If you cannot change the gate this session, log that gap in the report — do not silently skip.
5. **Never weaken** a test, golden, or assertion to make the incident “pass”.

`worked-as-designed` is valid: write the evidence line, skip 4–5, do not pad `lessons.md`.

## Step 1: Classify, then route

Write each candidate as a pair: **avoid X, do Y, because Z**. A candidate that cannot be written that way is a fact, not a lesson: drop it or put it in the plan's implementation notes.

| Class | Test | Destination |
|---|---|---|
| Prohibition, first time | "never / always" judgement a rule file does not already state | `lessons.md` entry `[x1]` (search first; increment instead of duplicating) |
| Prohibition, recurring | `[x3]`, or the same class on 2+ branches | The rule file (table below), then delete the lesson |
| Mechanically detectable | One regex on a tool call, or one checkable file shape | A deterministic control: Hookify rule (below) or a `check-*` script with `--selftest`, edit-hook advisory and CI caller (`hook-and-gate-authoring.md`, one detector three callers). Prefer this over prose once it recurs |
| Procedure | A sequence of steps that worked | The owning skill's `reference/`, through `/skill-create`'s improve path and `skill-reviewer` |
| Decision on one issue | Why this design, for this change | `docs/plans/<issue-N>-implementation-notes.md` (schema: `next-issue/references/implementation-notes.md`), not a lesson |
| Success | "Do Y" with no prior mistake | The owning skill's reference as a "what works" line, or nothing if it is already there |
| One-off fact | Coordinates, ids, a person's preference | Nothing (or user memory) |

Rule-file targets for promoted prohibitions:
   - "all tasks" → `core-behaviors.md`
   - "specific tech" → `code-standards.md` or the tech's skill reference
   - "specific pattern" → the owning skill's reference (`leverage-patterns.md` holds mandates only, and the always-loaded total has a ceiling: `check-context-budget.sh --strict`)
   - Category `Tech:Flutter` → `.claude/skills/flutter-mobile/` reference files
   - Category `Tech:NestJS` → `.claude/skills/nestjs-api/` reference files
   - Category `Tech:Java` → `.claude/skills/java-spring-api/` reference files
   - Category `Scope` → `core-behaviors.md`
   - Category `Verification` → `verification-and-reporting.md`
   - Category `Code Style` → `code-standards.md`
   - Category `Communication` → `core-behaviors.md`
   - Category `Architecture` → `core-behaviors.md` or the `architecture-design` skill

For each promotion: read the target, find the most relevant section, add the `**Rule:**` line, delete the lesson entry, and re-run `bash .claude/scripts/check-context-budget.sh --strict` when the target is always loaded. If it is a critical rule with no mechanical enforcement, pin an anchor in `.claude/context-canaries.tsv`.

**Hookify alternative.** If the mistake is detectable by a regex on one tool-call field (a Bash command, an edited file's path or new text, the stop event or the user prompt), enforce it with a Hookify rule instead of, or as well as, a rules-file line. Write `.claude/hookify.<verb>-<name>.local.md` using the schema in `.claude/commands/hookify.md`:

```markdown
---
name: warn-console-log-typescript
enabled: true
event: file          # bash | file | stop | prompt | all
pattern: console\.(log|warn|error)\(
action: warn         # warn | block
---

New production TypeScript must use the Logger, not console.* (first-principles.md Layer 1).
```

Test the pattern against a bad and a good sample (`python3 -c "import re; print(re.search(r'<pattern>', '<sample>'))"`), narrow it with `conditions:` (e.g. `file_path` `regex_match` `\.ts$`) when it would fire on unrelated files, then delete the lesson entry and report the rule file as its destination. Judgment calls (scope, communication) stay as rules-file text.

## Step 2: Consolidate and prune agent memory

If `.claude/agent-memory/` exists, read each agent's `MEMORY.md` (agents with `memory: project` in their frontmatter load it on every run, so it is their working memory, not an orphan). Route every item through the Step 1 table: mistake → lesson, reusable pattern → skill reference, coordinates or per-issue notes → drop. Rewrite the file keeping only agent-specific items that are still true (grep the files and flags they name) and keep it under 200 lines. Delete a directory only when its agent no longer exists or no longer declares `memory:`. Include `touch .claude/agent-memory/.last-consolidated` in the commands the user runs, so `stop-lessons-reminder.sh` only reports memory written after this pass. For the user's auto-memory (outside the repo), only report: index over 200 lines, entries that name files or flags that no longer exist (grep them), and duplicates.

## Step 3: Enforce the cap

`lessons.md` holds at most 15 dated entries; `pre-edit-lessons-dedup.sh` denies an edit that would exceed it. When it is full: promote `[x3]` entries, merge entries on the same topic (sum the counters), and remove `[x1]` entries older than 30 days that never recurred (list them in the report with their dates).

## Step 4: Report

```
## Lessons Lifecycle Report

### Promoted (x3+ → rules)
- [lesson summary] → [target-file:section | .claude/hookify.<name>.local.md (event, action)]

### Consolidated (agent-memory → lessons/skills)
- [agent]/[file]: [N] items → lessons.md, [M] items → [skill reference]

### Routed (intake → destination)
- [source: correction | finding | success | post-ship | memory] [avoid X, do Y, because Z] → [destination]

### Escaped defects (post-ship)
- [incident] | gate that missed: <name or no gate> | why: <reason> | evidence: <artifact> | strengthened: <test/script + selftest result> | unverified: <yes — stopped | no>

### Deterministic controls proposed or added
- [recurrence] → [hookify rule | check script] (selftest: [result])

### Pruned
- [entry] — removed (stale, never recurred)

### Current State
- lessons.md: [N]/15 entries
- agent-memory/: [exists/cleaned up]
```

Use instead when: `/end-session` — wrap the session (this classifier + `/checkpoint` snapshot + git dirty/unpushed + resume prompt); `/rules-distill` — the source is repeated patterns across skills, not corrections logged in `lessons.md`. Rule-file edits that change shared rules are proposals for human approval, not silent writes. Do not add `/post-ship-review` — escaped defects are Step 0b here.

$ARGUMENTS
