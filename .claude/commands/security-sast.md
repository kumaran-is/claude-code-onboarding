---
description: "SAST scan: Semgrep, Bandit, ESLint security, dart analyze, SpotBugs; SARIF report."
argument-hint: "[path]"
---

# SAST Security Scan

Run static application security testing on the specified path.

## Scan Path

Scan `$ARGUMENTS` if provided, otherwise the current directory. Claude Code substitutes `$ARGUMENTS` textually; `${ARGUMENTS:-.}` is never substituted and always meant `.`.

Steps 1 and 2 are one Bash call (shell variables and functions do not survive between calls): put the Step 1 block first.

## Step 1: Language Detection

Detection is recursive and by source file, so monorepos (`apps/`, `services/`) are covered.

```bash
SCAN_PATH="$ARGUMENTS"; [ -n "$SCAN_PATH" ] || SCAN_PATH="."
scan_find() { find "$SCAN_PATH" -mindepth 1 \( -name node_modules -o -name .git -o -name .claude -o -name .venv -o -name venv -o -name target -o -name build -o -name dist -o -name .dart_tool -o -name .angular -o -name Pods -o -name .symlinks -o -name ephemeral \) -prune -o -type f \( "$@" \) -print; }
dirs_of() { scan_find "$@" | sed 's|/[^/]*$||' | sort -u; }
FOUND=0
[ -n "$(scan_find -name '*.java')" ] && { echo "Java/Spring detected"; FOUND=1; }
[ -n "$(scan_find -name '*.ts' -o -name '*.tsx' -o -name '*.js' -o -name '*.jsx')" ] && { echo "TypeScript/Node detected"; FOUND=1; }
[ -n "$(scan_find -name '*.py')" ] && { echo "Python detected"; FOUND=1; }
[ -n "$(scan_find -name '*.dart')" ] && { echo "Dart/Flutter detected"; FOUND=1; }
# stock Flutter runner files are not counted; hand-written native code is
[ -z "$(scan_find \( -name '*.kt' -o -name '*.swift' -o -name '*.go' -o -name '*.rs' \) ! -name MainActivity.kt ! -name AppDelegate.swift ! -name SceneDelegate.swift ! -name RunnerTests.swift ! -name MainFlutterWindow.swift ! -name GeneratedPluginRegistrant.swift)" ] || echo "BLOCKED: Kotlin/Swift/Go/Rust sources have no scanner in this command"
[ "$FOUND" = 1 ] || echo "SAST: no scanner ran (report BLOCKED if the path holds source code, else NOT APPLICABLE)"
```

## Step 2: Run Language-Specific Scanners

Each scanner writes to a log and reports its OWN exit code; never pipe a scanner into `grep`/`head` before reading it. Status per scanner: PASS (ran, exit 0) / FAIL (findings) / BLOCKED (tool, profile or config missing; crash) / NOT RUN (not configured, with the reason). Semgrep exits 0 even with findings unless `--error` is passed (checked on semgrep 1.186.0 with a planted finding: exit 0 without, 1 with). Bandit exits 1 on findings (checked).

```bash
# Java — SpotBugs needs a `spotbugs` profile in pom.xml; without it: BLOCKED, not clean
dirs_of -name pom.xml | while IFS= read -r d; do
  grep -q '<module>' "$d/../pom.xml" 2>/dev/null && continue   # built by its aggregator
  log=/tmp/sast-spotbugs$(printf '%s' "$d" | tr './' '__').log
  (cd "$d" && mvn -q verify -Pspotbugs -DskipTests </dev/null > "$log" 2>&1); echo "SPOTBUGS $d EXIT:$? ($log)"
done
semgrep scan --config=p/java --metrics=off --error --json-output=/tmp/sast-semgrep-java.json "$SCAN_PATH"; echo "SEMGREP JAVA EXIT:$?"
# TypeScript (NestJS, Angular, React, Node) — the project's own ESLint config; if it does not load
# eslint-plugin-security, report that check NOT RUN (do not add CLI plugin flags: flat config ignores them)
[ -n "$(scan_find -name 'eslint.config.*' -o -name '.eslintrc*')" ] || echo "ESLINT: NOT RUN (no ESLint config)"
dirs_of -name 'eslint.config.*' -o -name '.eslintrc*' | while IFS= read -r d; do
  log=/tmp/sast-eslint$(printf '%s' "$d" | tr './' '__').log
  (cd "$d" && npx eslint . </dev/null > "$log" 2>&1); echo "ESLINT $d EXIT:$? ($log)"
done
semgrep scan --config=p/typescript --metrics=off --error --json-output=/tmp/sast-semgrep-ts.json "$SCAN_PATH"; echo "SEMGREP TS EXIT:$?"
# Python — bandit exits 1 on findings at or above -ll (medium). Run it on the PROJECT's Python: an older interpreter
# cannot parse 3.14 syntax (PEP 758 `except A, B:`), lists the file under `errors` and still exits 0 (checked, bandit 1.9.4 on 3.13)
PYV=$(cat "$SCAN_PATH/.python-version" 2>/dev/null || echo 3.14)
uvx --python "$PYV" --from bandit==1.9.4 bandit -r "$SCAN_PATH" -ll -x "$SCAN_PATH/.venv" -f json -o /tmp/sast-bandit.json; echo "BANDIT EXIT:$?"
jq -e '.errors == []' /tmp/sast-bandit.json > /dev/null || { echo "bandit: BLOCKED (files not parsed)"; jq -r '.errors[] | "\(.filename): \(.reason)"' /tmp/sast-bandit.json; }
semgrep scan --config=p/python --metrics=off --error --json-output=/tmp/sast-semgrep-py.json "$SCAN_PATH"; echo "SEMGREP PY EXIT:$?"
# Dart / Flutter — analyzer findings (security rules come from the project's analysis_options.yaml)
dirs_of -name pubspec.yaml | while IFS= read -r d; do
  log=/tmp/sast-analyze$(printf '%s' "$d" | tr './' '__').log
  (cd "$d" && flutter analyze </dev/null > "$log" 2>&1); echo "ANALYZE $d EXIT:$? ($log)"
done
# Project rules, when .semgrep.yml exists
[ -f "$SCAN_PATH/.semgrep.yml" ] && { semgrep scan --config="$SCAN_PATH/.semgrep.yml" --metrics=off --error --json-output=/tmp/sast-semgrep-local.json "$SCAN_PATH"; echo "SEMGREP LOCAL EXIT:$?"; }
```
Run only the blocks for detected ecosystems. A missing scanner (`command -v semgrep bandit mvn` fails) is BLOCKED with "install X". Findings are read from the JSON/log files. Web-only XSS sinks: `/xss-scan`; dependency CVEs: `/security-dependencies`; the full audit with an approval Lock Document: `/audit-security`.

## Step 3: Risk Score Calculation

```
Risk Score = min(100, sum of:
  CRITICAL findings x 10
  HIGH findings x 7
  MEDIUM findings x 4
  LOW findings x 1
)
```

The score ranks trend only and never sets the verdict: any open CRITICAL = BLOCK; else any open HIGH, or any scanner BLOCKED or NOT RUN = NEEDS_REVIEW; else APPROVE.

## Step 4: Output

```
SAST SCAN RESULTS
=================
Path: [scanned path]
Languages: [detected languages]
Risk Score: [0-100]
Verdict: [APPROVE / NEEDS_REVIEW / BLOCK]

CRITICAL ([count]):
  - [file:line] [finding description] [CWE]

HIGH ([count]):
  - [file:line] [finding description] [CWE]

MEDIUM ([count]):
  - [file:line] [finding description] [CWE]

LOW ([count]):
  - [finding description]

NEXT STEPS:
  [ ] Fix all CRITICAL findings before merge
  [ ] Review HIGH findings — fix or document accepted risk
  [ ] Run /security-hardening for comprehensive remediation
```

Use instead when: `/audit-security` — the full audit with a score and the Lock Document; `/xss-scan` — web XSS sinks with secure alternatives.

$ARGUMENTS
