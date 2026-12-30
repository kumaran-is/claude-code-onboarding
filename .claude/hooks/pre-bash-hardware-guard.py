#!/usr/bin/env python3
"""PreToolUse -> Bash: keep physical device operations in human hands.

DENY (exit 2): a command that flashes, erases, burns eFuses, provisions or updates a device over the air.
ASK: a serial, monitor or debug command (it can reset or halt a board), or a target or script whose name
suggests a device write (`make flash`, `./flash.sh`). Names containing only upload, erase or provision ask when
the working folder looks like a firmware project.
Builds, host tests, simulators and emulators pass silently.

Failure posture: security enforcement, fails CLOSED on an unreadable payload, a missing parser or an internal error.

This is defense in depth, NOT a sandbox. It reads the command text only, so it cannot see inside scripts,
Python or Node code, MCP tools, HTTP requests to a device, arguments held in variables or files, raw copies to a
mounted board, or a renamed binary. Physical authorization stays with a person.

Test: python3 .claude/hooks/pre-bash-hardware-guard.py --selftest
"""

import bisect
import importlib.util
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL_NAMES = (
    r"idf\.py|esptool|espefuse|parttool|otatool|espota|esp_prov|espflash|platformio|arduino-cli|esphome|probe-rs|"
    r"openocd|nrfjprog|nrfutil|picotool|st-flash|STM32_Programmer|dfu-util|avrdude|mpremote|ampy|rshell|pyocd|"
    r"JLinkExe|bossac|stm32flash|teensy_loader|mcumgr|cargo-flash|cargo-embed"
)
# Cheap first look: a command that matches none of these cannot reach a rule below.
INTEREST = re.compile(
    TOOL_NAMES + r"|\bpio\b|\bwest\b|cargo|particle|create-ota|flash|erase|upload|provision|efuse|\bota\b|gdb\b",
    re.IGNORECASE,
)
STRONG = re.compile(r"(^|[-_:./])(flash(all|er)?|efuse|ota)([-_:.]|$)", re.IGNORECASE)
WEAK = re.compile(r"(^|[-_:./])(erase|upload|provision)([-_:.]|$)", re.IGNORECASE)
FIRMWARE_MARKERS = ("platformio.ini", "sdkconfig", "sdkconfig.defaults", "west.yml", "prj.conf", "iot.config.mk")
# Programs that run another program named later in their own arguments.
RUNNERS = {
    "sudo", "doas", "env", "nice", "nohup", "time", "command", "exec", "builtin", "setsid", "stdbuf", "timeout",
    "gtimeout", "watch", "flock", "script", "caffeinate", "su", "ssh", "uv", "uvx", "poetry", "pipenv", "pipx",
    "pdm", "hatch", "conda", "nix", "mise", "direnv", "docker", "podman", "npx", "kubectl", "tmux", "screen",
    "nix-shell", "arch", "unbuffer", "parallel",
}
# These also take a whole command as one argument.
TEXT_RUNNERS = {"ssh", "watch", "flock", "script", "su", "env", "tmux", "screen", "nix-shell", "parallel"}
# A runner whose program only reads, installs or lints is not running anything that reaches a board.
READERS = {
    "echo", "printf", "grep", "rg", "cat", "sed", "awk", "man", "which", "ls", "head", "tail", "git", "add",
    "install", "apt", "apt-get", "brew", "pip", "ruff", "mypy", "black", "prettier", "eslint", "shellcheck",
}
BUILDERS = {"make", "gmake", "ninja", "just", "task"}
PACKAGE_MANAGERS = {"npm", "pnpm", "yarn", "bun", "nx"}
PYTHONS = re.compile(r"^python(\d(\.\d+)?)?$")


def has(args, pattern):
    return any(re.fullmatch(pattern, a) for a in args)


def either(args, deny, ask=()):
    """Subcommands are looked for anywhere, so a global option before them cannot hide them."""
    if set(args) & set(deny):
        return "deny"
    return "ask" if set(args) & set(ask) else None


def idf(args):
    if has(args, r"([\w]+-)*flash|erase[-_][\w-]+|efuse-burn[\w-]*"):
        return "deny"
    if "coredump-info" in args and not {"-c", "--core"} & set(args):
        return "ask"  # reads the core dump from the device
    if "qemu" in args:
        return None
    return "ask" if has(args, r"monitor|openocd|gdb(gui|tui)?") else None


def without_values(args, *options):
    """Drop `-e debug` style pairs, so an environment or folder name is not read as a subcommand."""
    return [a for i, a in enumerate(args) if a not in options and (i == 0 or args[i - 1] not in options)]


def pio(args):
    args = without_values(args, "-e", "--environment", "-d", "--project-dir")
    targets = {args[i + 1] for i, a in enumerate(args[:-1]) if a in ("-t", "--target")}
    targets |= {a.split("=", 1)[1] for a in args if a.startswith("--target=")}
    targets |= {a[2:] for a in args if a.startswith("-t") and len(a) > 2 and not a.startswith("--")}
    if any(re.fullmatch(r"(upload|erase)\w*|program|fuses|bootloader", t) for t in targets):
        return "deny"
    if "test" in args:
        return None if "--without-uploading" in args else "ask"  # uploads unless the environment is native
    return "ask" if "debug" in args or "monitor" in args else None


def arduino(args):
    args = without_values(args, "--fqbn")
    if "compile" in args and {"-u", "--upload"} & set(args):
        return "deny"
    return either(args, ("upload", "burn-bootloader"), ("monitor", "debug"))


def build_targets(args):
    """Every name after -t / --target, in any of its spellings."""
    found, collecting = [], False
    for a in args:
        if a in ("-t", "--target"):
            collecting = True
        elif a.startswith("--target=") or (a.startswith("-t") and len(a) > 2):
            found.append(a.split("=", 1)[1] if "=" in a else a[2:])
        elif a.startswith("-"):
            collecting = False
        elif collecting:
            found.append(a)
    return found


def west(args):
    args = without_values(args, "-d", "--build-dir")
    targets = set(build_targets(args))
    if "flash" in args or "flash" in targets or ("twister" in args and "--device-testing" in args):
        return "deny"
    return either(args, (), ("debug", "attach", "debugserver"))


def avrdude(args):
    for i, a in enumerate(args):
        if a.startswith("-U"):
            memory_op = a[2:] or (args[i + 1] if i + 1 < len(args) else "")
            if not re.search(r":[rv]:", memory_op):
                return "deny"  # a bare file name means "write flash"
    return "deny" if "-e" in args else "ask"


def flasher(pattern):
    return lambda args: "deny" if has(args, pattern) else "ask"


# program name -> verdict for its arguments
TOOLS = {
    "idf.py": idf,
    "esptool": lambda a: "deny" if has(a, r"(write|erase)[-_](flash|region|mem|flash[-_]status)|load[-_]ram") else None,
    "espefuse": lambda a: None if "--virt" in a else "deny"
    if has(a, r"(burn|execute)[\w-]*|(read|write)[-_]protect[\w-]*|set[-_]flash[\w-]*") else None,
    "parttool": lambda a: "deny" if has(a, r"(write|erase)_partition") else None,
    "otatool": lambda a: "deny" if has(a, r"(write|erase|switch)_ota\w*") else None,
    "espota": lambda a: "deny",
    "esp_prov": lambda a: "deny",
    "espflash": lambda a: "deny" if has(a, r"flash|erase-[\w-]+|write-bin")
    else either(a, (), ("monitor", "reset", "read-flash", "board-info")),
    "pio": pio,
    "platformio": pio,
    "arduino-cli": arduino,
    "esphome": lambda a: either(a, ("run", "upload", "update-all", "rename"), ("logs",)),
    "west": west,
    "probe-rs": lambda a: either(a, ("download", "run", "erase", "write"), ("attach", "debug", "reset", "gdb")),
    "cargo-flash": lambda a: "deny",
    "cargo-embed": lambda a: "deny",
    # any other openocd run still attaches to a board and can halt or reset it
    "openocd": lambda a: "deny" if any(re.search(r"\b(program|write_image|erase\w*|flash)\b", x) for x in a) else "ask",
    "pyocd": flasher(r"flash|erase|load"),
    "jlinkexe": lambda a: "ask",
    "bossac": flasher(r"-[ewbl]\w*|--(erase|write|boot|lock)"),
    "stm32flash": flasher(r"-[weEouk]"),
    "teensy_loader_cli": lambda a: "deny",
    "particle": lambda a: either(a, ("flash", "update"), ("serial",)),
    "mcumgr": lambda a: either(a, ("upload", "confirm", "erase"), ("reset",)),
    "nrfjprog": lambda a: "deny" if has(a, r"--(program|eraseall|erasepage|eraseuicr|recover|memwr|rbp)") else None,
    "nrfutil": lambda a: either(a, ("program", "erase", "recover", "dfu", "image-upload")),
    "picotool": lambda a: either(a, ("load", "erase")) or ("deny" if "otp" in a and {"set", "load"} & set(a) else None),
    "st-flash": lambda a: either(a, ("write", "erase", "reset")),
    "stm32_programmer_cli": lambda a: "deny"
    if has(a, r"-(w\d*|e|ob|d|rdu)|--(write|erase|download|optionbytes)\w*") else None,
    "dfu-util": lambda a: "deny" if has(a, r"-[a-zA-Z]*D.*|--download(=.*)?") else None,
    "avrdude": avrdude,
    "mpremote": lambda a: either(a, (), ("cp", "run", "rm", "fs", "mip", "reset", "exec", "repl", "connect")),
    "ampy": lambda a: either(a, (), ("put", "run", "rm", "rmdir", "reset")),
    "rshell": lambda a: "ask",
    "aws": lambda a: either(a, ("create-ota-update",)),
}
ALIASES = {"stm32_programmer": "stm32_programmer_cli"}


def tool_key(token):
    name = os.path.basename(token).lower()
    for suffix in (".py", ".exe", ".sh"):
        if name.endswith(suffix) and name[: -len(suffix)] in {*TOOLS, *ALIASES}:
            name = name[: -len(suffix)]
            break
    return ALIASES.get(name, name)


def without_comments(cmd):
    """Drop unquoted `# ...` and join backslash-continued lines, as the shell does.

    An apostrophe in a comment then cannot make a command unreadable, and a split command is read whole.
    """
    out, quote, i = [], None, 0
    while i < len(cmd):
        c = cmd[i]
        if c == "\\" and quote != "'" and cmd[i + 1 : i + 2] == "\n":
            i += 2
            continue
        if quote:
            quote = None if c == quote else quote
            if c == "\\" and quote == '"':
                out.append(cmd[i : i + 2])
                i += 2
                continue
        elif c in "'\"":
            quote = c
        elif c == "\\":
            out.append(cmd[i : i + 2])
            i += 2
            continue
        elif c == "#" and (i == 0 or cmd[i - 1] in " \t\n;&|("):
            end = cmd.find("\n", i)
            i = len(cmd) if end == -1 else end
            continue
        out.append(c)
        i += 1
    return "".join(out)


def flatten(cmd):
    """Turn unquoted grouping parentheses into separators and drop redirections with their targets.

    Substitutions `$( )`, `<( )`, `>( )` are kept for the shared parser.
    """
    out, stack, quote, i, n = [], [], None, 0, len(cmd)
    while i < n:
        c = cmd[i]
        if c == "\\" and quote != "'":
            out.append(cmd[i : i + 2])
            i += 2
            continue
        if quote:
            quote = None if c == quote else quote
        elif c in "'\"":
            quote = c
        elif c == "(":
            substitution = bool(out) and out[-1][-1:] in ("$", "<", ">", "(") and (out[-1] != "(" or stack[-1:] == [True])
            stack.append(substitution)
            c = c if substitution else ";"
        elif c == ")":
            c = c if stack and stack.pop() else ";"
        elif c in "<>" and cmd[i + 1 : i + 2] not in ("(", "<") and (i == 0 or cmd[i - 1] != "<"):
            match = re.compile(r"[<>]{1,2}[&|]?\s*[^\s;|&()<>]*").match(cmd, i)
            out.append(" ")
            i = match.end()
            continue
        out.append(c)
        i += 1
    return "".join(out)


def heredocs(cmd):
    """(text before `<<`, text after, body) for each terminated heredoc, in one pass over the lines."""
    lines = cmd.split("\n")
    exact, untabbed = {}, {}
    for n, line in enumerate(lines):
        exact.setdefault(line, []).append(n)
        untabbed.setdefault(line.lstrip("\t"), []).append(n)
    i = 0
    while i < len(lines):
        match = re.search(r"(?<!<)<<(-?)\s*(['\"]?)(\w+)\2", lines[i])
        if match:
            ends = (untabbed if match.group(1) else exact).get(match.group(3), [])
            k = bisect.bisect_right(ends, i)
            if k < len(ends):
                yield lines[i][: match.start()], lines[i][match.end() :], "\n".join(lines[i + 1 : ends[k]])
                i = ends[k]
        i += 1


def runs_heredoc(before, after):
    """True when the heredoc body is executed: a remote or container shell receives it, or it is piped to one."""
    words = [w for w in re.split(r"[;&|(]", before)[-1].split() if w != "sudo" and "=" not in w]
    receiver = os.path.basename(words[0]) if words else ""
    return receiver in ("ssh", "docker", "podman", "kubectl") or bool(
        re.search(r"\|\s*(sudo\s+)?((ba|z)?sh\b|ssh\s+\S+\s+(ba|z)?sh\b)", after)
    )


def reads_commands(tokens, shells):
    """True when a program fed by a pipe would execute what it reads."""
    word = os.path.basename(tokens[0])
    if word in shells:
        return True
    if word == "ssh" and len([a for a in tokens[1:] if not a.startswith("-")]) == 1:
        return True  # a host and nothing else: the remote login shell reads stdin
    return word in ("ssh", "sudo", "env", "docker", "podman", "kubectl") and os.path.basename(tokens[-1]) in shells


class Analysis:
    """Collects (verdict, program) for every command reachable from the text."""

    def __init__(self, parser, cwd):
        self.g = parser
        self.folders = [Path(cwd)]  # plus any folder the command moves into
        self.found = []

    def add(self, level, name):
        if level:
            self.found.append((level, name))

    def named(self, name):
        """A script, target or package script judged by its name alone."""
        base = os.path.basename(name)
        if base.startswith("test_") or base.endswith((".md", ".txt", ".json")):
            return
        if STRONG.search(base):
            self.add("ask", base)
        elif WEAK.search(base) and any((d / m).is_file() for d in self.folders for m in FIRMWARE_MARKERS):
            self.add("ask", base)

    def text(self, cmd, depth=0):
        if depth > 6:
            self.add("deny", "a command nested too deeply to read")
            return
        cmd = without_comments(cmd)
        for before, after, inner in heredocs(cmd):
            if runs_heredoc(before, after):
                self.text(inner, depth + 1)
        body, shell_bodies, _ = self.g.strip_heredocs(self.g.mark_lookups(cmd))
        segments, nested = self.g.scan(flatten(body))
        shell_vars, previous = {}, []
        for text, op in segments:
            tokens = self.g.shlex_safe(text)
            if tokens is None:
                if re.search(TOOL_NAMES, text, re.IGNORECASE):
                    self.add("deny", "a command that could not be parsed")
                continue
            self.g.track_assignments(tokens, op, shell_vars)
            tokens = self.command_of(tokens, shell_vars)
            if not tokens:
                continue
            fed = op == "|" and reads_commands(tokens, self.g.SHELLS)
            if fed and previous[:1] in (["echo"], ["printf"]):
                self.text(" ".join(previous[1:]), depth + 1)
            previous = tokens
            self.command(tokens, depth)
        for inner in nested + shell_bodies:
            self.text(inner, depth + 1)

    def command_of(self, tokens, shell_vars):
        """Drop assignments, keywords and grouping parentheses, so the program comes first."""
        t = list(tokens)
        while t and (re.match(r"^[A-Za-z_]\w*=", t[0]) or t[0] in self.g.KEYWORDS):
            t.pop(0)
        if t:
            t[0] = t[0].lstrip("({").replace(self.g.LOOKUP, "", 1)
            t[-1] = t[-1].rstrip(")}") if len(t[-1]) > 1 else t[-1].strip(")}")
        t = [x for x in t if x]
        return self.g.expand_command_word(t, shell_vars) if t else []

    def command(self, tokens, depth):
        """One simple command: unwrap whatever runs another program, otherwise judge it."""
        if depth > 6:
            self.add("deny", "a command nested too deeply to read")
            return
        word, args = os.path.basename(tokens[0]), tokens[1:]
        if word in self.g.SHELLS:
            self.shell(args, depth)
        elif word in ("source", "."):
            self.script(args, depth)
        elif word == "eval":
            self.text(" ".join(args), depth + 1)
        elif word == "xargs":
            self.xargs(args, depth)
        elif word == "find":
            for _flag, argv in self.g.split_find(args)[1]:
                if argv:
                    self.command(argv, depth + 1)
        elif word in RUNNERS:
            self.runner(word, args, depth)
        elif word in ("cd", "pushd"):
            self.folders.extend(self.folders[0] / a for a in args[-1:])
        elif {"--help", "--version"} & set(args):
            return
        elif PYTHONS.match(word):
            self.python(args, depth)
        else:
            self.program(tokens)

    def shell(self, args, depth):
        for i, a in enumerate(args):
            if a == "<<<" and i + 1 < len(args):
                self.text(args[i + 1], depth + 1)
                return
            if re.match(r"^-[A-Za-z]*c$", a) and i + 1 < len(args):
                self.text(args[i + 1], depth + 1)
                return
        if "-n" not in args:  # `bash -n` only checks syntax
            self.script(args, depth)

    def script(self, args, depth):
        rest = [a for a in args if not a.startswith("-")]
        if rest:
            self.command(rest, depth + 1)
            self.named(rest[0])

    def xargs(self, args, depth):
        run = self.g.xargs_command(args)
        if not run:
            return
        before = len(self.found)
        self.command(run, depth + 1)
        if len(self.found) == before and tool_key(run[0]) in TOOLS:
            self.add("ask", tool_key(run[0]))  # xargs supplies arguments that are not visible here

    def runner(self, word, args, depth):
        if word in TEXT_RUNNERS:
            for a in args:
                if " " in a:
                    self.text(a, depth + 1)
        if word == "command" and {"-v", "-V"} & set(args):
            return
        # Every place a program could start is judged: an option value can look like one and hide the real one.
        for i, a in enumerate(args):
            name = os.path.basename(a)
            if name in READERS and not (i and args[i - 1].startswith("-")):
                return
            wraps = name in self.g.SHELLS | BUILDERS | PACKAGE_MANAGERS | {"cargo", "cmake"} or PYTHONS.match(name)
            if wraps or tool_key(a) in TOOLS or name.endswith(("gdb", ".sh", ".py")):
                self.command(args[i:], depth + 1)

    def python(self, args, depth):
        i = 0
        while i < len(args):
            a = args[i]
            if a == "-c":
                return
            if a.startswith("-m"):
                module = a[2:] or (args[i + 1] if i + 1 < len(args) else "")
                rest = args[i + 1 :] if a[2:] else args[i + 2 :]
                if module:
                    self.command([module, *rest], depth + 1)
                return
            if a in ("-W", "-X"):
                i += 2
            elif a.startswith("-"):
                i += 1
            else:
                self.command(args[i:], depth + 1)
                return

    def program(self, tokens):
        word, args = os.path.basename(tokens[0]), tokens[1:]
        key = tool_key(tokens[0])
        if key in TOOLS:
            self.add(TOOLS[key](args), key)
        elif word == "cargo":
            self.cargo(args)
        elif word.endswith("gdb"):
            self.add("deny" if "load" in args else "ask" if "-ex" in args else None, word)
        elif word in BUILDERS:
            self.folders.extend(self.folders[0] / args[i + 1] for i, a in enumerate(args[:-1]) if a == "-C")
            for a in without_values(args, "-C", "-f", "-I", "-j", "-d"):
                if "=" not in a and not a.startswith("-"):
                    self.named(a)
        elif word == "cmake":
            for target in build_targets(args):
                self.named(target)
        elif word in PACKAGE_MANAGERS:
            self.package_script(args)
        elif "/" in tokens[0] or word.endswith((".sh", ".py")):
            self.named(word)

    def package_script(self, args):
        """Only the script being run is judged, never the package being installed."""
        if "run" in args or "run-script" in args:
            start = args.index("run" if "run" in args else "run-script") + 1
        elif args[:1] == ["workspace"]:
            start = 2
        else:
            start = 0
        names = [a for a in args[start:] if not a.startswith("-")]
        if names and names[0] not in ("add", "install", "i", "ci", "remove", "uninstall", "update", "info", "view"):
            self.named(names[0])

    def cargo(self, args):
        rest = [a for a in without_values(args, "--config", "-Z", "-C", "--color") if not a.startswith("+")]
        while rest and rest[0].startswith("-"):
            rest.pop(0)
        subcommand = rest[0] if rest else ""
        if subcommand in ("flash", "embed"):
            self.add("deny", "cargo")
        elif subcommand == "espflash":
            self.add(TOOLS["espflash"](rest), "cargo espflash")
        elif subcommand in ("run", "r"):
            for config in (d / ".cargo" / name for d in self.folders for name in ("config.toml", "config")):
                if config.is_file() and re.search(r"runner\s*=.*(probe-rs|espflash|probe-run)", config.read_text()):
                    self.add("ask", "cargo run (flashing runner)")


def load_parser():
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location("bash_guard", os.path.join(HERE, "pre-bash-guard.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def decide(payload):
    """(exit_code, stdout, stderr) for a raw hook payload."""
    try:
        data = json.loads(payload)
        cmd = data["tool_input"]["command"]
        if not isinstance(cmd, str):
            raise TypeError("command is not a string")
    except Exception as exc:
        return 2, "", f"BLOCKED: hardware guard cannot read the hook payload ({type(exc).__name__}); it fails closed."
    if not INTEREST.search(cmd):
        return 0, "", ""
    try:
        analysis = Analysis(load_parser(), data.get("cwd") or os.getcwd())
        analysis.text(cmd)
    except Exception as exc:
        return 2, "", f"BLOCKED: hardware guard could not analyse this command ({type(exc).__name__}); run it yourself."
    denied = sorted({name for level, name in analysis.found if level == "deny"})
    if denied:
        return 2, "", (
            f"BLOCKED: physical device operation ({', '.join(denied)}). Flashing, erasing, eFuses, provisioning and OTA "
            "are run by a person, in their own terminal, after checking the board and port. "
            "Build, host tests and emulation are fine."
        )
    asked = sorted({name for level, name in analysis.found if level == "ask"})
    if asked:
        reason = f"'{', '.join(asked)}' may touch a connected device. Confirm the target, or say it is simulated."
        return 0, json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "ask",
                                                     "permissionDecisionReason": reason}}), ""
    return 0, "", ""


DENY = [
    "idf.py flash", "idf.py -p /dev/ttyUSB0 build flash monitor", "idf.py erase-flash", "idf.py app-flash",
    "idf.py encrypted-flash", "idf.py efuse-burn KEY 1", "esptool.py --chip esp32s3 write_flash 0x0 a.bin",
    "esptool erase-flash", "python -m esptool erase_flash", "python3 $IDF_PATH/components/esptool/esptool.py write-flash 0 a",
    "espefuse.py burn_efuse JTAG_DISABLE", "espefuse burn-key BLOCK_KEY0 k.bin XTS_AES_128_KEY",
    "espefuse.py execute_efuse_python s.py", "parttool.py erase_partition --partition-name=nvs",
    "otatool.py switch_ota_partition --slot 1", "python espota.py -i 10.0.0.2 -f a.bin", "python esp_prov.py --transport ble",
    "pio run -t upload", "platformio run --target=erase", "pio run -tupload", "pio run -t uploadfsota",
    "arduino-cli upload -p /dev/ttyACM0", "arduino-cli compile -u -p x sketch", "arduino-cli --config-file a.yaml upload -p x",
    "arduino-cli --log-level debug compile -u", "esphome run device.yaml", "esphome update-all configs/",
    "esphome rename a.yaml b", "west flash", "west -z /p flash", "west build -t flash", "west twister --device-testing",
    "espflash flash target/app", "cargo flash --chip X", "cargo +nightly flash", "cargo +esp espflash flash", "cargo embed",
    "probe-rs run app.elf", "probe-rs --chip x download f", "probe-rs write b32 0 1", "pyocd flash a.hex",
    "openocd -f board.cfg -c 'program app.elf verify reset exit'", "nrfjprog --eraseall", "nrfutil dfu serial -pkg a.zip",
    "picotool load fw.uf2", "st-flash write fw.bin 0x8000000", "STM32_Programmer_CLI -c port=SWD -w fw.hex",
    "STM32_Programmer.sh -c port=SWD -w32 0x0 1", "dfu-util -D fw.bin", "dfu-util --download=fw.bin", "dfu-util -aD f",
    "avrdude -p m328p -U flash:w:fw.hex:i", "avrdude -p m328p -U fw.hex", "bossac -e -w -v a.bin", "stm32flash -w a.hex /dev/x",
    "teensy_loader_cli --mcu=x a.hex", "particle flash dev fw.bin", "mcumgr -c ser image upload a.bin",
    "aws iot create-ota-update --ota-update-id 1", "python -mesptool write_flash 0 a", "python -W ignore -m esptool write_flash 0 a",
    # indirect forms
    "cd fw && idf.py flash", "(idf.py flash)", "(cd fw && idf.py flash)", "(cd fw && idf.py -p /dev/x flash)",
    "(pio run -t upload)", "bash -c 'idf.py flash'", "eval \"esptool erase_flash\"", "echo $(idf.py flash)",
    ". ./export.sh && idf.py flash", "sudo esptool write_flash 0 a", "sudo -u me idf.py flash", "nice -n 5 idf.py flash",
    "env -u X idf.py flash", "env ESPPORT=/dev/x idf.py flash", "T=idf.py; $T flash", "uv run esptool erase_flash",
    "uv run bash -c 'idf.py flash'", "pipx run esptool erase_flash", "setsid idf.py flash", "watch idf.py flash",
    "nix develop -c idf.py flash", "direnv exec . idf.py flash", "docker run --device=/dev/x img idf.py flash",
    "docker run --device=/dev/x img bash -c 'idf.py flash'", "docker run img sh -c 'idf.py flash'",
    "docker exec -it c bash -lc \"esptool.py write_flash 0 a\"", "timeout 60 idf.py flash", "timeout 60 bash -c 'idf.py flash'",
    "find . -name '*.bin' -exec sh -c 'esptool write_flash 0 \"$1\"' _ {} \\;", "ls | xargs -I{} sh -c 'idf.py flash'",
    "echo 'idf.py flash' | bash", "bash <<< 'idf.py flash'", "ssh pi@lab 'idf.py flash'", "bash <<'EOF'\nidf.py flash\nEOF",
    "ssh pi@lab <<'E'\nidf.py flash\nE", "docker run -i img bash <<'E'\nidf.py flash\nE",
    "(cd fw && idf.py flash) 2>&1 | tail -5", "(idf.py flash) 2>&1", "(cd fw && idf.py flash) > log", "idf.py flash>log",
    "esptool erase_flash>/dev/null 2>&1", "time (idf.py flash)", "f(){ idf.py flash; }; f", "f() { idf.py flash; }; f",
    "case x in x) idf.py flash;; esac", "docker run --name git img idf.py flash", "sudo -u git idf.py flash",
    "docker run -w /work/esphome img idf.py flash", "docker run -v $PWD:/src/esphome img idf.py flash",
    "uv run --with esphome esptool write_flash 0 a", "cat <<'E' | bash\nidf.py flash\nE",
    "cat <<'E' | ssh host bash\nidf.py flash\nE", "echo 'idf.py flash' | ssh host bash", "west build --target=flash",
    "west build -tflash", "tmux new-session -d 'idf.py flash'", "nix-shell --run 'idf.py flash'", "env -S 'idf.py flash'",
    "kubectl exec pod -- esptool erase_flash", "arm-none-eabi-gdb -ex load fw.elf",
    "nrfutil mcu-manager serial image-upload --firmware a.zip",
    # split over lines
    "cd fw && \\\n  idf.py flash", "esptool.py -p /dev/x \\\nwrite_flash 0 a", "idf.py -p /dev/x \\\nflash",
    "timeout 60 \\\nidf.py flash", "bash -c \\\n  'idf.py flash'", "ssh host <<-E\n\tidf.py flash\n\tE",
]
ASK = [
    "make flash", "(make flash)", "make -C fw ota-push", "ninja -C build flash", "cmake --build build --target flash",
    "npm run flash", "npm --prefix fw run flash", "yarn workspace fw flash", "./scripts/flash.sh", "./flashall.sh",
    "source flash.sh", ". ./flash.sh", "uv run scripts/flash.py", "pio test", "pio device monitor", "pio debug",
    "west debug", "west attach", "ls *.bin | xargs esptool", "idf.py monitor", "idf.py openocd", "idf.py coredump-info",
    "openocd -f board.cfg", "esphome logs device.yaml", "arduino-cli monitor -p x", "mpremote cp main.py :", "mpremote run a.py",
    "ampy -p x put main.py", "JLinkExe -device x", "cmake --build build --target app flash",
    "cmake --build build --target=flash", "npx nx run fw:flash",
]
ASK_IN_FIRMWARE = [
    "make provision", "make erase", "bash provision_device.sh", "python tools/upload-fw.py", "npm run upload",
    "docker run --rm img python upload.py",
]
ALLOW = [
    "ls -la", "git status", "make build test", "idf.py build", "idf.py set-target esp32s3", "idf.py qemu monitor",
    "idf.py size", "idf.py coredump-info -c dump.bin", "idf.py flash --help", "west flash --help", "openocd --version",
    "esptool write_flash --help", "espefuse.py --virt burn_efuse JTAG_DISABLE 1", "esptool.py image_info app.bin",
    "esptool merge-bin -o out.bin 0x0 a.bin", "espefuse.py summary", "pio run -e native",
    "pio test -e native --without-uploading", "arduino-cli compile --fqbn x sketch", "esphome config device.yaml",
    "esphome compile device.yaml", "west build -b qemu_x86", "cargo build --release", "cargo run",
    "nvs_partition_gen.py generate a.csv a.bin 0x3000", "grep -rn 'idf.py flash' docs", "timeout 60 grep -rn esptool write_flash",
    "echo 'run idf.py flash yourself'", "git commit -m 'docs: explain esptool write_flash'", "cat flash-notes.md",
    "make iot-integration", "pytest tests/test_ota.py", "npm run build", "python3 -c 'print(1)'",
    "echo hi # it's an upload", "# don't upload\nls", "aws s3 cp a s3://b # don't upload secrets", "aws s3 ls",
    "yarn add react-flash-message", "npm install express-flash", "python3 tests/test_upload.py",
    "bash -n scripts/flash.sh", "make upload-docs", "make erase-db", "make provision", "python scripts/upload.py",
    "npm run upload:sourcemaps", "./scripts/provision.sh", "echo \"(idf.py flash)\"", "cargo test flash",
    "cargo test embed", "cargo run --example flash", "cargo build -p embed", "cargo add embed", "cargo clippy -p flash",
    "pio run -e debug", "pio run -e test", "pio check -e debug", "west build -d debug", "command -v openocd",
    "sudo apt-get install openocd avrdude", "uv add rshell", "uv run ruff check scripts/flash.py",
    "npx prettier --check scripts/flash.sh", "make -C ota build", "echo $((1 + 2)) > upload.log",
    "diff <(ls a) <(ls b) > flash.diff",
    "cat > docs/docker.md <<'EOF'\nidf.py flash\nEOF", "cat > docker-build.sh <<'EOF'\nidf.py flash\nEOF",
    "gh pr create --title \"docker: idf image\" --body \"$(cat <<'EOF'\nIt's how esptool write_flash is run\nEOF\n)\"",
    "echo 'idf.py flash' | grep bash", "echo idf.py flash | tee docs/sh", "echo 'idf.py flash' | ssh pi@lab 'cat > notes'",
]


def selftest():
    failures = []

    def run(command, cwd):
        code, out, _ = decide(json.dumps({"tool_input": {"command": command}, "cwd": str(cwd)}))
        return "deny" if code == 2 else "ask" if '"ask"' in out else "allow"

    with tempfile.TemporaryDirectory() as tmp:
        plain, firmware = Path(tmp) / "plain", Path(tmp) / "fw"
        (firmware / ".cargo").mkdir(parents=True)
        plain.mkdir()
        (firmware / "platformio.ini").write_text("")
        (firmware / ".cargo" / "config.toml").write_text('runner = "probe-rs run"\n')
        cases = [("deny", c, plain) for c in DENY] + [("ask", c, plain) for c in ASK]
        cases += [("ask", c, firmware) for c in [*ASK_IN_FIRMWARE, "cargo run"]]
        # from a monorepo root, the folder the command moves into decides
        cases += [("ask", c, Path(tmp)) for c in ("cd fw && make erase", "make -C fw provision", "cd fw && cargo run")]
        cases += [("allow", c, plain) for c in ALLOW]
        for expected, command, cwd in cases:
            got = run(command, cwd)
            if got != expected:
                failures.append(f"{command!r}: expected {expected}, got {got}")
        # an unmatched heredoc marker on every line must not approach the 10 s hook timeout
        large = "cat > a.cpp <<-EOF\n" + "std::cout << x; // flash\n" * 4000 + "\tEOF"
        start = time.monotonic()
        run(large, plain)
        if time.monotonic() - start > 3:
            failures.append("a 4000-line heredoc took longer than 3 s")
    for bad in ("", "{}", '{"tool_input": {"command": 1}}'):
        if decide(bad)[0] != 2:
            failures.append(f"payload {bad!r} did not fail closed")
    global HERE
    real, HERE = HERE, "/nonexistent"
    try:
        if decide(json.dumps({"tool_input": {"command": "idf.py build"}}))[0] != 2:
            failures.append("a missing parser did not fail closed")
        if decide(json.dumps({"tool_input": {"command": "ls"}}))[0] != 0:
            failures.append("a missing parser blocked an unrelated command")
    finally:
        HERE = real
    for line in failures:
        print(f"  FAIL {line}")
    print(f"controls: deny={len(DENY)} ask={len(ASK) + len(ASK_IN_FIRMWARE) + 1} allow={len(ALLOW)}")
    print(f"selftest {'FAIL' if failures else 'PASS'} ({len(failures)} failure(s))")
    return 1 if failures else 0


def main():
    if "--selftest" in sys.argv[1:]:
        return selftest()
    code, out, err = decide(sys.stdin.read())
    if out:
        print(out)
    if err:
        print(err, file=sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main())
