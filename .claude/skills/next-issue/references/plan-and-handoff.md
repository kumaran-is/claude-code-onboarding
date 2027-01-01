# `/next` — plan mode and handoff (do not duplicate `/verify` or `/ship-check`)

## Preflight (every run, before choosing work)

`python3 .claude/scripts/lifecycle.py preflight` and act on the report, in this order:

- `operation_in_progress` not empty, or a detached branch → stop and report.
- `merged_pr` is a number → it was merged outside this session: `lifecycle.py finish <merged_pr>` first (after `recover <N>` when another session owns the run). `"unknown"` → say the merge state could not be read; do not assume it is open.
- `run` present → resume that issue at its `phase`; never pick another. `owned_by_another_session` → stop; `lifecycle.py recover <N>` only when the user says that session is gone (it prompts). `plan_approval_current: false` → show the plan and get approval again.
- `uncommitted` unrelated to a run → leave it; tell the user `start` will refuse until it is committed or moved. Never stash, reset or commit it yourself.
- `base_ahead_of_origin` > 0 → report those commits; they were never reviewed.

Then select (Step 1), read (Step 2) and `lifecycle.py start <N> <slug>`: it synchronizes the integration branch (`.claude/lifecycle.json` `integration_branch`; default `develop`, else origin's default), claims the issue on origin so no other execution can take it, and branches from the synchronized base. `REFUSED` is final: report it. A local-plan project with no `origin` skips `start` and creates a plain branch.

## Human gates (mandatory)

1. **Plan approval** — every interactive run stops after the plan is saved. Wait for `approve` / `looks good`.
2. **PR review and merge** — after the PR is open and CI is green, stop. Report the PR number, head SHA and gate results. Auto-merge is forbidden: merge only under Merge and finish below. `/ship-check` is readiness (does not merge).

Between those two gates do not pause: plan approval covers implementation, tests, reviews, remediation of any severity inside scope (bounded retries), verification, documentation, changelog, feature-branch commits, push and PR creation. Ask again only for a scope change, a control-plane change that needs native approval (`core-behaviors.md` §5), a permission or credential change, a destructive or irreversible action, production, external publication beyond the PR, spending or legal attestation.

**These two gates are the whole of routine design and scope approval.** Never ask the user to write or commit an approval file, and never open a PR that only records an approval. Put the decision where its change is: scope and design choices in the saved plan (`lifecycle.py phase plan-approved`, run once the user approves, records its digest, so a later edit shows), a design exception as its `DESIGN.md` table row, an ADR when the Architecture Gate requires one, all merged by the feature PR. The record describes what the user approved; it is not itself an approval, so never write "approved by" for a decision the user did not state. A design exception the approved plan does not name is a scope change: ask, then record the user's answer in its row. Not covered: anything another rule requires a named or independent person to approve, including the security Lock Document (`/audit-security`, saved by a person), security waivers in `docs/approvals/`, `ai-decision-record` approvers and waivers, `ai-governance` sign-offs and native control-plane prompts.

Run `/review-code`, `/audit-security` and `/plan-review` below yourself with the Skill tool.

One stop per run before implementing. Batch clarifying questions once before drafting. Do not serial-ask.

## Plan depth (adaptive)

Reuse-first and AC-to-live-code checks are mandatory in **content**, not in length. Effort `1`/`2`: a few lines citing grep. Effort `5`/`8`: full tables. A plan longer than the diff is a smell. Existing skill: `plan-mode-review`.

## Security applicability

Every `--plan` names trust boundaries, STRIDE/ATLAS-relevant threats, security acceptance criteria and required negative tests. Dispatch `threat-modeling-expert` when the story adds an attack surface. Harness vs application-runtime: do not add RAG, vector, gateway or model-registry dependencies to a conventional app. Map autonomy onto `ai-governance` A0–A4; harness A4 is denied.

Every `--plan` output includes:

- **Plan Verdict** — Engineering Fit (Right / Over / Under) · Effort `1/2/3/5/8` · Risk Low/Med/High
- **Acceptance Criteria Mapping** — AC → work → how it will be verified. Where AI-DLC is configured, name the intent, story and AC IDs it records so the trace runs story → AC → change → test; AI-DLC's own artifacts stay authoritative (do not copy or rewrite them), and a missing ID is reported, never invented
- **Scope & follow-ups** — IN-SCOPE vs DEFER, with effort and routing
- **Test Strategy** — points at `/verify` and the stack's Definition of Done; Flutter Android/iOS E2E is Maestro; web E2E is Playwright CLI/Test (`playwright test` is the gate). Official Playwright Test Agents are conditional `/next` specialists for Angular/React journeys only (`.claude/skills/browser-testing/reference/playwright-test-agents.md`); Chrome DevTools MCP is diagnostics only
- **Final Recommendation** — Approve | Revise | Block. Only an Approve self-verdict reaches the human gate
- **Task contracts** (each implementation task, proportional to effort): objective/scope, files to create or modify, interfaces consumed/produced (`none` if none), dependencies, architecture constraints, acceptance criteria, exact stack verification command, review focus, completion evidence, out of scope. Use `docs/plans/TEMPLATE.md`. Scan with `python3 .claude/skills/subagent-driven-development/scripts/check-sdd-ledger.py --scan-plan <plan>`. Do not write a second plan when this file is already adequate; enrich it.

`/brainstorm` is optional and never a gate on an approved issue.

Save to `docs/plans/YYYY-MM-DD-issue-<N>-<short-title>.md` (or `docs/plans/YYYY-MM-DD-<slug>.md` when there is no issue number) **before** presenting. `--build` reads that file; missing plan → STOP, never re-plan silently.

`--html` is opt-in. The `.md` stays the content SSOT.

## Reuse-first (3a-0)

For every capability the story needs, grep the live tree. Verdict per capability: **REUSE** (`file:line`) / **ENHANCE** (`file:line` + what to add) / **BUILD-NEW** (grep proof of absence). "File X doesn't exist" ≠ "capability X doesn't exist". Also check shared packages and any reference source the project authorizes; for those record **ADAPT** / **PATTERN** / **REFERENCE** / **EXCLUDE** (with why) / **N/A**, plus the source revision and license. No new service/package/agent while an existing owner can take the endpoint.

**AI stories (runtime AI feature only):** retrieve the approved requirements, architecture and Decision Record (`ai-decision-record`) and plan the pattern they chose. If the story builds an agent where the record shows a single call or fixed workflow suffices, or no record exists, run the `ai-playbook` fast triage and challenge it in the plan. Escalate only a material conflict with an approved decision; this adds no approval prompt. Not for harness autonomy (Claude Code's own agents).

## AC-to-live-code

Every AC that names a contract (column, enum, route, path, event, shared widget) is grepped against **live** code before implementation. Mismatch → build to live truth, reconcile the AC, route leftovers: effort `1/2/3` fold into this PR; `5/8` become a follow-up work item visible to `/next` (same board/labels/wave as the parent, or it is invisible forever).

## Stack dispatch

Load the skill from `.claude/SKILLS_GUIDE.md` from the item's labels and the files in scope, **before writing the plan**: a plan written without it misses the stack's constraints. A story that touches a second stack loads that skill when it gets there; other skills stay unloaded. Do not embed stack implementation rules here.

| Signal | Skill |
|---|---|
| Java / Spring | `java-spring-api` |
| Payments, paywall, entitlement | `revenuecat` (in-app) or `stripe` (web/backend) |
| NestJS | `nestjs-api` |
| Python / FastAPI | `python-dev` |
| LangChain / LangGraph | `agentic-ai-dev` |
| Google ADK | `google-adk` |
| LlamaIndex | `llamaindex` (+ `rag-architect`) |
| RAG (any framework) | `rag-architect` then exactly one of `google-adk` / `llamaindex` / `agentic-ai-dev` |
| Angular | `angular-spa` (+ `modern-web-guidance` for HTML/CSS/browser APIs) |
| React | `react-spa` (+ `modern-web-guidance` for HTML/CSS/browser APIs) |
| Flutter | `flutter-mobile` (also `flutter-edge-ai` when the story names LiteRT, MediaPipe, LiteRT-LM, Gemma local, OS-managed FM, hybrid local/cloud intelligence, or on-device speech-to-text; D0 default; D1 before D3; STT does not require an LLM; do not install D3) |
| MCP server | `mcp-builder` |
| Schema / migration | `database-schema-designer` |

UI work loads `design-system` first (DESIGN.md, then `ux-principles-core.md` / `trust-safety-ai.md` / `interaction-contracts.md` §6d as the story needs); acceptance criteria for a UI story name its states (cold-slow, empty, filtered-empty, error, offline, pending) and the roles and risk level involved. Flutter UI work still follows `flutter-mobile` + `design-system` (DESIGN.md, tokens, Maestro). Web UI follows `angular-spa` or `react-spa` + `design-system` (Playwright). See **E2E quality contract** below — same gates, framework-specific tools; no extra Maestro agents.

## E2E quality contract (Flutter and web)

Same `/next` gates on every UI journey. Tools differ; the contract does not. Do **not** add Maestro Planner / Generator / Healer agents to match Playwright Test Agents.

| Gate | Flutter Android/iOS | Angular / React |
|---|---|---|
| Plan coverage from approved AC | `/next --plan` + MFRI + `flutter-mobile` | `/next --plan`; product `playwright-test-planner` only when a journey is new or changed |
| Implement | `flutter-mobile` + Riverpod | `angular-spa` / `react-spa` |
| Generate or update E2E for changed journeys | Maestro YAML via `flutter-mobile` E2E Workflow + Maestro MCP; files in `<app>/.maestro/` (`flutter-e2e-maestro.md` §4). Same-PR co-change: §6 | Product `playwright-test-generator` when coverage is missing/stale; else write the spec by hand |
| Execute on real target | `/verify` → `maestro test` on emulator/simulator/device. Missing Maestro/device = **BLOCKED**, never a browser | `/verify` → `npx playwright test --fail-on-flaky-tests`. Missing browser/server = **BLOCKED** |
| Classify a failure, then repair | traps §8: FAIL (app) / TEST_DEFECT (flow) / SETUP_FAIL / INFRA_FAIL. No dedicated healer agent. After a TEST_DEFECT YAML edit: `python3 .claude/skills/next-issue/scripts/check-next-issue.py --scan-skip-delta <edited flows>` (new `optional: true` = WEAKENED) | App bug → stack skill / bounded fix loop. Test/selector/timing → product `playwright-test-healer` only after diagnosis; then `--scan-skip-delta` on edited specs |
| Never weaken to go green | No `optional: true` on required checks; no deleted checkpoints (`flutter-e2e-maestro.md` §5) | No `test.fixme` / skip / weaker `expect()` |
| Independent review + ship | review (incl. Maestro co-change) → `/verify pre-pr` → `/ship-check` → human merge | review (incl. healer edits) → `/verify pre-pr` → `/ship-check` → human merge |

Cosmetic / unit-only work skips E2E generation. Unrelated stacks skip the other framework's runner.

## Branching

An optional worktree is **not mandatory**. Before creating a branch or worktree:

```bash
python3 .claude/scripts/check-worktree-isolation.py --detect
```

If already inside a linked worktree, stay there. If isolation is justified (parallel agents, dirty unrelated files you must not touch), `/worktree-sync --new <branch>` after `--propose-branch` exits 0. Do not stash, reset, discard, or commit `.gitignore`. Preserve unrelated staged, unstaged, and untracked files.

- `lifecycle.py start` already created `feature/<N>-<slug>` from the synchronized base: stay on it. Put `Closes #N` in the PR body when the whole issue ships, `Refs #N` for a slice.
- No GitHub or no origin → a local branch named from the plan slug. Do not invent a remote.

If the project board exists, flipping Status to In Progress is part of picking work up — the board is what humans read.

## Web E2E Test Agents (conditional, Angular/React only)

Load `.claude/skills/browser-testing/reference/playwright-test-agents.md` for Planner/Generator/Healer triggers. Not a parallel E2E lifecycle. Missing product agents → write specs by hand; mark those agents **NOT RUN**. After Healer, `--scan-skip-delta` on edited specs (new `test.fixme`/`test.skip` = fail), then the same `playwright test` command. Do not invoke all three agents on every change.

## Implementation notes (Step 5b, then continuous)

See `references/implementation-notes.md`. Seed `docs/plans/<N>-implementation-notes.md` (or the branch-slug file) **before the first code write** if it does not exist. Append-only. The `needs human review` flag is the product. End of run: print flagged entries into the PR concerns section.

## After implementation

1. Plan → diff checklist (`file:line` or NOT IMPLEMENTED). Reverse: every changed file must be in the plan's file list or be surfaced as scope creep.
2. `python3 .claude/scripts/check-verify-impact.py --stage iteration`, then `/verify` for the reached stacks (quick or full as the issue requires). Unknown impact → all present stacks. On FAIL, **stop** unless `--fix-loop` was requested. `--fix-loop` follows `references/loop-and-qualify.md`: GO/NO-GO, `--snapshot-contract`, then at most 5 fix/retest iterations with the **same shell command** you ran (never `/verify`). After 5 iterations or 3 identical failures report **ESCALATED**. `WEAKENED` contracts (skipped tests, dropped coverage, swapped verifier) do not complete. Do not push, merge, or start the next issue.
3. Reviewers from SKILLS_GUIDE (code-reviewer plus the domain reviewer). Prefer the `/review-code` steps, which build a BASE/HEAD or uncommitted package. Independent review is required before `/ship-check`. Fix every in-scope finding of any severity (round cap 3, then CRITICAL/HIGH stop the story and MEDIUM/LOW go into the PR body). Re-review is scoped (open/closed finding owners + newly appearing stacks + security when still applicable).
4. **Lessons, applied before the last review.** Look back over implementation, tests, reviews and fixes (`/promote-lessons` Step 1). For each real lesson: search for it first; if an existing skill, agent, command or rule should change, make that change now, in this PR (approval-tier files prompt: a refusal stays a listed follow-up, also recorded in the implementation notes with `Needs human review: yes`). "No new lesson" is a valid outcome. No speculative documentation, and never weaken a check to make a finding go away.
5. **Frozen order** (each step leaves the earlier evidence valid, so nothing is run twice):
   1. finish every file write: code, tests, lesson improvements, implementation notes, changelog, version;
   2. last review round on that tree;
   3. commit on the feature branch (content is unchanged, so review evidence holds);
   4. `python3 .claude/scripts/check-verify-impact.py --stage frozen`, then `/verify pre-pr` (writes the stamp; `/verify quick` is never pre-pr evidence);
   5. security audit (`.claude/commands/audit-security.md`) on that HEAD; the human saves the Lock Document, which does not invalidate any stamp;
   6. `/ship-check` for readiness (does not merge), reusing the pre-pr results. A missing Lock Document stays NOT READY but does not stop PR preparation: report it as the human's pending action;
   7. `git push -u origin HEAD`, `/create-pr` with the body in `$TMPDIR`, run the `gh pr create` it prints, `lifecycle.py phase pr-open`. Stop for review.
   Any later source change restarts from step 1 for the reached stacks and affected reviewers only.

## Merge and finish

Start only when the user approves the merge of a named PR (`approve`, `merge it`, `/next --finish #N`).

1. The approval covers the head SHA the user reviewed (the one you reported). `python3 .claude/scripts/lifecycle.py merge-gates <pr> <sha>`. `REFUSED` → report the failing gates; never fix evidence by hand. A moved head needs a new review and a new approval.
2. Run the printed `gh pr merge ... --match-head-commit <sha>` as its own command. Claude Code prompts the user: that click is the merge. Refused or headless → stop with the PR open.
3. `python3 .claude/scripts/lifecycle.py finish <pr>` (also the whole step when someone merged it elsewhere; safe to repeat).
4. For each issue it lists: confirm it is CLOSED (`gh issue view`), set board Status to Done, then unblock dependents as `discovery.md`, "After a merge", describes (a closed issue alone is not proof of delivery).
5. Authorized scope (`--continue`: record it with `lifecycle.py scope "wave 3"` at the first start) → select the next eligible issue in that scope, `start` it and stop at its plan. Scope exhausted → `lifecycle.py scope ""` and report. Without a scope, stop here.

Do not re-implement CI wait loops, reviewer prompts, or merge bash in this skill.

## Resume modes

| Mode | Enters | Stops |
|---|---|---|
| `/next` / `--plan` | preflight → claim → plan saved | plan gate |
| `/next --build #N` | load saved plan → branch → implement → impact `/verify` → `/create-pr` | merge gate (does not merge) |
| `/next --finish #N` | `/ship-check` readiness (does not merge); after the human merges: board Done + unblock | issue done |
| `/next --fix-loop` | after failing `/verify` only if qualify is GO | merge gate (does not merge; does not pick the next issue) |

`--build` without a saved plan → STOP.
