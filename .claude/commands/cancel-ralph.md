---
description: Show an active Ralph loop and the one command the user types to cancel it.
---

# Cancel Ralph Loop

The loop file is under `.claude/`, which agents may not delete. Report the state, then give the user the cancel command: `! rm .claude/ralph-loop.local.md`.

```bash
ROOT="${CLAUDE_PROJECT_DIR}"   # substituted by Claude Code: the directory the Stop hook reads
[[ -n "$ROOT" ]] || ROOT=$(git rev-parse --show-toplevel)
RALPH_STATE_FILE="$ROOT/.claude/ralph-loop.local.md"

if [[ -f "$RALPH_STATE_FILE" ]]; then
  ITERATION=$(grep '^iteration:' "$RALPH_STATE_FILE" | sed 's/iteration: *//')
  echo "Active Ralph loop at iteration ${ITERATION:-?}."
  echo "   To cancel (type it yourself): ! rm .claude/ralph-loop.local.md"
else
  echo "ℹ️  No active Ralph loop found."
fi

echo "   This command does not cancel /next --auto. Use /next --auto --cancel for the outer coordinator."

# Surface progress + escalated items from the surviving state file
RALPH_PROGRESS_FILE="$ROOT/.claude/ralph-state.local.md"
if [[ -f "$RALPH_PROGRESS_FILE" ]]; then
  echo ""
  echo "📄 Progress preserved at .claude/ralph-state.local.md"
  echo "   (re-running /ralph-loop resumes from it; delete it for an unrelated task)"
  ESCALATED=$(awk '/^## Escalated to humans/{flag=1; next} /^## /{flag=0} flag && NF' "$RALPH_PROGRESS_FILE")
  if [[ -n "$ESCALATED" ]] && [[ "$ESCALATED" != "- (none)" ]]; then
    echo ""
    echo "⚠️  Items escalated to humans during this loop:"
    echo "$ESCALATED"
  fi
fi
```
