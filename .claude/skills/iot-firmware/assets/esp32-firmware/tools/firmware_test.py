"""Firmware checks that need no hardware. It never flashes or opens a serial port.

    python3 firmware_test.py host      portable logic with a host C compiler, plus the JSON contract
    python3 firmware_test.py build     ESP32-S3 image with the pinned ESP-IDF container
    python3 firmware_test.py emulate   run that firmware in QEMU; with the gateway and broker present,
                                       deliver its telemetry over real MQTT

A pass proves host or emulated behavior only: no electrical, timing, radio or sensor evidence.
"""

import json
import os
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

IMAGE = "espressif/idf:v6.1.1@sha256:2b4f966c37eaedc19542b0637a5f850b2eff9478d8e858192aa0073d92c2dc91"
PROJECT = Path(__file__).resolve().parents[1]
SAMPLES = 8


def root_and_config() -> tuple[Path, dict[str, str]]:
    for parent in PROJECT.parents:
        config = parent / "iot.config.mk"
        if config.is_file():
            pairs = [line.split("?=", 1) for line in config.read_text().splitlines() if "?=" in line]
            return parent, {name.strip(): value.strip() for name, value in pairs}
    raise SystemExit("iot.config.mk not found above the firmware folder")


def check(label: str, ok: bool) -> None:
    print(f"{'PASS' if ok else 'FAIL'} {label}", flush=True)
    if not ok:
        raise SystemExit(1)


def require(tool: str) -> None:
    if not shutil.which(tool):
        raise SystemExit(f"BLOCKED: {tool} is not installed; nothing was checked")


def require_docker() -> None:
    require("docker")
    if subprocess.run(["docker", "info"], check=False, capture_output=True).returncode:
        raise SystemExit("BLOCKED: the Docker daemon is not reachable; nothing was checked")


def fixtures() -> None:
    """The hardware record checker and enrollment rejection cases, when the scaffold placed them here."""
    for label, script, args in (("hardware record checker rejects incomplete records", "hil/check_record.py",
                                 ["--selftest"]),
                                ("enrollment rejection fixtures pass", "provisioning/enrollment_policy.py", [])):
        if (PROJECT / script).is_file():
            done = subprocess.run([sys.executable, "-B", str(PROJECT / script), *args], check=False)
            check(label, done.returncode == 0)


def host() -> None:
    require("cc")
    fixtures()
    root, config = root_and_config()
    domain = PROJECT / "components" / "domain"
    with tempfile.TemporaryDirectory() as tmp:
        binary = Path(tmp) / "test_domain"
        compile_command = [
            "cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-fsanitize=address,undefined",
            "-fno-sanitize-recover=all", f"-I{domain / 'include'}", *map(str, sorted(domain.glob("*.c"))),
            str(PROJECT / "host_test" / "test_domain.c"), "-lm", "-o", str(binary),
        ]
        check("host test compiles", subprocess.run(compile_command, check=False).returncode == 0)
        check("host tests pass", subprocess.run([str(binary)], check=False).returncode == 0)
        lines = subprocess.run([str(binary), "--emit"], check=True, capture_output=True, text=True).stdout.splitlines()
    check("firmware messages are JSON", len(lines) == 4 and all(json.loads(line) for line in lines))

    gateway = root / config.get("IOT_EDGE_DIR", "edge/gateway")
    if not (gateway / "pyproject.toml").is_file():
        print("NOT RUN contract check: no edge gateway in this project")
        return
    require("uv")
    program = (
        "import sys; from pathlib import Path; from iot_edge_gateway.contract import Contract\n"
        "c = Contract(Path(sys.argv[1]))\n"
        "for line in sys.stdin.read().splitlines(): c.decode(line.encode())\n"
    )
    done = subprocess.run(
        ["uv", "run", "--project", str(gateway), "python", "-c", program,
         str(root / config["IOT_CONTRACTS_PATH"])],
        input="\n".join(lines), text=True, check=False,
    )
    check("firmware messages match the shared contract the gateway enforces", done.returncode == 0)


def container(*command: str, name: str = "", network: str = "") -> list[str]:
    run = ["docker", "run", "--rm", "--user", f"{os.getuid()}:{os.getgid()}", "-e", "HOME=/tmp",
           "-v", f"{PROJECT}:/project", "-w", "/project"]
    run += ["--name", name] if name else []
    run += ["--network", network] if network else []
    return [*run, IMAGE, *command]


def idf(build_dir: str, *extra: str) -> list[str]:
    """A separate build folder and sdkconfig, so your own configuration is never touched."""
    return ["idf.py", "-B", build_dir, "-D", f"SDKCONFIG={build_dir}/sdkconfig", *extra]


def build() -> None:
    require_docker()
    if (PROJECT / "sdkconfig").is_file():  # your menuconfig choices: build what you configured
        print("using your sdkconfig")
        # Explicit: an earlier defaults build leaves its SDKCONFIG in the CMake cache, which would otherwise win.
        command = ["idf.py", "-B", "build", "-D", "SDKCONFIG=sdkconfig", "build"]
    else:
        print("no sdkconfig: building the committed defaults")
        command = idf("build", "build")
    check("ESP32-S3 image builds", subprocess.run(container(*command), check=False).returncode == 0)


def emulator_build(settings: dict[str, str]) -> None:
    folder = PROJECT / "build-qemu"
    folder.mkdir(exist_ok=True)
    folder.chmod(0o700)  # the test broker password ends up in several generated files below
    (folder / ".gitignore").write_text("*\n")
    lines = [f'CONFIG_IOT_{key}="{value}"' if not value.isdigit() and value != "y" else f"CONFIG_IOT_{key}={value}"
             for key, value in settings.items()]
    # QEMU's console is the UART. It does not emulate the clock the USB-Serial-JTAG monitor waits for, so the
    # firmware would hang before app_main. The hardware build keeps the default.
    lines.append("CONFIG_ESP_CONSOLE_SECONDARY_NONE=y")
    (folder / "test.defaults").write_text("\n".join(lines) + "\n")  # holds a test password
    (folder / "sdkconfig").unlink(missing_ok=True)  # regenerate from the defaults every run
    command = idf("build-qemu", "-D", "SDKCONFIG_DEFAULTS=sdkconfig.defaults;build-qemu/test.defaults", "build")
    done = subprocess.run(container(*command), check=False, capture_output=True, text=True)
    if done.returncode:
        print(done.stdout[-4000:], done.stderr[-2000:], sep="\n")
    check("firmware builds for the emulator", done.returncode == 0)


def run_qemu(network: str = "", seconds: int = 180) -> str:
    """Boot the image in QEMU until it reports IOT_DONE, then stop the container."""
    name = f"iot-qemu-{os.getpid()}"
    with tempfile.TemporaryDirectory() as tmp:
        log = Path(tmp) / "serial.log"
        with log.open("wb") as out:
            process = subprocess.Popen(
                container(*idf("build-qemu", "qemu"), name=name, network=network),
                stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
            )
        try:
            deadline = time.monotonic() + seconds
            while time.monotonic() < deadline and process.poll() is None:
                if "IOT_DONE" in log.read_text(errors="replace"):
                    break
                time.sleep(1)
        finally:
            subprocess.run(["docker", "rm", "-f", name], check=False, capture_output=True)
            process.wait(timeout=30)
        text = log.read_text(errors="replace")
    if "IOT_DONE" not in text:
        print(text[-4000:])
    return text


def stop(process: subprocess.Popen | None) -> None:
    """Signal the whole group: stopping only the `uv` wrapper would leave the gateway itself running."""
    if process is None or process.poll() is not None:
        return
    os.killpg(process.pid, signal.SIGTERM)
    try:
        process.wait(timeout=20)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        process.wait()


def emulate_offline() -> None:
    emulator_build({"SAMPLE_COUNT": str(SAMPLES), "SAMPLE_PERIOD_MS": "200"})
    serial = run_qemu()
    check("firmware boots in QEMU and finishes its samples", "IOT_DONE" in serial)
    messages = [json.loads(line.split("TELEMETRY ", 1)[1]) for line in serial.splitlines() if "TELEMETRY {" in line]
    check("every sample was printed once, in order", [m["seq"] for m in messages] == list(range(SAMPLES)))
    check("a failed read is missing, not zero", any(m["quality"] == "missing" and m["value"] is None for m in messages))
    print("RESULT: PASS (emulated boot only; no network, no hardware)")


def emulate_with_gateway(root: Path, config: dict[str, str]) -> None:
    require("uv")
    infra, gateway = root / config["IOT_INFRA_DIR"], root / config["IOT_EDGE_DIR"]
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env = os.environ | {
        "IOT_MQTT_PORT": str(port), "MQTT_HOST": "127.0.0.1", "MQTT_PORT": str(port),
        "IOT_TOPIC_PREFIX": config["IOT_TOPIC_PREFIX"], "IOT_CONTRACTS_DIR": str(root / config["IOT_CONTRACTS_PATH"]),
    }
    env.pop("VIRTUAL_ENV", None)
    env.pop("MQTT_CA_FILE", None)
    subprocess.run(["bash", str(infra / "scripts" / "make-credentials.sh")], env=env, check=True)
    secrets = dict(line.split("=", 1) for line in (infra / "secrets" / "dev.env").read_text().split())
    project = f"iot-qemu-{os.getpid()}"
    compose = ["docker", "compose", "-p", project, "-f", str(infra / "compose.yaml")]
    gateway_process = None
    with tempfile.TemporaryDirectory() as tmp:
        database, log = Path(tmp) / "gateway.db", Path(tmp) / "gateway.log"
        try:
            check("broker starts", subprocess.run([*compose, "up", "-d", "--wait"], env=env, check=False).returncode == 0)
            with log.open("wb") as out:
                gateway_process = subprocess.Popen(
                    ["uv", "run", "--project", str(gateway), "python", "-m", "iot_edge_gateway"],
                    env=env | {"MQTT_USERNAME": "gateway", "MQTT_PASSWORD": secrets["IOT_GATEWAY_PASSWORD"],
                               "GATEWAY_DB": str(database)},
                    stdout=out, stderr=subprocess.STDOUT, start_new_session=True,
                )
            deadline = time.monotonic() + 60
            while ("gateway_ready" not in log.read_text(errors="replace") and gateway_process.poll() is None
                   and time.monotonic() < deadline):
                time.sleep(0.5)
            ready = "gateway_ready" in log.read_text(errors="replace")
            if not ready:
                print(log.read_text(errors="replace")[-4000:])
            check("gateway is ready", ready)

            container_id = subprocess.run([*compose, "ps", "-q", "mqtt"], env=env, check=True,
                                          capture_output=True, text=True).stdout.strip()
            address = subprocess.run(
                ["docker", "inspect", "-f", "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}", container_id],
                check=True, capture_output=True, text=True,
            ).stdout.strip()
            emulator_build({
                "NETWORK_OPENETH": "y", "BROKER_URI": f"mqtt://{address}:1883", "DEVICE_ID": "dev-001",
                "MQTT_PASSWORD": secrets["IOT_DEVICE_PASSWORD"], "TOPIC_PREFIX": config["IOT_TOPIC_PREFIX"],
                "SAMPLE_COUNT": str(SAMPLES), "SAMPLE_PERIOD_MS": "500",
            })
            serial = run_qemu(network=f"{project}_default")
            check("firmware delivered every sample and was acknowledged", "IOT_DONE" in serial)
            connection = sqlite3.connect(database)
            rows = [json.loads(row[0]) for row in
                    connection.execute("SELECT message FROM telemetry WHERE device_id='dev-001' ORDER BY seq")]
            connection.close()
            check(f"gateway stored {SAMPLES} messages from one boot",
                  [r["seq"] for r in rows] == list(range(SAMPLES)) and len({r["boot_id"] for r in rows}) == 1)
            check("the failed read is stored as missing",
                  any(r["quality"] == "missing" and r["value"] is None for r in rows))
        finally:
            try:
                stop(gateway_process)
            finally:  # -v: this throwaway project's volumes would otherwise accumulate
                subprocess.run([*compose, "down", "-v"], env=env, check=False, capture_output=True)
    print("RESULT: PASS (emulated firmware, real broker and gateway; no hardware involved)")


def emulate() -> None:
    require_docker()
    root, config = root_and_config()
    parts = (("IOT_INFRA_DIR", "compose.yaml"), ("IOT_EDGE_DIR", "pyproject.toml"))
    if all((root / config.get(name, "") / file).is_file() for name, file in parts):
        emulate_with_gateway(root, config)
    else:
        emulate_offline()


def espemu() -> None:
    """Optional second emulator. ESP_EMU is a Linux esp-emu binary you downloaded and verified yourself."""
    require_docker()
    binary = Path(os.environ.get("ESP_EMU", "")).expanduser()
    if not binary.is_file():
        raise SystemExit("BLOCKED: set ESP_EMU to a Linux esp-emu binary for your Docker architecture; see README")
    emulator_build({"SAMPLE_COUNT": str(SAMPLES), "SAMPLE_PERIOD_MS": "200"})
    merge = idf("build-qemu", "merge-bin", "-o", "merged.bin")
    check("flash image is merged", subprocess.run(container(*merge), check=False, capture_output=True).returncode == 0)
    command = [
        "docker", "run", "--rm", "--network", "none", "-v", f"{binary.resolve()}:/esp-emu:ro",
        "-v", f"{PROJECT / 'build-qemu'}:/firmware:ro", "--entrypoint", "/esp-emu", IMAGE,
        "--chip", "esp32s3", "--firmware", "/firmware/merged.bin",
        "--exit-on", "IOT_DONE", "--fail-text", "Rebooting", "--timeout", "120s",
    ]
    done = subprocess.run(command, check=False, capture_output=True, text=True)
    output = done.stdout + done.stderr
    check("firmware boots in ESP-EMU and finishes its samples", done.returncode == 0 and "IOT_DONE" in output)
    print("RESULT: PASS (emulated boot only; no network, no hardware)")


if __name__ == "__main__":
    actions = {"host": host, "build": build, "emulate": emulate, "espemu": espemu}
    if len(sys.argv) != 2 or sys.argv[1] not in actions:
        raise SystemExit("usage: firmware_test.py host|build|emulate|espemu")
    actions[sys.argv[1]]()
