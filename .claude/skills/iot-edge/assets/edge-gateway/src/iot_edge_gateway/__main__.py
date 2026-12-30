"""Run the gateway: `python -m iot_edge_gateway`."""

import logging
import os
import signal
import sqlite3
import sys
from pathlib import Path
from typing import Any

import paho.mqtt.client as mqtt
from paho.mqtt.enums import CallbackAPIVersion

from .contract import Contract
from .handler import Handler
from .store import Store, StoreFull

log = logging.getLogger("iot_edge_gateway")
LOOPBACK = {"127.0.0.1", "::1", "localhost"}


def required(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise SystemExit(f"missing required environment variable {name}")
    return value


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    host = required("MQTT_HOST")
    prefix = required("IOT_TOPIC_PREFIX")
    ca_file = os.environ.get("MQTT_CA_FILE")
    if host not in LOOPBACK and not ca_file:
        raise SystemExit("MQTT_CA_FILE is required when the broker is not on loopback")
    store = Store(
        Path(required("GATEWAY_DB")),
        max_rows=int(os.environ.get("GATEWAY_MAX_ROWS", "1000000")),
        max_rows_per_device=int(os.environ.get("GATEWAY_MAX_ROWS_PER_DEVICE", "100000")),
    )
    handler = Handler(Contract(Path(required("IOT_CONTRACTS_DIR"))), store, prefix)
    failed = False

    # A fixed client id with a persistent session makes the broker redeliver what was not acknowledged.
    client = mqtt.Client(
        CallbackAPIVersion.VERSION2,
        client_id=required("MQTT_USERNAME"),
        clean_session=False,
        manual_ack=True,
    )
    client.username_pw_set(required("MQTT_USERNAME"), required("MQTT_PASSWORD"))
    if ca_file:
        client.tls_set(ca_certs=ca_file)

    def stop_failed(client: mqtt.Client) -> None:
        nonlocal failed
        failed = True
        client.disconnect()

    def on_connect(client: mqtt.Client, _: Any, __: mqtt.ConnectFlags, reason: Any, ___: Any) -> None:
        if reason.is_failure:
            log.error("connect_failed reason=%s", reason)
            return
        client.subscribe(f"{prefix}/v1/devices/+/telemetry", qos=1)

    def on_subscribe(client: mqtt.Client, _: Any, __: int, reasons: list[Any], ___: Any) -> None:
        if any(reason.is_failure for reason in reasons):
            # Staying connected would look healthy while collecting nothing.
            log.error("subscribe_refused")
            stop_failed(client)
            return
        log.info("gateway_ready")

    def on_message(client: mqtt.Client, _: Any, message: mqtt.MQTTMessage) -> None:
        if failed:
            return
        try:
            reply = handler.handle(message.topic, bytes(message.payload))
        except (sqlite3.Error, StoreFull) as exc:
            # No PUBACK and no application ack: exit, and let the broker redeliver after restart.
            log.error("storage_failed type=%s", type(exc).__name__)
            stop_failed(client)
            return
        if reply is not None:
            client.publish(reply[0], reply[1], qos=1)
        client.ack(message.mid, message.qos)

    client.on_connect = on_connect
    client.on_subscribe = on_subscribe
    client.on_message = on_message
    for signum in (signal.SIGINT, signal.SIGTERM):
        signal.signal(signum, lambda *_: client.disconnect())
    client.connect(host, int(required("MQTT_PORT")))
    try:
        client.loop_forever()
    finally:
        store.close()
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
