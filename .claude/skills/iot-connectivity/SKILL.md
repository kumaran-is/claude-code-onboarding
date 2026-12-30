---
name: iot-connectivity
description: "IoT MQTT contracts and brokers: telemetry schema, topics, Mosquitto ACLs, QoS vs durable ack, offline recovery."
metadata:
  triggers: MQTT, Mosquitto, telemetry schema, device topics, broker ACL, QoS, device offline, store and forward
  related-skills: iot-edge, iot-testing, streaming-protocols
  domain: iot
  role: specialist
  scope: implementation
  output-format: code
  last-reviewed: "2026-12-29"
---

## Iron Law

**ONE APPROVED CONTRACT PER INTERFACE: never add a second telemetry schema, and never treat an MQTT QoS acknowledgment as proof the data was stored.**

# IoT connectivity

Use the project's own contract and topology if it has them. These templates are a starting point for projects
that have none. MQTT, a gateway and a broker are choices, not requirements.

## Contract (`assets/contracts/`)

- `telemetry.v1.schema.json` plus valid and invalid fixtures that every producer and consumer tests against.
- Missing is not zero: `quality: missing` carries `value: null`; a real zero is `quality: ok`, `value: 0`.
- `boot_id` + `seq` identify an event across retries. A reboot starts a new `boot_id`; never continue a sequence.
- `uptime_ms` is monotonic within a boot. `observed_at` is null when the device clock is not trusted.
- Integers stay within 2^53 - 1 so JSON consumers in other languages read them exactly.
- A breaking change is a new `schema_version` with its own file and fixtures; keep the old reader until no
  device sends it.

## Broker (`assets/mqtt-infra/`)

Mosquitto, loopback only, password per client, topic rules keyed on the authenticated user, and client ids
bound to user names (otherwise one device can take over another's session). No TLS: add TLS and real
credentials before exposing a port.

## Delivery

- At-least-once plus idempotent storage. Do not claim exactly-once.
- Senders keep a message until the application acknowledgment, in a bounded outbox. Overflow is a recorded gap.
- Back off on reconnect. Silence is not proof of a power cut.
- Keep command authority separate from telemetry: a topic that reads data must not be able to actuate.

## Verify

```bash
make iot-mqtt-up && make iot-mqtt-down   # broker starts and stops
make iot-integration                     # contract, ACL and redelivery against a real broker
```
