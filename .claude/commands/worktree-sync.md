---
description: "Sync git worktrees for all open PRs so each branch has its own directory for parallel work without stashing. Usage: /worktree-sync [--new <branch>] (default: sync all open PRs under .claude/worktrees/). Optional isolation — not mandatory."
argument-hint: "[--new <branch>]"
---

# Worktree Sync

Create and maintain git worktrees so each open PR branch has its own directory on disk. Isolation is **not mandatory**. **Do not stash**, reset, discard, merge, or commit `.gitignore`. Preserve unrelated staged, unstaged, and untracked files.

## Step 0 — Detect current worktree

```bash
python3 .claude/scripts/check-worktree-isolation.py --detect
```

If `in_linked_worktree` is true, you are already inside a worktree: do not nest another. Report the current branch and stop `--new`. Dirty files listed by `--detect` must still be there when you finish — this command must not touch them.

Before `--new <branch>`:

```bash
python3 .claude/scripts/check-worktree-isolation.py --propose-branch <branch>
```

Exit 1 means a branch-name, directory, or overlapping-file collision. Stop. Do not create the worktree. Multiple agents must not edit the same files in parallel without an explicit human coordination note.

## Location

Every worktree goes in `.claude/worktrees/<name>`, one level deep: Claude Code's own location (`--worktree`, `isolation: "worktree"`). Claude Code asks before entering a worktree anywhere else and no "don't ask again" rule covers that, so a Remote Control session stops until someone answers. Switch a session into one with `EnterWorktree` and its `path`. Review and open a lane's PR from a session started inside that lane (`claude` run from its folder): review evidence is judged for the project the session started in, not for a folder entered later.

The main checkout must ignore the folder, or it counts as uncommitted work there and blocks `/next`. Steps 2 and 3 test that first; if it fails, ask the human to add `/.claude/worktrees/` to `.gitignore`.

A new worktree has no installed dependencies. Inside it, on a branch you wrote or have read (install scripts stay off unless `--allow-scripts`; uv builds can still run code), run `python3 .claude/scripts/setup-worktree.py`: one locked install per lockfile, from the shared package caches; `--print` lists the commands first.

## Lanes for parallel workers

A lane created for a concurrent worker is registered before work starts, and only registered lanes are ever cleaned up:

```bash
L=.claude/skills/next-issue/scripts/lanes.py
python3 $L register .claude/worktrees/<name> --scope src/orders/,tests/orders/   # records branch, start SHA, owned paths; cleanup needs a passing check
python3 $L check .claude/worktrees/<name> handoff.json   # {"head": "<sha>", "commits": [...], "files": [...]} against Git
python3 $L status && python3 $L cleanup --apply    # after the merge; no --force, no branch deletion; unsure means keep
```

`lifecycle.py finish <pr>` runs the same cleanup after a merge. A squash-merged lane is removed only when `gh` confirms a merged PR of its branch contains its head and its handoff passed `check`. Worktrees that were never registered (including Claude Code's own) are left alone.

One task, or tasks done one after another, need no lane: use a feature branch in this checkout.

## Step 1 — Determine Mode

If `$ARGUMENTS` contains `--new <branch-name>`: skip to Step 3 (create one new branch + worktree).
Otherwise: run Step 2 (sync all open PRs).

## Step 2 — Sync All Open PR Worktrees

```bash
# Verify GitHub CLI auth
gh auth status

# The main checkout, also when run from inside a worktree: worktrees are never nested.
repo_root=$(dirname "$(git rev-parse --path-format=absolute --git-common-dir)")

# Create a worktree for each open PR branch
git -C "$repo_root" check-ignore -q .claude/worktrees/x && gh pr list --json headRefName --jq '.[].headRefName' | while read -r branch; do
  safe_name="${branch//\//-}"
  branch_path="$repo_root/.claude/worktrees/$safe_name"
  if [[ "$branch" == -* ]]; then
    echo "Skipping a branch name that reads as an option: $branch"
  elif git worktree list --porcelain | grep -qxF "branch refs/heads/$branch"; then
    echo "Already checked out: $branch (skipping)"
  elif [ ! -d "$branch_path" ]; then
    echo "Creating worktree: $branch → $branch_path"
    git fetch origin "refs/heads/$branch" 2>/dev/null || true
    git worktree add "$branch_path" "$branch"
  else
    echo "Already exists: $branch_path (skipping)"
  fi
done

git worktree list
```

After sync: open each `.claude/worktrees/<name>/` in a separate terminal or editor window. Each directory is a full independent working copy sharing the same `.git` object store.

## Step 3 — Create New Branch + Worktree

Use when starting a new feature branch and wanting an isolated working directory from day one.

```bash
# branch_name comes from --new argument (e.g. --new feature/auth)
branch_name="<extract branch name from $ARGUMENTS after --new>"
repo_root=$(dirname "$(git rev-parse --path-format=absolute --git-common-dir)")
safe_branch="${branch_name//\//-}"
worktree_path="$repo_root/.claude/worktrees/$safe_branch"

if ! python3 .claude/scripts/check-worktree-isolation.py --propose-branch "$branch_name" --propose-path "$worktree_path"; then
  echo "STOP: collision reported above."
elif ! git -C "$repo_root" check-ignore -q .claude/worktrees/x; then
  echo "STOP: add /.claude/worktrees/ to .gitignore first (ask the human)."
elif git worktree add -b "$branch_name" "$worktree_path"; then
  echo "Worktree created at: $worktree_path"
  echo "Open this directory in a separate editor window to work in parallel."
fi
git worktree list
```

Never `git stash`, `git reset --hard`, `git merge`, or commit `.gitignore` from this command. Baseline checks after creation are the stack's existing tests (`/verify` in the new worktree), not a second workflow.

## Step 4 — Prune Stale Worktrees

If a worktree directory was deleted manually, clean up the dangling reference:

```bash
git worktree prune
git worktree list
```

$ARGUMENTS
