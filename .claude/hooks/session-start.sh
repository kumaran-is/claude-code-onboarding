#!/usr/bin/env bash
# SessionStart (startup, resume, /clear, /compact): remind Claude to recover task state before new
# work (core-behaviors.md §9). Kept short on purpose: CLAUDE.md is loaded at launch and holds the
# full resume template and the stack → skill table, so this only points at them.
#
# Delivery: hookSpecificOutput.additionalContext (built with jq). The previous version printed a
# top-level {"additionalContext": ...}, a shape the hooks reference does not define.
# Test: bash .claude/hooks/session-start.sh --selftest
set -uo pipefail

CONTENT='SESSION RESUME (injected by hook): context may have been reset. Before any other action, run TaskList and, in a git repository, `python3 .claude/scripts/lifecycle.py preflight` (a saved `run` is resumed before new work); if tasks exist, present the "Session Resumed" summary from CLAUDE.md → Resuming Tasks and ask where to continue. Load the matching skill (CLAUDE.md → Skills, Agents and Commands) before writing code.'

if [ "${1:-}" = "--selftest" ]; then
  self="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/$(basename "${BASH_SOURCE[0]}")"
  bash -n "$self" || { echo "  FAIL does not parse"; exit 1; }
  echo "  ok   parses (bash -n)"
  tmp=$(mktemp -d); mkdir -p "$tmp/.claude"
  run() { echo '{"hook_event_name":"SessionStart","source":"compact"}' | CLAUDE_PROJECT_DIR="$tmp" "$BASH" "$self"; }
  out=$(run)
  if printf '%s' "$out" | jq -e '.hookSpecificOutput.hookEventName == "SessionStart" and (.hookSpecificOutput.additionalContext | contains("TaskList")) and (has("additionalContext") | not) and (has("systemMessage") | not)' >/dev/null 2>&1; then
    echo "  ok   positive: documented SessionStart shape, valid JSON, no notice without a failure"
  else
    echo "  FAIL output: $out"; echo "selftest FAIL"; exit 1
  fi
  echo rate_limit > "$tmp/.claude/api-error-pending.log"
  out=$(run); again=$(run); rm -rf "$tmp"
  if printf '%s' "$out" | jq -e '.systemMessage | contains("rate_limit")' >/dev/null 2>&1 && ! printf '%s' "$again" | grep -q systemMessage; then
    echo "  ok   positive: a pending API failure is shown once"; echo "selftest PASS"; exit 0
  fi
  echo "  FAIL notice: $out / $again"; echo "selftest FAIL"; exit 1
fi

cat > /dev/null 2>&1 || true
if command -v jq >/dev/null 2>&1; then
  notice=""
  pending="${CLAUDE_PROJECT_DIR:-.}/.claude/api-error-pending.log"
  if [ -f "$pending" ]; then
    etype=$(head -n 1 "$pending" | tr -cd 'a-z_' | head -c 40) # only the error class, never free text
    notice="An earlier turn ended on a Claude API error (${etype:-unknown}). Details: .claude/api-error-detected.log"
    rm -f "$pending"
  fi
  jq -n --arg c "$CONTENT" --arg n "$notice" '{hookSpecificOutput:{hookEventName:"SessionStart",additionalContext:$c}} + (if $n == "" then {} else {systemMessage:$n} end)'
else
  printf '%s\n' "$CONTENT" # SessionStart plain stdout is also added to context
fi
exit 0
