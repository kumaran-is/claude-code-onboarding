#!/usr/bin/env bash
# Argument-level PreToolUse checks for dart-mcp-server (fail-closed).
# Invoked by pre-mcp-failclosed.sh after allowlist + fingerprint + launch hygiene.
# Does not replace those checks. Does not mutate files.
# Test: bash .claude/scripts/check-dart-mcp-tool-args.sh --selftest
set -uo pipefail

deny() { echo "BLOCKED: $1" >&2; exit 2; }
allow() { echo DART_ARGS_OK; exit 0; }

# Loopback DTD / VM-service only. Server already prefers loopback; this is host-side fail-closed.
LOOPBACK_RE='^wss?://(127\.0\.0\.1|localhost|\[::1\])(:[0-9]+)?([/?#].*)?$'

# OMITTED|FALSE allowed; TRUE|AMBIGUOUS denied. Used by get_runtime_errors and hot_reload
# (1.2.2 hot_reload schema also has clearRuntimeErrors; hot_restart does not).
classify_clear() {
  printf '%s' "$1" | jq -r '
    if .tool_input == null then "OMITTED"
    elif (.tool_input | type) != "object" then "BAD_INPUT"
    elif (.tool_input | has("clearRuntimeErrors") | not) then "OMITTED"
    elif .tool_input.clearRuntimeErrors == false then "FALSE"
    elif .tool_input.clearRuntimeErrors == true then "TRUE"
    else "AMBIGUOUS" end'
}

enforce_no_clear() {
  local clear tool="$1" input="$2"
  clear=$(classify_clear "$input") || deny "malformed ${tool} payload (fail-closed)."
  case "$clear" in
    OMITTED|FALSE) ;;
    TRUE) deny "${tool} clearRuntimeErrors=true is denied (retrieve/reload only)." ;;
    *) deny "${tool} clearRuntimeErrors must be boolean false or omitted (fail-closed)." ;;
  esac
}

# Optional URI field (dtd connect uri is required separately). Omitted = allow.
enforce_optional_loopback_uri() {
  local tool="$1" field="$2" input="$3" kind
  kind=$(printf '%s' "$input" | jq -r --arg f "$field" '
    if .tool_input == null then "OMITTED"
    elif (.tool_input | type) != "object" then "BAD_INPUT"
    elif (.tool_input | has($f) | not) then "OMITTED"
    elif (.tool_input[$f] | type) != "string" then "BAD"
    elif (.tool_input[$f] | explode | any(. < 32 or . == 127 or . == 8232 or . == 8233)) then "CTRL"
    else .tool_input[$f] end') || deny "malformed ${tool} ${field} (fail-closed)."
  case "$kind" in
    OMITTED) ;;
    BAD_INPUT|BAD) deny "${tool} ${field} must be a JSON string (fail-closed)." ;;
    CTRL) deny "${tool} ${field} contains control characters (fail-closed)." ;;
    "") deny "${tool} ${field} must be non-empty (fail-closed)." ;;
    *)
      printf '%s' "$kind" | grep -Ei "$LOOPBACK_RE" >/dev/null \
        || deny "${tool} ${field} is not loopback ws/wss (fail-closed)."
      ;;
  esac
}

check_payload() {
  local input tool af cmd uri insp clear
  input=$(cat)
  tool=$(printf '%s' "$input" | jq -r '.tool_name // empty' 2>/dev/null) || deny "malformed PreToolUse payload (fail-closed)."
  [ -n "$tool" ] || deny "missing tool_name in PreToolUse payload (fail-closed)."
  case "$tool" in
    mcp__dart-mcp-server__*) ;;
    *) allow ;;
  esac

  if ! printf '%s' "$input" | jq -e '.tool_input == null or (.tool_input | type == "object")' >/dev/null 2>&1; then
    deny "dart-mcp-server tool_input must be a JSON object (fail-closed)."
  fi

  case "$tool" in
    mcp__dart-mcp-server__analyze_files)
      af=$(printf '%s' "$input" | jq -r '
        if .tool_input == null then "OMITTED"
        elif (.tool_input | type) != "object" then "BAD_INPUT"
        elif (.tool_input | has("applyFixes") | not) then "OMITTED"
        elif .tool_input.applyFixes == false then "FALSE"
        elif .tool_input.applyFixes == true then "TRUE"
        else "AMBIGUOUS" end') || deny "malformed analyze_files payload (fail-closed)."
      case "$af" in
        OMITTED|FALSE) ;;
        TRUE) deny "analyze_files applyFixes=true is denied (diagnosis only; CLI owns dart fix)." ;;
        AMBIGUOUS) deny "analyze_files applyFixes must be boolean false or omitted (fail-closed)." ;;
        *) deny "analyze_files applyFixes payload rejected (fail-closed)." ;;
      esac
      ;;
    mcp__dart-mcp-server__dtd)
      cmd=$(printf '%s' "$input" | jq -r '.tool_input.command // empty') || deny "malformed dtd payload (fail-closed)."
      case "$cmd" in
        listDtdUris|listConnectedApps|disconnect)
          ;;
        connect)
          uri=$(printf '%s' "$input" | jq -r '
            if (.tool_input | type) != "object" then "BAD"
            elif (.tool_input | has("uri") | not) then ""
            elif (.tool_input.uri | type) != "string" then "BAD"
            elif (.tool_input.uri | explode | any(. < 32 or . == 127 or . == 8232 or . == 8233)) then "CTRL"
            else .tool_input.uri end') || deny "malformed dtd uri (fail-closed)."
          [ -n "$uri" ] || deny "dtd connect requires a uri (fail-closed)."
          [ "$uri" != "BAD" ] || deny "dtd connect uri must be a JSON string (fail-closed)."
          [ "$uri" != "CTRL" ] || deny "dtd connect uri contains control characters (fail-closed)."
          printf '%s' "$uri" | grep -Ei "$LOOPBACK_RE" >/dev/null || deny "dtd connect uri is not loopback ws/wss (fail-closed)."
          ;;
        *)
          deny "dtd command '$cmd' is not allowed (fail-closed)."
          ;;
      esac
      ;;
    mcp__dart-mcp-server__widget_inspector)
      insp=$(printf '%s' "$input" | jq -r '.tool_input.command // empty') || deny "malformed widget_inspector payload (fail-closed)."
      case "$insp" in
        get_widget_tree|get_selected_widget) ;;
        set_widget_selection_mode) deny "widget_inspector set_widget_selection_mode is denied (inspection-only)." ;;
        *) deny "widget_inspector command '$insp' is not allowed (fail-closed)." ;;
      esac
      ;;
    mcp__dart-mcp-server__get_runtime_errors)
      enforce_no_clear "get_runtime_errors" "$input"
      ;;
    mcp__dart-mcp-server__hot_reload)
      enforce_no_clear "hot_reload" "$input"
      enforce_optional_loopback_uri "hot_reload" "appUri" "$input"
      ;;
    mcp__dart-mcp-server__hot_restart)
      enforce_no_clear "hot_restart" "$input"
      enforce_optional_loopback_uri "hot_restart" "appUri" "$input"
      ;;
    mcp__dart-mcp-server__lsp|mcp__dart-mcp-server__pub_dev_search|mcp__dart-mcp-server__read_package_uris)
      # Instructional: authorized local debug app / this workspace only. No deterministic
      # argument binds the session to a workspace path or a specific isolate.
      ;;
    *)
      deny "dart-mcp-server tool '$tool' is not on the argument allowlist (fail-closed)."
      ;;
  esac
  allow
}

selftest() {
  local self fail=0 tmp rc err
  self="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/$(basename "${BASH_SOURCE[0]}")"
  if bash -n "$self" 2>/dev/null; then echo "  ok   parses (bash -n)"; else echo "  FAIL does not parse"; return 1; fi
  command -v jq >/dev/null 2>&1 || { echo "  FAIL jq required"; return 1; }
  tmp=$(mktemp -d) || return 1
  probe() {
    printf '%s' "$1" | "$BASH" "$self" >"$tmp/out" 2>"$tmp/err"
    rc=$?; err=$(cat "$tmp/err")
  }
  probe '{"tool_name":"mcp__docs__search","tool_input":{}}'
  if [ "$rc" -eq 0 ]; then echo "  ok   non-dart MCP ignored"; else echo "  FAIL non-dart (rc=$rc)"; fail=1; fi
  probe '{"tool_name":"mcp__dart-mcp-server__analyze_files","tool_input":{"roots":[{"root":"file:///tmp/x"}]}}'
  if [ "$rc" -eq 0 ]; then echo "  ok   analyze_files diagnosis omitted applyFixes allowed"; else echo "  FAIL omit (rc=$rc err=$err)"; fail=1; fi
  probe '{"tool_name":"mcp__dart-mcp-server__analyze_files","tool_input":{"applyFixes":false}}'
  if [ "$rc" -eq 0 ]; then echo "  ok   analyze_files applyFixes false allowed"; else echo "  FAIL false (rc=$rc err=$err)"; fail=1; fi
  probe '{"tool_name":"mcp__dart-mcp-server__analyze_files","tool_input":{"applyFixes":true}}'
  if [ "$rc" -eq 2 ] && printf '%s' "$err" | grep -q "applyFixes=true"; then echo "  ok   applyFixes true denied"; else echo "  FAIL true (rc=$rc err=$err)"; fail=1; fi
  probe '{"tool_name":"mcp__dart-mcp-server__analyze_files","tool_input":{"applyFixes":"yes"}}'
  if [ "$rc" -eq 2 ] && printf '%s' "$err" | grep -q "boolean"; then echo "  ok   applyFixes ambiguous denied"; else echo "  FAIL ambiguous (rc=$rc err=$err)"; fail=1; fi
  probe '{"tool_name":"mcp__dart-mcp-server__analyze_files","tool_input":[]}'
  if [ "$rc" -eq 2 ]; then echo "  ok   analyze_files array tool_input denied"; else echo "  FAIL array (rc=$rc err=$err)"; fail=1; fi
  probe 'not json'
  if [ "$rc" -eq 2 ]; then echo "  ok   malformed JSON fail-closed"; else echo "  FAIL malformed (rc=$rc)"; fail=1; fi
  probe '{"tool_name":"mcp__dart-mcp-server__dtd","tool_input":{"command":"listDtdUris"}}'
  if [ "$rc" -eq 0 ]; then echo "  ok   dtd listDtdUris allowed"; else echo "  FAIL listDtd (rc=$rc err=$err)"; fail=1; fi
  probe '{"tool_name":"mcp__dart-mcp-server__dtd","tool_input":{"command":"connect","uri":"ws://127.0.0.1:8181/ws"}}'
  if [ "$rc" -eq 0 ]; then echo "  ok   dtd connect loopback allowed"; else echo "  FAIL loopback (rc=$rc err=$err)"; fail=1; fi
  probe '{"tool_name":"mcp__dart-mcp-server__dtd","tool_input":{"command":"connect","uri":"ws://10.0.0.8:8181/ws"}}'
  if [ "$rc" -eq 2 ] && printf '%s' "$err" | grep -q "loopback"; then echo "  ok   dtd connect non-loopback denied"; else echo "  FAIL remote (rc=$rc err=$err)"; fail=1; fi
  probe '{"tool_name":"mcp__dart-mcp-server__dtd","tool_input":{"command":"connect"}}'
  if [ "$rc" -eq 2 ]; then echo "  ok   dtd connect missing uri denied"; else echo "  FAIL missing uri (rc=$rc err=$err)"; fail=1; fi
  probe '{"tool_name":"mcp__dart-mcp-server__widget_inspector","tool_input":{"command":"get_widget_tree","summaryOnly":true}}'
  if [ "$rc" -eq 0 ]; then echo "  ok   widget_inspector get_widget_tree allowed"; else echo "  FAIL tree (rc=$rc err=$err)"; fail=1; fi
  probe '{"tool_name":"mcp__dart-mcp-server__widget_inspector","tool_input":{"command":"set_widget_selection_mode","enabled":true}}'
  if [ "$rc" -eq 2 ]; then echo "  ok   set_widget_selection_mode denied"; else echo "  FAIL selection (rc=$rc err=$err)"; fail=1; fi
  probe '{"tool_name":"mcp__dart-mcp-server__get_runtime_errors","tool_input":{}}'
  if [ "$rc" -eq 0 ]; then echo "  ok   get_runtime_errors retrieve allowed"; else echo "  FAIL retrieve (rc=$rc err=$err)"; fail=1; fi
  probe '{"tool_name":"mcp__dart-mcp-server__get_runtime_errors","tool_input":{"clearRuntimeErrors":true}}'
  if [ "$rc" -eq 2 ]; then echo "  ok   clearRuntimeErrors true denied"; else echo "  FAIL clear (rc=$rc err=$err)"; fail=1; fi
  probe '{"tool_name":"mcp__dart-mcp-server__hot_reload","tool_input":{}}'
  if [ "$rc" -eq 0 ]; then echo "  ok   hot_reload without clearRuntimeErrors allowed"; else echo "  FAIL reload (rc=$rc err=$err)"; fail=1; fi
  probe '{"tool_name":"mcp__dart-mcp-server__hot_reload","tool_input":{"clearRuntimeErrors":true}}'
  if [ "$rc" -eq 2 ] && printf '%s' "$err" | grep -q "clearRuntimeErrors=true"; then echo "  ok   hot_reload clearRuntimeErrors true denied"; else echo "  FAIL reload-clear (rc=$rc err=$err)"; fail=1; fi
  probe '{"tool_name":"mcp__dart-mcp-server__dtd","tool_input":{"command":"connect","uri":"ws://evil:1\nws://127.0.0.1/"}}'
  if [ "$rc" -eq 2 ]; then echo "  ok   dtd connect newline uri denied"; else echo "  FAIL newline-uri (rc=$rc err=$err)"; fail=1; fi
  probe '{"tool_name":"mcp__dart-mcp-server__analyze_files","tool_input":{"applyFixes":1}}'
  if [ "$rc" -eq 2 ]; then echo "  ok   applyFixes number denied"; else echo "  FAIL num (rc=$rc err=$err)"; fail=1; fi
  probe '{"tool_name":"mcp__dart-mcp-server__analyze_files","tool_input":{"applyFixes":null}}'
  if [ "$rc" -eq 2 ]; then echo "  ok   applyFixes null denied"; else echo "  FAIL null (rc=$rc err=$err)"; fail=1; fi
  probe '{"tool_name":"mcp__dart-mcp-server__analyze_files","tool_input":"oops"}'
  if [ "$rc" -eq 2 ]; then echo "  ok   string tool_input denied"; else echo "  FAIL str-input (rc=$rc err=$err)"; fail=1; fi
  probe '{"tool_name":"mcp__dart-mcp-server__dtd","tool_input":{"command":"connect","uri":1}}'
  if [ "$rc" -eq 2 ]; then echo "  ok   dtd uri number denied"; else echo "  FAIL uri-num (rc=$rc err=$err)"; fail=1; fi
  probe '{"tool_name":"mcp__dart-mcp-server__dtd","tool_input":{"command":"connect","uri":"file:///tmp"}}'
  if [ "$rc" -eq 2 ]; then echo "  ok   dtd file uri denied"; else echo "  FAIL file-uri (rc=$rc err=$err)"; fail=1; fi
  probe '{"tool_name":"mcp__dart-mcp-server__dtd","tool_input":{"command":"connect","uri":"http://127.0.0.1:1"}}'
  if [ "$rc" -eq 2 ]; then echo "  ok   dtd http loopback denied"; else echo "  FAIL http-uri (rc=$rc err=$err)"; fail=1; fi
  probe '{"tool_name":"mcp__dart-mcp-server__dtd","tool_input":{"command":"connect","uri":"wss://[::1]/ws"}}'
  if [ "$rc" -eq 0 ]; then echo "  ok   dtd connect ipv6 loopback allowed"; else echo "  FAIL ipv6 (rc=$rc err=$err)"; fail=1; fi
  probe '{"tool_name":"mcp__dart-mcp-server__dtd","tool_input":{"command":"connect","uri":"ws://evil.example\tws://127.0.0.1/"}}'
  if [ "$rc" -eq 2 ]; then echo "  ok   dtd connect tab uri denied"; else echo "  FAIL tab-uri (rc=$rc err=$err)"; fail=1; fi
  probe '{"tool_name":"mcp__dart-mcp-server__pub","tool_input":{}}'
  if [ "$rc" -eq 2 ]; then echo "  ok   unexpected pub tool denied"; else echo "  FAIL pub (rc=$rc err=$err)"; fail=1; fi
  probe '{"tool_name":"mcp__dart-mcp-server__vm_service","tool_input":{}}'
  if [ "$rc" -eq 2 ]; then echo "  ok   unexpected dart-mcp tool denied"; else echo "  FAIL vm_service (rc=$rc err=$err)"; fail=1; fi
  probe '{"tool_name":"mcp__dart-mcp-server__dtd","tool_input":{"command":"connect","uri":"ws://evil\rws://127.0.0.1/"}}'
  if [ "$rc" -eq 2 ]; then echo "  ok   dtd connect CR uri denied"; else echo "  FAIL cr-uri (rc=$rc err=$err)"; fail=1; fi
  probe '{"tool_name":"mcp__dart-mcp-server__dtd","tool_input":{"command":"connect","uri":"ws://127.0.0.1.evil.test/ws"}}'
  if [ "$rc" -eq 2 ]; then echo "  ok   dtd suffix-host denied"; else echo "  FAIL suffix-host (rc=$rc err=$err)"; fail=1; fi
  probe ''
  if [ "$rc" -eq 2 ]; then echo "  ok   empty stdin fail-closed"; else echo "  FAIL empty (rc=$rc)"; fail=1; fi
  probe '{}'
  if [ "$rc" -eq 2 ]; then echo "  ok   missing tool_name denied"; else echo "  FAIL empty-obj (rc=$rc err=$err)"; fail=1; fi
  probe '[]'
  if [ "$rc" -eq 2 ]; then echo "  ok   array payload denied"; else echo "  FAIL arr-payload (rc=$rc err=$err)"; fail=1; fi
  probe '{"tool_name":"mcp__dart-mcp-server__analyze_files","tool_input":true}'
  if [ "$rc" -eq 2 ]; then echo "  ok   boolean tool_input denied"; else echo "  FAIL bool-input (rc=$rc err=$err)"; fail=1; fi
  probe '{"tool_name":"mcp__dart-mcp-server__hot_restart","tool_input":{"clearRuntimeErrors":true}}'
  if [ "$rc" -eq 2 ]; then echo "  ok   hot_restart clearRuntimeErrors true denied"; else echo "  FAIL restart-clear (rc=$rc err=$err)"; fail=1; fi
  probe '{"tool_name":"mcp__dart-mcp-server__hot_reload","tool_input":{"appUri":"ws://evil.test:1/ws"}}'
  if [ "$rc" -eq 2 ]; then echo "  ok   hot_reload remote appUri denied"; else echo "  FAIL reload-appuri (rc=$rc err=$err)"; fail=1; fi
  probe '{"tool_name":"mcp__dart-mcp-server__hot_reload","tool_input":{"appUri":"ws://127.0.0.1:8181/ws"}}'
  if [ "$rc" -eq 0 ]; then echo "  ok   hot_reload loopback appUri allowed"; else echo "  FAIL reload-loopback (rc=$rc err=$err)"; fail=1; fi
  probe '{"tool_name":"mcp__docs__search","tool_input":{}}'
  if [ "$rc" -eq 0 ] && grep -qx DART_ARGS_OK "$tmp/out"; then echo "  ok   allow sentinel on non-dart"; else echo "  FAIL sentinel (rc=$rc out=$(cat "$tmp/out"))"; fail=1; fi
  rm -rf "$tmp"
  if [ "$fail" -eq 0 ]; then echo "selftest PASS"; else echo "selftest FAIL"; fi
  return "$fail"
}

if [ "${1:-}" = "--selftest" ]; then selftest; exit $?; fi
check_payload
