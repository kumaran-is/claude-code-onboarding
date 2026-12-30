---
name: iot-firmware
description: "MCU firmware: ESP32, ESP-IDF, FreeRTOS, ISRs, watchdogs, ESPHome, Arduino, PlatformIO, Zephyr, HAL/BSP layering, firmware debugging and brownfield migration."
metadata:
  triggers: firmware, microcontroller, MCU, ESP32, ESP-IDF, FreeRTOS, ISR, watchdog, ESPHome, Arduino, PlatformIO, Zephyr, ESP-IoT-Solution, Sensor Hub, board support package, firmware migration
  related-skills: iot-hardware-sensors, iot-security, iot-testing, iot-connectivity, iot-edge, systematic-debugging
  domain: iot
  role: specialist
  scope: implementation
  output-format: code
  last-reviewed: "2026-12-29"
---

## Iron Law

**NO FIRMWARE CHANGE BEFORE THE EXACT TARGET IS IDENTIFIED: chip, board revision, SDK and version, and what the current code does. An agent builds and analyzes; a human touches hardware.**

# IoT firmware

Applies to code that runs on a microcontroller. Do not load it for Linux gateway services (`iot-edge`),
broker and contract work (`iot-connectivity`), or ordinary web, mobile and backend code. Drivers, flash
journals, power budgets, calibration and signal analytics belong to `iot-hardware-sensors`; identity, OTA,
secure boot and flash encryption to `iot-security`.

**New ESP32-S3 / ESP-IDF firmware:** `/scaffold-iot` with the `esp32-firmware` profile (template:
`assets/esp32-firmware/`; host tests, pinned-image build, QEMU, optional ESP-EMU). No other chip or framework has a
scaffold: do not invent one and present it as part of the kit.

## Prerequisites

Establish these before writing code. An unknown one is stated as unknown, never guessed.

| Item | Where to look |
|---|---|
| Chip and module (cores, flash, PSRAM) | datasheet of the fitted part, not the dev board's name |
| Board revision, pin map, boot and strapping pins, output polarity | schematic, existing board files |
| Framework, SDK and toolchain versions | build files, lockfiles, CI, container image |
| Baseline build | the current commit builds before anything changes |
| Electrical limits, safe output state, deadlines | the hardware owner; do not supply defaults |

Toolchains are not installed by this kit. A missing tool is reported as BLOCKED with the command not run.

## Safety boundaries

Agents never flash, erase, provision, burn eFuses, run OTA, open a serial or debug session, or actuate
hardware. Prepare the command and the expected output; a human runs it.

| Agent may run (on the host) | Human only |
|---|---|
| `idf.py set-target`, `build`, `size` | `idf.py flash`, `erase-flash`, `monitor`, `openocd`; `esptool`, `espefuse` |
| `esphome config`, `esphome compile` | `esphome run`, `upload`, `logs` |
| `arduino-cli compile` | `arduino-cli upload`, `burn-bootloader`, `monitor` |
| `pio run`, `pio test -e <native-env> --without-uploading`, `pio check` | `pio run -t upload` or `-t erase`, `pio test` on a board env, `pio device monitor` |
| `west build`, `west twister` on a simulated platform | `west flash`, `debug`, `attach`, `twister --device-testing` |

- `idf.py monitor` resets the target by default, so it is not a read-only action.
- Before `pio run`, read `platformio.ini`: an env's `targets` or `extra_scripts` can upload.
- A build executes scripts from the repository and its dependencies. Review an unfamiliar one first.
- Never print or commit Wi-Fi passwords, keys or `secrets.yaml`. Do not use `esphome config --show-secrets`.
- Safety functions that protect people or equipment need hardware protection and a qualified owner. Firmware
  review does not certify them.

## Which reference

| Task | Read |
|---|---|
| Layers, host-testable core, HAL/BSP, new board, device roles | `reference/architecture.md` |
| Tasks, queues, ISRs, watchdogs, deadlines | `reference/concurrency.md` |
| ESP-IDF, ESPHome, Arduino, PlatformIO, Zephyr, ESP-IoT-Solution, dependencies | `reference/toolchains.md` |
| Crash, hang, reset loop, memory, field diagnostics | `reference/debugging.md` |
| Existing firmware: assess, then migrate in steps | `reference/brownfield.md` |

## Rules for every change

- Keep the framework the project already uses. A platform change is a decision record, not a side effect.
- Product decisions live in code that compiles on the host; SDK calls live in thin adapters.
- Every queue, buffer, retry and wait has a bound and a stated behavior at the bound.
- Missing, stale or failed readings stay unknown. Never turn them into zero or "normal".
- Safety outputs do not depend on the network, flash writes or analytics.
- One owner samples each physical input.
- Verify API names and signatures against the docs for the pinned SDK version and exact chip.

## Failure handling

| Situation | Action |
|---|---|
| Build fails | keep the first error and full command; fix the cause, not by disabling checks or warnings |
| Toolchain, SDK or dependency unavailable | BLOCKED; do not swap versions to make it pass |
| Hardware behavior needed to decide | write the measurement procedure for a human; leave the result NOT RUN |
| Code and documents disagree | report both with file and line; ask which is authoritative |
| Same fix fails three times | stop and report the attempts |

## Verify

- [ ] Target chip, board revision and SDK version are stated, with their source.
- [ ] Host tests for the changed logic ran: command and pass/fail counts shown.
- [ ] Target build ran (command and exit code), or is marked NOT RUN with the reason.
- [ ] No forbidden command was run; hardware steps are listed for a human with expected results.
- [ ] Evidence is labeled by level (`iot-testing`): a successful build proves no hardware behavior.
