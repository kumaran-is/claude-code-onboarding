# Opt-in Mobilewright scaffold (consuming Flutter apps)

Default `/scaffold-flutter-app` stays Maestro-primary (`.maestro/`). Add this tree **only** when the project selects Mobilewright. Never add these packages to a backend-only or web-only repo, and never to Flutter production `pubspec.yaml`.

Toolkit Node is **26 LTS**. Pins: `mobilewright@1.0.0`, `@mobilewright/test@1.0.0`. `mobilewright` transitively includes `@mobilewright/driver-mobilenext`; do not import it or set `MOBILENEXT_API_KEY`.

## Layout

```text
<app>/.maestro/                 # primary E2E — do not replace
<app>/mobilewright/
  .npmrc                        # ignore-scripts=true, engine-strict=true
  package.json                  # private, Node >=26
  package-lock.json
  tsconfig.json
  mobilewright.config.ts
  tests/
  fixtures/
```

`.mobilewright-cli/`, `<app>/mobilewright/test-results/` and `mobilewright-report/` stay gitignored.

## package.json (exact pins)

```json
{
  "name": "app-mobilewright",
  "private": true,
  "type": "module",
  "engines": { "node": ">=26.0.0" },
  "devDependencies": {
    "mobilewright": "1.0.0",
    "@mobilewright/test": "1.0.0"
  },
  "scripts": {
    "test": "DO_NOT_TRACK=1 MOBILEWRIGHT_DISABLE_TELEMETRY=1 mobilewright test"
  }
}
```

Human runs `npm ci --ignore-scripts` in `<app>/mobilewright/` (lockfile committed; copy `.npmrc` with `ignore-scripts=true` and `engine-strict=true` from `tools/mobile-testing/cli/.npmrc`). Agent does not `npm i` or `npx mobilewright init`.

## mobilewright.config.ts

```ts
import { defineConfig } from 'mobilewright';

export default defineConfig({
  platform: 'ios', // or 'android'
  bundleId: 'com.example.app',
  deviceType: 'simulator', // emulator | simulator; 'real' only with a named authorized UDID
  deviceId: process.env.MW_DEVICE_ID, // required AVD/simulator id (e.g. Maestro_Pixel_6_API_33_1); never emulator-5554-only and never a name regex that can match a personal phone
  timeout: 30_000,
  viewTree: 'on-failure',
});
```

Environment for every run: `DO_NOT_TRACK=1 MOBILEWRIGHT_DISABLE_TELEMETRY=1`.

## Existing-project upgrade

1. If `<app>/mobilewright/` exists, skip (idempotent).
2. If `.maestro/` exists, leave it. Add Mobilewright only for justified extra coverage.
3. Do not overwrite stronger security settings or existing tests.

## CI

Optional job on a self-hosted or macos runner **with a simulator/emulator**. Not required on ordinary hosted runners without devices. No cloud devices. Failure artifacts (`test-results/`, screenshots) stay in the job; do not upload to unapproved services. Missing device = BLOCKED.
