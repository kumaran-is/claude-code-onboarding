# Work Orders 00–19 (not 17): completion run

Branch `feature/wo00-19-completion` from `1887870`. One PR into `develop`, merged by the owner. `AUTO_MERGE` stays disabled.
Authorized by the owner's "Overnight Execution Authorization" message of 2026-12-30.
Builds on #7; its run log is `2026-12-30-overnight-work-orders-run.md`. Work #7 finished is not repeated.

## Items, in order

| # | WO | Gap left open | Delta | Proof |
|---|---|---|---|---|
| 1 | 04 | No lane registry or verified cleanup | `next-issue/scripts/lanes.py`: register, status, cleanup; no force, no branch delete | selftest |
| 2 | 05 | `on-hold` still picked; no post-merge unblock or board reconcile; no AI-DLC trace check | release-hold label; `reconcile-board.py`; trace check where AI-DLC is configured | selftests |
| 3 | 07 | No brand-asset owner | `brand-assets` skill adapted from the owner's VoleryApp skill, licence notice kept | its tests |
| 4 | 09 | Handoff and lane overlap are prose only | handoff fields checked against Git | selftest |
| 5 | 10 | No `AUTO_MERGE` mode; `--auto` cannot open a PR; no reviewed-file coverage | `merge_policy.py`, `lifecycle.py auto-merge`, review coverage, kit allows `--auto` PR with valid evidence | selftests with negative cases |
| 6 | 11 | NOT RUN | fresh headless session in a disposable repo: routing and skill loading only | transcript |
| 7 | 12, 13, 15 | Pattern libraries not ported | on-demand references under existing owners | skill lint |
| 8 | 16 | MVP agents require revenue | apply only when the approved business model charges users | agent lint |
| 9 | 18 | `/verify` loads no domain skill; `/next` loads it late | load at discovery and in `/verify` | context budget, fresh session |
| 10 | 19 | Not release-ready: install loop, two selftest strings, installed doc-ref check, no upgrade path, no release notes | fix each | disposable install and upgrade |
| 11 | — | `develop` ships `disableAllHooks: true` (#8) | restore `.claude/settings.json` to `091d959`, last commit | diff |

WO 01–03, 06, 08, 14 and 17: covered by #7 or earlier, or skipped.

## Verification

Affected selftests and lints per commit. One independent code and security review of the branch, one batched fix round,
re-review of fixed files. `/verify pre-pr` equivalents once on the final head. No GitHub Actions change, no live merge.

## Limits known before starting

The committed hooks are off for this session, so kit gates do not check this run's own steps.
Merge evidence is local and same-user: it is not equivalent to server-side checks.

## Run log

| Items | Result |
|---|---|
| 1–3, 5, 7–10 | Done and committed; affected selftests and lints pass |
| 4 | Done as handoff checking against Git (`lanes.py check`) |
| 6 (WO11) | **NOT RUN**: the harness denied the command that would have started a nested `claude` session; not retried. The install into a disposable repository was checked (hook paths, doc references, every `--selftest`) |
| 11 | **Not done.** Restoring `.claude/settings.json` would revert a commit merged on purpose (#8, "Temporarily disabling rules - debugging"), which `first-principles.md` says to ask about first. **Open decision for the owner** |

Reviews: code review (4 HIGH, 5 MEDIUM, 3 LOW) and security review (1 CRITICAL, 4 HIGH, 7 MEDIUM, 1 LOW), then two
security re-reviews. Final: PASS, no CRITICAL or HIGH open. Fixed in `cf6ebd5` and `76c714b`.

Open follow-ups, to close before any target branch sets `auto_merge`:

- MEDIUM `enforcement-kit.py`: computed `gh` commands (`$GH api`, `gh api $M`, brace expansion, `gh pr $V`) pass the
  unattended text check.
- MEDIUM `enforcement-kit.py`: combined short flags (`gh pr create -fHother`) count as a plain create.
- MEDIUM `merge_policy.py`: acronym names (`JWTService.java`, `CORSFilter.java`) and jwks, signup, ssrf, rate_limit
  and vendor paths are still ordinary.
- LOW `reconcile-blockers.py`: a blocker two lines below the declaration, or written `GH-2`, is dropped.
- LOW `check-verify-impact.py:158`, `check-worktree-isolation.py:145`: short `origin/<base>` can be shadowed by a tag.
- LOW `enforcement-kit.py`: `gh pr create --fill 2>&1` is refused unattended (fails safe).
- LOW, by design: the merge gate code runs from the candidate checkout; only `merge_policy.py` comes from the target.

Lessons: no user correction in this run. Recurring review findings became selftest controls (full ref names,
allow-lists instead of spelling matches, reviewer evidence bound to the reviewed tree).

Final-head local CI: two checks fail only because of #8's settings file (the AISEC installer check, and the settings
hash line of the AISEC matrix). Both pass with `.claude/settings.json` as of `091d959`. actionlint and the pinned
DESIGN.md gate on a clean install were NOT RUN. Hosted CI: NOT RUN.
