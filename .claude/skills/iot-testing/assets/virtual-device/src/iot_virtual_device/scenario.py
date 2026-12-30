"""Seeded scenarios and a bounded outbox. Time is simulated: the same seed gives the same messages."""

import random
from collections import OrderedDict
from typing import Any

SCENARIOS = ("nominal", "sensor-missing", "duplicate", "reorder")


def generate(scenario: str, device_id: str, boot_id: str, seed: int, count: int) -> list[dict[str, Any]]:
    if scenario not in SCENARIOS:
        raise ValueError(f"unknown scenario: {scenario}")
    rng = random.Random(seed)
    messages: list[dict[str, Any]] = []
    for seq in range(count):
        missing = scenario == "sensor-missing" and seq % 3 == 2
        value = round(20.0 + rng.uniform(-1.0, 1.0), 2)
        messages.append(
            {
                "schema_version": 1,
                "device_id": device_id,
                "boot_id": boot_id,
                "seq": seq,
                "channel": "temperature",
                "quality": "missing" if missing else "ok",
                "value": None if missing else value,
                "unit": "Cel",
                "uptime_ms": (seq + 1) * 1000,
                "observed_at": None,  # a simulated device has no trusted clock
            }
        )
    if scenario == "duplicate":
        messages = [copy for message in messages for copy in (message, dict(message))]
    if scenario == "reorder":
        rng.shuffle(messages)
    return messages


class Outbox:
    """Unacknowledged messages. When full, the oldest is dropped and counted as a coverage gap."""

    def __init__(self, capacity: int) -> None:
        if capacity < 1:
            raise ValueError("capacity must be at least 1")
        self._capacity = capacity
        self._pending: OrderedDict[int, dict[str, Any]] = OrderedDict()
        self.dropped = 0

    def add(self, message: dict[str, Any]) -> None:
        self._pending[message["seq"]] = message
        while len(self._pending) > self._capacity:
            self._pending.popitem(last=False)
            self.dropped += 1

    def acknowledge(self, seq: int) -> None:
        self._pending.pop(seq, None)

    def pending(self) -> list[dict[str, Any]]:
        return list(self._pending.values())
