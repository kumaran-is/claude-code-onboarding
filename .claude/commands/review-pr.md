---
description: "PR review by concern: comments, tests, error handling, types, quality, simplification (/review-pr)."
argument-hint: "[path] [topic]"
---

# PR Review — 6 Roles

Run a concern-specific review of code changes. Each role examines a different dimension regardless of tech stack.

## Roles

| Role | Agent | Focus |
|------|-------|-------|
| Comment accuracy | `comment-analyzer` | Comments vs actual code |
| Test coverage | `pr-test-analyzer` | Behavioral gaps, not line coverage |
| Error handling | `silent-failure-hunter` | Silent failures, swallowed exceptions |
| Type design | `type-design-analyzer` | Invariants, encapsulation, invalid states |
| Code quality | `code-reviewer` | Bugs, style, CLAUDE.md compliance |
| Simplification | `code-simplifier` | Unnecessary complexity |

## Process

## Step 0 — Risk-Gated Scope Assessment

Before dispatching reviewers, calculate the PR risk score to calibrate review depth.

Score the whole branch, not its last commit: diff against the merge-base with the PR's base branch (default `develop`; for an open PR, `gh pr view --json baseRefName -q .baseRefName`).

```bash
BASE_REF=${BASE_REF:-develop}
MERGE_BASE=$(git merge-base "origin/$BASE_REF" HEAD || git merge-base "$BASE_REF" HEAD) || echo "REVIEW: NOT RUN (no merge-base with $BASE_REF)"
git diff --shortstat "$MERGE_BASE"
git diff --name-status "$MERGE_BASE"        # committed on the branch, staged and unstaged
git ls-files --others --exclude-standard    # untracked files: part of the scope, count them too
```

Apply the Size Risk factor from `/pr-risk`:

| Files / Lines | Risk Tier | Review Depth |
|--------------|-----------|--------------|
| ≤ 5 files, ≤ 100 lines | 🟢 Low | Run roles: errors, code only (skip comment-analyzer, type-design-analyzer for speed) |
| 6-20 files, ≤ 600 lines | 🟡 Medium | Run all 6 roles |
| > 20 files OR > 600 lines | 🟠 High | Run all 6 roles + recommend running `/pr-risk` for full scoring |

Check for security-sensitive patterns:

```bash
git diff --name-only "$MERGE_BASE" | grep -iE "auth|login|token|jwt|crypto|secret|password|permission|role|guard"
```

If security-sensitive files changed: also dispatch the `security-reviewer` agent (flag it explicitly).

Print the risk tier before dispatching agents so the user sees it.

**Re-review rounds (a findings ledger exists for the branch):** a follow-up run after fixes dispatches only the reviewers `python3 .claude/scripts/review_state.py findings rereview` names (owners of open or newly closed findings), not the whole set again, plus a reviewer for a stack or concern that newly appears in the diff. Every reviewer report counts as a round (from round 3, MEDIUM/LOW findings stop blocking), and `/review-code` and `/review-pr` both dispatch `code-reviewer`: run one of them per round, never both, or the round count doubles.

1. **Determine scope** — From `$ARGUMENTS`; if not specified use the whole Step 0 scope (diff against `$MERGE_BASE` plus untracked files) and pass that file list to every agent. An empty scope is NOT RUN, never a pass
2. **Determine roles** — Parse topic filter from `$ARGUMENTS` (see Topic Filters below); default: all 6 (adjusted by risk tier from Step 0)
3. **Dispatch agents** — Run each selected agent against the scope; collect findings
4. **Aggregate** — Group all findings by severity across all roles

## Topic Filters

If `$ARGUMENTS` contains one of these words, run only that role:

| Filter word | Agent dispatched |
|-------------|-----------------|
| `comments` | comment-analyzer |
| `tests` | pr-test-analyzer |
| `errors` | silent-failure-hunter |
| `types` | type-design-analyzer |
| `code` | code-reviewer |
| `simplify` | code-simplifier |
| `all` or no filter | all 6 roles |

## Aggregated Output Format

```
## PR Review: [scope]

### CRITICAL — must fix before merge
- [role] [file:line] [description]

### IMPORTANT (HIGH) — fix, or justify in the PR
- [role] [file:line] [description]

### SUGGESTIONS — nice to have
- [role] [file:line] [description]

### POSITIVE
- [role] [description of what was done well]

### Summary

| Role | Issues | Critical |
|------|--------|---------|
| comment-analyzer | N | X |
| pr-test-analyzer | N | X |
| silent-failure-hunter | N | X |
| type-design-analyzer | N | X |
| code-reviewer | N | X |
| code-simplifier | N | X |
| **Total** | **N** | **X** |

Verdict: APPROVE / NEEDS_REVIEW / BLOCK (N critical, M high; checks BLOCKED or NOT RUN: ...)
```

Verdict (`.claude/rules/verification-and-reporting.md`): any CRITICAL → BLOCK; else any open HIGH, or a selected role or required check BLOCKED / NOT RUN → NEEDS_REVIEW; else APPROVE with advisories. Gap scores from `pr-test-analyzer` map 9-10 → CRITICAL, 7-8 → HIGH.

> For quantitative risk scoring (size, complexity, test coverage, dependencies, security) before this review: run `/pr-risk`.
> For two-stage PR review (internal analysis -> human approval -> posting to GitHub): load the `pr-review` skill.

Use instead when: `/review-code` — stack-specific reviewers (Spring, NestJS, Riverpod, Python, DB) plus security; `/pr-risk` — the full five-factor risk score; `pr-review` skill — post the review to GitHub after approval.

$ARGUMENTS
