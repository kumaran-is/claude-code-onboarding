"""Transport-independent message handling."""

import json
import logging
import re

from .contract import Contract, ContractError
from .store import DeviceQuotaExceeded, Store

log = logging.getLogger("iot_edge_gateway")


class Handler:
    def __init__(self, contract: Contract, store: Store, topic_prefix: str) -> None:
        self._contract = contract
        self._store = store
        self._topic = re.compile(rf"{re.escape(topic_prefix)}/v1/devices/([a-z0-9-]{{1,64}})/telemetry")
        self._prefix = topic_prefix

    def handle(self, topic: str, payload: bytes) -> tuple[str, bytes] | None:
        """Return the application acknowledgment to publish, or None.

        Storage errors propagate: the caller must not acknowledge what was not stored.
        """
        match = self._topic.fullmatch(topic)
        if match is None:
            log.warning("message_rejected code=unknown_topic")
            return None
        device_id = match.group(1)
        try:
            message = self._contract.decode(payload)
        except ContractError as exc:
            reason = exc.code  # a fixed literal, never payload text
            log.warning("message_rejected code=%s device_id=%s", reason, device_id)
            return None
        if message["device_id"] != device_id:
            # The broker authorizes the topic, so the topic is the identity that counts.
            log.warning("message_rejected code=identity_mismatch device_id=%s", device_id)
            return None
        try:
            outcome = self._store.admit(message)
        except DeviceQuotaExceeded:
            # No application ack, so the device keeps its copy. Other devices are unaffected.
            log.error("message_not_stored code=device_quota device_id=%s", device_id)
            return None
        ack = {
            "schema_version": 1,
            "device_id": device_id,
            "boot_id": message["boot_id"],
            "seq": message["seq"],
            "status": "rejected" if outcome == "conflict" else outcome,
        }
        if outcome == "conflict":
            ack["reason"] = "conflicting_duplicate"
            log.warning("message_rejected code=conflicting_duplicate device_id=%s", device_id)
        return f"{self._prefix}/v1/devices/{device_id}/ack", json.dumps(ack).encode()
