# Parallel wave (interactive `/next --wave N`)

Use it when the wave has 2 or more open, independent stories. One story, or stories that touch the same files, run as
a normal `/next`. `--auto` does not use this file: its coordinator stays one story at a time (`auto-loop.md`).

## 1. Declare scopes

After reading every open story in full, save `docs/plans/wave-<N>-scope.json`:

```json
{"19": {"files": ["services/catalog/"], "needs": []},
 "22": {"files": ["apps/web/"], "needs": [19]}}
```

`files`: every path the story writes, shared ones too (contracts, build files, lock files, shared packages).
A story that writes a hidden path (`.github/`, `.claude/`) stays out of this file and runs as a normal `/next`.
`needs`: stories whose output it uses. A missing entry can put two writers on one file: check against the code.

## 2. Order

```bash
python3 .claude/skills/next-issue/scripts/lanes.py plan docs/plans/wave-<N>-scope.json --done <merged numbers>
```

Do not regroup by hand: correct the scope and run it again. Each shared file then has one owner per group.

## 3. Run a group (at most 3)

1. Plan concurrently: one subagent per story, each writing only its own plan, then one `plan-challenger` per plan.
   Present the plans and grouping together; **wait for the user's approval**. Each later group needs its own.
2. Per story, create a lane and claim the story inside it:
   ```bash
   git worktree add --detach .claude/worktrees/<N>-<slug> origin/<base>
   (cd .claude/worktrees/<N>-<slug> && python3 .claude/scripts/lifecycle.py start <N> <slug>)
   python3 .claude/skills/next-issue/scripts/lanes.py register .claude/worktrees/<N>-<slug> --scope <its files>
   ```
   A refused claim drops the story. Run `setup-worktree.py` inside the lane, then one implementer subagent working
   only there (no `name`: see `subagent-driven-development`), returning `{"head", "commits", "files"}`.
   One-at-a-time resources go through `with-lock.py`.
3. Each story is verified, reviewed and opened as its own PR by **a session started inside its lane**
   (`claude` run from that folder; `EnterWorktree` from the main session is not enough), so reviews, findings and the PR gate use the same tree. After its last commit run
   `lanes.py check <lane> <handoff.json>` (without an accepted handoff the lane is never cleaned up), and once the PR
   is open run `lifecycle.py release <N>` there: the open PR marks the story in flight.
4. The user merges. Then run `/next --finish #N` from the main checkout for each merged PR, confirm its lane is gone
   (`lanes.py status`), and `plan` again with `--done` for the next group.
