# Closed-loop browser engineering

Adopted into `/next` and `/verify` owners. `/verify` remains the **exit-code** gate. This loop is how UI is proven in a real browser.

Do not treat successful HMR, `ng build` / `vite build`, or a screenshot as proof of correctness. Playwright WebKit is not Safari. Flutter Android/iOS stays on Maestro; Playwright is not a substitute.

## Workflow

1. Understand the feature and design authority (`DESIGN.md` sections the task touches; missing → say so).
2. Retrieve applicable Modern Web Guidance (`bin/mwg search` / `retrieve`). Report **NOT RUN** if the CLI is unavailable.
3. Determine the compatibility profile (`browser-baseline.md`). Project browsers win.
4. Adapt to framework idioms (`framework-adaptation.md`).
5. Implement the smallest correct change.
6. Launch an **authorized local** app (scaffold or the product app the human named). Isolated profiles only. No personal or production browser sessions.
7. Inspect actual DOM, accessibility tree, console, and relevant network behaviour (Playwright CLI snapshot / console / requests; Chrome DevTools MCP 1.13.0 for traces/Lighthouse — existing server, no new registration, no expanded permissions).
8. Diagnose from that evidence (`browser-testing/reference/agentic-debug-loop.md`, `systematic-debugging`).
9. Correct the defect (framework-compatible).
10. Re-inspect actual behaviour.
11. Run deterministic Playwright Test (`npx playwright test`; executed count > 0).
12. Run affected accessibility (axe + manual keyboard/focus) and performance checks (lab measurement ≠ field RUM).
13. Complete existing review gates (`/verify`, domain reviewers).

Bounded correction: existing **3-attempt hard stop**. Do not enable arbitrary `evaluate_script`, unrestricted navigation, form submission to real backends, or sensitive network-body access.

## Runtime fixtures

Authorized disposable apps live under `/tmp/cc-mwg-*`, created with `/scaffold-angular-app` or `/scaffold-react-app` (pinned CLIs). Do not modify DharmaScroll or other consuming repositories. Do not default `legacy-scan` at the toolkit root.

If SSR/hydration is claimed, run a representative SSR fixture. A Vite SPA build is not SSR evidence.

## Cross-browser

Cover Chromium, Firefox, and WebKit **where installed**. Report unavailable browsers as **NOT RUN** / **BLOCKED**, never as PASS. Do not claim Playwright WebKit ≡ Safari.

## Evidence words

PASS | FAIL | BLOCKED | NOT RUN | NOT APPLICABLE. Only PASS is a pass. Missing device/browser/server = BLOCKED. Skipped by choice = NOT RUN with a reason.
