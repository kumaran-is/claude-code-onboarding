# Sensor pipeline

```
acquire -> calibrate -> validate quality -> filter -> evaluate -> report
```

Each stage keeps the state it received or makes it worse. No stage upgrades a bad sample to a good one.

## Calibrate

- Identify each calibration: sensor, hardware revision, method, reference used, date, range covered.
- Apply it once. Convert units once, at a named boundary.
- A replaced sensor, board or installation invalidates the calibration and any learned baseline.
- Calibration against a physical reference is done by a qualified human.

## Quality states

| Device state | Meaning | Contract `quality` | `value` |
|---|---|---|---|
| valid | Fresh, calibrated, in range, sensor present | `ok` | number |
| disconnected | Absent, unpowered or not answering | `missing` | null |
| stale | Older than the channel's maximum age | `missing` | null |
| uncalibrated | No applicable calibration | `missing` | null |
| suspect | Stuck, inconsistent or warming up | `missing` | null |
| out of range | Outside the range the sensor or calibration covers | `out_of_range` | number or null |

- A verified zero is `ok` with `value: 0`. Missing is null. Never substitute zero, NaN, the previous value or a
  default.
- The v1 contract cannot carry why a value is missing. Keep the reason in device logs or diagnostics. If
  consumers must see it, that is a contract change through `iot-connectivity`, not a side schema.
- Publishing and receipt are not observation. Consumers age a sample from its observation time; with
  `observed_at` null, age cannot be taken from the arrival time.

## Filter and statistics

Keep raw samples or counts long enough to diagnose. Compute only from valid samples.

| Tool | Definition | Watch for |
|---|---|---|
| Moving average or median | Over a fixed window of valid samples | Averaging hides spikes; never the only protective input |
| EWMA | `m = m + a * (x - m)`, `0 < a <= 1` | State the seed; irregular sampling needs a time-based `a` |
| Stable variance | Welford: `n += 1; d = x - mean; mean += d / n; m2 += d * (x - mean)` | `n < 2` has no sample variance; do not use sum of squares minus squared sum |
| Z-score | `z = (x - mean) / max(sigma, sigma_floor)` | Floor comes from resolution and noise; require a minimum count |
| Hysteresis | Separate enter and clear limits | One limit chatters |
| Persistence | Condition holds for a monotonic duration and a minimum count of valid samples | A missing sample breaks continuity |

A large z-score is a deviation, not a cause and not a probability. Keep absolute physical limits alongside
relative ones; near a zero baseline use absolute limits.

## Baselines

Key a learned baseline by the things that change what is normal (unit, operating mode, calibration and
configuration version). Learn only from valid, settled, unsuspicious data. Freeze it while a fault is open,
and keep an approved commissioning reference separate so slow drift cannot become the new normal. No
determinism without a fixed update order, seed and reset rule.

## Evaluate and report

- Rules are versioned and take the clock as input. Same trace, configuration and version give same output.
- Report the observation, then the possible causes. Do not name a cause the sensors cannot separate.
- Keep supporting evidence, contradicting evidence and missing prerequisites with each result.
- Status is one of: observed normal (fresh valid evidence for a named capability, no open fault), fault or
  possible fault, can't tell, not monitored. Coverage is shown separately from condition.
- Missing data never clears a fault. Clearing needs positive recovery evidence.
- A command is not a physical response. Record separately: requested, output changed, effect verified by an
  independent measurement. Without the last, the effect is unknown.
