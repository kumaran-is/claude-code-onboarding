import json
import os
import re
from pathlib import Path
from typing import Any

import pytest

from iot_edge_gateway.contract import Contract, ContractError
from iot_edge_gateway.handler import Handler
from iot_edge_gateway.store import DeviceQuotaExceeded, Store, StoreFull


def contracts_dir() -> Path:
    """IOT_CONTRACTS_DIR (set by make), else the folder named in the project's iot.config.mk."""
    if os.environ.get("IOT_CONTRACTS_DIR"):
        return Path(os.environ["IOT_CONTRACTS_DIR"])
    for parent in Path(__file__).resolve().parents:
        config = parent / "iot.config.mk"
        if config.is_file():
            match = re.search(r"^IOT_CONTRACTS_PATH\s*\?=\s*(\S+)", config.read_text(), re.MULTILINE)
            if match:
                return parent / match.group(1)
    raise RuntimeError("set IOT_CONTRACTS_DIR: no iot.config.mk found above the tests")


CONTRACTS = contracts_dir()
TOPIC = "site/v1/devices/dev-001/telemetry"
VALID = sorted((CONTRACTS / "fixtures" / "valid").glob("*.json"))
INVALID = sorted((CONTRACTS / "fixtures" / "invalid").glob("*.json"))


def nominal(**changes: Any) -> dict[str, Any]:
    message: dict[str, Any] = json.loads((CONTRACTS / "fixtures" / "valid" / "nominal.json").read_text())
    return message | changes


@pytest.fixture
def contract() -> Contract:
    return Contract(CONTRACTS)


def test_fixtures_are_present() -> None:
    assert VALID and INVALID


@pytest.mark.parametrize("path", VALID, ids=lambda p: p.stem)
def test_valid_fixture_is_accepted(contract: Contract, path: Path) -> None:
    contract.decode(path.read_bytes())


@pytest.mark.parametrize("path", INVALID, ids=lambda p: p.stem)
def test_invalid_fixture_is_rejected(contract: Contract, path: Path) -> None:
    with pytest.raises(ContractError):
        contract.decode(path.read_bytes())


def test_oversized_payload_is_rejected(contract: Contract) -> None:
    with pytest.raises(ContractError, match="payload_too_large"):
        contract.decode(b" " * 5000)


def test_record_survives_reopen_and_duplicate_is_recognised(tmp_path: Path) -> None:
    db = tmp_path / "gateway.db"
    first = Store(db)
    assert first.admit(nominal()) == "stored"
    first.close()
    again = Store(db)
    assert again.admit(nominal()) == "duplicate"
    assert again.admit(nominal(value=99)) == "conflict"
    again.close()


def test_new_boot_is_a_new_identity_and_gaps_are_reported(tmp_path: Path) -> None:
    store = Store(tmp_path / "gateway.db")
    for seq in (4, 1):  # reordered
        assert store.admit(nominal(seq=seq)) == "stored"
    assert store.admit(nominal(seq=1, boot_id="boot-b")) == "stored"
    assert store.gaps("dev-001", "boot-a") == [(0, 0), (2, 3)]
    store.close()


def test_full_store_refuses_instead_of_dropping(tmp_path: Path) -> None:
    store = Store(tmp_path / "gateway.db", max_rows=1)
    store.admit(nominal())
    with pytest.raises(StoreFull):
        store.admit(nominal(seq=1))
    assert store.admit(nominal()) == "duplicate"
    store.close()


def test_one_device_cannot_use_up_the_journal(contract: Contract, tmp_path: Path) -> None:
    db = tmp_path / "gateway.db"
    first = Store(db, max_rows_per_device=1)
    first.admit(nominal())
    first.close()
    store = Store(db, max_rows_per_device=1)  # the count survives a restart
    with pytest.raises(DeviceQuotaExceeded):
        store.admit(nominal(seq=1))
    assert Handler(contract, store, "site").handle(TOPIC, json.dumps(nominal(seq=1)).encode()) is None
    assert store.admit(nominal(device_id="dev-002")) == "stored"
    store.close()


def test_ack_follows_storage_and_identity_must_match_topic(contract: Contract, tmp_path: Path) -> None:
    store = Store(tmp_path / "gateway.db")
    handler = Handler(contract, store, "site")
    reply = handler.handle(TOPIC, json.dumps(nominal()).encode())
    assert reply is not None
    assert reply[0] == "site/v1/devices/dev-001/ack"
    assert json.loads(reply[1])["status"] == "stored"
    assert handler.handle(TOPIC, json.dumps(nominal(device_id="dev-002", seq=9)).encode()) is None
    assert handler.handle("other/topic", json.dumps(nominal()).encode()) is None
    assert store.gaps("dev-002", "boot-a") == []
    store.close()


def test_storage_failure_propagates_so_nothing_is_acknowledged(contract: Contract, tmp_path: Path) -> None:
    store = Store(tmp_path / "gateway.db", max_rows=0)
    with pytest.raises(StoreFull):
        Handler(contract, store, "site").handle(TOPIC, json.dumps(nominal()).encode())
    store.close()
