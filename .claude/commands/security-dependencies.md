---
description: "Dependency vulnerability scan and SBOM (CVE audit) for npm, pip, Maven, pub."
argument-hint: "[path]"
---

# Dependency Vulnerability Scanner

Scan project dependencies across multiple ecosystems to identify vulnerabilities, generate an SBOM, and provide risk-weighted prioritization.

## Arguments

$ARGUMENTS

## Instructions

### Step 1: Detect ecosystems (all directories) and run their scanners

Manifests are discovered recursively, so monorepos (`apps/`, `services/`) are covered. Every scanner records its OWN exit code to a log. Status per directory: **PASS** (scanner ran, exit 0), **FAIL** (scanner reported findings at or above the threshold), **BLOCKED** (scanner missing, crashed or not configured). A missing tool is never "no vulnerabilities". **NOT APPLICABLE** only when there is no manifest and no source file.

Run this as one block (shell variables do not survive between Bash calls):

```bash
SCAN_PATH="$ARGUMENTS"; [ -n "$SCAN_PATH" ] || SCAN_PATH="."   # $ARGUMENTS is substituted by Claude Code; $1 is not set
cd "$SCAN_PATH" || { echo "BLOCKED: $SCAN_PATH not found"; exit 2; }
scan_find() { find . \( -name node_modules -o -name .git -o -name .claude -o -name .venv -o -name venv -o -name target -o -name build -o -name dist -o -name .dart_tool -o -name .angular -o -name Pods -o -name .symlinks -o -name ephemeral \) -prune -o -type f \( "$@" \) -print; }
dirs_of() { scan_find "$@" | sed 's|/[^/]*$||' | sort -u; }
slug() { printf '%s' "$1" | tr './' '__'; }
NPM_DIRS=$(dirs_of -name package.json); PIP_DIRS=$(dirs_of -name pyproject.toml -o -name requirements.txt)
MAVEN_DIRS=$(dirs_of -name pom.xml);    PUB_DIRS=$(dirs_of -name pubspec.yaml)
oneline() { printf '%s' "$1" | tr '\n' ' '; }
printf 'npm: %s\npip: %s\nmaven: %s\npub: %s\n' "$(oneline "$NPM_DIRS")" "$(oneline "$PIP_DIRS")" "$(oneline "$MAVEN_DIRS")" "$(oneline "$PUB_DIRS")"
# A Flutter app's own android/ Gradle files are covered by its pubspec; any other Gradle build is not scanned
GRADLE=$(scan_find -name 'build.gradle*' | while IFS= read -r f; do case $f in (*/android/*) [ -f "${f%/android/*}/pubspec.yaml" ] && continue ;; esac; echo "$f"; done)
[ -z "$GRADLE" ] || echo "gradle: BLOCKED (no Gradle scanner in this command)"
if [ -z "$NPM_DIRS$PIP_DIRS$MAVEN_DIRS$PUB_DIRS" ]; then
  if [ -n "$(scan_find -name '*.ts' -o -name '*.js' -o -name '*.py' -o -name '*.java' -o -name '*.kt' -o -name '*.dart')" ]
  then echo "dependencies: BLOCKED (source files found but no manifest, so no scanner ran)"
  else echo "dependencies: NOT APPLICABLE"; fi
fi
# covered DIR LOCKFILE FILE REGEX: an ancestor holds LOCKFILE and declares a workspace in FILE
covered() { p=$1; while [ "$p" != . ]; do p=$(dirname "$p"); [ -f "$p/$2" ] && grep -qE "$4" "$p/$3" 2>/dev/null && return 0; done; return 1; }

# NestJS / Angular / React / Node; exit 1 = findings at --audit-level
printf '%s\n' "$NPM_DIRS" | while IFS= read -r d; do [ -n "$d" ] || continue; out=/tmp/npm-audit$(slug "$d")
  if ! command -v npm >/dev/null; then echo "npm $d: BLOCKED (npm not installed)"
  elif [ -f "$d/package-lock.json" ] || [ -f "$d/npm-shrinkwrap.json" ]; then (cd "$d" && npm audit --audit-level=high --json </dev/null >"$out.json" 2>"$out.err"); echo "NPM AUDIT $d EXIT:$? ($out.json)"
  elif covered "$d" package-lock.json package.json '"workspaces"'; then echo "npm $d: covered by the workspace root lock"
  else echo "npm $d: BLOCKED (no package-lock.json; npm audit cannot read pnpm or yarn locks)"; fi
done

# Python: exit 1 = known vulnerabilities; --strict fails on unauditable deps.
# Audit the LOCKED set. Bare `pip-audit` audits the interpreter it runs in (a uv tool venv, the global one), not this project.
printf '%s\n' "$PIP_DIRS" | while IFS= read -r d; do [ -n "$d" ] || continue; out=/tmp/pip-audit$(slug "$d")
  if [ -f "$d/uv.lock" ]; then
    if (cd "$d" && uv export --locked --all-packages --no-dev --no-hashes --no-emit-workspace -o "$out.req.txt" </dev/null >"$out.export.log" 2>&1); then
      uvx --from pip-audit==2.10.1 pip-audit -r "$out.req.txt" --no-deps --disable-pip --strict --format=json --desc </dev/null >"$out.json" 2>"$out.err"; echo "PIP-AUDIT $d EXIT:$? ($out.json)"
    else echo "pip $d: BLOCKED (uv export --locked failed: stale or missing lock, see $out.export.log)"; fi
  elif [ -f "$d/requirements.txt" ]; then   # only meaningful if every line is pinned (==)
    uvx --from pip-audit==2.10.1 pip-audit -r "$d/requirements.txt" --strict --format=json --desc </dev/null >"$out.json" 2>"$out.err"; echo "PIP-AUDIT $d EXIT:$? ($out.json)"
  elif covered "$d" uv.lock pyproject.toml '^\[tool\.uv\.workspace\]'; then echo "pip $d: covered by the workspace root lock"
  else echo "pip $d: BLOCKED (pyproject.toml without uv.lock: run uv lock first)"; fi
done

# Maven: non-zero = CVSS >= 7 found, or plugin/NVD failure (read the log)
printf '%s\n' "$MAVEN_DIRS" | while IFS= read -r d; do [ -n "$d" ] || continue; out=/tmp/mvn-dc$(slug "$d").log
  if covered "$d" pom.xml pom.xml '<module>'; then echo "maven $d: covered by the aggregator pom (confirm it lists this module)"
  elif ! command -v mvn >/dev/null; then echo "maven $d: BLOCKED (mvn not installed)"
  else (cd "$d" && mvn -q org.owasp:dependency-check-maven:check -DfailBuildOnCVSS=7 -Dformat=JSON </dev/null >"$out" 2>&1); echo "DEPCHECK $d EXIT:$? ($out)"; fi
done

# There is no `pub audit` subcommand: on Flutter 3.50.1 `flutter pub audit` and `dart pub audit` exit 64
# ("Could not find a subcommand"); 3.44.2 printed the help and exited 0, which read as a clean scan
# (historical; not re-run on 3.50). Pub reports advisories during `pub get`
# ("affected by advisory", dart.dev/tools/pub/security-advisories).
printf '%s\n' "$PUB_DIRS" | while IFS= read -r d; do [ -n "$d" ] || continue; out=/tmp/pub-get$(slug "$d").log
  if command -v flutter >/dev/null; then (cd "$d" && flutter pub get </dev/null >"$out" 2>&1); rc=$?
  elif command -v dart >/dev/null; then (cd "$d" && dart pub get </dev/null >"$out" 2>&1); rc=$?
  else echo "pub $d: BLOCKED (neither flutter nor dart installed)"; continue; fi
  if [ "$rc" -ne 0 ]; then echo "pub $d: BLOCKED (pub get exit $rc)"
  elif grep -qi 'advisor' "$out"; then echo "pub $d: FAIL (advisories)"; grep -i 'advisor' "$out"
  else echo "pub $d: PASS (no advisories reported by pub get)"; fi
done
```
Read findings from the JSON/log files named in the output (`jq '.vulnerabilities'` for npm, `jq '.dependencies'` for pip-audit, each module's `target/dependency-check-report.json`). For a non-zero exit with no findings in the output, the scanner itself failed: BLOCKED, with the stderr tail.

### Step 2: Check coverage

Every directory listed by Step 1 must have a PASS, FAIL, BLOCKED or "covered by" line. A listed directory without one is NOT RUN, never PASS.

### Step 3: Calculate priority scores

For each CVE found, calculate a priority score:

```
priority_score = (cvss * 0.4) + (exploitability_score * 2.0) + (fix_available ? 1.0 : 0.0)
```

Where:
- `cvss`: CVSS base score (0.0-10.0)
- `exploitability_score`: CVSS exploitability sub-score (default 2.0 if not available)
- `fix_available`: 1.0 if a patched version exists, 0.0 otherwise

Sort all findings by priority_score descending.

### Step 4: Generate CycloneDX SBOM summary

For each detected dependency, output the PURL (Package URL) format:

```
pkg:{ecosystem}/{package}@{version}
```

Examples:
- `pkg:npm/express@4.18.2`
- `pkg:pypi/fastapi@0.165.0`
- `pkg:maven/org.springframework.boot/spring-boot-starter@4.2.0`
- `pkg:pub/riverpod@3.0.0`

### Step 5: Produce final report

```
DEPENDENCY VULNERABILITY SCAN
==============================
Scanned: [path]
Ecosystems: [list of detected ecosystems]
Total vulnerabilities: [count]

IMMEDIATE ACTION REQUIRED (CVSS 9.0+):
  Priority | Package        | CVE           | CVSS | Fix Available | Fix Version
  -------- | -------------- | ------------- | ---- | ------------- | -----------
  [sorted by priority_score desc]

SHORT-TERM (CVSS 7.0-8.9):
  Priority | Package        | CVE           | CVSS | Fix Available | Fix Version
  -------- | -------------- | ------------- | ---- | ------------- | -----------
  [sorted by priority_score desc]

MONITOR (CVSS < 7.0):
  [count] lower-severity findings -- run with --all to see full list

SBOM SUMMARY (CycloneDX PURL format):
  [list of pkg:... PURLs for all dependencies]

NEXT STEPS:
  [ ] Update packages with available patches for CVSS 9+ immediately
  [ ] Review short-term findings in next sprint planning
  [ ] Run /security-hardening for comprehensive remediation
```

Use instead when: `/audit-security` — full audit (runs this as its dependency step); `/security-sast` — code-level findings.
