#!/usr/bin/env bash
# PreToolUse matcher mcp__.* — FAIL-CLOSED MCP allowlist and config-hash enforcement.
# SessionStart (session-mcp-governance.sh) remains advisory and is NOT this boundary.
# Register in settings.json PreToolUse matcher mcp__.* (Claude Code hook contract).
# Name + hash do not identify the executing process; see aisec-harness-controls.md residuals.
# Test: bash .claude/scripts/pre-mcp-failclosed.sh --selftest
set -uo pipefail
ROOT="${CLAUDE_PROJECT_DIR:-$(git rev-parse --show-toplevel 2>/dev/null || pwd)}"
MCP_JSON="$ROOT/.mcp.json"
ALLOWLIST="$ROOT/.claude/mcp-allowlist.txt"
HASHFILE="$ROOT/.claude/mcp-config.sha256"
GOV="$ROOT/.claude/hooks/session-mcp-governance.sh"

deny() { echo "BLOCKED: $1" >&2; exit 2; }

sha256_of() {
  if command -v sha256sum >/dev/null 2>&1; then jq -S -c . "$1" 2>/dev/null | sha256sum | awk '{print $1}'
  else jq -S -c . "$1" 2>/dev/null | shasum -a 256 | awk '{print $1}'; fi
}

server_from_tool() {
  local n="$1"
  case "$n" in
    mcp__*) n="${n#mcp__}"; printf '%s' "${n%%__*}" ;;
    *) printf '' ;;
  esac
}

run_pretooluse() {
  command -v jq >/dev/null 2>&1 || deny "jq not found: MCP policy UNAVAILABLE (fail-closed). Install jq."
  [ -f "$MCP_JSON" ] || deny "no .mcp.json: MCP policy UNAVAILABLE (fail-closed)."
  [ -f "$ALLOWLIST" ] || deny "no approved MCP allowlist ($ALLOWLIST). Human: bash .claude/hooks/session-mcp-governance.sh --approve"
  [ -f "$HASHFILE" ] || deny "no approved MCP config hash ($HASHFILE). Human: bash .claude/hooks/session-mcp-governance.sh --approve"
  input=$(cat)
  tool=$(printf '%s' "$input" | jq -r '.tool_name // empty' 2>/dev/null) || deny "malformed PreToolUse payload (fail-closed)."
  [ -n "$tool" ] || deny "missing tool_name in PreToolUse payload (fail-closed)."
  case "$tool" in
    mcp__*) ;;
    *) exit 0 ;;
  esac
  server=$(server_from_tool "$tool")
  [ -n "$server" ] || deny "cannot parse MCP server from tool_name '$tool'"
  if ! jq -e --arg s "$server" '.mcpServers | type == "object" and has($s)' "$MCP_JSON" >/dev/null 2>&1; then
    deny "MCP server '$server' is not in project .mcp.json mcpServers (name-only or user-scope identity denied). Trust is project config + allowlist + hash, not the tool name."
  fi
  if ! grep -Fxq -- "$server" "$ALLOWLIST"; then
    deny "MCP server '$server' is not on the approved allowlist. Human review, then session-mcp-governance.sh --approve"
  fi
  cur=$(sha256_of "$MCP_JSON")
  stored=$(tr -dc 'a-f0-9' < "$HASHFILE")
  [ -n "$cur" ] || deny "cannot hash .mcp.json (fail-closed)."
  [ "$cur" = "$stored" ] || deny ".mcp.json CHANGED since last approval (hash mismatch). Review, then session-mcp-governance.sh --approve"
  [ -f "$GOV" ] || deny "MCP hygiene script missing ($GOV) (fail-closed)."
  hyg=$("$BASH" "$GOV" --hygiene "$MCP_JSON") || deny "MCP hygiene UNAVAILABLE (fail-closed)."
  if printf '%s' "$hyg" | grep -q .; then
    deny "MCP hygiene findings (credential or unpinned package). Names only: $(printf '%s' "$hyg" | tr '\n' ';')"
  fi
  exit 0
}

selftest() {
  local self fail=0 tmp rc out err
  self="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/$(basename "${BASH_SOURCE[0]}")"
  if bash -n "$self" 2>/dev/null; then echo "  ok   parses (bash -n)"; else echo "  FAIL does not parse"; return 1; fi
  command -v jq >/dev/null 2>&1 || { echo "  FAIL jq required"; return 1; }
  [ -f "$GOV" ] || { echo "  FAIL session-mcp-governance.sh missing"; return 1; }
  tmp=$(mktemp -d) || return 1
  mkdir -p "$tmp/good/.claude/hooks"
  cp "$GOV" "$tmp/good/.claude/hooks/session-mcp-governance.sh"
  jq -n '{mcpServers:{docs:{command:"npx",args:["-y","docs-mcp@1.2.3"]}}}' > "$tmp/good/.mcp.json"
  CLAUDE_PROJECT_DIR="$tmp/good" "$BASH" "$tmp/good/.claude/hooks/session-mcp-governance.sh" --approve >/dev/null
  probe() {
    jq -n --arg t "$1" '{tool_name:$t,tool_input:{}}' | CLAUDE_PROJECT_DIR="$2" "$BASH" "$self" >"$tmp/out" 2>"$tmp/err"
    rc=$?; out=$(cat "$tmp/out"); err=$(cat "$tmp/err")
  }
  probe "mcp__docs__search" "$tmp/good"
  if [ "$rc" -eq 0 ]; then echo "  ok   positive: approved server + matching hash allowed"; else echo "  FAIL allow (rc=$rc err=$err)"; fail=1; fi
  probe "Bash" "$tmp/good"
  if [ "$rc" -eq 0 ]; then echo "  ok   non-MCP tool ignored"; else echo "  FAIL non-MCP (rc=$rc err=$err)"; fail=1; fi
  mkdir -p "$tmp/nogov/.claude"
  cp "$tmp/good/.mcp.json" "$tmp/nogov/.mcp.json"
  cp "$tmp/good/.claude/mcp-allowlist.txt" "$tmp/nogov/.claude/mcp-allowlist.txt"
  cp "$tmp/good/.claude/mcp-config.sha256" "$tmp/nogov/.claude/mcp-config.sha256"
  probe "mcp__docs__search" "$tmp/nogov"
  if [ "$rc" -eq 2 ] && printf '%s' "$err" | grep -q "hygiene script missing"; then echo "  ok   missing hygiene script fail-closed"; else echo "  FAIL missing gov (rc=$rc err=$err)"; fail=1; fi
  probe "mcp__evil__x" "$tmp/good"
  if [ "$rc" -eq 2 ] && printf '%s' "$err" | grep -q "not in project .mcp.json"; then echo "  ok   negative: name absent from project mcpServers denied"; else echo "  FAIL unapproved identity (rc=$rc err=$err)"; fail=1; fi
  printf '%s\n' shadow >> "$tmp/good/.claude/mcp-allowlist.txt"
  probe "mcp__shadow__x" "$tmp/good"
  if [ "$rc" -eq 2 ] && printf '%s' "$err" | grep -q "not in project .mcp.json"; then echo "  ok   collision: allowlisted name missing from project mcpServers denied"; else echo "  FAIL collision (rc=$rc err=$err)"; fail=1; fi
  jq '.mcpServers.extra = {command:"npx",args:["-y","extra@1.0.0"]}' "$tmp/good/.mcp.json" > "$tmp/good/m2" && mv "$tmp/good/m2" "$tmp/good/.mcp.json"
  printf '%s\n' "$(sha256_of "$tmp/good/.mcp.json")" > "$tmp/good/.claude/mcp-config.sha256"
  probe "mcp__extra__x" "$tmp/good"
  if [ "$rc" -eq 2 ] && printf '%s' "$err" | grep -q "not on the approved allowlist"; then echo "  ok   negative: project server missing from allowlist denied"; else echo "  FAIL allowlist (rc=$rc err=$err)"; fail=1; fi
  jq -n '{mcpServers:{docs:{command:"npx",args:["-y","docs-mcp@1.2.3"]}}}' > "$tmp/good/.mcp.json"
  CLAUDE_PROJECT_DIR="$tmp/good" "$BASH" "$tmp/good/.claude/hooks/session-mcp-governance.sh" --approve >/dev/null
  jq '.mcpServers.docs.args = ["-y","docs-mcp@9.9.9"]' "$tmp/good/.mcp.json" > "$tmp/good/m" && mv "$tmp/good/m" "$tmp/good/.mcp.json"
  probe "mcp__docs__search" "$tmp/good"
  if [ "$rc" -eq 2 ] && printf '%s' "$err" | grep -q "CHANGED since last approval"; then echo "  ok   mutation: hash drift denied"; else echo "  FAIL drift (rc=$rc err=$err)"; fail=1; fi
  mkdir -p "$tmp/empty/.claude"
  printf '%s' '{"mcpServers":{}}' > "$tmp/empty/.mcp.json"
  probe "mcp__docs__search" "$tmp/empty"
  if [ "$rc" -eq 2 ] && printf '%s' "$err" | grep -q "allowlist"; then echo "  ok   missing policy denied"; else echo "  FAIL missing policy (rc=$rc err=$err)"; fail=1; fi
  printf 'not json' | CLAUDE_PROJECT_DIR="$tmp/good" "$BASH" "$self" >"$tmp/out" 2>"$tmp/err"
  rc=$?; err=$(cat "$tmp/err")
  if [ "$rc" -eq 2 ]; then echo "  ok   malformed payload fail-closed"; else echo "  FAIL malformed (rc=$rc)"; fail=1; fi
  printf '%s\n' '{"tool_name":"mcp__docs__search"}' | PATH="/nonexistent" CLAUDE_PROJECT_DIR="$tmp/good" "$BASH" "$self" >"$tmp/out" 2>"$tmp/err"
  rc=$?; err=$(cat "$tmp/err")
  if [ "$rc" -eq 2 ] && printf '%s' "$err" | grep -q "jq not found"; then echo "  ok   missing jq fail-closed"; else echo "  FAIL jq-missing (rc=$rc err=$err)"; fail=1; fi
  mkdir -p "$tmp/badjson/.claude/hooks"
  cp "$GOV" "$tmp/badjson/.claude/hooks/session-mcp-governance.sh"
  printf 'not json' > "$tmp/badjson/.mcp.json"
  printf 'docs\n' > "$tmp/badjson/.claude/mcp-allowlist.txt"
  printf 'abc\n' > "$tmp/badjson/.claude/mcp-config.sha256"
  probe "mcp__docs__search" "$tmp/badjson"
  if [ "$rc" -eq 2 ]; then echo "  ok   malformed .mcp.json fail-closed"; else echo "  FAIL bad mcp json (rc=$rc err=$err)"; fail=1; fi
  rm -rf "$tmp"
  if [ "$fail" -eq 0 ]; then echo "selftest PASS"; else echo "selftest FAIL"; fi
  return "$fail"
}

if [ "${1:-}" = "--selftest" ]; then selftest; exit $?; fi
run_pretooluse
