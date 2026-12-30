# Frameworks, build systems and dependency governance

Commands below are taken from official docs and were **not executed** when this file was written (no embedded
toolchain was installed). Check them against the version the project pins.

## Choosing

Keep what the project uses. For a new project, decide on: chip support, timing control, security and update
features, license, team skill, and support lifetime. Record the choice and its exit cost.

| Option | Fits | Check first |
|---|---|---|
| ESP-IDF | Espressif products needing control of RTOS, security, OTA | SDK branch support window |
| ESPHome | configuration-driven devices, bench proofs | C++ runtime is GPLv3, Python is MIT: legal review before distributing a product |
| Arduino-ESP32 | existing sketches and libraries | LGPL-2.1 core; library quality varies |
| PlatformIO | multi-board builds and test runner | which core versions its platform package ships |
| Zephyr | several silicon vendors, devicetree | board support level and blobs |

## ESP-IDF

```bash
idf.py set-target esp32s3     # clears the build directory and regenerates sdkconfig
idf.py build
idf.py size
```

Commit `sdkconfig.defaults` and the partition table source. A partition table or bootloader change on fielded
devices needs its own recovery plan.

Components: `idf_component.yml` declares dependencies, `idf.py add-dependency namespace/name<range>` adds one,
and `dependencies.lock` records the resolved versions. Commit the lock when dependencies come from the registry
or Git; local path dependencies can make it machine-specific. Never edit the lock or `managed_components/`.
`idf.py update-dependencies` is a deliberate change with its own review.

Host tests: the `linux` target is a preview (`idf.py --preview set-target linux`, then `idf.py build`), runs
single-core and supports only some components. Plain host tests of the domain core need none of it.

## ESP-IoT-Solution and Sensor Hub

Add single components from the registry, not the whole repository. Check the branch's supported ESP-IDF range.
Sensor Hub (`sensor_hub`) manages polling or interrupt acquisition and delivers events for supported sensor
classes. Use it when the sensor has a supported driver and its timing fits; a timing-critical counter or
capture path can stay on the native driver. Do not run both on one input. It is not a safety layer.

## ESPHome

```bash
esphome config device.yaml    # validate; secrets are redacted
esphome compile device.yaml
```

- Pin the ESPHome version in CI or a container. Pin `external_components` with `ref:`; without it the default
  branch is used.
- Treat lambdas and external components as code: review and test them.
- Keep complex logic in plain C++ headers that host tests can compile.
- List the control, OTA and web interfaces the YAML exposes, and remove the ones the product does not need.

## Arduino

```bash
arduino-cli compile --profile <name> <sketch-dir>
```

`sketch.yaml` profiles pin the board (`fqbn`), platform and library versions. Arduino can also be an ESP-IDF
component (`idf.py add-dependency "espressif/arduino-esp32<range>"`): pick the matching pair of core and IDF
versions from its docs, which also require a 1000 Hz FreeRTOS tick.

## PlatformIO

```bash
pio run -e <env>
pio test -e <native-env> --without-uploading          # host tests
pio test -e <board-env> --without-uploading --without-testing   # build test firmware only
pio check -e <env>
```

Pin the platform (`platform = platformio/espressif32@<version>`) and `lib_deps` versions. The official
Espressif platform has lagged the upstream Arduino core, and a community fork (pioarduino) exists: check the
current state, and treat a fork as a new dependency to review.

## Zephyr

```bash
west build -b <board> <app-dir>       # for example esp32s3_devkitc/esp32s3/procpu
west build -b native_sim <app-dir>    # host executable; documented for Linux
west twister -T <test-dir> -p native_sim
```

Hardware is described in devicetree and features in Kconfig; prefer overlays to editing board files. Pin
project revisions to tags or SHAs in `west.yml` (`west manifest --freeze` writes a SHA-pinned manifest).
Espressif targets also need `west blobs fetch hal_espressif`: binary blobs belong in the license review.

## Dependency governance

For each component or library record: source, exact version or commit, license and notices, supported SDK and
chips, maintenance state, flash/RAM cost, known advisories, owner and replacement plan.

- Pin versions; no floating branches in a release build.
- Prefer upstream extension points to forks. A fork records its patch, upstream issue, owner and exit.
- One upgrade per change, with the target build and tests rerun.
- Archive the lockfiles, toolchain versions and image hash of every release. Keep signing keys out of the
  repository and the build logs.
- Generate an SBOM (for ESP-IDF, `esp-idf-sbom`) and triage its findings.
