---
paths:
  - "**/*.ino"
  - "**/sdkconfig*"
  - "**/partitions*.csv"
  - "**/idf_component.yml"
  - "**/platformio.ini"
  - "**/prj.conf"
  - "**/*.overlay"
  - "**/west.yml"
  - "**/firmware/**/*.{c,h,cpp,hpp,cc,S,rs}"
  - "**/drivers/**/*.[ch]"
  - "**/components/**/*.[ch]"
  - "**/main/*.[ch]"
  - "**/main/*.cpp"
---

# Firmware and hardware guardrails

Path-scoped: loads only for firmware files. Load the `iot-firmware` skill before changing them
(`iot-hardware-sensors` for drivers and sensors, `iot-security` for identity and updates).

- **People operate hardware.** Never flash, erase, burn eFuses, provision, run OTA or actuate, directly or through a
  script, target or tool. `pre-bash-hardware-guard.py` stops common commands; it is not a sandbox.
- **Unknown is a blocker.** Do not infer pins, ratings, peripherals, memory or sleep behavior from a similar chip,
  board photo or dev kit. Record the board revision.
- **Bounded by design.** Queues, buffers, retries and journals have limits; ISRs do not block, allocate or log.
- **Evidence integrity.** Missing, stale, out-of-range or uncalibrated data is never zero, normal or healthy.
- **Separate the claims.** Compiled, host-tested, emulated, physically qualified and release-authorized are five
  different states. A pass for one board or firmware digest says nothing about another.
- **Secrets stay out** of source, images, partition files in git and logs.
