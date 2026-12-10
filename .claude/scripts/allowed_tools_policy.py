"""Which `allowed-tools` frontmatter lint-skills.sh and lint-commands.sh reject.

The field pre-approves tools; it does not restrict them. So no model-invocable file may carry it, and a
manual-only file (`disable-model-invocation: true`) may only pre-approve narrow rules.
"""
import re

RUNNER = re.compile(r"(python[\d.]*|node|nodejs|deno|bun|bunx|ruby|perl|php|bash|sh|zsh|npx|npm|pnpm|yarn|uv|uvx|pip3?|pipx|poetry|"
                    r"mvnw?|gradlew?|make|cargo|go|dart|flutter|docker|env|xargs|eval|sudo)")
SCRIPT = re.compile(r"""\.(py|sh|js|mjs|cjs|ts)["']?$""")


def is_broad(grant: str) -> bool:
    m = re.fullmatch(r"([^()]+?)(?:\((.*)\))?", grant.strip(), re.S)
    if not m:
        return True
    tool, spec = m.groups()
    if "*" in tool or (spec is None and tool in {"Bash", "PowerShell", "Write", "Edit", "NotebookEdit"}):
        return True
    if tool not in {"Bash", "PowerShell"}:
        return False
    spec = re.sub(r":\*$", " *", spec.strip())
    if "*" not in spec:
        return False
    words = spec.split("*", 1)[0].split()
    if len(words) < 2:  # any arguments to one program
        return True
    if not RUNNER.fullmatch(words[0].rsplit("/", 1)[-1]):
        return False
    rest = words[2:] if words[1] == "run" else words[1:]
    return not (rest and SCRIPT.search(rest[0]))  # a runner must name one script


def error(frontmatter: dict) -> str | None:
    if "allowed-tools" not in frontmatter:
        return None
    value = frontmatter["allowed-tools"]
    items = value if isinstance(value, list) else [value or ""]
    grants = [g for item in items for g in re.findall(r"[^\s,()]+(?:\([^)]*\))?", str(item))]
    broad = [g for g in grants if is_broad(g)]
    if broad:
        return f"allowed-tools pre-approves a bare or wildcard grant: {broad[0].replace('|', '/')}"
    if str(frontmatter.get("disable-model-invocation", "")).lower() not in {"true", "yes", "on", "1"}:
        return "allowed-tools on a model-invocable file; remove it or set disable-model-invocation: true"
    return None
