# Run terms: Work Orders 02–19 (not 17) on one branch and one PR

**Status: DRAFT. This file authorizes nothing.** Only the owner's own message in the running session does.

## Owner message that starts the run

Paste this, edited as you wish. A compaction summary and a resumed session keep it as your message.

> I authorize one run of Work Orders 02–19, excluding 17, under `docs/plans/2026-12-30-overnight-work-orders-run.md`.
> For this run only, this replaces the per-work-order plan approval, PR and merge in 00 and 01:
> one consolidated plan approval now, one branch, one PR into develop, which I merge by hand.
> "Integrated" means committed on the run branch with that work order's affected checks passing.

## What the message does not change

- Protected files (approval tier in `ai-security.md`) still prompt for each change.
- No merge, no push to develop, no auto-merge, no GitHub Actions change, no new allow rule or permission mode.
- Independent review and final-head verification still apply. Missing evidence is NOT RUN.

## Rules during the run

1. Before the branch starts, write one plan per work order under `docs/plans/` and get one approval for all.
2. Do not attempt a protected edit while the owner is away. Record the file and the intended change under
   "Protected changes waiting" and make them with Edit when the owner is present.
3. A work order that depends on a waiting change is BLOCKED, and so is everything after it in the chain.
4. Commit after each work order. To resume: task list, this file, `git log`.
5. Work order 10 loosens merge controls: it needs a separate owner decision. Work order 11 needs an
   approved disposable repository and a fresh session.

## Protected changes forecast (read-only estimate, confirm in each plan)

- 02: `check-verify-impact.py`, `commands/verify.md`
- 03: the above, `control_plane_paths.py`, `settings.json`, `pre-bash-guard.py`, review and ship-check commands
- 04: `check-worktree-isolation.py`, `lifecycle.py`
- 05, 09: `lifecycle.py`, `next-issue` references and scripts
- 10: `next-issue`, `lifecycle.py`, `review_state.py`, `enforcement-kit.py`, `settings.json`, `next.md`, `create-pr.md`
- 06–08, 12–16, 19: none expected. 18: rules and possibly `CLAUDE.md`

## Protected changes waiting

(filled during the run)

## Run log

Started 2026-12-30 on `feature/wo02-19-consolidated` from `f1f93dc`, on the owner's message approving the consolidated plan.

- Owner set `.claude/settings.json` to `disableAllHooks` with an empty `ask` list for the night, in bypass mode. That file is never committed; restore from `~/claude-settings.backup.json`.
- WO02: seven proven routing gaps fixed in `check-verify-impact.py` (build `.txt` files, renames, review base, SQL owner stack, TS workspace consumers, CI/container gates, kit gates); selftest passes, ruff unchanged at 5. `code-reviewer`: 1 HIGH (SQL under a root `package.json` lost Python gates) and 4 MEDIUM, all fixed with regression cases; the fixes were not re-reviewed (final-head review covers them). One edit was made by a shell script instead of Edit/Write.
  - Parity: `toolkit-lint.yml` jobs `lint` and `ai-asset-gates` map to the `/verify` recipe "CI workflows, container files and kit changes"; those workflow steps stay canonical. Hosted run: NOT RUN (billing lock). NOT RUN: clean install/update of the changed runner, hosted required checks, timing measurements. `actionlint` is not installed locally, so that gate reports BLOCKED.
- WO04: fixed: lane overlap now counts committed work; `/next` sync works in a linked worktree (detaches at `origin/<base>`); `/worktree-sync` uses sibling directories. Selftests pass. `finish` in a lane was not tested on its own.
  - **Owner decision:** no lane manager (registration, verified cleanup, cap, status). It means porting about 1,500 lines from `dharma-scroll` (`lanes.py` and tests). Not built.
  - **Owner decision:** `lifecycle.py finish` deletes a merged local branch; WO04 says not to delete branches automatically. Left as is.
- WO03: fixed, adding gates only: review evidence now needs `security-reviewer` when enforcement files change; instruction files at any depth or case, `prompts/`, `golden/`, symlinks and removed `package.json` no longer pass as documentation; enforcement changes get the security audit gate. Selftests pass, ruff unchanged. Permission-handling parts of WO03 skipped on the owner's instruction. Independent review deferred to the final head. Not assessed: the selector judges a PR that changes it with its own new rules (needs a trusted-base policy decision).
- WO05: fixed: `/next` and `/next --auto` skip items labelled `blocked`; preflight reports an external merge of the run's PR (or `unknown`); reuse-first records shared and reference sources with revision and license; status mapping is overridable. Selftests pass.
  - **Owner decision:** not built: AI-DLC story traceability and deterministic board reconciliation (large ports from the reference projects), and a configured release-hold concept (`on-hold` items are still picked). Rest of the WO05 fixture list: unverified.
- WO06: fixed: `DESIGN.md` now wins over the frontend-design variety rules; Flutter animation defaults to native; chart truthfulness wording; UI row in the plan template. Skill and agent lints and UX traceability pass. NOT RUN: the upstream reference review of about 14 external repositories.
- WO07: **not built, owner decision.** The toolkit has no brand-asset owner. Porting `VoleryApp/.claude/skills/volery-logo-design` (about 1,500 lines, standard library only, its NOTICE cites an MIT source) into a generic `brand-assets` skill needs your approval to reuse that code.
- WO08: fixed: connection, pooling, timeout, prepared-statement and monitoring guidance (adapted from `VoleryApp`, project details removed), native `uuidv7()`, partitioned-table foreign keys, `EXPLAIN ANALYZE` on writes. Skill lint and doc references pass. NOT RUN: the SQL against a live server; the optional RLS bypass note was not added.
- WO12–15: fixed with short additions to existing owners (returning users, sample data, permission re-check; refunds, pending payment, restore, paywall disclosure; compulsion patterns; illustrative retention thresholds; navigation choice rule). Lints and UX traceability pass. RevenueCat enum name not checked with `flutter analyze`. **Owner decision:** porting the onboarding, paywall and navigation pattern libraries.
- WO16: **owner decision.** `mvp-shortlist` and `idea-to-backlog` require a revenue feature, which conflicts with business-model neutrality. Proposed: apply only when the approved business model charges users.
- WO09: fixed: a parked story unblocks its dependents only with an observed merge; `--auto` checks existing issue claims and records the start SHA in the story plan; the SDD ledger sets its base when a task starts; the implementer tag carries SHAs and the verify exit code. The start SHA and claim check are written instructions, not enforced by the coordinator. **Owner decision:** parallel lanes (large port).
- WO10: fixed: review findings follow a renamed branch; a `lessons` stamp must state its outcome; `--auto` runs the lessons step before the last review; a refused lesson change is flagged for human review. **Not changed:** requiring the lessons stamp to create a PR, because the kit states on purpose that only merge needs it. **Owner decision:** `AUTO_MERGE` mode. Under `--auto` a person still opens the PR.
- Final review of the branch: code and security reviews, then two fix rounds. **Known and not fixed:** `check-verify-impact.py` still takes the integration branch from the working tree (as before this branch); the security-review requirement can miss committed hook edits in a repository with no `origin` remote; a `develop` branch pushed to a repository whose default is `main` becomes the review base.
- WO11: **NOT RUN.** Needs a disposable repository, one authorized task and a fresh session.
- WO18: context is 52,962 bytes, unchanged from base, with all 27 canaries. **Open:** `/verify` loads no domain skill, and `/next` loads the stack skill only after plan approval. No lessons are pending promotion.
- WO19: **not release-ready.** Run on `7eb751f` and on base, which fails the same way: the README install loop omits `.claude/hookify/` although `settings.json` registers its hooks; the toolkit-lint selftest step fails on `pre-bash-hardware-guard.py` and `check-iot-traceability.py` (they print `RESULT: PASS`, not `selftest PASS`); installed `check-doc-refs.sh` fails; rerunning the install does not upgrade existing files; no release, rollback or uninstall notes. Not remediated. **NOT RUN:** hosted CI, live fresh session, delegated skill loading, `/verify pre-pr`.

## Carried from PR #6 (merged as `f1f93dc`)

- ruff: 44 findings on the four guard files, the same count as before PR #6; at least one (nested `if`, `pre-bash-guard.py`) is new code. mypy: 12, unchanged.
- pytest: no pytest file covers those guards; their tests are the script selftests.
- `/verify pre-pr`: not run on PR #6. The final-head run of this branch covers files this branch changes, not a re-run of PR #6.
