# Web gate for /verify

Loaded by `/verify` (`.claude/commands/verify.md`) when this stack is reached. Run the bash block verbatim from the repo root; the verdict rules in `/verify` apply.

## Web apps — Angular (`angular.json`) and React (`package.json` with `react` + `vite` / `react-scripts` / `next`)

Run this block once from the repo root with `MODE=quick`, `MODE=full` or `MODE=pre-pr`. It finds every app root up to 4 levels deep (`web/<app>/angular.json`, `apps/<app>/package.json`), so nested apps are never skipped, and prints one `PASS` / `FAIL` / `BLOCKED` / `NOT RUN` line per check from the command's own exit code. React Native and NestJS packages are excluded. Local binaries run through `npm exec --no --`, which uses the app's own `node_modules/.bin` and never downloads a package (npm 11 docs for `npm exec`: "When standard input is not a TTY or a CI environment is detected, `--yes` is assumed", so a bare `npx <typo>` in this gate would install from the registry). Nothing here needs `zone.js`: Angular 22 apps are zoneless by default. Angular checks follow the CLI-first rule (`.claude/rules/web-frontend.md`): lint, unit and build run through the workspace's own `ng`, never a `package.json` script or raw `eslint`; `tsc -p` is the one non-`ng` step, because `ng` has no type-check-only command and `ng build` does not compile `tsconfig.spec.json`.

| Check | Angular 22 | React (Vite / CRA / Next) |
|---|---|---|
| Type-check | `tsc -p tsconfig.app.json --noEmit` and `tsconfig.spec.json` (the root tsconfig is `"files": []`, so plain `tsc --noEmit` checks nothing). Templates are checked only by `ng build` / `ng test` | `tsc -b` when tsconfig.json has `references` (create-vite), else `tsc --noEmit` |
| Lint (quick+) | `ng lint` (the `lint` target in `angular.json`); none → **NOT RUN** (a new Angular 22 workspace has no linter until `ng add angular-eslint`) | `npm run lint` / `eslint.config.*`; none → **NOT RUN** |
| UI mode (quick+) | `angular-ui-mode.sh detect`: `package.json` `config.uiMode` matches the installed UI packages and the global stylesheet (`angular-spa/reference/ui-mode-selection.md`); a plain-CSS workspace passes as `none` | — |
| Unit (full+) | `ng test --watch=false` (`@angular/build:unit-test`: Vitest + jsdom by default; no Karma `--browsers` flag) | `vitest run`, else `npm test` |
| Build (full+) | `ng build` (production by default) | `npm run build` |
| E2E (full+) | `playwright test --fail-on-flaky-tests` when `playwright.config.*` exists; PASS needs exit 0 **and** executed > 0 (an all-skipped run exits 0); missing browser/server → **BLOCKED**. Planner/Generator/Healer are not this gate (`.claude/skills/browser-testing/reference/playwright-test-agents.md`) | same |
| Audit (pre-pr) | `npm audit --audit-level=high` | same |

```bash
MODE="${MODE:-quick}" bash <<'WEB_GATE'
# Web gate: Angular + React (Vite / CRA / Next) apps, nested roots included. MODE=quick|full|pre-pr.
# Runs under bash like the Node gate: zsh (the macOS login shell) makes `status` read-only and aborts the helpers.
MODE="${MODE:-quick}"; WEB_FAIL=0; WEB_BLOCKED=0; WEB_NOTRUN=0; WEB_RAN=0; WEB_ROOTS=""; TOP=$(pwd)
SUMMARIZE="$TOP/.claude/scripts/summarize-test-log.py"
summarize_log() { # log rc [framework] [json] — display only; the runner's $rc is the gate
  if [ -f "$SUMMARIZE" ]; then
    python3 "$SUMMARIZE" --log "${1}" --exit-code "${2}" ${3:+--framework "${3}"} ${4:+--json "${4}"}
  else
    echo "TEST SUMMARY | framework=unknown | status=UNKNOWN | reason=summarizer_missing | log=${1} | exit=${2}"
    tail -15 "${1}"
  fi
}
pkg_has() { node -e 'const p=require(process.argv[1]);const s={...p.dependencies,...p.devDependencies};process.exit(process.argv.slice(2).some(n=>n in s)?0:1)' "${1}/package.json" "${@:2}" 2>/dev/null; }
has_script() { node -e 'const p=require(process.argv[1]);process.exit(p.scripts&&p.scripts[process.argv[2]]?0:1)' "${1}/package.json" "${2}" 2>/dev/null; }
web_check() { # root label cmd... -> PASS/FAIL from the command's OWN exit code; log tail only on failure
  local root="${1}" label="${2}" log rc; shift 2; log=$(mktemp)
  (cd "$root" && CI=true NO_COLOR=1 FORCE_COLOR=0 "$@") > "$log" 2>&1; rc=$?
  if [ "$rc" -eq 0 ]; then echo "WEB $root | $label: PASS (exit 0)"; WEB_RAN=$((WEB_RAN + 1))
  else echo "WEB $root | $label: FAIL (exit $rc)"; tail -15 "$log"; WEB_FAIL=1; WEB_RAN=$((WEB_RAN + 1)); fi
  rm -f "$log"
}
not_run() { echo "WEB ${1} | ${2}: NOT RUN (${3})"; WEB_NOTRUN=$((WEB_NOTRUN + 1)); }
web_unit() { # root label framework cmd... -> test run; keep log; UNKNOWN summary never PASS
  local root="${1}" label="${2}" fw="${3}" log rc report status; shift 3
  log=$(mktemp /tmp/verify-web-unit.XXXXXX)
  (cd "$root" && CI=true NO_COLOR=1 FORCE_COLOR=0 "$@") > "$log" 2>&1; rc=$?
  echo "TEST EXIT:$rc"
  report=$(summarize_log "$log" "$rc" "$fw")
  printf '%s\n' "$report"
  status=$(printf '%s\n' "$report" | sed -n 's/.*status=\([A-Z][A-Z]*\).*/\1/p' | head -1)
  if [ "$status" = PASS ] && [ "$rc" -eq 0 ]; then echo "WEB $root | $label: PASS (exit 0)"; WEB_RAN=$((WEB_RAN + 1))
  elif [ "$status" = UNKNOWN ]; then echo "WEB $root | $label: FAIL (TEST SUMMARY status=UNKNOWN, never PASS; log=$log)"; WEB_FAIL=1; WEB_RAN=$((WEB_RAN + 1))
  else echo "WEB $root | $label: FAIL (exit $rc)"; WEB_FAIL=1; WEB_RAN=$((WEB_RAN + 1)); fi
}
web_e2e() { # root -> Playwright Test; PASS = exit 0 AND executed > 0; flaky fails; missing browser/server = BLOCKED
  local root="${1}" log json rc ran report status; log=$(mktemp /tmp/verify-web-e2e.XXXXXX); json=$(mktemp /tmp/verify-web-e2e.XXXXXX.json)
  (cd "$root" && CI=true NO_COLOR=1 FORCE_COLOR=0 PLAYWRIGHT_JSON_OUTPUT_FILE="$json" npm exec --no -- playwright test --reporter=line,json --fail-on-flaky-tests) > "$log" 2>&1; rc=$?
  echo "TEST EXIT:$rc"
  report=$(summarize_log "$log" "$rc" playwright "$json")
  printf '%s\n' "$report"
  ran=$(node -e 'const s=JSON.parse(require("fs").readFileSync(process.argv[1],"utf8")).stats;console.log(s.expected+s.unexpected+s.flaky)' "$json" 2>/dev/null)
  status=$(printf '%s\n' "$report" | sed -n 's/.*status=\([A-Z][A-Z]*\).*/\1/p' | head -1)
  if grep -qE "Executable doesn't exist|browserType\.launch|ECONNREFUSED" "$log"; then echo "WEB $root | e2e: BLOCKED (exit $rc: browser or server missing)"; WEB_BLOCKED=1
  elif [ "$status" = UNKNOWN ]; then echo "WEB $root | e2e: FAIL (TEST SUMMARY status=UNKNOWN, never PASS; log=$log)"; WEB_FAIL=1; WEB_RAN=$((WEB_RAN + 1))
  elif [ "$rc" -eq 0 ] && [ "${ran:-0}" -gt 0 ] && [ "$status" = PASS ]; then echo "WEB $root | e2e: PASS (exit 0, executed $ran)"; WEB_RAN=$((WEB_RAN + 1))
  elif [ "$rc" -eq 0 ]; then echo "WEB $root | e2e: FAIL (exit 0 but executed ${ran:-0}: all skipped or filtered out)"; WEB_FAIL=1; WEB_RAN=$((WEB_RAN + 1))
  else echo "WEB $root | e2e: FAIL (exit $rc, executed ${ran:-?}; flaky counts as failure)"; WEB_FAIL=1; WEB_RAN=$((WEB_RAN + 1)); fi
}
has_cfg() { local e; for e in js mjs cjs ts mts cts; do [ -f "${1}/${2}.$e" ] && return 0; done; return 1; } # real config names only: eslint.config.js.bak must not count
FOUND=$(find . -maxdepth 4 \( -name node_modules -o -name dist -o -name .git -o -name .angular \) -prune -o \( -name angular.json -o -name package.json \) -print)
while IFS= read -r f; do
  [ -n "$f" ] || continue; d=$(dirname "$f")
  case "$f" in
    */angular.json) WEB_ROOTS="${WEB_ROOTS}angular:$d
" ;;
    */package.json) [ -f "$d/angular.json" ] && continue
      pkg_has "$d" react && pkg_has "$d" vite react-scripts next && ! pkg_has "$d" react-native @angular/core && WEB_ROOTS="${WEB_ROOTS}react:$d
" ;;
  esac
done <<EOF_FOUND
$FOUND
EOF_FOUND
[ -n "$WEB_ROOTS" ] || echo "WEB: NOT APPLICABLE (no Angular/React app within 4 levels of $(pwd))"
while IFS= read -r entry <&3; do
  [ -n "$entry" ] || continue
  kind="${entry%%:*}"; root="${entry#*:}"
  echo "WEB $root: $kind"
  if [ ! -d "$root/node_modules" ]; then echo "WEB $root | all checks: BLOCKED (no node_modules: run npm ci in $root)"; WEB_BLOCKED=1; continue; fi
  # 1. type-check (the root tsconfig of Angular 22 / create-vite has "files": [] -> plain `tsc --noEmit` there checks nothing)
  if [ ! -f "$root/tsconfig.json" ]; then not_run "$root" typecheck "no tsconfig.json (JavaScript-only app)"
  elif [ ! -x "$root/node_modules/.bin/tsc" ]; then echo "WEB $root | typecheck: BLOCKED (tsconfig.json present but no local typescript: npm ci)"; WEB_BLOCKED=1
  elif [ "$kind" = angular ]; then
    for cfg in tsconfig.app.json tsconfig.spec.json; do
      [ -f "$root/$cfg" ] && web_check "$root" "typecheck $cfg" npm exec --no -- tsc -p "$cfg" --noEmit
    done
  elif grep -q '"references"' "$root/tsconfig.json" 2>/dev/null; then web_check "$root" "typecheck" npm exec --no -- tsc -b
  else web_check "$root" "typecheck" npm exec --no -- tsc --noEmit; fi
  # 2. lint: only a configured linter; absence is NOT RUN, never PASS
  # Angular is CLI-first (.claude/rules/web-frontend.md): lint, test and build run through the workspace's own `ng`.
  if [ "$kind" = angular ]; then
    if grep -q '"lint"' "$root/angular.json"; then web_check "$root" lint npm exec --no -- ng lint
    else not_run "$root" lint "no lint target in angular.json (ng add angular-eslint)"; fi
  elif has_script "$root" lint; then web_check "$root" lint npm run lint
  elif has_cfg "$root" eslint.config; then web_check "$root" lint npm exec --no -- eslint .
  else not_run "$root" lint "no lint script or eslint.config.*"; fi
  # 2b. Angular UI mode: config.uiMode matches the installed UI packages and the global stylesheet
  if [ "$kind" = angular ]; then
    if [ -f "$TOP/.claude/scripts/angular-ui-mode.sh" ]; then web_check "$root" "ui mode (angular-ui-mode.sh detect)" bash "$TOP/.claude/scripts/angular-ui-mode.sh" detect .
    else not_run "$root" "ui mode" "no .claude/scripts/angular-ui-mode.sh at the repo root"; fi
  fi
  [ "$MODE" = quick ] && continue
  # 3. unit tests
  if [ "$kind" = angular ]; then
    if grep -q '"@angular/build:unit-test"' "$root/angular.json"; then web_unit "$root" "unit (ng test, Vitest)" vitest npm exec --no -- ng test --watch=false
    elif grep -q '"test"' "$root/angular.json"; then web_unit "$root" "unit (ng test, configured builder)" auto npm exec --no -- ng test --watch=false
    else not_run "$root" unit "no test target in angular.json"; fi
  elif [ -x "$root/node_modules/.bin/vitest" ]; then web_unit "$root" "unit (vitest)" vitest npm exec --no -- vitest run
  elif has_script "$root" test; then web_unit "$root" "unit (npm test)" auto npm test
  else not_run "$root" unit "no vitest and no test script"; fi
  # 4. production build (Angular: also the only template type-check)
  if [ "$kind" = angular ]; then web_check "$root" build npm exec --no -- ng build
  elif has_script "$root" build; then web_check "$root" build npm run build
  else not_run "$root" build "no build script"; fi
  # 5. E2E (Playwright), when configured
  if has_cfg "$root" playwright.config; then web_e2e "$root"
  else not_run "$root" e2e "no playwright.config.*"; fi
  [ "$MODE" = pre-pr ] && web_check "$root" "npm audit (high)" npm audit --audit-level=high
done 3<<EOF_ROOTS
$WEB_ROOTS
EOF_ROOTS
if [ "$WEB_FAIL" -ne 0 ]; then v=FAIL; elif [ "$WEB_BLOCKED" -ne 0 ]; then v=BLOCKED; elif [ -z "$WEB_ROOTS" ]; then v="NOT APPLICABLE"; elif [ "$WEB_RAN" -eq 0 ]; then v="NOT RUN"; else v=PASS; fi
echo "WEB VERDICT: $v; $WEB_NOTRUN check(s) NOT RUN (not passes: report each with its reason)"
[ "$v" = PASS ] || [ "$v" = "NOT APPLICABLE" ]
WEB_GATE
```

Proven on 2026-11-23, `MODE=full`, Node 26.13.1, against an Angular 22.3.0 workspace (`ng new` 22.3 output: zoneless, `@angular/build:unit-test`, TypeScript 6.0.3, Vitest 5.1.1, jsdom 31.0.1, angular-eslint 22.8.0) and a create-vite 9.3.4 React SPA (React 19.3.1, Vite 8.3.8, TypeScript 6.0.3, Vitest 5.1.1, ESLint 10.15.0, Playwright 1.65.1): clean apps → PASS (e2e ran 8 Playwright tests in Chromium); planted `const n: number = "x"` → typecheck + build FAIL in both (plus `ng test`, which compiles the app, and the React Playwright run, whose `webServer` builds it); an unknown template binding (NG8002) passes `tsc` and FAILs `ng test` and `ng build`; one changed assertion → unit FAIL only (Angular 1 of 2, React 4 of 4 failed); no lint setup → NOT RUN with verdict PASS (Angular: no `lint` target in `angular.json` → NOT RUN even with an `eslint.config.js` and a `lint` script present, because Angular lint runs only as `ng lint`); a planted `any` → `ng lint` FAIL; an `eslint.config.js.bak` alone is not a config (it used to make ESLint exit 2); no `node_modules` → BLOCKED. The previous line `npm run build -- --configuration=production --silent 2>&1 | tail -5; echo "EXIT:$?"` printed `EXIT:0` on a broken build (`--silent` is also rejected by `ng build`). In a multi-project Angular workspace, run `ng test <project>` / `ng build <project>` per project (UNVERIFIED — check `ng test --help` before relying on the no-argument form). Web UI tool choice: `.claude/rules/testing-tool-selection.md`.
