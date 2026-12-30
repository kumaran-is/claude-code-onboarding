#!/usr/bin/env python3
"""Deterministic helper behind /scaffold-iot and /iot-doctor. Works without Claude Code.

    scaffold_iot.py detect   --target DIR
    scaffold_iot.py scaffold --target DIR --profile P [--profile Q] [--dir edge=PATH]
                             [--topic-prefix X] [--apply] [--keep-existing]
    scaffold_iot.py --selftest

`scaffold` is a dry run unless --apply is given. Every destination is checked first: one conflict and
nothing is written. A file with identical content is skipped, so a repeat run changes nothing.
It copies files; it merges no settings and keeps no install records.
Exit: 0 ok, 2 bad input or blocked path, 3 conflict.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

SKILLS = Path(__file__).resolve().parents[2]
SKIP = {".git", "node_modules", ".venv", "build", "dist", "target", ".dart_tool", "__pycache__",
        ".pytest_cache", ".ruff_cache", ".mypy_cache", "secrets", ".claude",
        # ESP-IDF output in the kit's own template: sdkconfig may hold the Wi-Fi password of whoever built there
        "sdkconfig", "sdkconfig.old", "build-qemu", "managed_components", "dependencies.lock"}
PROFILES = ("edge-gateway", "virtual-device", "mqtt-infra", "esp32-firmware")
INTEGRATION = {"edge-gateway", "virtual-device", "mqtt-infra"}  # the host integration test needs these three
# Added after the first release: an older iot.config.mk need not set it (make/iot-esp32.mk supplies the default).
OPTIONAL = {"IOT_FIRMWARE_DIR"}
# key: (make variable, default destination)
DIRS = {
    "contracts": ("IOT_CONTRACTS_PATH", "contracts/iot"),
    "edge": ("IOT_EDGE_DIR", "edge/gateway"),
    "sim": ("IOT_SIM_DIR", "sim/virtual-device"),
    "infra": ("IOT_INFRA_DIR", "infra/mqtt"),
    "tests": ("IOT_TESTS_DIR", "tests/iot-integration"),
    "firmware": ("IOT_FIRMWARE_DIR", "firmware/esp32"),
}
DIR_RE = r"[a-z][a-z0-9_-]*(/[a-z0-9][a-z0-9_-]*)*"
PREFIX_RE = r"[a-z][a-z0-9_-]{0,30}"
CONFIG = "iot.config.mk"
GITIGNORE = (".venv/", "__pycache__/", "*.db", "*.db-wal", "*.db-shm")

# (technology, confidence, path regex, content regex or None, profiles it suggests)
RULES = [
    ("ESP-IDF", "positive", r"(^|/)sdkconfig(\.defaults[^/]*)?$", None, ()),
    ("ESP-IDF", "positive", r"(^|/)CMakeLists\.txt$", r"tools/cmake/project\.cmake|idf_component_register", ()),
    ("ESP-IDF", "positive", r"(^|/)idf_component\.yml$", None, ()),
    ("Arduino", "positive", r"\.ino$", None, ()),
    ("ESPHome", "positive", r"\.ya?ml$", r"^esphome:", ()),
    ("PlatformIO", "positive", r"(^|/)platformio\.ini$", None, ()),
    ("Zephyr", "positive", r"(^|/)west\.ya?ml$", r"zephyr", ()),
    ("Zephyr", "ambiguous", r"(^|/)prj\.conf$", None, ()),
    ("Device tree", "ambiguous", r"\.(dts|dtsi|overlay)$", None, ()),
    ("ROS 2", "positive", r"(^|/)package\.xml$", r"ament_|rosidl", ()),
    ("Hardware design (KiCad)", "positive", r"\.kicad_(sch|pcb|pro)$", None, ()),
    ("MQTT broker", "positive", r"(^|/)mosquitto\.conf$", None, ("mqtt-infra",)),
    ("MQTT broker", "positive", r"(^|/)(docker-)?compose[^/]*\.ya?ml$",
     r"image:\s*[\"']?([\w.-]+(:\d+)?/)*(eclipse-mosquitto|emqx|hivemq)", ("mqtt-infra",)),
    ("MQTT client (Python)", "positive", r"(^|/)(pyproject\.toml|requirements[^/]*\.txt)$",
     r"paho-mqtt|aiomqtt|gmqtt", ("edge-gateway", "virtual-device")),
    ("MQTT client (Node)", "positive", r"(^|/)package\.json$", r"\"(mqtt|async-mqtt)\"\s*:", ()),
    ("MQTT client (Dart)", "positive", r"(^|/)pubspec\.yaml$", r"^\s+mqtt_client:", ()),
]


class ScaffoldError(Exception):
    """Bad input or a destination that cannot be written. The message is shown to the user."""


def detect(target: Path) -> dict:
    """Read-only. 'positive' names a technology; 'ambiguous' needs the user to confirm."""
    found: dict[str, dict] = {}
    scanned = 0
    for dirpath, dirnames, filenames in os.walk(target):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP)
        for filename in sorted(filenames):
            path = Path(dirpath) / filename
            if path.is_symlink() or not path.is_file():
                continue
            scanned += 1
            rel = path.relative_to(target).as_posix()
            text = None
            for technology, confidence, pattern, content, profiles in RULES:
                if not re.search(pattern, rel):
                    continue
                if content:
                    if text is None:
                        with path.open("rb") as handle:
                            text = handle.read(256 * 1024).decode("utf-8", "replace")
                    if not re.search(content, text, re.MULTILINE):
                        continue
                entry = found.setdefault(technology, {"confidence": "ambiguous", "evidence": [], "profiles": []})
                if confidence == "positive":
                    entry["confidence"] = "positive"
                if len(entry["evidence"]) < 5:
                    entry["evidence"].append(rel)
                entry["profiles"] = sorted(set(entry["profiles"]) | set(profiles))
    guarded = guard_registered(target)
    status = "none"
    if found:
        status = "positive" if any(v["confidence"] == "positive" for v in found.values()) else "ambiguous"
    return {
        "status": status,
        "files_scanned": scanned,
        "technologies": found,
        "tools": {tool: bool(shutil.which(tool)) for tool in ("uv", "docker", "make", "cc")},
        "hardware_guard": "registered" if guarded else "MISSING",
    }


def guard_registered(target: Path) -> bool:
    """A PreToolUse entry for Bash runs the guard, and the guard and the parser it imports are there."""
    hooks = target / ".claude" / "hooks"
    if not all((hooks / name).is_file() for name in ("pre-bash-hardware-guard.py", "pre-bash-guard.py")):
        return False
    try:
        data = json.loads((target / ".claude" / "settings.json").read_text(encoding="utf-8"))
        return any(
            "Bash" in entry.get("matcher", "").split("|")
            and any("pre-bash-hardware-guard.py" in hook.get("command", "") for hook in entry["hooks"])
            for entry in data["hooks"]["PreToolUse"]
        )
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return False  # unreadable or unexpected settings count as not registered


def sources(profiles: set[str], integration: bool) -> list[tuple[Path, str, str]]:
    """(asset, directory key or "", destination relative to that directory or to the root)."""
    edge = SKILLS / "iot-edge" / "assets"
    link = SKILLS / "iot-connectivity" / "assets"
    test = SKILLS / "iot-testing" / "assets"
    plan: list[tuple[Path, str, str]] = [(edge / "common" / "iot.mk", "", "iot.mk")]
    if "edge-gateway" in profiles:
        plan += [(edge / "edge-gateway", "edge", ""), (edge / "make" / "iot-edge.mk", "", "make/iot-edge.mk")]
    if "virtual-device" in profiles:
        plan += [(test / "virtual-device", "sim", ""), (test / "make" / "iot-sim.mk", "", "make/iot-sim.mk")]
    if profiles & {"edge-gateway", "virtual-device", "esp32-firmware"}:
        plan.append((link / "contracts", "contracts", ""))
    if "esp32-firmware" in profiles:
        firmware = SKILLS / "iot-firmware" / "assets"
        plan += [(firmware / "esp32-firmware", "firmware", ""),
                 (firmware / "make" / "iot-esp32.mk", "", "make/iot-esp32.mk"),
                 (test / "hil", "firmware", "hil"), (test / "provisioning", "firmware", "provisioning")]
    if "mqtt-infra" in profiles:
        plan += [(link / "mqtt-infra", "infra", ""), (link / "make" / "iot-mqtt.mk", "", "make/iot-mqtt.mk")]
    if integration:
        plan += [(test / "integration", "tests", ""),
                 (test / "make" / "iot-integration.mk", "", "make/iot-integration.mk")]
    return plan


def read_config(target: Path) -> dict[str, str]:
    """Values of the settings this script owns. Any other way of writing them is an error, not a default."""
    path = target / CONFIG
    if not path.is_file():
        return {}
    known = {variable for variable, _ in DIRS.values()} | {"IOT_TOPIC_PREFIX"}
    values: dict[str, str] = {}
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except UnicodeDecodeError as exc:
        raise ScaffoldError(f"{CONFIG} is not UTF-8 text") from exc
    for number, line in enumerate(lines, 1):
        name = re.match(r"\s*(?:export\s+|override\s+)?(IOT_[A-Z_]+)", line)
        if not name or name.group(1) not in known:
            continue
        exact = re.fullmatch(r"(IOT_[A-Z_]+)\s*\?=\s*([^\s#]+)\s*", line)
        if not exact:
            raise ScaffoldError(f"{CONFIG} line {number}: write it as `{name.group(1)} ?= value`, with nothing after")
        if exact.group(1) in values:  # Make keeps the first `?=`, so a second one would mislead
            raise ScaffoldError(f"{CONFIG} line {number}: {exact.group(1)} is set twice")
        values[exact.group(1)] = exact.group(2)
    missing = sorted(known - set(values) - OPTIONAL)
    if missing:
        raise ScaffoldError(f"{CONFIG} does not set {', '.join(missing)}; add them or delete the file")
    return values


def settings_for(target: Path, given: dict[str, str], prefix: str | None, firmware: bool) -> dict[str, str]:
    """Make variables: the project's existing config wins; a contradicting option is refused."""
    existing = read_config(target)
    unknown = sorted(set(given) - set(DIRS))
    if unknown:
        raise ScaffoldError(f"unknown --dir key(s): {', '.join(unknown)}; choose from {', '.join(DIRS)}")
    values: dict[str, str] = {}
    wanted = [(var, default, given.get(key), DIR_RE) for key, (var, default) in DIRS.items()]
    wanted.append(("IOT_TOPIC_PREFIX", "site1", prefix, PREFIX_RE))
    for variable, default, option, rule in wanted:
        if option and variable in existing and existing[variable] != option:
            raise ScaffoldError(f"{CONFIG} already sets {variable} = {existing[variable]}; edit it yourself to change it")
        if option and existing and variable not in existing and option != default:
            raise ScaffoldError(f"add `{variable} ?= {option}` to {CONFIG}, then run again without --dir for it")
        value = option or existing.get(variable, default)
        if not re.fullmatch(rule, value):
            raise ScaffoldError(f"{variable}: {value!r} does not match {rule}")
        values[variable] = value
    # A project without firmware must not collide with a firmware folder it never asked for.
    folders = [values[variable] for variable, _ in DIRS.values() if firmware or variable not in OPTIONAL]
    for index, first in enumerate(folders):
        for second in folders[index + 1 :]:
            if f"{first}/".startswith(f"{second}/") or f"{second}/".startswith(f"{first}/"):
                raise ScaffoldError(f"folders must not be equal or nested: {first!r} and {second!r}")
    return values


def destination(target: Path, rel: str) -> Path:
    """Target path for rel; refuses escapes, symlinks and non-directories on the way."""
    parts = Path(rel).parts
    if not parts or Path(rel).is_absolute() or ".." in parts or parts[0] in (".git", ".claude"):
        raise ScaffoldError(f"unsafe destination: {rel!r}")
    current = target
    for index, part in enumerate(parts):
        current = current / part
        if current.is_symlink():
            raise ScaffoldError(f"{rel}: {current} is a symlink; refusing to write through it")
        if current.exists() and index < len(parts) - 1 and not current.is_dir():
            raise ScaffoldError(f"{rel}: {current} is a file, so the folder cannot be created")
    if current.exists() and not current.is_file():
        raise ScaffoldError(f"{rel}: {current} exists and is not a regular file")
    return current


def build(target: Path, profiles: list[str], given: dict[str, str], prefix: str | None) -> dict:
    bad = sorted(set(profiles) - set(PROFILES))
    if bad or not profiles:
        raise ScaffoldError(f"choose --profile from: {', '.join(PROFILES)}")
    firmware = "esp32-firmware" in profiles or (target / "make" / "iot-esp32.mk").is_file()
    values = settings_for(target, given, prefix, firmware)
    # Only the requested profiles are copied: files of installed ones are the user's to change or remove.
    # Installed profiles only decide whether the integration test now applies.
    requested = set(profiles)
    present = {
        name
        for name, fragment in zip(PROFILES, ("iot-edge.mk", "iot-sim.mk", "iot-mqtt.mk", "iot-esp32.mk"), strict=True)
        if (target / "make" / fragment).is_file()
    }
    selected = requested | present
    integration = INTEGRATION <= selected and (
        INTEGRATION <= requested or not (target / "make" / "iot-integration.mk").is_file()
    )

    files: dict[str, tuple[bytes, bool, bool]] = {}  # rel -> (content, executable, seed)
    for asset, key, rel in sources(requested, integration):
        base = values[DIRS[key][0]] if key else ""
        if asset.is_file():
            pairs = [(asset, f"{base}/{rel}" if base else rel)]
        else:
            folder = f"{base}/{rel}" if rel else base
            pairs = [
                (path, f"{folder}/{path.relative_to(asset).as_posix()}")
                for path in sorted(asset.rglob("*"))
                if path.is_file() and not SKIP.intersection(path.relative_to(asset).parts)
            ]
        if not pairs:
            raise ScaffoldError(f"template missing: {asset}")
        for path, out in pairs:
            # Manifests are stored as *.tmpl so the kit's own copy is never detected as a project.
            files[out.removesuffix(".tmpl")] = (path.read_bytes(), path.suffix == ".sh", False)
    config = "# Project paths and protocol settings for the IoT targets. Edit freely; it is never overwritten.\n"
    config += "".join(f"{name} ?= {value}\n" for name, value in values.items())
    files[CONFIG] = (config.encode(), False, True)
    # GNU Make prefers these names, so a generated Makefile beside them would never be read.
    # Exact directory entries: on a case-insensitive disk "makefile" would also match our own Makefile.
    names = {entry.name for entry in target.iterdir()} if target.is_dir() else set()
    other_makefile = bool(names & {"GNUmakefile", "makefile"})
    if not other_makefile:
        files["Makefile"] = ((SKILLS / "iot-edge" / "assets" / "common" / "Makefile").read_bytes(), False, True)

    actions: list[tuple[str, str]] = []
    writes: dict[str, tuple[bytes, bool]] = {}
    for rel, (content, executable, seed) in sorted(files.items()):
        path = destination(target, rel)
        if not path.exists():
            actions.append(("create", rel))
            writes[rel] = (content, executable)
        elif path.read_bytes() == content:
            actions.append(("same", rel))
        else:
            actions.append(("kept" if seed else "conflict", rel))

    ignore = destination(target, ".gitignore")
    # Bytes, not text: existing line endings and encoding must survive the append.
    current = ignore.read_bytes() if ignore.is_file() else b""
    wanted = list(GITIGNORE)
    if "mqtt-infra" in selected:
        wanted.append(f"{values['IOT_INFRA_DIR']}/secrets/")
    if "esp32-firmware" in selected:  # here too: a project may keep its own .gitignore in the firmware folder
        wanted += [f"{values['IOT_FIRMWARE_DIR']}/{name}"
                   for name in ("sdkconfig", "sdkconfig.old", "build*/", "managed_components/")]
    missing = [line.encode() for line in wanted if line.encode() not in current.splitlines()]
    if missing:
        newline = b"\r\n" if b"\r\n" in current else b"\n"
        separator = b"" if not current or current.endswith(b"\n") else newline
        writes[".gitignore"] = (current + separator + newline.join(missing) + newline, False)
        actions.append(("append", ".gitignore"))

    notes = []
    if ("kept", "Makefile") in actions or other_makefile:
        notes.append("your makefile was not changed: add `include iot.mk` at its END, or run `make -f iot.mk`")
    return {"actions": actions, "writes": writes, "notes": notes, "profiles": sorted(selected)}


def write(target: Path, writes: dict[str, tuple[bytes, bool]]) -> None:
    done = 0
    temp = None
    try:
        # make/ fragments go last: their presence is what marks a profile as installed.
        for rel, (content, executable) in sorted(writes.items(), key=lambda item: (item[0].startswith("make/"), item[0])):
            path = destination(target, rel)
            path.parent.mkdir(parents=True, exist_ok=True)
            mode = path.stat().st_mode & 0o777 if path.is_file() else (0o755 if executable else 0o644)
            handle, temp = tempfile.mkstemp(dir=path.parent, prefix=".scaffold-")
            with os.fdopen(handle, "wb") as out:
                out.write(content)
            os.chmod(temp, mode)
            os.replace(temp, path)
            temp = None
            done += 1
    except OSError as exc:
        raise ScaffoldError(
            f"stopped after {done} of {len(writes)} files ({exc.strerror}: {exc.filename}). "
            "Fix the cause and run again; files already written are skipped."
        ) from exc
    finally:
        if temp and os.path.exists(temp):
            os.unlink(temp)


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="scaffold_iot.py")
    parser.add_argument("command", choices=["detect", "scaffold"])
    parser.add_argument("--target", required=True)
    parser.add_argument("--profile", action="append", default=[])
    parser.add_argument("--dir", action="append", default=[])
    parser.add_argument("--topic-prefix")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--keep-existing", action="store_true")
    args = parser.parse_args(argv)
    try:
        target = Path(args.target).expanduser().resolve()
        if target.exists() and not target.is_dir():
            raise ScaffoldError(f"target is not a directory: {target}")
        if args.command == "detect":
            if not target.is_dir():
                raise ScaffoldError(f"target does not exist: {target}")
            print(json.dumps(detect(target), indent=2))
            return 0
        if ".git" in target.parts or target.name == ".claude":
            raise ScaffoldError(f"refusing to scaffold into {target}: it belongs to git or Claude Code")
        if any("=" not in item for item in args.dir):
            raise ScaffoldError("--dir takes key=path")
        plan = build(target, args.profile, dict(d.split("=", 1) for d in args.dir), args.topic_prefix)
        for action, rel in plan["actions"]:
            print(f"{action:9} {rel}")
        for note in plan["notes"]:
            print(f"NOTE: {note}")
        conflicts = [rel for action, rel in plan["actions"] if action == "conflict"]
        if conflicts and not args.keep_existing:
            print(f"CONFLICT: {len(conflicts)} existing file(s) differ from the templates. Nothing written.")
            print("Review them; --keep-existing keeps yours and creates only the missing files.")
            return 3
        if not args.apply:
            print(f"DRY RUN: {len(plan['writes'])} file(s) would be written. Nothing written.")
            return 0
        write(target, plan["writes"])
        print(f"OK: {len(plan['writes'])} file(s) written, {len(conflicts)} kept; profiles: {', '.join(plan['profiles'])}")
        return 0
    except ScaffoldError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


def selftest() -> int:
    import contextlib
    import io
    import subprocess

    failures: list[str] = []

    def check(label: str, ok: bool) -> None:
        print(f"  {'ok  ' if ok else 'FAIL'} {label}")
        if not ok:
            failures.append(label)

    def call(*argv: str) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = run(list(argv))
        return code, out.getvalue()

    def snapshot(base: Path) -> dict[str, bytes]:
        return {p.relative_to(base).as_posix(): p.read_bytes() for p in base.rglob("*") if p.is_file()}

    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()
        target = base / "app"
        target.mkdir()
        (target / "Makefile").write_text("mine:\n")
        (target / ".gitignore").write_text("node_modules")
        args = ("scaffold", "--target", str(target), "--profile", "edge-gateway")

        before = snapshot(target)
        code, _ = call(*args)
        check("dry run writes nothing", code == 0 and snapshot(target) == before)
        code, _ = call(*args, "--apply")
        check("apply creates the gateway", code == 0 and (target / "edge/gateway/pyproject.toml").is_file())
        check("existing Makefile kept", (target / "Makefile").read_text() == "mine:\n")
        check("gitignore appended", (target / ".gitignore").read_text().startswith("node_modules\n.venv/\n"))
        once = snapshot(target)
        code, out = call(*args, "--apply")
        check("second run changes nothing", code == 0 and snapshot(target) == once and "0 file(s) written" in out)

        code, _ = call("scaffold", "--target", str(target), "--profile", "virtual-device", "--profile", "mqtt-infra", "--apply")
        check("third profile adds the integration test", code == 0 and (target / "tests/iot-integration/run.py").is_file())

        readme = target / "edge/gateway/README.md"
        readme.write_text("mine\n")
        (target / "edge/gateway/env.example").unlink()
        before = snapshot(target)
        code, out = call(*args, "--apply")
        check("a changed file is a conflict and nothing is written", code == 3 and snapshot(target) == before)
        code, _ = call(*args, "--apply", "--keep-existing")
        check("--keep-existing keeps it and restores the missing file", code == 0 and readme.read_text() == "mine\n"
              and (target / "edge/gateway/env.example").is_file())

        code, _ = call(*args, "--dir", "edge=services/gw", "--apply")
        check("moving a configured folder is refused", code == 2 and not (target / "services").exists())
        custom = base / "custom"
        code, _ = call("scaffold", "--target", str(custom), "--profile", "edge-gateway", "--dir", "edge=services/gw",
                       "--topic-prefix", "plant2", "--apply")
        config = read_config(custom) if custom.is_dir() else {}
        recorded = (config.get("IOT_EDGE_DIR"), config.get("IOT_TOPIC_PREFIX")) == ("services/gw", "plant2")
        check("custom folder and prefix are used and recorded",
              code == 0 and recorded and (custom / "services/gw/pyproject.toml").is_file())

        for label, extra in (("path escape", ("--dir", "edge=../out")), ("bad prefix", ("--topic-prefix", "a/#"))):
            code, _ = call("scaffold", "--target", str(base / "t2"), "--profile", "edge-gateway", *extra, "--apply")
            check(f"{label} is refused", code == 2 and not (base / "t2").exists())
        (base / "t3").mkdir()
        (base / "t3" / "edge").write_text("a file")
        before = snapshot(base / "t3")
        code, _ = call("scaffold", "--target", str(base / "t3"), "--profile", "edge-gateway", "--apply")
        check("a file blocking a folder stops before any write", code == 2 and snapshot(base / "t3") == before)
        outside = base / "outside"
        outside.mkdir()
        (base / "t4").mkdir()
        (base / "t4" / "edge").symlink_to(outside)
        code, _ = call("scaffold", "--target", str(base / "t4"), "--profile", "edge-gateway", "--apply")
        check("symlinked destination is refused", code == 2 and not list(outside.iterdir()))

        for label, extra in (("equal folders", ("--dir", "edge=svc", "--dir", "sim=svc")),
                             ("nested folders", ("--dir", "sim=edge/gateway/sim"))):
            code, _ = call("scaffold", "--target", str(base / "t5"), "--profile", "edge-gateway", *extra, "--apply")
            check(f"{label} are refused", code == 2 and not (base / "t5").exists())
        code, _ = call("scaffold", "--target", str(base / "t6" / ".git"), "--profile", "edge-gateway")
        check("a .git folder is refused as a target", code == 2)

        # A project with the kit copied into it must be able to scaffold itself.
        own = base / "own"
        shutil.copytree(SKILLS, own / ".claude" / "skills", ignore=shutil.ignore_patterns("__pycache__", ".venv"))
        script = own / ".claude" / "skills" / "iot-edge" / "scripts" / "scaffold_iot.py"
        done = subprocess.run(
            [sys.executable, "-B", str(script), "scaffold", "--target", str(own), "--profile", "edge-gateway", "--apply"],
            capture_output=True,
            check=False,
        )
        check("a copied kit scaffolds its own project", done.returncode == 0 and (own / "iot.mk").is_file())

        # Installed profiles are left alone when another is added.
        later = base / "later"
        call("scaffold", "--target", str(later), "--profile", "edge-gateway", "--apply")
        (later / "edge/gateway/README.md").write_text("mine\n")
        (later / "edge/gateway/env.example").unlink()
        code, _ = call("scaffold", "--target", str(later), "--profile", "virtual-device", "--apply")
        check("adding a profile ignores edits and removals in others",
              code == 0 and not (later / "edge/gateway/env.example").exists())

        config_file = later / "iot.config.mk"
        config_file.write_text(config_file.read_text().replace("IOT_SIM_DIR ?=", "IOT_SIM_DIR :="))
        code, out = call("scaffold", "--target", str(later), "--profile", "mqtt-infra")
        check("an unreadable config line stops with its number", code == 2 and "line" in out)

        # An add that stops half way must be completed by running it again.
        half = base / "half"
        call("scaffold", "--target", str(half), "--profile", "edge-gateway", "--apply")
        (half / "sim").mkdir()
        (half / "sim").chmod(0o500)
        add = ("scaffold", "--target", str(half), "--profile", "virtual-device", "--profile", "mqtt-infra", "--apply")
        first, _ = call(*add)
        (half / "sim").chmod(0o755)
        second, _ = call(*add)
        check("an interrupted add is completed by a rerun",
              (first, second) == (2, 0) and (half / "tests/iot-integration/run.py").is_file())

        code, out = call("scaffold", "--target", str(half), "--profile", "edge-gateway")
        check("our own Makefile is not taken for another one", code == 0 and "was not changed" not in out)

        twice = half / "iot.config.mk"
        twice.write_text(twice.read_text() + "IOT_EDGE_DIR ?= other\n")
        code, out = call("scaffold", "--target", str(half), "--profile", "edge-gateway")
        check("a setting given twice is refused", code == 2 and "twice" in out)

        guard = base / "guard"
        (guard / ".claude").mkdir(parents=True)
        _, before = call("detect", "--target", str(guard))
        (guard / ".claude" / "hooks").mkdir()
        for name in ("pre-bash-hardware-guard.py", "pre-bash-guard.py"):
            (guard / ".claude" / "hooks" / name).write_text("")
        (guard / ".claude" / "settings.json").write_text('{"command": "pre-bash-hardware-guard.py"}\n')
        _, mention = call("detect", "--target", str(guard))
        entry = {"matcher": "Bash", "hooks": [{"command": "python3 pre-bash-hardware-guard.py"}]}
        (guard / ".claude" / "settings.json").write_text(json.dumps({"hooks": {"PreToolUse": [entry]}}))
        _, after = call("detect", "--target", str(guard))
        check("detect reports whether the hardware guard is registered",
              '"MISSING"' in before and '"MISSING"' in mention and '"registered"' in after)

        node = base / "node"
        code, _ = call("scaffold", "--target", str(node), "--profile", "esp32-firmware", "--apply")
        check("the firmware profile brings the project, contract, hardware record and enrollment fixtures",
              code == 0 and all((node / name).is_file() for name in (
                  "firmware/esp32/main/app_main.c", "firmware/esp32/.gitignore", "firmware/esp32/hil/check_record.py",
                  "firmware/esp32/provisioning/fixtures.json", "contracts/iot/telemetry.v1.schema.json",
                  "make/iot-esp32.mk")) and not (node / "tests").exists())

        older = base / "older"
        call("scaffold", "--target", str(older), "--profile", "edge-gateway", "--apply")
        old_config = older / "iot.config.mk"
        old_config.write_text("".join(line for line in old_config.read_text().splitlines(keepends=True)
                                      if "FIRMWARE" not in line))
        add_firmware = ("scaffold", "--target", str(older), "--profile", "esp32-firmware")
        refused, _ = call(*add_firmware, "--dir", "firmware=fw/node", "--apply")
        added, _ = call(*add_firmware, "--apply")
        check("an earlier config without the firmware folder still works, and a custom one must be recorded",
              (refused, added) == (2, 0) and (older / "firmware/esp32/CMakeLists.txt").is_file())

        check("firmware credentials are ignored from the root too",
              "firmware/esp32/sdkconfig" in (node / ".gitignore").read_text().splitlines())

        clash = base / "clash"
        call("scaffold", "--target", str(clash), "--profile", "edge-gateway", "--dir", "edge=firmware", "--apply")
        clash_config = clash / "iot.config.mk"
        clash_config.write_text("".join(line for line in clash_config.read_text().splitlines(keepends=True)
                                        if "FIRMWARE" not in line))
        rerun, _ = call("scaffold", "--target", str(clash), "--profile", "edge-gateway", "--apply")
        add, _ = call("scaffold", "--target", str(clash), "--profile", "esp32-firmware", "--apply")
        check("an unused firmware default never blocks a project; a real clash is still refused", (rerun, add) == (0, 2))

        gnu = base / "gnu"
        gnu.mkdir()
        (gnu / "GNUmakefile").write_text("mine:\n")
        code, out = call("scaffold", "--target", str(gnu), "--profile", "edge-gateway", "--apply")
        check("GNUmakefile is respected", code == 0 and not (gnu / "Makefile").exists() and "include iot.mk" in out)

        probe = base / "probe"
        probe.mkdir()
        (probe / "package.json").write_text('{"dependencies":{"react":"19.0.0"}}')
        check("detect: a web project is none", detect(probe)["status"] == "none")
        (probe / "board.dts").write_text("")
        check("detect: weak evidence is ambiguous", detect(probe)["status"] == "ambiguous")
        (probe / "platformio.ini").write_text("[env]\n")
        check("detect: strong evidence is positive", detect(probe)["status"] == "positive")

    print(f"RESULT: {'FAIL' if failures else 'PASS'} ({len(failures)} failure(s))")
    return 1 if failures else 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--selftest"]:
        sys.exit(selftest())
    sys.exit(run(sys.argv[1:]))
