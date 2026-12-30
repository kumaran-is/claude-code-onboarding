---
name: iot-hardware-sensors
description: "Embedded hardware and sensors: board qualification, peripheral drivers, flash/NVS journal, power loss, sleep budgets, calibration, filtering, anomaly statistics, trace replay, TinyML."
metadata:
  triggers: temperature sensor, calibrate sensor, noisy readings, sensor driver, board bring-up, datasheet, ADC calibration, I2C, SPI, NVS, flash journal, power loss, deep sleep, wake source, power budget, sensor fusion, EWMA, hysteresis, stale sensor, trace replay, TinyML
  related-skills: iot-connectivity, iot-testing, iot-edge, systematic-debugging
  domain: iot
  role: specialist
  scope: implementation
  output-format: code
  last-reviewed: "2026-12-29"
---

## Iron Law

**NO HARDWARE CLAIM WITHOUT A KNOWN BOARD AND MEASURED EVIDENCE. Unknown is BLOCKED or "can't tell", never zero, normal or healthy.**

# IoT hardware and sensors

Applies to a project that reads physical sensors or runs on a specific board. Do not load it for ordinary web,
mobile or backend work. The project's own schematic, datasheets, contracts and safety rules win over this skill.

## Pick the reference

| Task | Read | Capability |
|---|---|---|
| New board or revision, limits, resource fit, qualification record | [board-qualification.md](reference/board-qualification.md) | EMB-08, EMB-15 |
| Sensor abstraction, drivers, buses, one owner per input | [drivers.md](reference/drivers.md) | EMB-06, EMB-08 |
| Flash, NVS, journal, power loss | [storage-power-loss.md](reference/storage-power-loss.md) | EMB-09 |
| Sleep, wake sources, energy budget | [sleep-power.md](reference/sleep-power.md) | EMB-10 |
| Calibration, quality states, filters, statistics, rules, evidence | [sensor-pipeline.md](reference/sensor-pipeline.md) | EMB-22 |
| Trace replay, golden data, TinyML | [replay-tinyml.md](reference/replay-tinyml.md) | EMB-22 |
| Preparing a repeatable production build (optional) | [manufacturing-readiness.md](reference/manufacturing-readiness.md) | optional |

## Order of work

1. Identify the exact board revision, part numbers and the documents that govern them. Missing: BLOCKED.
2. Write the event statement: when X is observed, in operating context Y, with quality Q, for duration T,
   record or report Z. List how the input can fail before writing the happy path.
3. Keep the math and rules in host-testable code with no vendor SDK imports. Clock, sensor and storage are
   injected.
4. Prove logic on the host, then ask a qualified human to measure on the board.
5. Record results per level (`iot-testing`: L1 host to L4 hardware). One level never proves another.

## Safety boundaries

- A qualified human does all physical work: wiring, powering, flashing, erasing, fuse or key programming,
  calibration against a reference, fault injection, and any actuator or load operation.
- An agent may write code and test plans and analyze captured logs. It does not operate hardware.
- Mains voltage, pressurized or moving equipment, batteries, heat and outdoor installation need qualified
  design review. This skill gives no wiring or protection design.
- Analytics report evidence. They do not authorize actuation; a protective action needs its own approved,
  independently tested device-local policy.

## Failure handling

| Situation | Do |
|---|---|
| Rating, pin function or sensor range unknown | Mark BLOCKED, name the missing document. Do not assume a development-board default |
| Read fails, times out or the sensor is absent | Publish no value, state why, keep the previous fault open |
| Calibration missing or for another part | Do not publish a normal reading |
| Storage full, corrupt or interrupted | Keep what is valid, record the gap. Never erase to make the error go away |
| Host tests pass, hardware not run | Report hardware as NOT RUN |
| Three failed bring-up attempts | Stop, hand the captured evidence to the human (`systematic-debugging`) |

## Telemetry

Use the project's contract. Without one, use
`.claude/skills/iot-connectivity/assets/contracts/telemetry.v1.schema.json`. Its wire states are `ok`,
`missing` and `out_of_range`. The finer device states are mapped onto them in
[sensor-pipeline.md](reference/sensor-pipeline.md). Do not create a second schema.

## Verify

- [ ] Board revision, build digest and governing documents are named in the qualification record.
- [ ] Every check is PASS, FAIL, BLOCKED or NOT RUN, with evidence for each PASS.
- [ ] Each input has one acquisition owner.
- [ ] Tests cover true zero, disconnected, stale, uncalibrated, out of range and recovery.
- [ ] Missing data cannot clear a fault or produce a healthy result (planted flaw turns a test red).
- [ ] Golden replay matches within the stated tolerance.
- [ ] Project test command exits 0; hardware results are reported separately.
