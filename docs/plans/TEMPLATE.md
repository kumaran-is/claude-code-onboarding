# Plan Template — `docs/plans/YYYY-MM-DD-<feature>.md`

This template is the required format for all plan files in this workspace.
Created by `/plan-review`. Validated by `subagent-driven-development` Step 0-PRE.

---

## Plan: [Feature Name]

**Created:** YYYY-MM-DD
**Status:** DRAFT | APPROVED | IN PROGRESS | COMPLETE
**Tech layers:** [ ] NestJS  [ ] Angular  [ ] Flutter  [ ] Spring Boot  [ ] FastAPI  [ ] PostgreSQL  [ ] Firebase

---

## Objective

[One paragraph. What problem does this solve? For whom? What is the success condition?]

---

## Tasks

### Task 1: [Title]

**Stack:** NestJS 12.x | Angular 22.3.x | React 19.3 | Flutter 3.50 | Spring Boot 4.2 | FastAPI | PostgreSQL | Firebase

#### Context Brief

> A fresh agent must be able to execute this task reading only this section — no prior context required.

| Field | Value |
|-------|-------|
| **Affected files** | `src/path/to/file.ts`, `src/path/to/other.ts` (create or modify) |
| **Preconditions** | What must be true before this task starts (e.g. "Task 0 complete — users table exists") |
| **Invariants** | What must remain true throughout (e.g. "existing /api/users endpoint must continue to respond 200") |
| **Verification command** | Stack-specific, exact: `npm test -- --testPathPattern=auth` or `flutter test test/feature_test.dart` — never a generic placeholder |
| **Interfaces consumed** | Existing functions/types/routes this task calls (`none` if none) |
| **Interfaces produced** | New functions/types/routes this task adds (`none` if none) |
| **Review focus** | What a fresh reviewer should inspect (risks, error paths, authz) |
| **Completion evidence** | Command + expected observable (e.g. `pytest tests/test_foo.py` exit 0, 2 passed) |
| **Out of scope** | Explicit non-goals for this task |
| **UI (UI tasks only)** | Surfaces, `DESIGN.md` sections, components and tokens, loading/empty/error states, accessibility evidence; component reuse, technology choice, animation, new dependency (or "none") |

#### Rollback Strategy

| Scenario | Rollback Action |
|----------|----------------|
| NestJS/Node change | `git revert <sha>` + `npm run prisma:migrate:reset` if schema changed |
| DB migration | Run `migration_name_down.sql` — down script is mandatory per database-schema-designer Iron Law |
| Flutter change | Restore previous `pubspec.lock`: `git checkout HEAD~1 -- pubspec.lock && flutter pub get` |
| Spring Boot change | Disable feature flag in `application.yml` + `git revert <sha>` |
| Firebase config | Re-apply previous `firebase.json` + `firebase deploy --only hosting` |

#### Acceptance Criteria

- [ ] [Specific, testable criterion 1]
- [ ] [Specific, testable criterion 2]

#### Architecture and engineering constraints

[Patterns to follow or forbidden shortcuts — e.g. "use Riverpod AsyncNotifier not StateProvider". Omit on Complexity S when the Context Brief already states them.]

Complexity S (one file, no new public contract) may set Interfaces consumed/produced to `none`. Do not omit Review focus, Completion evidence, or Out of scope. Do not write a second plan when an approved plan already exists — enrich this file instead.

---

<!-- Copy the Task 1 block for Task 2+. Each copy must include the Context Brief contract rows. -->

---

## Dependency Graph

```
Task 1 → Task 2 → Task 4
Task 1 → Task 3 → Task 4   (Task 3 parallel with Task 2 if no shared files)
```

**Parallel candidates:** Tasks that share NO files and have no output dependency on each other.
Run [reference/parallel-dispatch-checklist.md] in `subagent-driven-development` skill before dispatching in parallel.

---

## Mutations Log

Record every change to this plan after it is APPROVED. Do NOT edit tasks silently.

| Date | Type | Task Affected | Reason | Author |
|------|------|---------------|--------|--------|
| YYYY-MM-DD | split \| insert \| skip \| reorder \| abandon | Task N | [why] | human \| agent |

**Mutation types:**
- `split` — one task became two or more
- `insert` — new task added after approval
- `skip` — task deferred (must state why and when it will be addressed)
- `reorder` — dependency order changed
- `abandon` — task permanently dropped (must state what replaces it or why it's no longer needed)

> Every mutation must be recorded in this table before work continues.

---

## Known Gaps / Deferred

[Populated from implementer handoff tag `DEFERRED:` entries after all tasks complete]

---

## Implementation notes

[Do not log decisions in this plan. Decisions too small for an ADR go in `docs/plans/<issue-N>-implementation-notes.md` (or `<branch-slug>-implementation-notes.md` when there is no issue), append-only, using the entry schema in `.claude/skills/next-issue/references/implementation-notes.md` (Category, Files, Reversibility, Needs human review); validate with `python3 .claude/skills/next-issue/scripts/check-next-issue.py --check-notes <file>`. The PR body lists every entry flagged `needs human review: yes`. Link the notes file here: ]

---

## PR References

| Task | Branch | PR | Status |
|------|--------|----|--------|
| Task 1 | `feature/ticket-description` | #N | Open \| Merged |
