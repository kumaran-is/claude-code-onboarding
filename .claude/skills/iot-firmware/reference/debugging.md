# Debugging and diagnostics

Use `systematic-debugging`: root cause before fixes. For firmware, an agent reads code, builds and analyzes
captured output. A human captures from the device.

## Ask for this evidence

- Firmware version or commit, image hash, board revision, SDK version, build configuration.
- The full boot log including the reset reason, not only the last lines.
- The panic output and the matching ELF file. Addresses decoded with a different build are wrong.
- What changed, how often it happens, power source, radio state, uptime at failure.

## Triage

| Symptom | Check |
|---|---|
| Reset loop | reset reason, brownout and supply, strapping pins, panic before or after `app_main` |
| Task watchdog report | which task or core; busy loop, long blocking call, priority starvation |
| Interrupt watchdog panic | long ISR or critical section |
| Cache-related panic during flash work | ISR or its data not in IRAM/DRAM |
| Random corruption | stack overflow, buffer length, shared data without a lock, use after free |
| Slow memory decline | free heap, minimum free heap and largest free block over time |
| Lost events | queue drop counters, ISR latency during flash and radio activity |
| Works on the bench only | power, wiring, noise, timing with the monitor attached |

## Tools

- `idf.py monitor` decodes addresses (human-run; it resets the target unless `--no-reset` is given).
- Core dumps: `idf.py coredump-info` reads from the device flash by default. An agent may only analyze an
  already saved dump with `-c <file>`, on the matching build. Dumps can hold credentials: keep them out of
  Git, issues and prompts.
- `idf.py size` for static memory; compare before and after.
- JTAG and `openocd` stop the CPU: never on equipment that is actuating.

## Build diagnostics into the firmware

- Version, build id and board revision.
- Reset reason and a boot counter that cannot wear out flash in a reset loop.
- Queue drops, missed deadlines, stack and heap low-water marks.
- Sensor quality and time since the last valid sample.
- Rate-limited, leveled logs with no secrets.

A fix is verified when the failure was reproduced first and then does not recur under the same conditions. If it
cannot be reproduced, say so and describe the added instrumentation instead of claiming a fix.
