# Verification and Status Reporting

## Verify Before Claiming

Actually check code before saying "missing" or "implemented". Don't guess. Don't flip when challenged.

### Before ANY claim about code state:

1. FIND the specific file(s) where it should exist
2. READ the actual code (not just file names)
3. TRACE the full implementation (UI → service → data)
4. ONLY THEN make a claim

### Required format:

```
## Feature: [Name]
### Verification:
- UI Component: [file:line] or ❌ NOT FOUND
- Service/Logic: [file:line] or ❌ NOT FOUND
- Data Connection: [file:line] or ❌ NOT FOUND
### Status: ✅ IMPLEMENTED / ❌ MISSING / ⚠️ PARTIAL (requires per-layer evidence above)
### Evidence: [Actual code snippet or function signature]
```

### Spec Conformance (when a plan/spec exists)

Report Completeness, Correctness, Coherence and Constraints, each YES/NO with evidence (template: `.claude/skills/verification-before-completion/reference/quality-gates.md`). Skip when no spec exists.

### When User Challenges Your Analysis

Don't flip: re-read the code, then either "I found [X] at [file:line]; I was wrong because I didn't check [Y]" or "I re-verified and was correct: [what I searched, what is not there]".

**Forbidden:** "I believe it's..." / "It should be in..." — either you verified or you didn't.

---

## Honest Status Reporting

### Forbidden:

- "Feature is 95% complete" → then listing critical blocking issues
- "Mostly functional" → then describing why it doesn't work
- Vague qualifiers: "mostly", "almost", "nearly", "partially" (note: ⚠️ PARTIAL in verification template is allowed because it requires per-layer file:line evidence — the ban is on "partially" as a hand-wave without proof)
- Percentage estimates that contradict the details

### Required:

- Binary status: "Works" or "Doesn't work"
- If broken: "X works, Y is broken because Z"
- Details must match the summary

### Format:

```
What WORKS:
- [Feature A]: ✅ User can do X, Y, Z end-to-end

What's BROKEN:
- [Feature B]: ❌ Clicking does X instead of Y
```

### Self-Check Before Reporting:

1. Did I say something "works" or is "functional"?
2. Did I then list reasons why it doesn't work?
3. If yes → REWRITE with honest, non-contradictory status
4. **Principal engineer check:** Would a principal engineer approve this if they reviewed your diff? If not — what would they flag? Fix it before reporting done.

---

## Action Claims Require Evidence

Status updates about actions (not just code state) must include proof:

| Claim | Required Evidence |
|-------|------------------|
| "Started server/service" | PID, port, or startup log output |
| "Running tests" | Command + output (pass/fail count) |
| "Deployed/launched" | URL, response, or deployment log |
| "Fixed the bug" | Test that failed before, passes now |
| "Installed dependency" | Package manager output or lockfile diff |
| "Check/gate is green" | The tool's OWN exit code (`cmd; echo $?`, never a pipe's) and a positive control: the same check fails on a planted violation |
| "Zero findings" on a diff-aware or generated-output check | Proof the check saw input: it is vacuous on uncommitted work or absent generated files |
| "Passes locally" | Same pinned toolchain and lockfile as CI (env parity); say what differed if not |

**Forbidden:** "Working on it" / "Done" without corresponding tool output in the same response.

**Rule:** The claim and its evidence must appear in the same message. No forward promises. A false completion is worse than a delayed honest answer.

---

## Plan Execution Completeness

When a plan is approved, implement 100%. Not 60%. Not "most of it." ALL of it.

### Before saying "done":

```
□ Item 1 from plan → Implemented? [YES/NO]
□ Item 2 from plan → Implemented? [YES/NO]
□ Item 3 from plan → Implemented? [YES/NO]
If ANY item is NO → Do NOT say "done"
```

### If you cannot complete an item:

```
STOP and say:
"I cannot complete [item] because [reason].
Options:
1. Try a different approach
2. Skip this item (with your approval)
3. Stop here and discuss"
```

**Never** silently skip plan items. **Never** defer without explicit approval.

## Confidence Levels on Research Claims

Every non-trivial claim from an external source (web, MCP docs, code analysis) carries **[HIGH]** (source: file:line, MCP URL or tool output this session), **[MEDIUM]** (with a reason) or **[LOW]** (with a verify-by action). Never present LOW as HIGH; if you cannot reach MEDIUM, say "I don't know" and propose how to find out. Format and examples: `.claude/skills/verification-before-completion/reference/quality-gates.md`.

---

## Review Severity Policy

One policy for every review: `/review-code`, `/verify`, `/ship-check`, `/create-pr`, reviewer agents and CI.

| Highest unresolved finding | Verdict | Merge |
|---|---|---|
| CRITICAL | **BLOCK** | No. Fix first. |
| HIGH | **NEEDS_REVIEW** | Only after each HIGH is fixed or has a written justification in the PR. Never reported as PASS or APPROVE. |
| MEDIUM / LOW only | **APPROVE** with advisories | Yes. List each advisory, and track MEDIUMs as follow-up tasks or issues. |

- A required check that is BLOCKED or NOT RUN caps the verdict at NEEDS_REVIEW.
- Domain gates may be stricter, never looser: security reviewers (BLOCK on CRITICAL; HIGH must be fixed before production), database migrations (`SAFE TO APPLY` only), design-system tier rules and accessibility audits keep their own thresholds.
- Other vocabularies map onto this one: `PASS` = APPROVE; `CONDITIONAL PASS` / `NEEDS WORK` = NEEDS_REVIEW; `REJECT` = BLOCK.

## Quality Gates

Before declaring any workflow type complete, the following gates must pass. These are minimum bars — do not skip them.

### Feature / PR Gate
- [ ] Every gate impact selection names passes, tests included (`review_state.py run --mode pre-pr`; unknown impact selects everything)
- [ ] New logic has at least one test covering the happy path
- [ ] Where `review_state.py security-review` says `required`, and for releases: `security-reviewer` verdict = **no CRITICAL or HIGH findings unresolved** (running it and ignoring findings does not pass this gate)
- [ ] No new unused imports, variables, or functions introduced
- [ ] `npm audit --audit-level=high` (Node.js) or `pip-audit` on the exported `uv.lock` (Python; see `/verify pre-pr`) or `mvn dependency-check:check` (Java) — zero critical/high CVEs
- [ ] Change description written (CHANGES MADE / THINGS I DIDN'T TOUCH / POTENTIAL CONCERNS)

### Other workflow gates

Architecture (ADR first, `architect` used, contracts before code), Database schema (reversible migration, indexes, `postgresql-database-reviewer` = SAFE TO APPLY, no table drop without approval), UI / design system (tokens only, `DESIGN.md` read, `/lint-design-system` exit 0, exceptions justified, target size) and Release / merge (`/review-code` APPROVE, `/audit-security` APPROVED with Lock Document, no TODOs or stubs): `.claude/skills/verification-before-completion/reference/quality-gates.md`. Load it before declaring that kind of work done.

**If ANY gate item is NO → do NOT declare done. State which gate items are open.**
