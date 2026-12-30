---
description: "Pick the next actionable work item from GitHub issues/project, local plans, session tasks, and in-flight branches. Use for /next, next issue, what should I work on, or start next issue. Supports --plan, --wave N, --build #N, --finish #N, --fix-loop, --auto."
argument-hint: "[--plan] [--wave N] [--build #N] [--finish #N] [--fix-loop] [--continue] [--auto] [#N]"
---

# /next

Load `.claude/skills/next-issue/SKILL.md` and follow it. Angular/React Playwright Test Agents (Planner/Generator/Healer) are conditional specialists in that skill (`browser-testing/reference/playwright-test-agents.md`); `/verify` still runs `playwright test`. Do not implement, branch, or edit files until the full issue or local plan has been read. Every interactive run synchronizes the integration branch, claims the issue and stops for plan approval, then goes through to an open PR without pausing (`references/plan-and-handoff.md`). The human reviews and approves the merge (under `--auto`, only a target branch that sets `auto_merge` merges a qualified PR without one); `/ship-check` is readiness (does not merge). `/create-pr` prints `gh pr create` and does not run it; the approved `/next` run then runs that command. During implement/review-fix run `python3 .claude/scripts/check-verify-impact.py --stage iteration` then the listed gates; on a frozen tree before PR run `--stage frozen` then `/verify pre-pr`. `--fix-loop` is opt-in after a failing `/verify`: qualify GO/NO-GO (`references/loop-and-qualify.md`), then the bounded in-session fix loop with a real shell `--verify-cmd` and max 5 iterations. Never chain the next issue outside a scope the user authorized with `--continue`. Seed and append `docs/plans/<N>-implementation-notes.md` (`references/implementation-notes.md`) for any choice a reviewer would question. `/brainstorm` is optional and never blocks an approved issue. Optional worktree isolation is not a gate; detect first with `python3 .claude/scripts/check-worktree-isolation.py --detect`. If `$ARGUMENTS` contains the exact token `--auto` (not `--autoresearch`), also load `references/auto-loop.md` and run `check-next-auto.py`; `--auto` is never implied. After a confirmed merge, reconcile blocked items and the board (`references/discovery.md`, "After a merge").

**Request:** $ARGUMENTS

Flutter/Dart implementation of an issue that changes `lib/` in a running app: after code edits, follow `.claude/skills/flutter-mobile/reference/dart-mcp-runtime.md` (DTD of this app, batched hot reload/restart, re-inspect). `/verify` remains the exit-code gate. Missing runtime session = NOT RUN. Do not enable Dart MCP `pub` / `launch_app` / Flutter Driver.

Angular/React HTML/CSS/browser-API work: load `modern-web-guidance`, retrieve via `tools/modern-web-guidance/bin/mwg` (1.0.3), adapt with `angular-spa` / `react-spa`, then closed-loop inspect + Playwright (`modern-web-guidance/reference/closed-loop-verification.md`). `/verify` remains the exit-code gate. HMR/build/screenshot ≠ proof. Maestro stays native Flutter.

## 1. Gate

```bash
python3 .claude/scripts/lifecycle.py preflight
python3 .claude/skills/next-issue/scripts/check-next-issue.py --selftest
python3 .claude/skills/next-issue/scripts/check-next-issue.py --scan-skill
```

All must exit 0. Act on the preflight report first (`references/plan-and-handoff.md` → Preflight), then collect candidates (`references/discovery.md`), rank with `--pick`, and continue the skill steps.

## 2. Not this command

- Binary feature health → `/status-check`
- Repo inventory → `/project-status`
- Session snapshot → `/checkpoint`
- Build+test → `/verify`
- Paired manual QA → `/test-partner`
