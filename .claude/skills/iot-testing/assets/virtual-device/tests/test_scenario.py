import json
import os
import re
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from iot_virtual_device.scenario import SCENARIOS, Outbox, generate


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


SCHEMA = json.loads((contracts_dir() / "telemetry.v1.schema.json").read_text())


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_scenario_is_deterministic_and_matches_contract(scenario: str) -> None:
    first = generate(scenario, "dev-001", "boot-a", seed=7, count=9)
    assert first == generate(scenario, "dev-001", "boot-a", seed=7, count=9)
    validator = Draft202012Validator(SCHEMA)
    assert first and all(validator.is_valid(message) for message in first)


def test_missing_reading_has_no_invented_value() -> None:
    missing = [m for m in generate("sensor-missing", "dev-001", "b", 1, 9) if m["quality"] == "missing"]
    assert missing and all(m["value"] is None for m in missing)


def test_full_outbox_counts_what_it_drops() -> None:
    outbox = Outbox(capacity=2)
    for message in generate("nominal", "dev-001", "b", 1, 5):
        outbox.add(message)
    assert [m["seq"] for m in outbox.pending()] == [3, 4]
    assert outbox.dropped == 3
    outbox.acknowledge(3)
    outbox.acknowledge(3)
    assert [m["seq"] for m in outbox.pending()] == [4]


def test_unknown_scenario_is_refused() -> None:
    with pytest.raises(ValueError, match="unknown scenario"):
        generate("nope", "dev-001", "b", 1, 1)
