# Implementation notes — Enterprise Flutter mobile testing upgrade

Seeded 2026-12-05 during Phases 2–3 of the approved plan. Append-only after this seed.

---
### 2026-12-05T21:56Z — Dual-stack Mobilewright versions

**Category:** tradeoff
**Context:** `@mobilenext/mobile-mcp@1.0.21` depends on `mobilewright@^0.0.73`; standalone CLI/Test pin is `1.0.0`.
**Files:** `.mcp.json` (human-applied), `tools/mobile-testing/` (if lockfile is applied), `.claude/skills/flutter-mobile/reference/flutter-device-automation.md`
**Options considered:**
- A: Force MCP to resolve Mobilewright 1.0.0 — rejects independent MCP tree; untested by vendor.
- B: Keep MCP 0.0.73 transitive and pin CLI/Test 1.0.0 separately — two stacks, documented residual.
**Chosen:** B — plan forbids forcing MCP's tree to 1.0.0.
**Confidence:** high
**Needs human review:** yes — operators must not assume MCP snapshots match CLI/Test locators 1:1.

---
### 2026-12-05T22:05Z — Node 26.14.0 LTS is the active toolkit baseline

**Category:** decision
**Context:** Follow-up approval overrides “do not upgrade host Node”. Official current Lithium LTS is 26.14.0 (nodejs.org 2026-11-30). nvm already had 26.13.1; Hermes Agent ships Node 22.22.3 via `~/.local/bin` and was shadowing nvm.
**Files:** `.nvmrc`, `.node-version`, `CLAUDE.md`, `README.md`, `tools/mobile-testing/`
**Options considered:**
- A: Keep documenting 26.13.x because many skill evidence lines were verified on 26.13.1.
- B: Pin the toolkit baseline to 26.14.0; leave historical “verified on 26.13.1” evidence intact; do not rewrite Docker digests until re-resolved.
**Chosen:** B. Installed `nvm install 26.14.0` / `nvm alias default 26.14.0`. npm 11.21.3 ships with it. Historical 26.13.1 verification records stay. Flutter/Dart/Android SDK/Xcode unchanged.
**Confidence:** high
**Needs human review:** yes — zshrc must call `nvm use default` after Hermes PATH prepends so `node` is 26.14.0 in new shells.

---
### 2026-12-05T22:05Z — Split CLI vs MCP lockfiles

**Category:** tradeoff
**Context:** A single `tools/mobile-testing/package.json` with both `@mobilewright/cli@1.0.0` and `@mobilenext/mobile-mcp@1.0.21` hoisted `mobilewright@0.0.73` to the top level (MCP's range), hiding CLI 1.0.0's independent tree.
**Files:** `tools/mobile-testing/cli/`, `tools/mobile-testing/mcp/`
**Chosen:** Separate lockfiles. CLI tree is `@mobilewright/cli@1.0.0` + `@mobilewright/core@1.0.0` + `driver-mobilecli@1.0.0` (no `driver-mobilenext`). MCP tree keeps `mobilewright@0.0.73` including transitive `driver-mobilenext@0.0.73` (do not import/enable).
**Confidence:** high
**Needs human review:** no

---
### 2026-12-05T22:20Z — CHANGELOG.md proposal (do not apply until final approval)

**Category:** decision
**Context:** User forbade editing CHANGELOG.md until final approval. Proposed addition under existing `[1.0.0] - 2026-11-27`.
**Proposed bullets (not applied):**

### Added
- Native Flutter testing hierarchy: Maestro primary deterministic E2E; Mobile Next MCP and Mobilewright CLI/Test complementary. Official `mobilewright-cli` and `mobilewright-write-tests` skills vendored from 1.0.0 with a security overlay.
- Toolkit-managed split lockfiles in `tools/mobile-testing/{cli,mcp}` for `@mobilewright/cli@1.0.0` and `@mobilenext/mobile-mcp@1.0.21` (independent `mobilewright@0.0.73` MCP tree).
- `.nvmrc` / `.node-version` pin Node.js 26.14.0 LTS.

### Changed
- Replaced exclusive “Maestro only” Flutter E2E policy with Maestro-primary complementary automation. Browser Playwright remains forbidden as a native substitute.
- Mobile Next MCP registration prepared at 1.0.21 with telemetry opt-outs; hash remains fail-closed until human `--approve`.
- Maestro CLI/CI pin 2.13.0.
- Toolkit Node baseline 26.13.x → 26.14.x LTS (historical 26.13.1 evidence lines retained).

### Security
- Explicit `settings.json` denies for Mobile Next cloud, clipboard, URL, install/uninstall, clear-data, recording, location, and `get_more_tools`.
**Needs human review:** yes — do not edit CHANGELOG.md until asked.

---
### 2026-12-05T21:56Z — MCP hash is human-approved only

**Category:** assumption
**Context:** `.mcp.json` pin bump 1.0.19 → 1.0.21 plus telemetry env.
**Chosen:** Agent prepares the exact JSON; does not run `session-mcp-governance.sh --approve`. Drift remains fail-closed until a human approves.
**Confidence:** high
**Needs human review:** yes — apply `.mcp.json` and run `--approve` from a human TTY.

---
### 2026-12-05T22:45Z — Closure verification (no commit)

**Category:** procedure
**Context:** Final verification round. Independent review found `mobile_batch_commands` bypassed the deny list and GUI-launched `node` was Hermes 22.
**Chosen:** Deny `mobile_batch_commands` and Maestro cloud tools; add `tools/mobile-testing/bin/node` launcher; put `tools/mobile-testing/` on the control plane; Maestro MCP analytics env; iOS Semantics fixture via authorized `CC_SCAFFOLD=scaffold-flutter-app flutter create` in `/tmp`.
**Evidence:** iOS Maestro CLI increment flow exit 0; Mobilewright Test 1.0.0 `tsc --noEmit` + 1 passed; MCP 1.0.21 protocol tools/list (35) and identifier mapping; `getByTestId('increment_button')` after removing ancestor `ValueKey`. Android APK install FAIL (`Requested internal only, but not enough space` / earlier package-service broken pipe). MCP hash still drifted; `--approve` not run. This Cursor session still has `npm exec @mobilenext/mobile-mcp@1.0.19`.
**Confidence:** high
**Needs human review:** yes — human `--approve` then restart the Claude Code/Cursor session so native MCP lifecycle loads the launcher + 1.0.21.

---
### 2026-12-05T23:05Z — Android closure + screenshot cwd + CHANGELOG

**Category:** procedure
**Context:** Final Android verification. Medium_Phone_API_36.1 package service was dead / `/data` 92%+; AVD not wiped. Used existing `Maestro_Pixel_6_API_33_1` (API 33 google_apis, 3.2G free). Split arm64 APK 82MB installed.
**Chosen:** MCP launch wrapper `tools/mobile-testing/bin/mobile-mcp` sets cwd to `tools/mobile-testing/artifacts` so 1.0.21 `validateOutputPath` rejects repo source writes. `/tmp` remains vendor-allowed (MEDIUM residual). Maestro MCP YAML `run` returned in 19s with Android driver port 7001 startup timeout — CLI remains deterministic owner (MCP PARTIAL). Did not `--approve`. Did not commit: stored hash still 601acbd3… vs current 5b681232….
**Evidence:** Maestro CLI increment.yaml exit 0 on `--udid emulator-5554` / AVD `Maestro_Pixel_6_API_33_1`. MCP 1.0.21 protocol: launch, identifiers, tap Count 0→1, screenshot artifacts allowed / repo denied. MW CLI getByTestId+getByRole exit 0. MW Test 1 passed (9.7s). iOS 26.4 evidence retained. CHANGELOG.md updated under `[1.0.0] - 2026-11-27`.
**Confidence:** high
**Needs human review:** yes — `bash .claude/hooks/session-mcp-governance.sh --approve` from a human TTY, session restart, then commit/push.

---
### 2026-12-05T23:10Z — GHSA-ghv9-86vm-4v8m in MCP contract-test fixture

**Category:** security
**Context:** `npm audit` on `.claude/skills/mcp-builder/scripts/contract-test` reported 1 critical. Not in `tools/mobile-testing/{cli,mcp}` (0 vulns).
**Finding:** `cross-spawn@7.0.6` via `@modelcontextprotocol/client@2.4.0` (`^7.0.5`). Advisories: CRITICAL `GHSA-ghv9-86vm-4v8m` (Windows batch command injection); HIGH `GHSA-m6qr-m48x-3xhh`, `GHSA-w3gc-668g-rf8f`. Identical lockfile at baseline `74172cb`. This upgrade did not change the fixture. No prior approved exception. Windows-only; local skill fixture shipped under `.claude/`, not a production MCP process.
**Chosen:** `overrides: { "cross-spawn": "7.1.1" }` (satisfies `^7.0.5`, covers all three ranges; no MCP SDK bump). Do not treat as a severity downgrade of the original advisory.
**Confidence:** high
**Needs human review:** no — compatible pin inside the fixture lockfile.

