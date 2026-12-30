---
name: iot-testing
description: "IoT and firmware test levels: host tests, emulation, virtual devices with a real broker, hardware-in-the-loop evidence."
metadata:
  triggers: virtual device, device simulator, IoT integration test, firmware testing levels, HIL, hardware-in-the-loop, QEMU, ESP-EMU
  related-skills: iot-edge, iot-connectivity, test-driven-development
  domain: iot
  role: specialist
  scope: implementation
  output-format: code
  last-reviewed: "2026-12-29"
---

## Iron Law

**EVIDENCE COUNTS ONLY AT THE LEVEL IT RAN: a build is not an emulation, a simulation is not hardware, and an unrun test is NOT RUN.**

# IoT testing

| Level | Question | Proves nothing about | Kit support |
|---|---|---|---|
| L1 host tests | Is the logic right with fake clock, sensors, storage, network? | timing, peripherals, radio | gateway, simulator and `make iot-esp32-test` |
| L2 emulation | Does the real firmware image boot and behave on an emulated target? | unsupported peripherals, power, radio | `make iot-esp32-emulate` (QEMU); optional `iot-esp32-espemu` |
| L3 virtual system | Do contracts and services work end to end with a real broker? | the firmware itself, sensors | `make iot-integration`; `iot-esp32-emulate` adds the emulated firmware |
| L4 hardware | Is the physical device correct? | fleet reliability, certification | human-run only |

## Writing tests

- Fake the clock and seed the data; a time-dependent test is a flaky test.
- Cover nominal, boundary, invalid, disconnected, stale, true zero and recovery.
- Make each new safety or delivery check fail once by planting the flaw it guards against. Acknowledging before
  storing must turn the integration run red.
- Shared valid and invalid fixtures are the cross-language contract test.
- Report PASS, FAIL, BLOCKED or NOT RUN per level. A skipped critical test is not a pass.

## Virtual device (`assets/virtual-device/`)

Deterministic scenarios (`nominal`, `sensor-missing`, `duplicate`, `reorder`) over a loopback broker only.
Add a scenario by extending `scenario.py` and its test; do not build a second simulation source.

## Hardware (L4)

Agents may draft plans and analyze captured logs. A qualified person operates the hardware: no agent flashing,
erasing, provisioning, eFuse, OTA, relay or fixture control. A record names board revision, image hash,
fixture, approved limits, measurements, operator and result. Missing approval, hardware or limits is BLOCKED.
A pass for one firmware or board revision does not carry to another.

Template: `assets/hil/record.template.json`; `check_record.py RECORD --image BIN` rejects an incomplete record or one
for a different image. It cannot tell whether the test was really run.

## Capability status

`reference/capabilities.json` records what exists for each of the 25 capability ids. Validate with
`python3 .claude/scripts/check-iot-traceability.py --check`.

## Verify

```bash
make iot-sim-test && make iot-integration
```
