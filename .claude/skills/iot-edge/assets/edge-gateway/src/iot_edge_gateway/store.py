"""SQLite journal. A row is committed to disk before admit() returns."""

import hashlib
import json
import sqlite3
from collections import Counter
from pathlib import Path
from typing import Any, Literal

Admission = Literal["stored", "duplicate", "conflict"]


class StoreFull(Exception):
    """The journal reached its row limit. Nothing was stored; the sender keeps its copy."""


class DeviceQuotaExceeded(Exception):
    """One device reached its row limit. Nothing was stored for it."""


class Store:
    def __init__(self, path: Path, max_rows: int = 1_000_000, max_rows_per_device: int = 100_000) -> None:
        self._max_rows = max_rows
        self._max_rows_per_device = max_rows_per_device
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA synchronous=FULL")
        with self._db:
            self._db.execute(
                "CREATE TABLE IF NOT EXISTS telemetry ("
                "device_id TEXT NOT NULL, boot_id TEXT NOT NULL, seq INTEGER NOT NULL,"
                "digest TEXT NOT NULL, message TEXT NOT NULL,"
                "received_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),"
                "PRIMARY KEY (device_id, boot_id, seq))"
            )
        # Counted once at start; this process is the only writer.
        self._rows: Counter[str] = Counter(
            dict(self._db.execute("SELECT device_id, COUNT(*) FROM telemetry GROUP BY device_id"))
        )

    def admit(self, message: dict[str, Any]) -> Admission:
        canonical = json.dumps(message, sort_keys=True, separators=(",", ":"), allow_nan=False)
        digest = hashlib.sha256(canonical.encode()).hexdigest()
        device_id = message["device_id"]
        key = (device_id, message["boot_id"], message["seq"])
        with self._db:
            row = self._db.execute(
                "SELECT digest FROM telemetry WHERE device_id=? AND boot_id=? AND seq=?", key
            ).fetchone()
            if row is not None:
                return "duplicate" if row[0] == digest else "conflict"
            if self._rows.total() >= self._max_rows:
                raise StoreFull
            if self._rows[device_id] >= self._max_rows_per_device:
                raise DeviceQuotaExceeded
            self._db.execute(
                "INSERT INTO telemetry (device_id, boot_id, seq, digest, message) VALUES (?,?,?,?,?)",
                (*key, digest, canonical),
            )
        self._rows[device_id] += 1
        return "stored"

    def gaps(self, device_id: str, boot_id: str) -> list[tuple[int, int]]:
        """Missing sequence ranges, inclusive. A gap is reported, never filled."""
        seqs = [
            row[0]
            for row in self._db.execute(
                "SELECT seq FROM telemetry WHERE device_id=? AND boot_id=? ORDER BY seq", (device_id, boot_id)
            )
        ]
        expected = 0
        missing: list[tuple[int, int]] = []
        for seq in seqs:
            if seq > expected:
                missing.append((expected, seq - 1))
            expected = seq + 1
        return missing

    def close(self) -> None:
        self._db.close()
