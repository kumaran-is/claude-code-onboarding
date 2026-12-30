"""Publish one scenario and wait for application acknowledgments.

Exit 0 only when every message was acknowledged as stored or duplicate.
"""

import argparse
import json
import logging
import os
import secrets
import sys
import threading
from typing import Any

import paho.mqtt.client as mqtt
from paho.mqtt.enums import CallbackAPIVersion

from .scenario import SCENARIOS, Outbox, generate

log = logging.getLogger("iot_virtual_device")
LOOPBACK = {"127.0.0.1", "::1", "localhost"}


def required(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise SystemExit(f"missing required environment variable {name}")
    return value


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    parser = argparse.ArgumentParser(prog="iot_virtual_device")
    parser.add_argument("--scenario", choices=SCENARIOS, default="nominal")
    parser.add_argument("--count", type=int, default=10)
    parser.add_argument("--seed", type=int, default=1)
    # A new boot id per run, like a real reboot: reusing one with other values is a conflict.
    parser.add_argument("--boot-id", default=f"sim-{secrets.token_hex(4)}")
    parser.add_argument("--ack-timeout", type=float, default=5.0)
    parser.add_argument("--attempts", type=int, default=3)
    args = parser.parse_args()

    device_id = required("MQTT_USERNAME")
    prefix = required("IOT_TOPIC_PREFIX")
    host = required("MQTT_HOST")
    # The simulator is for isolated local testing only.
    if host not in LOOPBACK:
        raise SystemExit("the virtual device only connects to a broker on loopback")

    messages = generate(args.scenario, device_id, args.boot_id, args.seed, args.count)
    outbox = Outbox(capacity=max(args.count, 1))
    for message in messages:
        outbox.add(message)
    lock = threading.Lock()
    subscribed = threading.Event()
    drained = threading.Event()
    rejected: list[int] = []
    duplicates: list[int] = []

    client = mqtt.Client(CallbackAPIVersion.VERSION2, client_id=device_id)
    client.username_pw_set(device_id, required("MQTT_PASSWORD"))

    def on_connect(client: mqtt.Client, _: Any, __: mqtt.ConnectFlags, reason: Any, ___: Any) -> None:
        if reason.is_failure:
            log.error("connect_failed reason=%s", reason)
            return
        client.subscribe(f"{prefix}/v1/devices/{device_id}/ack", qos=1)

    def on_subscribe(*_: Any) -> None:
        subscribed.set()

    def on_message(_: mqtt.Client, __: Any, message: mqtt.MQTTMessage) -> None:
        try:
            ack = json.loads(message.payload)
            seq, boot, status = int(ack["seq"]), ack["boot_id"], ack["status"]
        except ValueError, KeyError, TypeError:
            log.warning("ack_ignored code=malformed")
            return
        if boot != args.boot_id:
            return
        if status not in ("stored", "duplicate", "rejected"):
            log.warning("ack_ignored code=unknown_status")
            return
        with lock:
            if status == "rejected":
                rejected.append(seq)
            if status == "duplicate":
                duplicates.append(seq)
            outbox.acknowledge(seq)
            if not outbox.pending():
                drained.set()

    client.on_connect = on_connect
    client.on_subscribe = on_subscribe
    client.on_message = on_message
    client.connect(host, int(required("MQTT_PORT")))
    client.loop_start()
    try:
        if not subscribed.wait(args.ack_timeout):
            log.error("not_connected")
            return 1
        queue = messages
        for attempt in range(1, args.attempts + 1):
            for message in queue:
                client.publish(f"{prefix}/v1/devices/{device_id}/telemetry", json.dumps(message), qos=1)
            if drained.wait(args.ack_timeout):
                break
            with lock:
                queue = outbox.pending()
            log.warning("ack_timeout attempt=%d pending=%d", attempt, len(queue))
    finally:
        client.disconnect()
        client.loop_stop()
    pending = len(outbox.pending())
    log.info(
        "scenario=%s unacknowledged=%d rejected=%d duplicates=%d",
        args.scenario,
        pending,
        len(rejected),
        len(duplicates),
    )
    return 0 if pending == 0 and not rejected else 1


if __name__ == "__main__":
    sys.exit(main())
