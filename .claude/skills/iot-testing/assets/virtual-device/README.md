# Virtual device

A seeded simulator that publishes telemetry and waits for the application acknowledgment. It connects to a
loopback broker only.

```bash
make iot-sim-setup
make iot-sim-test
make iot-sim-run SCENARIO=sensor-missing   # nominal | sensor-missing | duplicate | reorder
```

`iot-sim-run` needs `MQTT_HOST`, `MQTT_PORT`, `MQTT_USERNAME` (the device id) and `MQTT_PASSWORD`; Make sets
`IOT_TOPIC_PREFIX`. Each run uses a new boot id unless you pass `--boot-id`.
A simulator run is protocol evidence. It is not firmware emulation and not a hardware test.
