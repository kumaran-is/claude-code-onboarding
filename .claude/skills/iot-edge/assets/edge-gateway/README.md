# Edge gateway

Collects telemetry over MQTT, stores it in SQLite, then acknowledges. Runs on Linux (including a Raspberry Pi)
and macOS.

```bash
make iot-edge-setup   # uv sync
make iot-edge-test    # ruff, mypy --strict, pytest
make iot-edge-run     # needs the variables in env.example
```

Behaviour to keep when you extend it:

- The application acknowledgment is sent only after the row is committed. An MQTT PUBACK alone is not proof.
- A repeated `(device_id, boot_id, seq)` is a duplicate; the same key with different content is rejected.
- When storage fails or the journal is full, nothing is acknowledged and the process exits. After a restart the
  broker redelivers what it never got a PUBACK for.
- A device over its own row limit gets no application acknowledgment; other devices are unaffected.
- The topic names the device. A payload that claims another identity is dropped.
- A broker that is not on loopback needs TLS (`MQTT_CA_FILE`).

A full journal needs a higher limit or pruned rows; restarting alone does not help.
Not included: retention or pruning, cloud synchronization, TLS certificates and service units.
Passing tests here says nothing about physical hardware.
