# Sensor abstraction and peripheral drivers

## Reuse first

Use the SDK's drivers or a maintained component with a suitable license and a pinned version. A sensor hub
framework earns its place only when several sensors need shared scheduling, and after its timing and memory
cost are measured. Write a thin adapter, not a second driver.

## One acquisition owner per input

Each physical input (pin, ADC channel, counter, bus device) has exactly one component that configures and
reads it. Everyone else consumes its published samples.

- Two readers of a counter or a read-to-clear register lose events.
- Two configurators of a peripheral overwrite each other.
- A shared bus has one bus owner that serializes transactions; device drivers go through it.
- List owners in one place and reject a second claim at start-up.

## Boundary

Domain code sees a typed sample, never a vendor struct.

| Field | Meaning |
|---|---|
| `channel` | Stable logical name, not a pin number |
| `value`, `unit` | Calibrated value, or absent |
| `raw` | Optional count for diagnosis, never presented as the measurement |
| `uptime_ms` | Monotonic time of acquisition, not of publication |
| `state` | See `sensor-pipeline.md` |
| `calibration_id` | Which calibration produced the value |

## Driver rules

- Every transfer has a timeout and a bounded retry count. Return a typed error; do not return 0, the last
  value or a sentinel.
- Verify device identity and configuration at start and after a bus or power recovery.
- Interrupt handlers capture and hand off. No blocking, allocation or formatting inside them.
- Queues are bounded. Overflow is counted and reported as a gap.
- Pulse inputs need conditioning and glitch filtering chosen from measured signals; handle counter overflow.
- Analog inputs need the input range checked against the part, the converter calibration the SDK provides,
  and a separate sensor calibration.
- Respect the sensor's warm-up and minimum sampling interval after power-up or wake.

## Telling silence apart from zero

A quiet line can mean a true zero, a broken wire, an unpowered sensor or a signal below the sensor's range.
Software cannot separate these without a hardware means to do so: a supply or line-health signal, a
diagnostic reply, a live-zero output, or an independent measurement. If the board has none, record that the
condition is indistinguishable and report "can't tell".

## Tests

Fake the peripheral behind the adapter and cover: normal read, timeout, not present, wrong identity, garbage
or checksum error, saturated input, overflow, recovery after reconnect. Host tests prove the handling, not the
electrical behavior.
