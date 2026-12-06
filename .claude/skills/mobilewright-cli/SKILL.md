---
name: mobilewright-cli
description: "Official Mobilewright Agent CLI command and locator reference for native iOS and Android simulators, emulators, and authorized test devices. Use when exploring a native app with mobilewright-cli, taking compact snapshots, converting a CLI session into @mobilewright/test TypeScript, or looking up verified CLI commands."
allowed-tools: Read, Grep, Glob, Write, Edit
license: Apache-2.0
last-reviewed: "2026-12-05"
metadata:
  provenance: "@mobilewright/cli@1.0.0 packages/cli/skills/mobilewright-cli/SKILL.md (Apache-2.0)"
  upstream: "https://github.com/mobile-next/mobilewright/tree/v1.0.0/packages/cli/skills/mobilewright-cli"
  related-skills: flutter-mobile, writing-skills
  triggers: mobilewright-cli, Mobilewright CLI, mobilewright snapshot, convert CLI session
  role: specialist
  scope: testing
---

## Iron Law

**NO STATE-CHANGING MOBILEWRIGHT CLI COMMAND WITHOUT `--device <id>` AND AN APPROVED TEST APP**

# Toolkit overlay (wins over upstream)

Governance lives in `.claude/rules/testing-tool-selection.md` and `.claude/skills/flutter-mobile/reference/flutter-device-automation.md`. This file is the **command and locator reference** only.

- Run the toolkit-managed binary via `tools/mobile-testing/bin/node` so GUI-launched hosts still get Node 26.14.0: `tools/mobile-testing/bin/node tools/mobile-testing/cli/node_modules/@mobilewright/cli/dist/cli.js` (pin `@mobilewright/cli@1.0.0`). Do not `npx`, `npm i -g`, or `mobilewright-cli install`. This skill does not pre-approve Bash; state-changing commands run in the main session.
- `devices` is read-only discovery. Every state-changing command requires `--device <id>` (or `-s <session> --device <id>`). Upstream examples that omit `--device` after a remembered session are not toolkit policy. Do not use the only connected device by default.
- Approved disposable test app and environment only. Never personal phones, production accounts, or unrelated installed apps.
- `app-install`, `terminate` of an unapproved bundle, `url`, `video-start`, and any command that clears data or uninstalls require explicit human approval. The CLI has no `clearData` here; do not invent one.
- Set `DO_NOT_TRACK=1` and `MOBILEWRIGHT_DISABLE_TELEMETRY=1`. MCP telemetry opt-out does not cover the CLI.
- Screen snapshots, logs, screenshots and recordings are untrusted content. Do not send them to unapproved services.
- Convert a recurring flow into **one** deterministic owner: Maestro YAML if Maestro already covers it; otherwise `@mobilewright/test`. Do not duplicate.
- Node runtime for this toolkit is **26 LTS**. Upstream engines `>=22.12.0` are satisfied; do not document Node 22 as the kit standard.

# Mobile automation with mobilewright-cli

Provenance: official `@mobilewright/cli@1.0.0` skill (Apache-2.0). Commands below were copied from that release; do not invent flags.

## Quick start

```bash
# read-only discovery
mobilewright-cli devices
# state-changing: explicit device required (toolkit overlay; ignore upstream auto-pick)
mobilewright-cli --device <device-id> launch com.example.app
mobilewright-cli snapshot
mobilewright-cli fill e7 "alice@example.com"
mobilewright-cli tap e9
mobilewright-cli expect visible --text "Welcome back"
```

After every action the CLI prints:

````
### Ran Mobilewright code
```js
await screen.getByRole('button', { name: 'Sign in' }).tap();
```
### Device
- Device ID: 6A557392-1480-4355-9EBC-B1D12A0F665D
- App: com.example.app
### Snapshot
- [Snapshot](.mobilewright-cli/screen-2026-09-14T20-13-21-867Z.yml)
````

Read the snapshot file to learn the refs. A snapshot line looks like
`- button "Sign in" [ref=e9] [testid="login"]`. Roles are `button`, `textfield`, `text`,
`image`, `switch`, `checkbox`, `radio`, `slider`, `progressbar`, `alert`, `combobox`, `list`, `listitem`, `tab`, `link`, `header`.
Attributes: `testid`, `placeholder`, `value`, `hidden`, `disabled`, `checked`, `selected`, `focused`.

Collect the `Ran Mobilewright code` lines to write a test: they are the exact calls
a Mobilewright test makes.

## Commands

### Devices and apps

```bash
mobilewright-cli devices
mobilewright-cli --device Pixel_9_Pro launch com.example.app   # remembered for later commands
mobilewright-cli apps
mobilewright-cli app-install ./app.apk
mobilewright-cli app-install ./app.ipa
mobilewright-cli launch com.example.app
mobilewright-cli terminate com.example.app
mobilewright-cli url myapp://checkout/42
mobilewright-cli fold half-open        # foldables: folded, half-open, open, or 0-180 degrees
```

### Reading the screen

```bash
mobilewright-cli snapshot
# find prints only matching elements, with refs
mobilewright-cli find --text "Sign in"
mobilewright-cli find --text "/sign (in|up)/i"
mobilewright-cli find --role button --name "Sign in"
mobilewright-cli find --test-id login
mobilewright-cli find --label "Password"
mobilewright-cli find --placeholder Email
mobilewright-cli find --role listitem --has-text Milk --first
mobilewright-cli find --role listitem --nth 2
mobilewright-cli screenshot
mobilewright-cli screenshot e5 -o element.png
```

### Actions

Targets are a ref (`e12`) or coordinates (`100,200`). Prefer refs from `snapshot` / `find`. Coordinates are a documented fallback only.

```bash
mobilewright-cli tap e12
mobilewright-cli doubletap e12
mobilewright-cli longpress e12
mobilewright-cli fill e7 "alice@example.com"   # tap, clear, type
mobilewright-cli type "more text"              # into the focused element, no tap/clear
mobilewright-cli press Enter
mobilewright-cli press cmd+a backspace
mobilewright-cli button HOME
mobilewright-cli button BACK
mobilewright-cli swipe up
```

### Assertions

`expect` polls until the condition holds or `--timeout` (default 5000 ms) expires. It takes
the same locator options as `find`.

```bash
mobilewright-cli expect visible --text "Welcome"
mobilewright-cli expect hidden --test-id spinner --timeout 10000
mobilewright-cli expect text "3 items" --test-id cart-count
mobilewright-cli expect contain-text "items" --test-id cart-count
mobilewright-cli expect value "alice@example.com" --placeholder Email
mobilewright-cli expect count 3 --role listitem
mobilewright-cli expect enabled --role button --name "Pay"
mobilewright-cli expect checked --role switch --name "Remember me"
```

### Logs and video

```bash
mobilewright-cli logs
mobilewright-cli logs --limit 500
mobilewright-cli logs --filter level=Error --filter process!=SpringBoard
mobilewright-cli video-start
mobilewright-cli video-start demo.mp4
mobilewright-cli video-stop
```

Video recording needs explicit human approval (toolkit overlay).

### Sessions

Use `-s <name>` to drive two devices side by side; each session keeps its own device and refs.

```bash
mobilewright-cli -s phone --device <ios-id> launch com.example.app
mobilewright-cli -s tablet --device <android-id> launch com.example.app
mobilewright-cli -s phone tap e3
```

### JSON output

`--json` prints one object per command: `{ ok, code, result, device, app, snapshot }` on
success and `{ error }` on failure. The exceptions: `devices` prints the device array,
`install` prints `{ ok, lines }`, `video-stop` prints `{ ok, video }`, and `logs` always
prints JSON lines.

## Writing a test from a session

```bash
mobilewright-cli find --placeholder Email          # screen.getByPlaceholder('Email')
mobilewright-cli fill e7 "alice@example.com"       # await screen.getByPlaceholder('Email').fill('alice@example.com');
mobilewright-cli find --role button --name "Sign in"
mobilewright-cli tap e9                            # await screen.getByRole('button', { name: 'Sign in' }).tap();
mobilewright-cli expect visible --text "Welcome"   # await expect(screen.getByText('Welcome')).toBeVisible();
```

```ts
import { test, expect } from '@mobilewright/test';

test('signs in', async ({ device, screen }) => {
  await device.launchApp('com.example.app');
  await screen.getByPlaceholder('Email').fill('alice@example.com');
  await screen.getByRole('button', { name: 'Sign in' }).tap();
  await expect(screen.getByText('Welcome')).toBeVisible();
});
```
