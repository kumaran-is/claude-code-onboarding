---
description: "Scaffold IoT projects (ESP32-S3 firmware, Python edge gateway, virtual device, MQTT broker) into a new or existing repository."
argument-hint: "[target directory] [esp32-firmware|edge-gateway|virtual-device|mqtt-infra ...]"
---

# Scaffold: IoT

**Arguments:** $ARGUMENTS (first word = target directory, default `.`; the rest = profiles).

Load the `iot-edge` skill. Application parts keep their own scaffolders (`/scaffold-python-api`,
`/scaffold-flutter-app`, `/scaffold-angular-app`, `/scaffold-spring-api`, ...).

The helper is `.claude/skills/iot-edge/scripts/scaffold_iot.py`, called `$SCAFFOLD` below. It works without
Claude Code.

All folder settings are recorded on the first run. To change one later, edit `iot.config.mk`
(`NAME ?= value`), not `--dir`.

## Steps

Put paths and names from the arguments in double quotes.

1. **Detect (read-only):** `python3 $SCAFFOLD detect --target "<dir>"`
   - `ambiguous`, or `none` with no profiles named: ask which profiles to create. Never pick a board,
     toolchain or topology for the user.
   - `esp32-firmware` is a starter for **new** ESP32-S3 / ESP-IDF firmware. Existing ESP-IDF firmware is not
     re-scaffolded: use the `iot-firmware` brownfield reference.
   - ESPHome, Arduino, PlatformIO, Zephyr and ROS 2 are detected but have no scaffold. Say so.
2. **Preview:** `python3 $SCAFFOLD scaffold --target "<dir>" --profile <p> [--profile <q>]`
   - Optional: `--dir edge|sim|infra|contracts|tests|firmware=<path>`, `--topic-prefix <name>`.
   - Show the file list. Exit 3 is a conflict and nothing is written: show the differing files. Only if the user
     wants to keep theirs, add `--keep-existing`.
3. **Apply after the user confirms:** the same command with `--apply`.
4. **Check tools:** `uv --version`, `docker info`. Report a missing tool as BLOCKED with the install step; do
   not install it silently.
5. **Verify in the target**, each with its own exit code: `make iot-edge-test`, `make iot-sim-test`, and with
   all three host profiles `make iot-integration`. With `esp32-firmware`: `make iot-esp32-test` (needs `cc`),
   `make iot-esp32-build` and `make iot-esp32-emulate` (Docker; the first run downloads several GB, so ask).
   Report PASS, FAIL, BLOCKED or NOT RUN per command.
6. **Join a workspace:** if the root has a uv workspace, say each new Python project has its own lockfile and
   ask before adding it as a member (`polyglot-monorepo` skill).

## Boundaries

- A simulator or broker run is protocol evidence only. It says nothing about firmware or hardware.
- Never flash, erase, provision, run OTA or touch a physical device from this command.
- The generated broker is for loopback testing and has no TLS.

Use instead when: `/scaffold-python-worker` for a queue or scheduled job that is not an MQTT collector.
