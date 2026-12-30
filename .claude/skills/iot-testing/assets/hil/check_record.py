"""Check a hardware test record for completeness. It cannot know whether the test was really run.

    python3 check_record.py RECORD.json [--image build/iot_node.bin]
    python3 check_record.py --selftest

Exit 0: every case is PASS and the record is complete. 1: incomplete or a case is not PASS. 2: unreadable.
"""

import argparse
import copy
import hashlib
import json
import math
import re
import sys
from pathlib import Path

RESULTS = ("PASS", "FAIL", "BLOCKED", "NOT RUN")


def filled(value: object, number_allowed: bool = False) -> bool:
    """A non-empty string. null, {} or false would otherwise turn into text and count as an answer."""
    if number_allowed and isinstance(value, (int, float)) and not isinstance(value, bool):
        return math.isfinite(value)  # json accepts NaN and Infinity; neither is a measurement
    return isinstance(value, str) and bool(value.strip())


def problems(record: dict, image: bytes | None) -> list[str]:
    found = []
    for section, keys in (("board", ("model", "revision")), ("firmware", ("source_revision", "idf_version", "config"))):
        found += [f"{section}.{key} is empty" for key in keys if not filled(record.get(section, {}).get(key))]
    found += [f"{key} is empty" for key in ("fixture", "operator", "approved_by", "date") if not filled(record.get(key))]
    digest = str(record.get("firmware", {}).get("image_sha256", ""))
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        found.append("firmware.image_sha256 is not a SHA-256 digest")
    elif image is not None and hashlib.sha256(image).hexdigest() != digest:
        found.append("firmware.image_sha256 does not match the image: this record is for a different build")
    cases = record.get("cases") or []
    if not cases:
        found.append("there are no test cases")
    seen: set[str] = set()
    for case in cases:
        name = case.get("id")
        if not filled(name):
            found.append("a case has no id")
            name = "a case without id"
        elif name in seen:
            found.append(f"{name}: id is used twice")
        seen.add(name)
        result = case.get("result")
        if result not in RESULTS:
            found.append(f"{name}: result must be one of {', '.join(RESULTS)}")
        elif result != "PASS":
            found.append(f"{name}: {result}")
        else:
            found += [f"{name}: PASS needs '{key}'" for key in ("limit", "measured")
                      if not filled(case.get(key), number_allowed=True)]
    return found


def selftest() -> int:
    image = b"synthetic image"
    complete = {
        "board": {"model": "m", "revision": "r"},
        "firmware": {"source_revision": "s", "idf_version": "v", "config": "c",
                     "image_sha256": hashlib.sha256(image).hexdigest()},
        "fixture": "f", "operator": "o", "approved_by": "a", "date": "d",
        "cases": [{"id": "HIL-001", "limit": 0, "measured": 0, "result": "PASS"}],
    }
    case = complete["cases"][0]
    changes = {
        "null approval": {"approved_by": None},
        "null revision": {"board": {"model": "m", "revision": None}},
        "null measurement": {"cases": [case | {"measured": None}]},
        "NaN measurement": {"cases": [case | {"measured": float("nan")}]},
        "case without id": {"cases": [case | {"id": None}]},
        "repeated id": {"cases": [case, case]},
        "no cases": {"cases": []},
        "not run": {"cases": [case | {"result": "NOT RUN"}]},
    }
    failures = [] if not problems(complete, image) else ["the complete record was refused"]
    failures += [name for name, change in changes.items() if not problems(copy.deepcopy(complete) | change, image)]
    if not problems(complete, b"another build"):
        failures.append("another image was accepted")
    for name in failures:
        print(f"FAIL {name}")
    print(f"record checker controls: {len(changes) + 2} cases, {len(failures)} failed")
    return 1 if failures else 0


def main(argv: list[str]) -> int:
    if argv == ["--selftest"]:
        return selftest()
    parser = argparse.ArgumentParser()
    parser.add_argument("record", type=Path)
    parser.add_argument("--image", type=Path)
    args = parser.parse_args(argv)
    try:
        record = json.loads(args.record.read_text(encoding="utf-8"))
        image = args.image.read_bytes() if args.image else None
        if not isinstance(record, dict):
            raise TypeError("the record must be a JSON object")
        found = problems(record, image)
    except (OSError, ValueError, AttributeError, TypeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    for line in found:
        print(line)
    print("RECORD COMPLETE, all cases PASS" if not found else f"NOT QUALIFIED: {len(found)} item(s)")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
