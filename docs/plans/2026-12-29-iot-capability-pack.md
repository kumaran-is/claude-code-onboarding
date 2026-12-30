## Plan: IoT / embedded capability pack (Work Order 14)

**Created:** 2026-12-29
**Status:** APPROVED (owner, in session)
**Tech layers:** Python, ESP-IDF, MQTT, Claude Code harness

## Objective

Project-neutral, optional IoT support in the kit's existing `.claude/` layout, with `/scaffold-iot` creating
runnable projects in a target repository. Kit copies carry the IoT files dormant; no IoT SDK or dependency is
installed unless a profile is scaffolded.

## Delivery (three PRs, manual merge after each)

### PR 1: runnable scaffolding
- Skills `iot-edge`, `iot-connectivity`, `iot-testing`, with templates for `edge-gateway`, `virtual-device`,
  `mqtt-infra` and their local integration test.
- `scaffold_iot.py` (detect, dry run, apply, selftest), `/scaffold-iot`, `/iot-doctor`,
  `check-iot-traceability.py`, routing rows, README, toolkit lint steps.
- Done when: empty, mixed and non-IoT fixtures behave, a second run changes nothing, user files survive, and a
  freshly scaffolded project passes its tests and integration run.

### PR 2: guidance, roles and safety
- Skills `iot-firmware`, `iot-hardware-sensors`, `iot-security`; two agents, path rules, physical-operation
  guard hook.
- Skill routing proven through `/next`, `/next --auto`, `/verify` and a delegated worker in fresh sessions.

### PR 3: ESP32-S3 firmware and evidence
- `esp32-firmware` profile (ESP-IDF, FreeRTOS, MQTT), host tests, QEMU, optional ESP-EMU, HIL records,
  provisioning and OTA fixtures, `/verify` support for embedded.

## Constraints (from approval)

- No new onboarding framework and no migration of existing stacks.
- Never overwrite customizations, settings, permissions or hooks.
- No new hosted CI workflow. No weakened gate. Work Order 15, `AUTO_MERGE` and Graphify untouched.
- Physical flashing, provisioning, eFuse, OTA and production access stay human-only.
- Guidance is written only after the applicable Volery reference sections are read; no Volery product logic.

## Mutations Log

| Date | Type | Task Affected | Reason | Author |
|------|------|---------------|--------|--------|
| 2026-12-29 | reorder | PR 1, PR 3 | Owner requires `/scaffold-iot` to create runnable projects, so the Python and MQTT profiles move to PR 1 | agent |
| 2026-12-29 | replace | all | Owner: follow the existing `.claude/` layout; no `packs/`, installer or install lock. Templates live in `iot-*` skill assets; `scaffold_iot.py` copies them. PR 1 ships skills `iot-edge`, `iot-connectivity`, `iot-testing`; PR 2 the other three. Replaces the earlier installer design and its "non-IoT receives no assets" requirement | owner |
