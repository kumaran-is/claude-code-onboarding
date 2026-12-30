"""Reference enrollment checks against synthetic fixtures. A test model, NOT a provisioning service.

    python3 enrollment_policy.py

It uses a shared test key and HMAC only so the rejection paths can run anywhere. A real design uses the
platform's device identity and an approved protocol: see the iot-security skill.
"""

import hashlib
import hmac
import json
import sys
from pathlib import Path

TEST_KEY = b"synthetic-test-key-not-a-secret"
FIELDS = ("device_id", "owner", "nonce", "expires_at")


def signature(request: dict) -> str:
    message = json.dumps([request[field] for field in FIELDS]).encode()
    return hmac.new(TEST_KEY, message, hashlib.sha256).hexdigest()


class Registry:
    def __init__(self, known: dict[str, str]) -> None:
        self.allowed = known  # device_id -> owner allowed to claim it
        self.enrolled: set[str] = set()
        self.used_nonces: set[str] = set()

    def enroll(self, request: dict, now: int) -> str:
        """'accepted' or the reason. Nothing changes unless it is accepted."""
        if any(field not in request for field in (*FIELDS, "signature")):
            return "incomplete"
        if not hmac.compare_digest(str(request["signature"]), signature(request)):
            return "tampered"
        if now >= request["expires_at"]:
            return "expired"
        if request["nonce"] in self.used_nonces:
            return "replayed"
        if request["device_id"] not in self.allowed:
            return "unknown_device"
        if self.allowed[request["device_id"]] != request["owner"]:
            return "wrong_owner"
        if request["device_id"] in self.enrolled:
            return "already_enrolled"
        self.enrolled.add(request["device_id"])
        self.used_nonces.add(request["nonce"])
        return "accepted"


def run(fixtures: dict) -> list[str]:
    registry = Registry(fixtures["allowed"])
    failures = []
    for case in fixtures["cases"]:
        request = dict(case["request"])
        if "signature" not in request and case["name"] != "interrupted":
            request["signature"] = signature(request)
        request.update(case.get("after_signing", {}))
        got = registry.enroll(request, fixtures["now"])
        print(f"{'ok  ' if got == case['expect'] else 'FAIL'} {case['name']}: {got}")
        if got != case["expect"]:
            failures.append(case["name"])
    return failures


if __name__ == "__main__":
    data = json.loads((Path(__file__).parent / "fixtures.json").read_text(encoding="utf-8"))
    failed = run(data)
    print(f"enrollment fixtures: {len(data['cases'])} cases, {len(failed)} failed")
    sys.exit(1 if failed or not data["cases"] else 0)
