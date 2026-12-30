# Sleep, wake and power budgets

## Decide what must stay observed

Sleeping removes observation. A device that samples periodically gives periodic evidence, not continuous
detection. State the longest event that can be missed. Continuous requirements need an always-powered path
that has been qualified for them.

## Sleep depth

On ESP32 (ESP-IDF v6.1.1 sleep-mode page; other targets differ, so check yours):

| Mode | Retained | Consequence |
|---|---|---|
| Light sleep | CPU and most RAM state, clocks gated | Resumes where it stopped |
| Deep sleep | RTC controller, ULP coprocessor, RTC memories | Most RAM and digital peripherals are lost; initialize again |

After deep sleep, treat the wake as a new boot: new `boot_id`, sequence restarted, unless the project's
contract owner has defined and tested a retained identity, sequence and monotonic time.

## Wake sources

- List each source, its condition and the pins it needs. Confirm the board routes them.
- Read the wake cause early (on ESP-IDF, the `esp_sleep_get_wakeup_cause` family) and handle "unknown" and
  multiple causes.
- Always keep a bounded timer wake as a way back.
- Check the condition is not already true before sleeping, or the device wakes in a loop.
- Before sleep: commit storage, settle or stop radio and buses, put outputs in their documented safe state.
- After wake: allow sensor warm-up and discard samples taken before it completes.
- Persistence and hysteresis state either survives in retained memory or restarts. Never assume continuity
  across a gap.

## Budget

```
average current = sum(current_in_state * time_in_state) / period
energy per day  = average current * supply voltage * 24 h
runtime         = usable capacity / average current
```

List every state (deep sleep, wake and boot, sensor warm-up, sampling, radio connect, transmit, failed
connect and retry) and include regulator and board quiescent draw. Usable capacity allows for temperature,
ageing, peak current and cut-off voltage.

Datasheet values give an estimate, labelled as one. A claim about runtime needs a human measurement of the
whole board with suitable instruments, bound to board revision and build digest. Include the bad case: no
network. Retries with backoff and a maximum awake time stop an outage from draining the supply.
