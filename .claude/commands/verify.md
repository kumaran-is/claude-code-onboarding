---
description: "Build and test every detected stack with real exit codes: quick, full, pre-commit, pre-pr."
argument-hint: "[quick|full|pre-commit|pre-pr]"
---

# /verify — Binary Build + Test Verification

Runs the fastest **safe** verification for stacks the diff can reach. Returns binary PASS/FAIL with counts. Unknown impact → broader (all present stacks). `/verify quick` is never evidence for `/create-pr` or `/ship-check`.

## Impact selection (run first)

Never skip a gate the diff can reach. Print each skip with its reason.

```bash
# implement / review-fix loops — cheapest safe set for the current diff
python3 .claude/scripts/check-verify-impact.py --stage iteration
# source tree frozen (version, changelog, PR body done) before /ship-check or /create-pr
python3 .claude/scripts/check-verify-impact.py --stage frozen
```

Read the JSON. `/verify quick` runs `cheap_gates` only. `/verify full` and `/verify pre-pr` run `gates` (cheap + tests + Maestro/security of the stage). Never execute a generic `flutter test` at repo root when `flutter_packages` is non-empty — run per package. `selection=FULL` (unclassified files) → every **present** stack, same commands as today (`gates` is populated). `scope=docs` or `scope=toolkit` → run **only** the listed `gates`: every stack, design-system, AI-asset and parity block below is NOT APPLICABLE. `components` lists the affected Node, Python and Maven package folders, dependents included, only when the manifests account for all of them: run that stack's recipe in those folders (Maven from the reactor root: `./mvnw test -pl <paths> -am`). Empty, or nothing listed for a reached stack → run the whole stack. At `--stage frozen` it stays empty unless the project has set `"component_scoping": true` (committed on the integration branch): set it only when packages import each other solely through declared dependencies. A project places file types the selector cannot in `.claude/lifecycle.json` (`"impact_paths": {"proto/**": ["java"]}`, committed on the integration branch). Shared `path:` / OpenAPI consumers are already fanned out. Preserve a VALID `review_state.py` stamp only when `stamp check` still prints VALID (fingerprint unchanged); otherwise re-run. `python3 .claude/scripts/check-verify-impact.py --selftest` is the positive/negative/mutation control.

| Caller | Stage | What runs |
|---|---|---|
| `/verify` / `/verify quick` | `iteration` | Compile + lint of **reached** stacks. No tests. Not PR evidence. |
| `/verify full` during implement or review-fix | `iteration` | Compile + lint + tests of reached stacks (and path-dep consumers). |
| `/verify pre-commit` | `iteration` | Quick of reached stacks + staged TODO/FIXME scan. Not PR evidence. |
| `/verify pre-pr`, `/ship-check`, `/create-pr` | `frozen` | Mandatory full + security of reached stacks on a **frozen** tree. Unknown → all present stacks. |

## `full` and `pre-pr`: one command runs the gates

```bash
python3 .claude/scripts/review_state.py run --mode pre-pr   # or --mode full; --force re-runs a reused result
```

It selects the gates by impact, runs them (cheap ones first, stopping at the first failure), prints one line per gate with its log, and records the `verify` stamp from their exit codes only when every one PASSED. Report its lines: do not run the recipes below by hand for these modes, and do not run a second time for `/ship-check`, `/create-pr` or an AI-DLC build-and-test stage. A gate it reports BLOCKED (missing tool or lockfile, no recipe) is fixed in the project, never stamped by hand. The recipes below are what it runs, and what `quick` and `pre-commit` use.

## Order, concurrency and reuse

1. **Fail fast.** Run `cheap_gates` first. If one FAILs, stop: report it and list every later gate as `NOT RUN`.
2. **Independent stacks run concurrently** (one background Bash call per stack, each with its own log and exit code). The recipes below show `/tmp/<name>` logs: when runs can overlap (another stack or worktree), take `LOGS=$(mktemp -d)` and write there instead, or one run reads another's results. Inside a stack use the project's own parallel test setting (for example `pytest -n auto` where `pytest-xdist` is installed).
3. **One-at-a-time resources take a lock** shared by every worktree: `python3 .claude/scripts/with-lock.py <devices|database|port-NNNN> -- <command>`. Use it for devices and emulators, a shared local database or Compose stack, and fixed ports.
4. **Nx workspaces** (the selector lists `nx affected`): run `env -u NX_HEAD npx --no-install nx affected -t <the lint, test and build targets the projects define> --base=origin/<integration branch>` in addition to the other gates. Never add `--head`: Nx then ignores uncommitted and untracked work.
5. **Reuse.** A VALID `pre-pr` stamp on the current tree needs no re-run. A project may list Markdown folders that cannot affect a check in `.claude/lifecycle.json` (`"non_impacting": ["docs/notes/**/*.md"]`); only the copy committed on the integration branch counts.

## Modes

| Mode | Runs |
|---|---|
| `/verify` (default: quick) | Compile + lint of reached stacks. No test execution. Fastest feedback. Never substitutes for full/pre-pr. |
| `/verify full` | Compile + lint + tests of reached stacks + parity checks (env, l10n, deprecations, Alembic). On a frozen tree, use `pre-pr` instead. |
| `/verify pre-commit` | Quick verify + check for TODO/FIXME/console.log in staged files. |
| `/verify pre-pr` | Frozen-tree full verify + security scan + coverage check. Required before `/create-pr` / `/ship-check`. |

## Test-log summary

After every **test** command (not compile/lint), keep the full log and the runner's own exit code, then print a compact summary. Do not pipe the runner into the summarizer (`cmd | summarize-test-log.py` makes `$?` the summarizer's status). Do not delete the log.

```bash
cmd > /tmp/test.log 2>&1; rc=$?; echo "TEST EXIT:$rc"
python3 .claude/scripts/summarize-test-log.py --log /tmp/test.log --exit-code "$rc" --framework <pytest|surefire|flutter|vitest|jest|playwright>
```

The script prints one `TEST SUMMARY | framework=… | status=PASS|FAIL|UNKNOWN | passed=… failed=… errors=… skipped=… executed=… | exit=… | log=… | reason=…` line, then named failures (capped) or an unparsed tail. **UNKNOWN, never PASS** — unparseable, truncated, or malformed output cannot fill the Tests column as PASS even when `TEST EXIT` is 0 (the stack is FAIL: executed count was not proven). Pass `--junit` / `--json` when the runner wrote a report; those artifacts win over stdout regex. The summarizer always exits 0 on a written report (including FAIL/UNKNOWN) and 2 on usage errors; it is not the gate. `python3 .claude/scripts/summarize-test-log.py --selftest` is the positive/negative control.

## Stack Detection + Commands

**Iteration:** run the stacks `check-verify-impact.py` listed (file presence is the FULL fallback when impact is unknown). **Frozen / pre-pr:** reached stacks, or all present stacks when `selection=FULL`. When a stack's gate FAILs or is BLOCKED, load that stack's skill (`.claude/SKILLS_GUIDE.md` "Routing") before diagnosing it; a passing run loads none. Commands below are the per-stack recipes — do not run a recipe for a stack the selector skipped unless selection is FULL.

### Spring Boot (`pom.xml` with spring-boot)
```bash
# quick
./mvnw compile -q > /tmp/mvn-compile.log 2>&1; echo "COMPILE EXIT:$?"; tail -10 /tmp/mvn-compile.log

# full
./mvnw test -q > /tmp/mvn-test.log 2>&1; rc=$?; echo "TEST EXIT:$rc"
python3 .claude/scripts/summarize-test-log.py --log /tmp/mvn-test.log --exit-code "$rc" --framework surefire --junit target/surefire-reports

# pre-pr additions (needs the OWASP dependency-check plugin configured in pom.xml; otherwise BLOCKED)
./mvnw dependency-check:check -DfailBuildOnCVSS=7 -q > /tmp/mvn-dc.log 2>&1; echo "DEPCHECK EXIT:$?"; grep -E "(CRITICAL|HIGH)" /tmp/mvn-dc.log
```

### Python (`pyproject.toml` or `requirements.txt`)

Each command's OWN exit code is captured (`cmd | tail; echo $?` reports `tail`'s status: `false | tail; echo $?` prints 0).

Toolchain = the project's own: the interpreter from `.python-version` / `requires-python` and the versions in `uv.lock`. Check the lock and sync with `--locked` FIRST, then run every tool with `uv run --no-sync`. A plain `uv run` re-locks and re-syncs silently, so a drifted `pyproject.toml` passes; in a project with no `.venv` it also creates one and may download a Python. A project without `uv.lock` (bare `requirements.txt`) is **BLOCKED** for this block: say so rather than running tools from whatever is on `PATH`.

```bash
# toolchain (every mode): record what ran, fail on a stale lock before anything can re-lock it
uv --version; uv lock --check > /tmp/lock.log 2>&1; echo "LOCK EXIT:$?"; tail -3 /tmp/lock.log   # 1 = pyproject and uv.lock disagree
uv sync --locked > /tmp/sync.log 2>&1; echo "SYNC EXIT:$?"; tail -3 /tmp/sync.log
uv run --no-sync python -VV; echo "PYTHON EXIT:$?"

# quick
uv run --no-sync ruff check . > /tmp/ruff.log 2>&1; echo "RUFF EXIT:$?"; tail -10 /tmp/ruff.log
uv run --no-sync ruff format --check . > /tmp/fmt.log 2>&1; echo "FORMAT EXIT:$?"; tail -5 /tmp/fmt.log
uv run --no-sync mypy > /tmp/mypy.log 2>&1; echo "MYPY EXIT:$?"; tail -10 /tmp/mypy.log   # targets from [tool.mypy] files; exit 2 "Missing target" = BLOCKED (configure it)

# full
uv run --no-sync pytest -q --junitxml=/tmp/junit.xml > /tmp/pytest.log 2>&1; rc=$?; echo "PYTEST EXIT:$rc"   # exit 5 (no tests collected) = FAIL
python3 .claude/scripts/summarize-test-log.py --log /tmp/pytest.log --exit-code "$rc" --framework pytest --junit /tmp/junit.xml
uv run --no-sync python -c "import sys, xml.etree.ElementTree as E; s=[x for x in E.parse(sys.argv[1]).iter('testsuite')]; n=sum(int(x.get('tests',0))-int(x.get('skipped',0)) for x in s); print('EXECUTED', n); sys.exit(0 if n else 1)" /tmp/junit.xml; echo "EXECUTED EXIT:$?"   # all-skipped exits 0 in pytest

# pre-pr additions
uv export --locked --no-dev --no-hashes --no-emit-project -o /tmp/req.audit.txt > /tmp/export.log 2>&1; echo "EXPORT EXIT:$?"
uv run --no-sync pip-audit -r /tmp/req.audit.txt --no-deps --disable-pip > /tmp/audit.log 2>&1; echo "AUDIT EXIT:$?"; tail -15 /tmp/audit.log
# migrations, when the project has Alembic: the round-trip gate in skills/python-dev/reference/alembic-migration-safety.md section 7, then drift
uv run --no-sync alembic check > /tmp/alembic-check.log 2>&1; echo "ALEMBIC CHECK EXIT:$?"; tail -3 /tmp/alembic-check.log   # non-zero = models changed without a revision
```

`pip-audit` has no severity column: gate on its exit code (0 = PASS, 1 = findings = FAIL unless every ID is listed with `--ignore-vuln <ID>` and a reason, 2 = tool/usage error = BLOCKED). It audits the exported lock, not the interpreter it runs in. `pip audit` is not a command. A tool missing from the dev group (`Failed to spawn: mypy`) is BLOCKED, not PASS. Security lint is ruff's `S` rules in `ruff check`; Bandit/Semgrep live in `/security-sast`. Details: `skills/deployment-ci-cd/reference/python-ci-supply-chain.md`.

Proven on 2026-11-23 with uv 0.13.9 and Python 3.14.10 on a `/scaffold-python-api` project (FastAPI 0.165.0, SQLAlchemy 2.1.9, PostgreSQL 18.7): clean → every line exit 0 (22 tests executed); `pyproject.toml` edited without `uv lock` → LOCK and SYNC exit 1 (a plain `uv run` would have re-locked it); a `str` passed to an `int` ORM column → MYPY exit 1; `print()` + an unused import → RUFF exit 1; an unformatted file → FORMAT exit 1; an auth bypass, a widened JWT algorithm list, a dropped owner filter, a 422 that echoes input → PYTEST exit 1; a model column with no revision → ALEMBIC CHECK exit 255.

### Node.js — NestJS, TypeScript Node services and MCP servers (`package.json` with `@nestjs/core`, `@modelcontextprotocol/*`, or a `tsconfig.json`)

Type-check, lint, unit, build, MCP server probe and `npm audit` per package root; one `PASS` / `FAIL` / `BLOCKED` / `NOT RUN` line per check from its own exit code.

**Required:** Read `.claude/skills/verification-before-completion/reference/verify-node-gate.md` and run its bash block verbatim with `MODE=quick|full|pre-pr`. A gate that was not read and run is `NOT RUN`, never PASS.

### Web apps — Angular (`angular.json`) and React (`package.json` with `react` + `vite` / `react-scripts` / `next`)

Angular and React app roots (nested included): type-check, lint, UI mode, unit, build, Playwright E2E and `npm audit`; one line per check from its own exit code.

**Required:** Read `.claude/skills/verification-before-completion/reference/verify-web-gate.md` and run its bash block verbatim with `MODE=quick|full|pre-pr`. A gate that was not read and run is `NOT RUN`, never PASS.

Closed-loop browser inspection (Modern Web Guidance retrieve → DOM/a11y/console inspect → Playwright) lives in `.claude/skills/modern-web-guidance/reference/closed-loop-verification.md`. This command stays the exit-code gate. Do not treat HMR, a green build, or a screenshot as `/verify` PASS.

### Flutter (`pubspec.yaml` with flutter: — nested packages included)

Capture each command's OWN exit code (a pipe into `tail` reports `tail`'s status, not the tool's). Do **not** run only at the repo root: `check-verify-impact.py` lists every reached package (path-dep consumers included). Mixing package roots in one `flutter test` fabricates failures.

```bash
MODE="${MODE:-quick}" bash <<'FLUTTER_GATE'
# Flutter gate, one run per package (nested included). MODE=quick|full|pre-pr. Runs under bash: zsh does not
# word-split an unquoted list, and a package path such as apps/mobile must not become part of a log file name.
set -u
TOP=$(pwd); LOGS=$(mktemp -d); FL_FAIL=0; FL_BLOCKED=0; FL_RAN=0
STAGE=iteration; [ "$MODE" = pre-pr ] && STAGE=frozen
IMPACT=$(python3 "$TOP/.claude/scripts/check-verify-impact.py" --stage "$STAGE") || { echo "FLUTTER VERDICT: BLOCKED (check-verify-impact.py failed)"; exit 1; }
jq_py() { printf '%s' "$IMPACT" | python3 -c "import json,sys; d=json.load(sys.stdin); ${1}"; }
PACKAGES=$(jq_py 'print("\n".join(d.get("flutter_packages") or []))')
SCOPE=$(jq_py 'print(d.get("scope") or "app")')
if [ -z "$PACKAGES" ] && [ "$SCOPE" = app ]; then # fallback (never for docs or toolkit changes): every Flutter pubspec
  PACKAGES=$(find . -maxdepth 4 \( -name .dart_tool -o -name build -o -name .git -o -name node_modules \) -prune -o -name pubspec.yaml -print \
    | while IFS= read -r p; do grep -q 'sdk: flutter' "$p" && dirname "$p"; done)
fi
MAESTRO_REQUIRED=$(jq_py 'print(1 if (d.get("maestro") or {}).get("required") else 0)')
MAESTRO_FLOWS=$(jq_py 'print("\n".join((d.get("maestro") or {}).get("flows") or []))')
MW_REQUIRED=$(jq_py 'print(1 if (d.get("mobilewright") or {}).get("required") else 0)')
MW_ROOTS=$(jq_py 'print("\n".join((d.get("mobilewright") or {}).get("roots") or []))')
step() { # pkg label log cmd... -> the command's OWN exit code
  local pkg="${1}" label="${2}" log="${3}" rc; shift 3
  (cd "$pkg" && "$@") > "$log" 2>&1; rc=$?
  echo "$label EXIT ($pkg):$rc"; FL_RAN=$((FL_RAN + 1))
  [ "$rc" -eq 0 ] || { tail -5 "$log"; FL_FAIL=1; }
  return "$rc"
}
[ -n "$PACKAGES" ] || echo "FLUTTER: NOT APPLICABLE (no Flutter package found)"
while IFS= read -r pkg <&3; do
  [ -n "$pkg" ] || continue
  safe=${pkg//\//_}
  grep -q 'build_runner:' "$pkg/pubspec.yaml" && step "$pkg" CODEGEN "$LOGS/codegen-$safe.log" dart run build_runner build
  step "$pkg" FORMAT "$LOGS/fmt-$safe.log" dart format --output=none --set-exit-if-changed .
  step "$pkg" ANALYZE "$LOGS/analyze-$safe.log" flutter analyze --no-pub
  # Dart MCP analyze_files is for the agent loop only. It does not replace this exit code.
  # Unavailable DTD / hot_reload is NOT RUN for runtime, never a PASS of this gate.
  [ "$MODE" = quick ] && continue
  step "$pkg" TEST "$LOGS/test-$safe.log" flutter test; rc=$?
  sum=$(python3 "$TOP/.claude/scripts/summarize-test-log.py" --log "$LOGS/test-$safe.log" --exit-code "$rc" --framework flutter)
  printf '%s\n' "$sum"
  case "$sum" in # exit 0 is not a pass unless the summary proves that tests executed
    *"executed=0 "*) echo "TEST ($pkg): FAIL (zero tests executed)"; FL_FAIL=1 ;;
    *"status=PASS"*) ;;
    *) echo "TEST ($pkg): FAIL (summary is not PASS)"; FL_FAIL=1 ;;
  esac
done 3<<EOF_PKGS
$PACKAGES
EOF_PKGS

# Maestro: explicit executable step when the impact JSON requires it. Playwright is never a Flutter Android/iOS substitute.
if [ "$MODE" = quick ]; then echo "MAESTRO: NOT RUN (quick mode; not a pass)"
elif [ "$MAESTRO_REQUIRED" != 1 ]; then echo "MAESTRO: NOT RUN (impact JSON: not required for this change; not a pass)"
elif [ -z "$MAESTRO_FLOWS" ]; then echo "MAESTRO: BLOCKED (required by the impact JSON but no flows are configured)"; FL_BLOCKED=1
elif ! command -v maestro >/dev/null 2>&1; then echo "MAESTRO: BLOCKED (maestro CLI not on PATH; a device/emulator is also required)"; FL_BLOCKED=1
else
  while IFS= read -r flow <&3; do
    [ -n "$flow" ] || continue
    python3 "$TOP/.claude/scripts/with-lock.py" devices -- maestro test "$flow" > "$LOGS/maestro.log" 2>&1; rc=$?; echo "MAESTRO EXIT ($flow):$rc"
    [ "$rc" -eq 0 ] || { tail -15 "$LOGS/maestro.log"; FL_FAIL=1; }
  done 3<<EOF_FLOWS
$MAESTRO_FLOWS
EOF_FLOWS
fi
# Mobilewright Test: only when the app selected the capability. Never a Maestro substitute and never browser Playwright.
if [ "$MODE" = quick ]; then echo "MOBILEWRIGHT: NOT RUN (quick mode; not a pass)"
elif [ "$MW_REQUIRED" != 1 ]; then echo "MOBILEWRIGHT: NOT RUN (impact JSON: capability not selected; not a pass)"
elif [ -z "$MW_ROOTS" ]; then echo "MOBILEWRIGHT: BLOCKED (required by the impact JSON but no <app>/mobilewright/ tree)"; FL_BLOCKED=1
else
  while IFS= read -r mwroot <&3; do
    [ -n "$mwroot" ] || continue
    if [ ! -d "$mwroot/node_modules" ]; then echo "MOBILEWRIGHT: BLOCKED ($mwroot: run npm ci --ignore-scripts)"; FL_BLOCKED=1; continue; fi
    # with-lock runs from the repository root, so npm is pointed at the package
    DO_NOT_TRACK=1 MOBILEWRIGHT_DISABLE_TELEMETRY=1 python3 "$TOP/.claude/scripts/with-lock.py" devices -- npm --prefix "$mwroot" test > "$LOGS/mobilewright.log" 2>&1; rc=$?
    echo "MOBILEWRIGHT EXIT ($mwroot):$rc"
    [ "$rc" -eq 0 ] || { tail -15 "$LOGS/mobilewright.log"; FL_FAIL=1; }
  done 3<<EOF_MW
$MW_ROOTS
EOF_MW
fi
if [ "$FL_FAIL" -ne 0 ]; then v=FAIL; elif [ "$FL_BLOCKED" -ne 0 ]; then v=BLOCKED; elif [ -z "$PACKAGES" ]; then v="NOT APPLICABLE"; elif [ "$FL_RAN" -eq 0 ]; then v="NOT RUN"; else v=PASS; fi
echo "FLUTTER VERDICT: $v (logs: $LOGS)"
[ "$v" = PASS ] || [ "$v" = "NOT APPLICABLE" ]
FLUTTER_GATE
```

Count `error`, `warning` AND `info` findings from `flutter analyze`: on Flutter 3.50.1 it exits 1 on a single info, e.g. the
`deprecated_member_use` info for `package:flutter/material.dart` (deprecated since 3.47; import `package:material_ui/material_ui.dart`).
Proven 2026-11-23 on Flutter 3.50.1: a clean sample app → format, analyze, codegen and 9 tests exit 0; a deleted
`*.mocks.dart` → analyze exit 1 until codegen re-runs; one unformatted file, one deprecated import, one broken assertion → exit 1 each.

**Proportional validation.** Run what the change can affect — not everything, not less. The full change-type table is in
[flutter-testing-traps.md §10](../skills/flutter-mobile/reference/flutter-testing-traps.md); summary:

| Change | Minimum before reporting PASS |
|--------|-------------------------------|
| Dart source (logic, state) | format + analyze + the tests that reach the changed code |
| Widget / screen / navigation | the above + a widget test per state; a routing/boot test for navigation |
| Offline / sync | the above + the sync/outbox tests; device-only checks on a simulator are BLOCKED, not PASS |
| Native / platform config (Gradle, Info.plist, manifests, entitlements) | analyze + a build for each affected platform |
| Generated code / l10n inputs | regenerate first, then format + analyze + tests |
| CI, hooks, scripts | run the script itself (self-test or dry run); app tests are NOT APPLICABLE |
| Docs / comments only | app checks are NOT APPLICABLE; confirm no code file changed |

**UI/E2E on a Flutter Android/iOS target** uses Maestro as the primary deterministic framework (`.claude/rules/testing-tool-selection.md`). Mobilewright Test runs only when that capability is selected and impact JSON requires it. If the required runner or a device is missing the check is `BLOCKED`, never a browser substitute.

### IoT and firmware (`iot.config.mk`, or firmware sources; otherwise NOT APPLICABLE)

The Python recipe covers the gateway and simulator code. Also run the targets the project has and capture each exit
code: `full` and `pre-pr` run `make iot-edge-test`, `make iot-sim-test` and `make iot-integration` (needs Docker;
without it BLOCKED, never PASS). Use `make -f iot.mk <target>` when the project kept its own Makefile. Firmware from
the kit (`make/iot-esp32.mk`): `make iot-esp32-test`, and in `full` and `pre-pr` also `make iot-esp32-build` and
`make iot-esp32-emulate` (Docker; otherwise BLOCKED). Other firmware: run the project's build and host tests if it has
them, otherwise NOT RUN. Physical hardware and hardware-in-the-loop are
NOT RUN unless a person supplies a record for this exact board and firmware digest; simulation never substitutes.
`/verify` never flashes, erases, provisions or updates a device.

### AISEC harness (control-plane, MCP PreToolUse, traceability; every mode when those files changed or selection is FULL)

```bash
python3 .claude/scripts/apply-aisec-hook-registration.py --check > /tmp/aisec-hooks.log 2>&1; echo "AISEC HOOKS EXIT:$?"; tail -20 /tmp/aisec-hooks.log
# The matrix exists only in the toolkit repository (its CI always checks it). Elsewhere it is NOT APPLICABLE.
if [ -f docs/plans/2026-12-05-ai-security-traceability.md ]; then
  python3 .claude/scripts/check-aisec-traceability.py --check docs/plans/2026-12-05-ai-security-traceability.md > /tmp/aisec-matrix.log 2>&1; echo "AISEC MATRIX EXIT:$?"; tail -20 /tmp/aisec-matrix.log
else
  echo "AISEC MATRIX: NOT APPLICABLE (not the toolkit repository)"
fi
python3 .claude/scripts/control_plane_paths.py --selftest; python3 .claude/scripts/check-control-plane-edit.py --selftest; python3 .claude/scripts/check-control-plane-bash.py --selftest
bash .claude/scripts/pre-mcp-failclosed.sh --selftest
```

Exit 0 = the named control is registered or the selftest passed. Exit 1 = FAIL. Missing scripts = BLOCKED, never PASS. A green matrix is integrity, not runtime security. Native Claude Code PreToolUse lifecycle is NOT RUN until observed on Claude Code.

### CI workflows, container files and kit changes (when the selector lists these gates; every mode)

```bash
# "actionlint" and "action pin check": workflows. A missing actionlint is BLOCKED, never PASS.
command -v actionlint >/dev/null || echo "ACTIONLINT: BLOCKED (not installed)"
actionlint > /tmp/actionlint.log 2>&1; echo "ACTIONLINT EXIT:$?"; tail -20 /tmp/actionlint.log
bash .claude/scripts/check-pins.sh <changed workflow and Dockerfile paths that still exist; skip deleted or renamed-away ones>; echo "PINS EXIT:$?"
# "docker config check": static only, no build or run. Use the Dockerfile's own directory as context.
docker compose -f <changed compose file> config -q; echo "COMPOSE EXIT:$?"
docker build --check <context dir>; echo "DOCKERFILE EXIT:$?"
# "kit lints and selftests": the local equivalent of .github/workflows/toolkit-lint.yml, whose run steps are canonical.
for s in lint-skills lint-agents lint-commands lint-testing-tools check-mcp-register check-doc-refs; do
  bash .claude/scripts/$s.sh > /tmp/$s.log 2>&1; echo "$s EXIT:$?"
done
# then the traceability, AI-asset and changed hook/script --selftest steps from that workflow
```

### Design system (any Flutter, Angular or React target; every mode)

```bash
python3 .claude/scripts/check-design-system.py --root . > /tmp/ds-gate.log 2>&1; echo "DESIGN GATE EXIT:$?"; tail -25 /tmp/ds-gate.log
# pre-pr: a missing designmd CLI must be BLOCKED (exit 1), not PARTIAL
python3 .claude/scripts/check-design-system.py --root . --require-designmd-cli > /tmp/ds-gate.log 2>&1; echo "DESIGN GATE (pre-pr) EXIT:$?"; tail -25 /tmp/ds-gate.log
```

Exit 0 = PASS (or `NOT APPLICABLE` when no UI source exists) · 3 = PARTIAL (the pinned `designmd` CLI did not run) · 1 = FAIL (literal design values, missing tier marker, presentational violation, second icon family, unwrapped animation runtime, parallel token scale) · 2 = BROKEN (the gate's own detector selftest failed; nothing was judged → FAIL). A missing `DESIGN.md` is a warning line, not a failure, unless the project passes `--require-design-md`. The verdict line reads `PARTIAL (NOT RUN: DS-DESIGN-MD-FORMAT)` with exit 3 when the pinned `designmd` CLI is absent and `PASS (NOT APPLICABLE: ...)` when DESIGN.md has no front-matter tokens: report both as they print, never as a plain PASS. In `pre-pr` mode add `--require-designmd-cli` so a missing CLI is BLOCKED. Rules and fixes: `/lint-design-system`. A token or shared-component change makes every consuming stack/app a reached gate: run `check-verify-impact.py` and verify consumers, not only the edited file. A green design gate never substitutes for contrast, keyboard, reduced-motion or async-state tests, which stay BLOCKED or NOT RUN when they did not run.

### AI assets and evals (golden data, `prompts/`, governance records or AI code present; otherwise NOT APPLICABLE)

```bash
AI_OUT=$(mktemp -d) # outside the repo: gate output must not dirty the frozen tree
python3 .claude/scripts/check-ai-assets.py --root . --json "$AI_OUT/ai-assets.json" > "$AI_OUT/ai-assets.log" 2>&1; echo "AI ASSETS EXIT:$?"; tail -20 "$AI_OUT/ai-assets.log"
# full+ (Python AI services): the deterministic R1 tier only, scripted fake model, never a live provider
uv run --no-sync pytest -m r1 -q --junit-xml="$AI_OUT/pytest-r1.xml" > "$AI_OUT/r1.log" 2>&1; rc=$?; echo "R1 EXIT:$rc"
python3 .claude/scripts/summarize-test-log.py --log "$AI_OUT/r1.log" --exit-code "$rc" --framework pytest --junit "$AI_OUT/pytest-r1.xml"
```

`check-ai-assets.py`: exit 0 = PASS, REVIEW (list each item for the human) or NOT_APPLICABLE · 1 = a BLOCK finding (missing dataset manifest, invalid manifest, prompt card or governance record, secret in a prompt, golden, notebook or eval-report file, prompt label `latest`) → FAIL; REVIEW includes unpinned model ids and LiteLLM fallback defaults · 3 = BLOCKED (a delegate validator is missing or crashed). ADVISORY lines are pattern-only and never count as pass or fail. R1: no `r1` marker → NOT RUN; executed count 0 → FAIL. Judged (R2), red-team and live-provider suites are NOT RUN here (`eval-guide/reference/ci-tiers.md`).

### Parity checks (`full` and `pre-pr`; any stack)

Stdlib checkers (Python 3.10+) catch drift that compiles and tests clean: a config key read in code or compose but missing from `.env.example` (`check_env_parity.py`), the **aggregate** env/infra SSOT (`check-infra-env-ssot.py` — wraps that presence check plus compose `${VAR:-default}` for required keys, Terraform and dart-define keys, and local/staging/prod *example* key drift; Docker/Terraform optional; do not inline the sub-scripts), an ARB locale missing template keys (`check_l10n_parity.py`), Flutter `Text('…')` literals that never entered ARB (`check_l10n_hardcoded.py`), screen/route drift vs DESIGN.md / inventory (`check-design-route-parity.py`; exit 2 = no design-side routes), a `REMOVE-BY: YYYY-MM-DD` deprecation past its date (`check_deprecations.py`), a model table no Alembic revision creates (`check_alembic_models.py`). Exit 2 means no inputs and is NOT APPLICABLE, never PASS.

```bash
# Parity gate: env/config, l10n, deprecations, Alembic. MODE=full|pre-pr. Stdlib checkers; exit 2 = no inputs.
PCK=".claude/scripts"; P_FAIL=0; P_BLOCKED=0; P_RAN=0
parity() { # label cmd... -> PASS / WARN / FAIL / NOT APPLICABLE from the checker's OWN exit code
  local label="${1}" out rc; shift
  out=$("$@" 2>&1); rc=$?
  case "$rc" in
    0) if printf '%s\n' "$out" | grep -q '^WARN'; then echo "PARITY $label: PASS with warnings"; printf '%s\n' "$out" | grep '^WARN' | head -5
       else echo "PARITY $label: PASS"; fi; P_RAN=$((P_RAN + 1)) ;;
    2) echo "PARITY $label: NOT APPLICABLE ($(printf '%s\n' "$out" | tail -1))" ;;
    *) echo "PARITY $label: FAIL (exit $rc)"; printf '%s\n' "$out" | grep -E '^(FAIL|WARN)' | head -10; P_FAIL=1; P_RAN=$((P_RAN + 1)) ;;
  esac
}
if ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then
  echo "PARITY: BLOCKED (the checkers need python3 >= 3.10; found $(python3 -V 2>&1))"; P_BLOCKED=1
else
  ROOTS=$(find . -maxdepth 4 \( -name node_modules -o -name .git -o -name .venv -o -name build -o -name dist \) -prune -o \
          \( -name .env.example -o -name l10n.yaml -o -name alembic.ini \) -print)
  [ -n "$(printf '%s' "$ROOTS" | grep '/.env.example$')" ] || echo "PARITY env: NOT APPLICABLE (no .env.example)"
  [ -n "$(printf '%s' "$ROOTS" | grep '/l10n.yaml$')" ] || echo "PARITY l10n: NOT APPLICABLE (no l10n.yaml)"
  [ -n "$(printf '%s' "$ROOTS" | grep '/alembic.ini$')" ] || echo "PARITY alembic: NOT APPLICABLE (no alembic.ini)"
  while IFS= read -r f; do
    [ -n "$f" ] || continue; d=$(dirname "$f")
    case "$f" in
      */.env.example) parity "env $d" python3 "$PCK/check_env_parity.py" "$d" ;;
      */l10n.yaml) dir=$(sed -n 's/^arb-dir:[[:space:]]*//p' "$f" | tr -d "\"'"); parity "l10n $d" python3 "$PCK/check_l10n_parity.py" "$d/${dir:-lib/l10n}"; [ -d "$d/lib" ] && parity "l10n-coverage $d" python3 "$PCK/check_l10n_hardcoded.py" "$d/lib" ;;
      */alembic.ini) parity "alembic $d" python3 "$PCK/check_alembic_models.py" "$d" ;;
    esac
  done <<EOF_PARITY
$ROOTS
EOF_PARITY
  parity "deprecations" python3 "$PCK/check_deprecations.py" .
  parity "env-ssot" python3 "$PCK/check-infra-env-ssot.py" --root .
  parity "route-map" python3 "$PCK/check-design-route-parity.py" --root .
fi
if [ "$P_FAIL" -ne 0 ]; then v=FAIL; elif [ "$P_BLOCKED" -ne 0 ]; then v=BLOCKED; elif [ "$P_RAN" -eq 0 ]; then v="NOT APPLICABLE"; else v=PASS; fi
echo "PARITY VERDICT: $v"
[ "$v" = PASS ] || [ "$v" = "NOT APPLICABLE" ]
```

Proven 2026-11-24 on fixtures: a clean API + Flutter tree → 4 PASS; an `os.environ` key missing from `.env.example`, a missing ARB key, an unmigrated model and an overdue `REMOVE-BY` → 4 FAIL with file:line; a repo with none of the inputs and no `REMOVE-BY` marker → NOT APPLICABLE (the deprecations checker exits 2 when no marker exists, so it never counts as ran); python3 3.9 → BLOCKED.

**Status vocabulary** (per check, never blended): `PASS` ran and succeeded · `FAIL` ran and failed · `BLOCKED` could not run (say why: no device, tool missing, backend down) · `NOT RUN` skipped by choice (say why) · `NOT APPLICABLE` the change cannot affect it. Only `PASS` counts as a pass.

## Output Format

```
## Verification — {mode} — {date}

| Stack | Compile | Tests | Status |
|-------|---------|-------|--------|
| Spring Boot | ✅ EXIT 0 | ✅ 47 passed | PASS |
| Python | ✅ EXIT 0 | ❌ 2 failed | FAIL |
| NestJS | ✅ EXIT 0 | ✅ 83 passed | PASS |
| Angular `web/admin` | ✅ EXIT 0 (lint NOT RUN: no linter) | ✅ 12 passed | PASS |
| React `apps/site` | ✅ EXIT 0 | ❌ 1 failed | FAIL |
| Flutter | ✅ EXIT 0 | ✅ 31 passed | PASS |
| AI assets | ✅ EXIT 0 (2 REVIEW listed) | ✅ R1 24 passed | PASS |

### FAIL Details
From `TEST SUMMARY` (raw log preserved; do not diagnose beyond the listed names):
Python — 2 failures (log=/tmp/pytest.log):
- tests/test_user.py::test_create_user_duplicate: AssertionError
- tests/test_payment.py::test_payment_timeout: TimeoutError

## Final Verdict: ❌ FAIL (2 of 6 stacks failing)
```

**Evidence stamp:** `review_state.py run` writes the `full` / `pre-pr` record itself; a hand-written `pre-pr` stamp is refused. For a passing `quick` or `pre-commit` run you may record `python3 .claude/scripts/review_state.py stamp write verify --mode <quick|pre-commit> --note "<stacks>"`. Only `pre-pr` is evidence for `gh pr create` / `gh pr merge`: `full` skips the dependency audits, and quick and pre-commit run no tests. Check it with `stamp check verify --mode pre-pr`. A record stops counting when a file in the tree (code, lockfile, gate script or config) or a recorded tool version changes. Executed Playwright or Maestro runs that passed record `ui-web` / `ui-mobile` with `stamp write`. The stamp goes stale as soon as a file in its scope changes; `gh pr create` and `gh pr merge` check it (`verification-loop.md` §4, enforcement kit).

**Binary rule:** If ANY stack fails → overall verdict is FAIL. No partial credit. `/verify` reports build/test PASS/FAIL only; review-finding severities (CRITICAL → BLOCK, HIGH → NEEDS_REVIEW) follow the Review Severity Policy in `.claude/rules/verification-and-reporting.md`.

## pre-commit Checks

```bash
# Check staged files for forbidden patterns
git diff --cached --name-only | xargs grep -n "TODO\|FIXME\|console\.log\|print(" 2>/dev/null

# Staged skill files: the same lint CI runs (frontmatter, triggers, body size, references)
if git diff --cached --name-only | grep -q '^\.claude/skills/'; then
  bash .claude/scripts/lint-skills.sh > /tmp/lint-skills.log 2>&1; echo "LINT-SKILLS EXIT:$?"; tail -5 /tmp/lint-skills.log
fi
```

Pattern matches are not blocking (human decides) but must be acknowledged. `LINT-SKILLS EXIT` non-zero is a FAIL: fix it before committing (CI runs the same script).

## Rules

- Run ALL **reached** stacks from `check-verify-impact.py` — never skip a gate the diff can reach. Unknown/unclassified files → FULL (all present stacks). Presence-only “run everything” is the FULL fallback, not the iteration default. `/verify quick` never substitutes for required full/pre-pr evidence.
- Report exact exit codes — not "it looks like it passed"; use the command's own exit code, never a pipe's
- A scan that reports ZERO findings needs a positive control: a known-bad input the same scan must flag
- A test run that EXECUTED zero tests is not a PASS (all-skipped exits 0): report collected / skipped / executed
- A diff-aware check that is green on UNCOMMITTED work is vacuous (it sees no changed files) — commit first or say "vacuous"
- If a stack build tool is missing (`mvnw`, `flutter`, `node_modules`, etc.) → report BLOCKED with "install X" — never PASS
- A check with nothing configured (no lint script, no E2E config) is NOT RUN with its reason, never PASS
- After each test command: keep the log, echo the runner's own `TEST EXIT:$rc`, then run `summarize-test-log.py --exit-code "$rc"`. A pipe into the summarizer or into `tail` before `echo $?` is not the gate (reports the pager or summarizer status).
- `TEST SUMMARY status=UNKNOWN` (unparseable, truncated, or malformed logs) is not a pass: Tests column UNKNOWN, stack FAIL. UNKNOWN, never PASS
- Do NOT interpret test failure messages — copy names/locations from `TEST SUMMARY`; the raw log is the diagnostic record, human diagnoses

## Related

Use instead when: `/ship-check` — release readiness (runs this gate plus release builds and the security Lock Document check); `/test-coverage` — coverage percentages per stack; `/validate-changes` — advisory LLM judgement of the staged diff (never a substitute for this gate); `/status-check` — feature-level WORKS / BROKEN report backed by this evidence.
