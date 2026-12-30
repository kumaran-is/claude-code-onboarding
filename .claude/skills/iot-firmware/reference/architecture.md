# Layered firmware architecture and board development

## Layers

```
product firmware        modes, configuration, safety policy, actuation decisions
        |
domain logic            filtering, state machines, event rules (portable, no SDK headers)
        |  narrow interfaces: clock, sensor, output, storage, transport
adapters / HAL          translate SDK and driver types into domain values
        |
BSP                     pins, polarity, buses, fitted parts for one board revision
        |
SDK and RTOS            ESP-IDF + FreeRTOS, Arduino core, Zephyr, vendor components
```

Dependencies point downward through interfaces the upper layer owns. The test: **the domain directory compiles
and runs its tests on the host with no SDK installed.** If it does not, an SDK type has leaked in.

- Pass time in. Domain code takes a monotonic timestamp or a clock interface; it never reads a tick count.
- Exchange value types that carry unit, quality (valid, missing, stale, out of range) and time. A valid zero
  and no reading are different values.
- Domain code returns a decision ("request output off, reason X"). An adapter performs it.
- Report separately: command requested, output driven, physical effect observed. Without a feedback sensor the
  third is unknown.
- Shared libraries stay free of product names, pins and product safety rules.

## When not to add a layer

- One board and one product: interfaces only where host tests need a fake.
- Reuse the SDK's drivers, network, storage, crypto and update facilities. Do not wrap an API only to rename it.
- Start as a directory or component in the existing build. A separate repository or package waits for a second
  real consumer.

## Board development

1. Record the exact module, board revision and schematic source. Chip variants differ in core count,
   peripherals, ADC behavior and pins, so check capabilities per target.
2. Put pins and polarity in one BSP file per revision. No pin numbers in domain or product logic.
3. Check boot, strapping, flash/PSRAM and USB pins against the datasheet before assigning a signal.
4. Define each output's state through power-up, reset, bootloader, flashing, panic and brownout. Software
   initialization is too late for the first of these: that needs circuit design.
5. Bring up one peripheral at a time on a harmless load, with a human operating the bench.
6. Reject an unknown board revision at build time or boot. Do not assume the newest one.

## Device roles

A product often has more than one firmware. Name each role and its constraints before sharing code.

| Question | Mains-powered controller | Battery sensor node |
|---|---|---|
| Lifetime | always running | wake, sample, report, sleep |
| Main risk | unsafe output, blocked control loop | drained cell, lost reports |
| Network loss | control continues locally | bounded pending records, recorded gaps |
| Tests to add | reset and safe-state sequences | wake sequence, awake-time cap, reset loops |

What transfers between them is usually the test seam, the data contract and the quality vocabulary, not the
scheduling or power code. Extract common code after both need the same behavior.
