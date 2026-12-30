# Board and resource qualification

A firmware build that compiles for a chip family says nothing about a particular board.

## Sources of authority

| Question | Authority |
|---|---|
| What is connected to which pin, rail and connector | Schematic and bill of materials for that board revision |
| Electrical limits, timing, boot-time pin behavior | Datasheets and errata for the exact part numbers |
| SDK behavior | Official documentation for the pinned SDK version and target |
| What was actually assembled | Inspection of the physical board by a qualified human |

A development-board guide, a photo, a silkscreen label or a similar product is a lead to check, not an
authority. When the schematic and the board disagree, the check is BLOCKED until the difference is explained.
An unknown limit blocks every claim that depends on it. Do not fill it with a typical value.

## Before writing a pin map

- Voltage level and current of each signal in both directions, including what a sensor outputs when faulty.
- Pins with a boot, strapping, flash, debug or memory role on this module.
- State of every output during reset, boot, update and crash. A load must stay safe while firmware is absent.
- Shared buses, addresses, DMA channels, timers and interrupt sources.
- Which signals survive sleep and which can wake the device.

## Resource fit

Set a budget from the project's needs, then measure on the target. Record the build configuration with each
number.

| Resource | Evidence |
|---|---|
| Flash and static RAM | Size report of the exact build |
| Heap | Minimum free heap and largest free block after a long run |
| Task stacks | High-water mark per task under worst-case input |
| CPU and latency | Worst observed time from input change to handled event, under radio and storage load |
| Storage | Bytes per record times rate times required offline duration |
| Energy | Measured current per state (`sleep-power.md`) |

Host-side timing and emulator figures are estimates. Label them as such. Optimize only a measured shortfall.

## Qualification record

One record per board revision and build. Keep it in the project, not in this skill.

```yaml
board_revision: <as printed and as in the schematic>
hardware_serial: <unit tested>
build_digest: sha256:<image>
sdk: <name and exact version>
configuration_digest: sha256:<build and runtime configuration>
documents: [<schematic rev>, <datasheets and errata revs>]
operator: <person>
date: <ISO 8601>
instruments: [<model, calibration reference>]
checks:
  - id: input-limits
    status: PASS | FAIL | BLOCKED | NOT RUN
    limit: <value and source document>
    measured: <value or null>
    evidence: <log, capture or photo path>
    reason: <required unless PASS>
```

- **PASS**: ran on this board and image, met a documented limit, evidence attached.
- **FAIL**: ran and missed the limit.
- **BLOCKED**: cannot run or judge (no limit, document, instrument or approval).
- **NOT RUN**: runnable but not run.

The overall result is PASS only when every required check is PASS. A new board revision, part substitution,
image digest or configuration digest makes earlier results history: re-run, or record the reviewed reason a
check is unaffected and keep its status tied to the original build.
