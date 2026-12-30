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
