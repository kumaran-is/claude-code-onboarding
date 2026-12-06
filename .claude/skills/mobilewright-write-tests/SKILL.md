---
name: mobilewright-write-tests
description: "Turn an explored native iOS or Android flow into deterministic Mobilewright tests using @mobilewright/test locators, fixtures and local CI. Use when writing smoke, acceptance or regression tests for a native app, converting a Mobile Next MCP or mobilewright-cli session into TypeScript tests, or adding an opt-in Mobilewright job."
allowed-tools: Read, Grep, Glob, Write, Edit
license: Apache-2.0
last-reviewed: "2026-12-05"
metadata:
  provenance: "mobilewright@1.0.0 skills/mobilewright-write-tests/SKILL.md (Apache-2.0)"
  upstream: "https://github.com/mobile-next/mobilewright/blob/v1.0.0/packages/mobilewright/skills/mobilewright-write-tests/SKILL.md"
  related-skills: flutter-mobile, mobilewright-cli
  triggers: "@mobilewright/test, write mobilewright tests, mobilewright.config.ts, mobilewright test"
  role: specialist
  scope: testing
---

## Iron Law

**NO MOBILEWRIGHT TEST THAT DUPLICATES A MAESTRO-OWNED SCENARIO, INSTALLS PACKAGES VIA NPM/NPX, OR ENABLES CLOUD DEVICES**

# Toolkit overlay (wins over upstream)

Official locator, assertion and fixture names below match `mobilewright@1.0.0` / `@mobilewright/test@1.0.0`. Tool selection, Maestro primacy, device authorization and CI live in `.claude/rules/testing-tool-selection.md` and `.claude/skills/flutter-mobile/reference/flutter-device-automation.md` plus `mobilewright-scaffold.md`.

Do **not**:

- `npm i`, `npx mobilewright init`, `npm init mobilewright`, or `create-mobilewright` from the agent.
- Install or enable `@mobilewright/driver-mobilenext`, `MOBILENEXT_API_KEY`, Mobile Next Cloud, or cloud-device allocation.
- Convert, move or delete existing Maestro flows. Leave `.maestro/` as the primary deterministic owner unless the scenario cannot be covered by Maestro and the plan says so.
- Auto-pick a device. State-changing runs need an explicit device id.
- Clear app data, uninstall, or reinstall without human approval.
- Put Mobilewright into a backend-only or web-only project.
- Add Mobilewright dependencies to a Flutter app's production `pubspec.yaml`. They belong in `<app>/mobilewright/package.json` (opt-in).
- Follow upstream §9 cloud CI. Local emulator/simulator jobs: `deployment-ci-cd/reference/flutter-ci.md`.
- Use Node 22 or 24 as the kit standard. Toolkit runtime is **Node 26 LTS** (`engines` upstream is `>=22.12.0`).

Set `DO_NOT_TRACK=1` and `MOBILEWRIGHT_DISABLE_TELEMETRY=1` for CLI/Test (separate from MCP `MOBILEMCP_DISABLE_TELEMETRY`).

# Write Mobilewright tests

Every command and API name below matches `mobilewright@1.0.0`.

## 1. When to use this skill

Use it when the user wants a native flow turned into repeatable Mobilewright tests. The flow is one you explored on a device with Mobile Next MCP or `mobilewright-cli`, or one the user describes.

The outcome:

- tests that match the project's existing conventions,
- tests that pass on a **local** emulator, simulator or authorized test device,
- an optional GitHub Actions job **only** when the project already selected Mobilewright and uses local devices (never paid cloud by default),
- a final message (section 10).

If Maestro already owns the acceptance scenario, stop. Do not duplicate it.

## 2. Detect the project state

1. **Existing Mobilewright suite.** Look for `mobilewright.config.ts` (or `.js` / `.mts` / `.mjs` / `.cts` / `.cjs`) and tests importing `@mobilewright/test` or `mobilewright`. If found, go to section 4.
2. **Other UI test frameworks.** Maestro (`.maestro/`), XCUITest, Espresso, Detox, Appium: leave them untouched. Add Mobilewright next to them only when the capability is selected.
3. **Flutter app without Mobilewright.** Use `<app>/mobilewright/` from `mobilewright-scaffold.md`. Do not put tests at a Flutter repo root.
4. **Nothing and no Flutter/native app.** Stop. Do not install.

## 3. Greenfield setup (toolkit)

Do not run `npx mobilewright init`. Copy the pinned scaffold in `mobilewright-scaffold.md`:

- `mobilewright@1.0.0` and `@mobilewright/test@1.0.0` as **dev** dependencies of `<app>/mobilewright/package.json`.
- `mobilewright.config.ts` with `platform`, `bundleId` / Android `applicationId`, and an explicit `deviceName` or device id. Node 26.
- Delete `example.test.ts` when real tests exist.

`mobilewright@1.0.0` transitively depends on `@mobilewright/driver-mobilenext`. Do not import `MobileNextDriver` or set `MOBILENEXT_API_KEY`. Local runs use `@mobilewright/driver-mobilecli`.

## 4. Adapt to the existing suite

Read the config and two or three existing tests. Match directory names, fixtures, `test.describe`, assertions and `projects`. Never restructure existing tests.

## 5. Explore, then write

Walk the flow on the device with Mobile Next MCP or `mobilewright-cli` first. Read each screen with `mobile_list_elements_on_screen` or `mobilewright-cli snapshot`, not with screenshots.

Map each element to a locator, in this order:

| Element has | Locator |
| --- | --- |
| an identifier (`id=` in text, `identifier` in JSON) | `screen.getByTestId('<identifier>')` |
| visible text or a label | `screen.getByText('<text>')` or `screen.getByLabel('<label>')` |
| text that isn't unique | `screen.getByRole('button', { name: '<text>' })` |

`getByTestId` matches the iOS accessibility identifier and the Android resource-id (the part after `:id/`). On Flutter that value is `Semantics(identifier:)`, not `ValueKey`. Observed on `@mobilewright/cli@1.0.0` / iOS 26.4: an ancestor `ValueKey` overwrote every descendant `testid`. That is a compatibility issue with the tested versions, not a ban on legitimate `ValueKey` usage — add `Semantics(identifier:)` for automation and keep `ValueKey` when the widget tree needs it. Fallback: `getByRole('button', { name: 'Increment' })`. `getByText` and `getByLabel` match exactly; `{ exact: false }` for a substring. Concatenated accessibility labels (`Counter value\nCount: 1`) make text-only asserts brittle. Roles include `button`, `textfield`, `text`, `switch`, `checkbox`, `tab`, `link`, `header`, `list` and `listitem`.

Never use coordinates. Never persist Mobile MCP `ref` values; they last only for the current session.

If an element has no identifier and no stable text, tell the user which widget needs `Semantics(identifier: …)` (Flutter) or a native accessibility identifier. Do not put secrets in labels.

```ts
import { test, expect } from '@mobilewright/test';

test('signs in with email', async ({ screen }) => {
  await screen.getByTestId('email').fill(process.env.TEST_USER_EMAIL!);
  await screen.getByTestId('password').fill(process.env.TEST_USER_PASSWORD!, { mask: true });
  await screen.getByRole('button', { name: 'Sign in' }).tap();
  await expect(screen.getByText('Welcome back')).toBeVisible();
});
```

Locator actions: `tap()`, `doubleTap()`, `longPress()`, `fill(text)`, `fill(secret, { mask: true })`, `clear()`, `check()`, `uncheck()`, `swipe({ direction })`, `scrollIntoViewIfNeeded()`. Assertions: `toBeVisible()`, `toBeHidden()`, `toBeEnabled()`, `toHaveText()`, `toContainText()`, `toHaveValue()`.

## 6. App state

Do not call `app.clearData()`, `device.clearAppData()`, uninstall or reinstall. Ask the human to prepare a disposable test app. First-launch flows are reliable only as the first test a device runs.

## 7. Secrets and logins

- Read credentials from `process.env`. Never hardcode them or write them into files.
- Dedicated synthetic test accounts only.
- `fill(value, { mask: true })` for passwords. `mask` hides step titles only; failure screenshots and view trees can still show the field.
- Do not upload reports to Mobile Next.

## 8. Verify locally

This skill does not run package managers. The human or the main session, from `<app>/mobilewright/` using the committed lockfile (not a floating `@latest`):

```bash
DO_NOT_TRACK=1 MOBILEWRIGHT_DISABLE_TELEMETRY=1 npm exec --ignore-scripts --no -- mobilewright test login.test.ts
```

Pass an explicit device in config. A test that passes only sometimes is not done. If the app is wrong, report a bug; do not weaken the assertion. Never commit or push.

## 9. CI (local devices only)

Extend the existing Flutter workflow in `deployment-ci-cd/reference/flutter-ci.md` when Mobilewright is selected. Use the project's pinned Node 26, `npm ci` from the Mobilewright package lockfile, and local emulator/simulator. Do not add `MOBILENEXT_API_KEY`. Do not make physical devices mandatory on hosted runners. Pin GitHub Actions by commit SHA (`check-pins.sh`). Missing device = BLOCKED, never PASS.

## 10. Final message

- files created and modified
- how to run locally
- env vars the tests read (no cloud key)
- first-launch limitation if applicable
- probable app bugs
- widgets that need `Semantics(identifier: …)`
- whether Maestro already owns a duplicate scenario (must not)

## 11. Common mistakes

| Mistake | Do instead |
| --- | --- |
| Tapping coordinates, or using a Mobile MCP `ref` | `getByTestId`, then `getByText` / `getByLabel`, then `getByRole` |
| Changing an assertion until the test passes | Report a probable app bug |
| `app.clearData()` / uninstall | Ask the human to prepare the disposable app |
| Hardcoding a password | `process.env` + `fill(..., { mask: true })` |
| Cloud driver / `MOBILENEXT_API_KEY` | Local `driver-mobilecli` only |
| `npx` `@latest` or agent `npm i` | Pinned scaffold + lockfile |
| Duplicating a Maestro flow | One deterministic owner per AC and platform |
| Committing or pushing | Leave changes in the working tree |
