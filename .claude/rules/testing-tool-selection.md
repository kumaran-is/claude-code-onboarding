# Testing tool selection (authoritative)

Choose the test tool from the **application target under test**, never from the repository's overall stack. In a hybrid repo (Flutter app + Angular/React site) each target gets its own tool. Other files link here instead of restating this table.

**Browser tool routing (web targets)** — one tool per job:

| Task | Tool |
|---|---|
| Interactive browser automation by Claude (reproduce, explore, fill forms, evidence screenshots, mock a response) | **Playwright CLI** via Bash: `npx playwright cli` from the project's pinned `@playwright/test`, else pinned `@playwright/cli` |
| Automated, repeatable web regression (PR gate, CI) | **Playwright Test** (`@playwright/test`, `npx playwright test`) |
| Plan / generate / heal Playwright specs (product Angular/React, after `init-agents`) | Official Test Agents — `browser-testing/reference/playwright-test-agents.md`. Conditional `/next` specialists; `/verify` still runs `playwright test` |
| Performance traces, Core Web Vitals, Lighthouse, deep network/console/JS diagnostics | **Chrome DevTools MCP** |

No Playwright MCP server and no Browser Use MCP server: neither is configured in this toolkit, and the lint (`lint-testing-tools.sh` R5) flags instructions that call them.

| Target under test | UI / E2E tool | Never use |
|---|---|---|
| Flutter app on an Android emulator, iOS simulator or physical device | **Maestro CLI** (`maestro test`) and **Maestro MCP** as the primary deterministic native gate. Complementary: Mobile Next MCP (exploratory), Mobilewright CLI, Mobilewright Test (`@mobilewright/test` uses Playwright Test infrastructure — not browser Playwright) | Browser Playwright, Chrome DevTools, claude-in-chrome, or any browser automation as a native-app substitute |
| Flutter unit, widget, golden and accessibility-guideline tests | `flutter test` | — |
| Flutter static validation | `flutter analyze`, `dart format --output=none --set-exit-if-changed .` | — |
| Angular website or web app, marketing site (E2E, responsive-viewport, a11y, visual) | `@playwright/test` suites (CI), Playwright CLI (interactive), Chrome DevTools MCP (performance and diagnostics) | Maestro device flows |
| React website or web app (E2E, responsive-viewport, a11y, visual) | Same as Angular: `@playwright/test`, `playwright-cli`, Chrome DevTools MCP | Maestro device flows |
| Angular unit and component tests | `ng test` (Vitest via `@angular/build:unit-test`, jsdom by default; CI: `ng test --no-watch`) — or the runner the `angular.json` test builder already names | a browser E2E tool for logic a unit test can cover |
| React unit and component tests | Vitest + React Testing Library + user-event (`vitest run`) | snapshot-only tests as the sole assertion |
| Flutter **web** build served in a browser | browser tools are allowed (it is a web target) | treating the result as proof about the Android/iOS app |

**Rules**

1. Flutter native Android/iOS E2E uses Maestro as the primary deterministic framework. Mobile Next MCP and Mobilewright provide complementary native mobile automation. Browser automation is not a substitute for native Flutter testing. Detail: `.claude/skills/flutter-mobile/reference/flutter-e2e-maestro.md` and `flutter-device-automation.md`.
2. If the required native runner, emulator, simulator or device is unavailable, report **BLOCKED** or **NOT RUN** with the reason. Never substitute a browser, Flutter Web screenshot or resized viewport. Status words: `.claude/rules/flutter-verification.md`.
3. A mobile *viewport* in a browser tests a web layout. It is never evidence about a mobile app.
4. Pick mobile tools from the hierarchy in `flutter-device-automation.md`. One primary deterministic owner per acceptance scenario and platform; do not duplicate Maestro and Mobilewright tests without a stated coverage need.
5. Hybrid repos: route **per target**. `apps/mobile` → `flutter test` + Maestro (Mobilewright only if selected); `web/` → unit tests + Playwright. One target's green run is never evidence for the other.
6. Maestro's Chromium web mode may drive a **web** target; it is web evidence only, never evidence about the mobile app.
7. jsdom-based unit/component tests cannot compute colour contrast or layout. Contrast, overflow and viewport checks run in a real browser (Playwright + `@axe-core/playwright`). Web suite guidance: `.claude/skills/browser-testing/reference/playwright-test-suite.md`.
8. `/next` E2E contract: `.claude/skills/next-issue/references/plan-and-handoff.md` (same gates per target; no Maestro Planner/Generator/Healer agents).

**Enforcement:** `bash .claude/scripts/lint-testing-tools.sh` (static; run it after editing skills, agents, commands, rules or docs) and the advisory hook `pre-browser-tool-advisory.sh`, which reminds Claude of this rule when a browser tool is invoked in a workspace that contains a Flutter mobile app.
