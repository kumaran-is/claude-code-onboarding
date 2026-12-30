"""Real broker, real gateway, simulated device. Proves protocol integration, not hardware.

Run with `make iot-integration`. Needs Docker and uv. Uses its own compose project and port.
"""

import json
import os
import re
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path


def find_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / "iot.config.mk").is_file():
            return parent
    raise SystemExit("iot.config.mk not found above this script")


ROOT = find_root()
CONFIG = dict(
    re.findall(r"^(IOT_[A-Z_]+)\s*\?=\s*(\S+)", (ROOT / "iot.config.mk").read_text(), re.MULTILINE)
)


def setting(name: str) -> str:
    return os.environ.get(name) or CONFIG[name]


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def eventually(condition: Callable[[], bool], seconds: float = 30) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.2)
    return condition()


def stop(process: subprocess.Popen[bytes]) -> None:
    process.terminate()
    try:
        process.wait(timeout=20)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=10)


def uv_run(project: Path, module: str) -> list[str]:
    locked = ["--locked"] if (project / "uv.lock").is_file() else []
    return ["uv", "run", *locked, "--project", str(project), "python", "-m", module]


def main() -> int:
    infra = ROOT / setting("IOT_INFRA_DIR")
    edge = ROOT / setting("IOT_EDGE_DIR")
    sim = ROOT / setting("IOT_SIM_DIR")
    prefix = setting("IOT_TOPIC_PREFIX")
    port = free_port()
    env = os.environ | {
        "IOT_MQTT_PORT": str(port),
        "MQTT_HOST": "127.0.0.1",
        "MQTT_PORT": str(port),
        "IOT_TOPIC_PREFIX": prefix,
        "IOT_CONTRACTS_DIR": str(ROOT / setting("IOT_CONTRACTS_PATH")),
    }
    env.pop("VIRTUAL_ENV", None)
    env.pop("MQTT_CA_FILE", None)
    subprocess.run(["bash", str(infra / "scripts" / "make-credentials.sh")], env=env, check=True)
    secrets = dict(line.split("=", 1) for line in (infra / "secrets" / "dev.env").read_text().split())
    compose = ["docker", "compose", "-p", f"iot-it-{os.getpid()}", "-f", str(infra / "compose.yaml")]
    device_env = env | {"MQTT_USERNAME": "dev-001", "MQTT_PASSWORD": secrets["IOT_DEVICE_PASSWORD"]}

    def device(*args: str, password: str | None = None) -> tuple[int, str]:
        run_env = device_env | ({"MQTT_PASSWORD": password} if password else {})
        command = [*uv_run(sim, "iot_virtual_device"), *args]
        done = subprocess.run(command, check=False, env=run_env, timeout=120, capture_output=True, text=True)
        return done.returncode, done.stderr

    def check(label: str, ok: bool) -> None:
        print(f"{'PASS' if ok else 'FAIL'} {label}", flush=True)
        if not ok:
            raise AssertionError(label)

    with tempfile.TemporaryDirectory() as tmp:
        database = Path(tmp) / "gateway.db"
        logs: list[Path] = []
        running: list[subprocess.Popen[bytes]] = []

        def query(sql: str, *values: str) -> int:
            connection = sqlite3.connect(database)
            try:
                return int(connection.execute(sql, values).fetchone()[0])
            finally:
                connection.close()

        def rows(boot: str) -> int:
            sql = "SELECT COUNT(*) FROM telemetry WHERE device_id=? AND boot_id=?"
            return query(sql, "dev-001", boot)

        def seen() -> str:
            return "".join(log.read_text(errors="replace") for log in logs)

        def start_gateway(**extra: str) -> subprocess.Popen[bytes]:
            log = Path(tmp) / f"gateway-{len(logs)}.log"
            logs.append(log)
            gateway_env = env | {
                "MQTT_USERNAME": "gateway",
                "MQTT_PASSWORD": secrets["IOT_GATEWAY_PASSWORD"],
                "GATEWAY_DB": str(database),
                **extra,
            }
            with log.open("wb") as out:
                process = subprocess.Popen(
                    uv_run(edge, "iot_edge_gateway"), env=gateway_env, stdout=out, stderr=subprocess.STDOUT
                )
            running.append(process)
            eventually(lambda: "gateway_ready" in log.read_text(errors="replace") or process.poll() is not None)
            if "gateway_ready" not in log.read_text(errors="replace"):
                sys.stderr.write(log.read_text(errors="replace"))
                raise AssertionError("gateway never became ready")
            return process

        def raw_publish(topic_device: str, boot: str, client_id: str | None = None) -> None:
            """Publish from inside the broker container with dev-001's own credentials."""
            payload = json.dumps(
                {
                    "schema_version": 1,
                    "device_id": topic_device,
                    "boot_id": boot,
                    "seq": 0,
                    "channel": "temperature",
                    "quality": "ok",
                    "value": 1,
                    "unit": "Cel",
                    "uptime_ms": 1,
                    "observed_at": None,
                }
            )
            login = ["-u", "dev-001", "-P", secrets["IOT_DEVICE_PASSWORD"]]
            login += ["-i", client_id] if client_id else []
            topic = f"{prefix}/v1/devices/{topic_device}/telemetry"
            publish = ["mosquitto_pub", "-h", "127.0.0.1", "-V", "mqttv5", "-q", "1"]
            command = [*compose, "exec", "-T", "mqtt", *publish, *login, "-t", topic, "-m", payload]
            subprocess.run(command, env=env, check=False, timeout=30, capture_output=True)
            time.sleep(2)

        try:
            subprocess.run([*compose, "up", "-d", "--wait"], env=env, check=True)
            time.sleep(1)
            gateway = start_gateway()

            code, _ = device("--boot-id", "it-nominal")
            check("nominal scenario is acknowledged", code == 0)
            check("nominal scenario is stored", rows("it-nominal") == 10)
            code, output = device("--scenario", "duplicate", "--boot-id", "it-dup")
            check("duplicates are acknowledged as duplicates", code == 0 and "duplicates=0" not in output)
            check("duplicates are stored once", rows("it-dup") == 10)
            code, _ = device("--scenario", "reorder", "--boot-id", "it-reorder")
            check("reordered messages are stored", code == 0 and rows("it-reorder") == 10)
            code, output = device("--boot-id", "it-nominal", "--seed", "2")
            check(
                "same identity with new content is rejected",
                code == 1 and "rejected=10" in output and rows("it-nominal") == 10,
            )
            code, _ = device("--boot-id", "it-auth", "--ack-timeout", "3", password="wrong")
            check("wrong password cannot publish", code != 0 and rows("it-auth") == 0)

            # The first publish proves the probe reaches the gateway, so the later results mean something.
            raw_publish("dev-001", "it-acl-own")
            check("control: a device can publish for itself", rows("it-acl-own") == 1)
            raw_publish("dev-002", "it-acl-other")
            others = query("SELECT COUNT(*) FROM telemetry WHERE device_id=?", "dev-002")
            check(
                "a device cannot publish for another device",
                others == 0 and "dev-002" not in seen() and gateway.poll() is None,
            )
            sessions = seen().count("gateway_ready")
            raw_publish("dev-001", "it-takeover", client_id="gateway")
            check(
                "a device cannot take over the gateway session",
                rows("it-takeover") == 1 and seen().count("gateway_ready") == sessions,
            )

            # A gateway that cannot store must not acknowledge, and nothing may be lost.
            stop(gateway)
            failing = start_gateway(GATEWAY_MAX_ROWS="0")
            code, _ = device("--boot-id", "it-redeliver", "--ack-timeout", "3", "--attempts", "1")
            exited = eventually(lambda: failing.poll() is not None)
            check(
                "a storage failure stops the gateway without an acknowledgment",
                code != 0 and exited and failing.poll() != 0 and rows("it-redeliver") == 0,
            )
            start_gateway()
            check(
                "unacknowledged messages are redelivered after restart",
                eventually(lambda: rows("it-redeliver") == 10),
            )
        finally:
            try:
                for process in running:
                    if process.poll() is None:
                        stop(process)
            finally:
                subprocess.run([*compose, "down", "-v"], env=env, check=False)
    print("RESULT: PASS (protocol integration with a simulated device; no hardware involved)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
