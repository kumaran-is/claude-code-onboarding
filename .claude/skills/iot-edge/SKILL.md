---
name: iot-edge
description: "IoT edge gateway (Python, Linux, Raspberry Pi): MQTT telemetry collector, durable store-then-ack, /scaffold-iot."
metadata:
  triggers: IoT, edge gateway, telemetry collector, Raspberry Pi gateway, scaffold iot, iot doctor, offline edge
  related-skills: iot-connectivity, iot-testing, python-dev, docker
  domain: iot
  role: specialist
  scope: implementation
  output-format: code
  last-reviewed: "2026-12-29"
---

## Iron Law

**NEVER ACKNOWLEDGE TELEMETRY BEFORE IT IS COMMITTED TO STORAGE. A broker PUBACK is not durable admission.**

# IoT edge gateway

Applies to a project that has, or wants, a process collecting device data over MQTT. Do not load it for
ordinary web, mobile or backend work.

## Scaffold

`/scaffold-iot` runs `scripts/scaffold_iot.py`, which also works without Claude Code:

```bash
python3 .claude/skills/iot-edge/scripts/scaffold_iot.py detect --target <dir>
python3 .claude/skills/iot-edge/scripts/scaffold_iot.py scaffold --target <dir> --profile edge-gateway   # dry run
```

| Profile | Creates | Template owner |
|---|---|---|
| `edge-gateway` | collector with SQLite journal, tests | `assets/edge-gateway/` |
| `virtual-device` | seeded simulator, tests | `iot-testing` |
| `mqtt-infra` | loopback Mosquitto with per-device rules | `iot-connectivity` |
| `esp32-firmware` | ESP32-S3 ESP-IDF starter, hardware record and enrollment fixtures | `iot-firmware` |

The three host profiles together also add a real-broker integration test. Needs `uv` (Python 3.14) and, for the broker,
Docker. Folders and the topic prefix are set with `--dir key=path` and `--topic-prefix`, recorded in
`iot.config.mk`. The first test run creates `uv.lock`; commit it.

## Rules when you change the gateway

- Order is: validate, check identity against the topic, commit, then application ack, then PUBACK.
- Storage failure or a full journal: acknowledge nothing and exit, so unacknowledged messages come back.
- `(device_id, boot_id, seq)` is the identity. Same key and content is a duplicate; different content is rejected.
- Report sequence gaps. Never fill them, and never show a missing reading as zero.
- One collector owns a topic space. Two collectors acknowledging the same data need an approved handover design.
- Off loopback the broker needs TLS and per-device credentials.
- A screen or UI is a separate process that reads a projection. Its crash must not stop collection, and stale
  data must be shown as stale.

## Not covered

Retention, cloud sync, service units, certificates, and anything about physical hardware. Say so rather than
implying it.

## Verify

```bash
python3 .claude/skills/iot-edge/scripts/scaffold_iot.py --selftest   # in the kit
make iot-edge-test                                                   # in a scaffolded project
```
