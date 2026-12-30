# ESP32-S3 starter (ESP-IDF 6.1.1, FreeRTOS, MQTT)

It samples a **simulated** sensor, publishes the shared telemetry contract and keeps each sample until the
gateway acknowledges it.

| Command (project root) | What it checks | Needs |
|---|---|---|
| `make iot-esp32-test` | portable logic under sanitizers, and its JSON against the gateway's contract | `cc`, `uv` |
| `make iot-esp32-build` | the ESP32-S3 image | Docker |
| `make iot-esp32-emulate` | the firmware booting in QEMU; with the gateway and broker scaffolded, real MQTT delivery | Docker, `uv` |

### Optional: ESP-EMU

`make iot-esp32-espemu` runs the same image on Espressif's second emulator (Apache-2.0; verified with 1.7.0).
Nothing downloads it for you: take the `*-unknown-linux-gnu` archive for your Docker architecture and
`SHA256SUMS` from the espressif/esp-emulator releases, check it with `shasum -a 256 -c`, unpack it, and run
`ESP_EMU=/path/to/esp-emu make iot-esp32-espemu`. It runs in a container with no network.

The emulator builds turn off the secondary USB-Serial-JTAG console: under QEMU the firmware otherwise hangs
before `app_main`, waiting for a clock that is not emulated.

The first Docker run downloads the pinned ESP-IDF image (several GB). Components are pinned in
`main/idf_component.yml`; commit the `dependencies.lock` the build writes.

## Layout

- `components/domain/`: no ESP-IDF headers. Telemetry, reading quality, a bounded outbox, update eligibility.
- `main/`: one task owns the outbox; network is none, emulated Ethernet (QEMU) or Wi-Fi.
- `host_test/`, `tools/firmware_test.py`.

## Before real hardware

Flashing and monitoring are done by a person, in their own terminal. Run `idf.py menuconfig` for Wi-Fi,
broker and credentials; `sdkconfig` then holds secrets and must stay out of git. **Do not run
`idf.py save-defconfig` with credentials set:** it writes them into `sdkconfig.defaults`, which is committed.
`make iot-esp32-build` uses your `sdkconfig` when there is one; the emulator targets always use their own.

Not included: a real sensor driver, device provisioning, TLS, signed updates, secure boot, flash encryption,
persistent outbox and trusted time. `components/domain/update_policy.c` decides eligibility only; it downloads
and writes nothing. Emulation says nothing about radio, power, timing or sensor accuracy.
