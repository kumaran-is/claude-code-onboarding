# Local MQTT broker

Eclipse Mosquitto with password authentication and per-device topic rules, bound to loopback.

```bash
make iot-mqtt-up     # writes the topic rules, and test credentials on first run, into secrets/
make iot-mqtt-down
```

`secrets/` ignores itself in git. To rotate the credentials, delete it and run `make iot-mqtt-up` again. The users are `gateway` and `dev-001`; add devices with `mosquitto_passwd`.
The topic prefix comes from `IOT_TOPIC_PREFIX` in `iot.config.mk`; restart the broker after changing it.
This setup has no TLS. Do not expose the port beyond loopback without adding TLS and real credentials.
