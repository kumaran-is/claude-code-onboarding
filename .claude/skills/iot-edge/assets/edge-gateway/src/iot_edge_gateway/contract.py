"""Strict decoding of telemetry against the shared JSON Schema."""

import json
import math
from pathlib import Path
from typing import Any, NoReturn

from jsonschema import Draft202012Validator

MAX_PAYLOAD_BYTES = 4096


class ContractError(ValueError):
    """Payload does not match the contract. `code` is safe to log; the payload is not."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _reject_constant(_: str) -> NoReturn:
    raise ContractError("non_finite_number")


def _finite_float(text: str) -> float:
    value = float(text)
    if not math.isfinite(value):  # 1e999 is valid JSON text and overflows to infinity
        raise ContractError("non_finite_number")
    return value


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    keys = [key for key, _ in pairs]
    if len(keys) != len(set(keys)):
        raise ContractError("duplicate_key")
    return dict(pairs)


class Contract:
    def __init__(self, contracts_dir: Path) -> None:
        schema = json.loads((contracts_dir / "telemetry.v1.schema.json").read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(schema)
        self._validator = Draft202012Validator(schema)

    def decode(self, payload: bytes) -> dict[str, Any]:
        if len(payload) > MAX_PAYLOAD_BYTES:
            raise ContractError("payload_too_large")
        try:
            message = json.loads(
                payload.decode("utf-8"),
                parse_constant=_reject_constant,
                parse_float=_finite_float,
                object_pairs_hook=_reject_duplicate_keys,
            )
        except ContractError:
            raise
        except (UnicodeDecodeError, ValueError, RecursionError) as exc:
            raise ContractError("not_json") from exc
        if not self._validator.is_valid(message):
            raise ContractError("schema_mismatch")
        result: dict[str, Any] = message
        return result
