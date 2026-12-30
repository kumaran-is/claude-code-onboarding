# RTOS concurrency: FreeRTOS on ESP-IDF

Checked against ESP-IDF stable docs for ESP32-S3 and the FreeRTOS-Kernel headers. Confirm for your pinned
version and target. Other RTOSes share the principles, not the API names.

## ESP-IDF differs from vanilla FreeRTOS

- Task stack sizes are in **bytes**.
- It is SMP on dual-core chips. `xTaskCreate` makes an unpinned task; `xTaskCreatePinnedToCore` pins one.
  Pin only for a measured reason, and check the chip has a second core.
- Critical sections take a spinlock: `taskENTER_CRITICAL(&lock)`, with `_ISR` variants. They mask interrupts
  on the local core only. Keep them short, with no blocking and no FreeRTOS calls inside.

## Design the task set first

For each task write down: trigger, deadline, priority, stack budget, what it may block on, and what happens
when it is late. A task that can block on network or flash must not also own a deadline.

## Bounded queues

```
producer -> fixed-length queue -> consumer
              full? -> the policy you chose: reject, drop oldest, or coalesce; always counted
```

- Items are copied into the queue. Send small values, or a pointer with one stated owner.
- Always check the send result. A full queue returns `errQUEUE_FULL`.
- An ISR cannot wait. A task waits with a finite timeout on any path that has a deadline.
- Separate critical from routine traffic so routine load cannot displace critical records.
- Expose depth and drop counts as diagnostics.

## ISR rules

- Do the minimum: capture, timestamp, hand off to a task. No logging with `printf`, no allocation, no flash or
  network work.
- Use only `...FromISR` APIs. Initialize `woken = pdFALSE`, pass `&woken`, then call `portYIELD_FROM_ISR` as
  the SDK documents for the port.
- Mutexes are not usable from an ISR. Signal with a task notification, queue or semaphore.
- Flash writes and erases disable the cache by default. Only IRAM-safe handlers (registered with
  `ESP_INTR_FLAG_IRAM`, with all code and data they use in IRAM or DRAM) run then; other interrupts are held
  off, and events can be missed. Test timing while flash is being written.
- A hardware counter or capture unit is better than an interrupt per edge when the chip has one.

## Shared data

Prefer one owning task and message passing. Otherwise use a mutex between tasks (priority inheritance; a
binary semaphore has none) and take multiple locks in one fixed order. `volatile` is not synchronization.

## Watchdogs

| Watchdog | Catches | Note |
|---|---|---|
| Interrupt WDT | ISRs or critical sections holding off the tick | panics |
| Task WDT | tasks that starve the idle task, or subscribed tasks that stop reporting | by default it only logs; set `CONFIG_ESP_TASK_WDT_PANIC` if a reset is required |

- Subscribe tasks whose progress matters (`esp_task_wdt_add`) and reset from the loop that does the work
  (`esp_task_wdt_reset`). Feeding from a timer or unrelated task hides the hang.
- Do not raise the timeout or disable the watchdog to silence it. Find the long operation.
- A watchdog is not a safety interlock: it does not guarantee an output's physical state.

## Deadlines

- State each deadline as a number approved by the owner, then measure the worst case under load: radio
  reconnect, flash writes, full queues.
- For periodic work use `xTaskDelayUntil`; a `pdFALSE` return means the wake time had already passed. Count it.
- Use a monotonic clock for durations. Wall-clock time can step.
- Tick resolution limits software timing; use a hardware timer for finer needs.
- A missed window is marked invalid, not filled with zero.

## Review checklist

- [ ] Every blocking call has a chosen timeout, or a reason to wait forever.
- [ ] Every queue has a full-queue policy and a counter.
- [ ] No non-`FromISR` RTOS call is reachable from an ISR.
- [ ] IRAM-flagged handlers reach nothing in flash.
- [ ] Stack headroom read with `uxTaskGetStackHighWaterMark` after worst-case paths (human-run on target).
- [ ] No lock is held across network or flash work on a deadline path.
