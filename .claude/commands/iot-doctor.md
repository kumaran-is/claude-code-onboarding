---
description: "Read-only IoT check: detect embedded and IoT technologies, missing tools and unsupported profiles."
argument-hint: "[project directory]"
---

# IoT doctor

**Arguments:** $ARGUMENTS (project directory, default `.`). Read-only: install nothing, change nothing, connect
to no device or cloud service.

1. `python3 .claude/skills/iot-edge/scripts/scaffold_iot.py detect --target "<dir>"` (keep the quotes)
2. Report, in this order:
   - **Status:** `positive`, `ambiguous` (ask the user to confirm) or `none` (say this is not an IoT project and
     stop).
   - **Technologies** with their evidence files.
   - **Tools:** `uv`, `docker`, `make`, `cc` present or missing. For detected firmware also report whether `idf.py`,
     `esphome`, `pio`, `arduino-cli` or `west` is on PATH.
   - **Support:** what has a scaffold profile today (new ESP32-S3 / ESP-IDF firmware, edge gateway, virtual device, MQTT broker) and what is
     guidance only or not supported yet, per `.claude/skills/iot-testing/reference/capabilities.json`.
   - **Hardware guard:** `hardware_guard` from the same output. On `MISSING` in a project with firmware or hardware,
     warn that nothing blocks flash, erase or OTA commands, and name the `PreToolUse` entry to copy from the kit's
     `.claude/settings.json`. Do not edit settings.
3. Suggest the next command. Do not run it.
