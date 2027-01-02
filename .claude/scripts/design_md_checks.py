#!/usr/bin/env python3
"""DESIGN.md structure checks used by check-design-system.py (stdlib only, Python 3.10+).

Rules (all judged from the project's canonical DESIGN.md; subjective design judgement stays with reviewers):
  DS-ANIM-DECISION    an animation runtime (see ENGINES) in the dependencies needs a structured decision record
                      in the DESIGN.md Motion section: decision, rationale, state source, reduced motion.
                      Merely naming the engine does not satisfy it; `decision: reject` with the dependency present fails.
  DS-EXCEPTION        the `### Exceptions` register: unique ids, owner, approver, ISO expiry not in the past,
                      no waiver of a legal/security/safety/accessibility requirement; `ignore-design: EX-n` cites a row.
  DS-CONTRAST         component backgroundColor/textColor pairs in the DESIGN.md front matter below WCAG AA 4.5:1.
  DS-TOKEN-DRIFT      a hex colour in the DESIGN.md `colors` front matter that the token source does not define
                      for that role in the default/light theme. Contrast-pair names (on-primary, …) do not bind
                      the role; a dark-theme value cannot hide a drifted light/default value.
  DS-DESIGN-MD-FORMAT result of the pinned `designmd lint --format json` CLI; errors and contrast-ratio warnings
                      block; a missing CLI is reported as NOT RUN, never as a pass.

Usage: design_md_checks.py --selftest      (positive, negative and mutation controls; exit 0 ok, 2 broken)
Env:   DESIGNMD_BIN (CLI path), DESIGN_CHECK_TODAY (YYYY-MM-DD, for deterministic expiry tests).
"""

from __future__ import annotations

import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

SKIP_DIRS = {
    "node_modules", ".git", ".dart_tool", "build", "dist", ".angular", "coverage", ".next", "out",
    ".worktrees", "worktrees", ".claude", ".idea", ".vscode", "Pods", ".gradle", "playwright-report", "test-results",
}
ENGINES = ("lottie", "rive", "flutter_animate", "ng-motion", "omnedia", "threejs", "ogl")
MOTION_FIELDS = {
    "decision": re.compile(r"decision\s*[:=]\s*([^;|\n]+)", re.I),
    "rationale": re.compile(r"rationale\s*[:=]\s*([^;|\n]+)", re.I),
    "state source": re.compile(r"state[ -]source\s*[:=]\s*([^;|\n]+)", re.I),
    "reduced motion": re.compile(r"reduced[ -]motion\s*[:=]\s*([^;|\n]+)", re.I),
}
PLACEHOLDERS = {"tbd", "todo", "n/a", "na", "?", "unknown", "later", "pending"}
NO_WAIVER = re.compile(r"(?i)\b(wcag|a11y|accessib\w*|contrast|focus|touch targets?|tap targets?|target sizes?|keyboard|reduced[ -]motion|"
                       r"screen reader|semantics|aria|alt text|labels?|captions?|authenticat\w*|sign-?in|log-?in|encrypt\w*|legal|licen[cs]e\w*|gdpr|security|"
                       r"safety|privacy|pci)\b")


def _empty_value(v: str) -> bool:
    """A value that carries no decision: too short, no letters or digits ('---', '...'), or led by a placeholder word."""
    first = re.split(r"\W+", v.strip().lower(), maxsplit=1)[0] if v.strip() else ""
    return len(v.strip()) < 3 or not re.search(r"[A-Za-z0-9]", v) or first in PLACEHOLDERS
CITE = re.compile(r"ignore-design:\s*(EX-\d+)", re.I)
HEX = re.compile(r"#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b")
TOKEN_FILE = re.compile(r"(?i)(^|/)(tokens?|theme|themes|typography|foundations|design_system)/|(tokens?|theme)[^/]*\.(css|scss|dart|ts)$|(^|/)index\.css$|styles\.css$")


@dataclass(frozen=True)
class Issue:
    path: str
    line: int
    rule: str
    severity: str
    message: str


# ---------------------------------------------------------------- DESIGN.md parsing


def split_front_matter(text: str) -> tuple[str, str]:
    lines = text.splitlines()
    if lines and lines[0].strip() == "---":
        for i in range(1, len(lines)):
            if lines[i].strip() == "---":
                return "\n".join(lines[1:i]), "\n".join(lines[i + 1 :])
    return "", text


def strip_comment(val: str) -> str:
    """Drop a trailing ` # comment` that sits outside quotes (a quoted "#FFF" keeps its hash)."""
    quote = ""
    for i, ch in enumerate(val):
        if quote:
            if ch == quote:
                quote = ""
        elif ch in "\"'":
            quote = ch
        elif ch == "#" and (i == 0 or val[i - 1] in " \t"):
            return val[:i].rstrip()
    return val


def parse_inline_map(val: str) -> dict:
    out: dict = {}
    parts, depth, cur, quote = [], 0, "", ""
    for ch in val[1:-1]:
        if quote:
            quote = "" if ch == quote else quote
        elif ch in "\"'":
            quote = ch
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        if ch == "," and depth == 0 and not quote:
            parts.append(cur)
            cur = ""
        else:
            cur += ch
    parts.append(cur)
    for part in parts:
        k, sep, v = part.partition(":")
        if sep:
            out[k.strip().strip("\"'")] = v.strip().strip("\"'")
    return out


def parse_front_matter(block: str) -> dict:
    """Maps, nested maps and `- item` lists; scalars unquoted. Enough for the DESIGN.md token schema."""
    root: dict = {}
    stack: list[tuple[int, object]] = [(-1, root)]
    for raw in block.splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip())
        line = raw.strip()
        while len(stack) > 1 and indent <= stack[-1][0]:
            stack.pop()
        parent = stack[-1][1]
        if line.startswith("- ") and isinstance(parent, list):
            parent.append(line[2:].strip().strip("\"'"))
            continue
        if ":" not in line or not isinstance(parent, dict):
            continue
        key, _, val = line.partition(":")
        key, val = key.strip().strip("\"'"), strip_comment(val.strip())
        if val.startswith("{") and val.endswith("}") and ":" in val:  # inline map: {a: "x", b: y}
            parent[key] = parse_inline_map(val)
            continue
        if val == "" or val in ("{}", "[]"):
            child: object = [] if val == "[]" else {}
            parent[key] = child
            stack.append((indent, child))
        else:
            parent[key] = val.strip("\"'")
    return root


def sections(body: str) -> list[tuple[int, str, int, list[str]]]:
    """(level, title, start_line, lines) outside code fences, to the next heading of any level."""
    out: list[tuple[int, str, int, list[str]]] = []
    fence = False
    for n, line in enumerate(body.splitlines(), 1):
        if line.lstrip().startswith("```"):
            fence = not fence
        m = None if fence else re.match(r"^(#{1,6})\s+(.*\S)\s*$", line)
        if m:
            out.append((len(m.group(1)), m.group(2), n, []))
        elif out:
            out[-1][3].append(line)
    return out


def section_text(body: str, title_prefix: str) -> tuple[str, int] | None:
    """Text of the first heading starting with title_prefix, including its deeper subsections."""
    secs = sections(body)
    for i, (lvl, title, start, lines) in enumerate(secs):
        bare = re.sub(r"^\d+(\.\d+)*\.?\s*", "", title).lower()  # "### 6. Exceptions" == "### Exceptions"
        if bare.startswith(title_prefix.lower()):
            chunk = list(lines)
            for lvl2, _, _, lines2 in secs[i + 1 :]:
                if lvl2 <= lvl:
                    break
                chunk.extend(lines2)
            return "\n".join(chunk), start
    return None


def resolve(fm: dict, ref: str) -> str | None:
    ref = ref.strip()
    m = re.fullmatch(r"\{([\w.\-]+)\}", ref)
    if not m:
        return ref
    node: object = fm
    for part in m.group(1).split("."):
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node if isinstance(node, str) else None


# ---------------------------------------------------------------- rules


ENGINE_LABELS = {  # how people write the engine in DESIGN.md; the key itself otherwise
    "flutter_animate": r"flutter[_ ]animate",
    "ng-motion": r"(?:@scripttype/)?ng[- ]?motion",
    "omnedia": r"(?:omnedia|ngxui)",
    "threejs": r"three(?:\.?js)?",
}


def _record_label(engine: str) -> re.Pattern[str]:
    return re.compile(rf"^[\W\d]*(?:{ENGINE_LABELS.get(engine, engine)})\b", re.I)


def check_motion_decision(body: str, deps: set[str]) -> list[Issue]:
    issues: list[Issue] = []
    found = section_text(body, "Motion")
    text, start = found if found else ("", 0)
    for engine in sorted(deps & set(ENGINES)):
        block = ""
        lines = text.splitlines()
        for i, ln in enumerate(lines):
            if _record_label(engine).match(ln):  # a record starts with its engine; a mention elsewhere is prose
                j = i
                chunk = [ln]
                while j + 1 < len(lines) and lines[j + 1].strip() and not any(
                        _record_label(e).match(lines[j + 1]) for e in ENGINES if e != engine):
                    j += 1
                    chunk.append(lines[j])
                block += " ".join(chunk) + " "
        if not block:
            issues.append(Issue("DESIGN.md", start, "DS-ANIM-DECISION", "error",
                                f"{engine} is a dependency but the Motion section has no decision record for it"))
            continue
        vals = {}
        for name, rx in MOTION_FIELDS.items():
            m = rx.search(block)
            vals[name] = m.group(1).strip() if m else ""
        missing = [n for n, v in vals.items() if _empty_value(v)]
        if missing:
            issues.append(Issue("DESIGN.md", start, "DS-ANIM-DECISION", "error",
                                f"{engine}: naming the engine is not a decision; missing {', '.join(missing)} "
                                "(record: `decision: adopt|reject; rationale: ...; state source: ...; reduced motion: ...`)"))
        elif re.match(r"(?i)reject", vals["decision"]):
            issues.append(Issue("DESIGN.md", start, "DS-ANIM-DECISION", "error",
                                f"{engine} is a dependency but its Motion decision is `{vals['decision']}`: remove it or change the decision"))
    return issues


def parse_exceptions(body: str) -> tuple[list[dict[str, str]], int] | None:
    found = section_text(body, "Exceptions")
    if not found:
        return None
    text, start = found
    rows: list[dict[str, str]] = []
    header: list[str] | None = None
    for ln in text.splitlines():
        if not ln.strip().startswith("|"):
            continue
        cells = [c.strip() for c in ln.strip().strip("|").split("|")]
        if all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
            continue
        if header is None:
            header = [c.lower() for c in cells]
            continue
        if not any(cells):
            continue
        rows.append({header[i] if i < len(header) else str(i): c for i, c in enumerate(cells)})
    return rows, start


def _col(row: dict[str, str], *needles: str) -> str:
    for k, v in row.items():
        if any(n in k for n in needles):
            return v
    return ""


def today() -> datetime.date:
    env = os.environ.get("DESIGN_CHECK_TODAY")
    return datetime.date.fromisoformat(env) if env else datetime.date.today()


def check_exceptions(body: str, cited: set[str]) -> list[Issue]:
    issues: list[Issue] = []
    parsed = parse_exceptions(body)
    rows, start = parsed if parsed else ([], 0)
    if not parsed and re.search(r"(?m)^\s*\|\s*EX-\d+", body):
        issues.append(Issue("DESIGN.md", 0, "DS-EXCEPTION", "error", "exception rows (EX-n) exist outside a recognised `### Exceptions` section: register not checked"))
    seen: set[str] = set()
    if rows:  # a register without a required column cannot be judged: fail instead of skipping the check
        keys = list(rows[0])
        for col, needles in (("id", ("id",)), ("requirement", ("requirement",)), ("owner", ("owner",)),
                             ("approver", ("approv",)), ("expiry", ("expires", "review"))):
            if not any(n in k for k in keys for n in needles):
                issues.append(Issue("DESIGN.md", start, "DS-EXCEPTION", "error",
                                    f"exception register has no `{col}` column: it cannot be checked, add it"))
    for row in rows:
        rid = _col(row, "id")
        label = rid or "(no id)"
        if not rid or rid in seen:
            issues.append(Issue("DESIGN.md", start, "DS-EXCEPTION", "error", f"exception {label}: missing or duplicate id"))
        seen.add(rid)
        for name, needles in (("owner", ("owner",)), ("approver", ("approv",)), ("rationale", ("rationale",))):
            if _empty_value(_col(row, *needles)):
                issues.append(Issue("DESIGN.md", start, "DS-EXCEPTION", "error", f"exception {label}: no {name}"))
        if NO_WAIVER.search(_col(row, "requirement")):
            issues.append(Issue("DESIGN.md", start, "DS-EXCEPTION", "error",
                                f"exception {label} waives a legal, security, safety or accessibility requirement: not allowed"))
        exp = _col(row, "expires", "review")
        try:
            if datetime.date.fromisoformat(exp) < today():
                issues.append(Issue("DESIGN.md", start, "DS-EXCEPTION", "error", f"exception {label} expired {exp}: remove or re-approve"))
        except ValueError:
            issues.append(Issue("DESIGN.md", start, "DS-EXCEPTION", "error",
                                f"exception {label}: expiry `{exp}` is not an ISO date (YYYY-MM-DD); an open-ended exception is not allowed"))
    for cid in sorted(c.upper() for c in cited):
        if cid not in {s.upper() for s in seen}:
            issues.append(Issue("DESIGN.md", start, "DS-EXCEPTION", "error", f"`ignore-design: {cid}` cites a row that is not in the register"))
    return issues


def _lum(hexv: str) -> float:
    h = hexv.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    chans = [int(h[i : i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in chans]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast(a: str, b: str) -> float:
    la, lb = _lum(a), _lum(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def check_contrast(fm: dict) -> list[Issue]:
    issues: list[Issue] = []
    comps = fm.get("components", {})
    if not isinstance(comps, dict):
        return issues
    for name, props in comps.items():
        if not isinstance(props, dict):
            issues.append(Issue("DESIGN.md", 0, "DS-CONTRAST", "warning", f"components.{name}: not a property map, contrast not evaluated"))
            continue
        bg = resolve(fm, props.get("backgroundColor", "")) if props.get("backgroundColor") else None
        fg = resolve(fm, props.get("textColor", "")) if props.get("textColor") else None
        if bg and fg and HEX.fullmatch(bg) and HEX.fullmatch(fg):
            ratio = contrast(bg, fg)
            if ratio < 4.5:
                issues.append(Issue("DESIGN.md", 0, "DS-CONTRAST", "error",
                                    f"components.{name}: {fg} on {bg} is {ratio:.2f}:1, below WCAG AA 4.5:1"))
        elif props.get("backgroundColor") or props.get("textColor"):
            issues.append(Issue("DESIGN.md", 0, "DS-CONTRAST", "warning", f"components.{name}: colour pair not evaluated (missing, unresolved or non-hex value)"))
    return issues


def _key(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def _norm_hex(v: str) -> str:
    h = v.lstrip("#")
    return ("".join(c * 2 for c in h) if len(h) == 3 else h[:6]).lower()


def _hex_set(text: str) -> set[str]:
    out = {("".join(c * 2 for c in m.group(1)) if len(m.group(1)) == 3 else m.group(1)).lower() for m in HEX.finditer(text)}
    out |= {m.group(1).lower() for m in re.finditer(r"0[xX][fF]{2}([0-9a-fA-F]{6})\b", text)}
    return out


# Contrast-pair prefixes: `--on-primary` must not bind DESIGN.md `colors.primary`.
_CONTRAST_PREFIXES = frozenset({"on", "foreground", "fg", "content", "text", "muted", "inverse"})
_DARK_NEAR = re.compile(
    r"(?i)(?:\.dark\b|\[data-theme\s*=\s*['\"]dark['\"]\]|prefers-color-scheme\s*:\s*dark|"
    r"ColorScheme\.dark|darkColorScheme|darkTheme|Brightness\.dark)"
)


def _theme_at(text: str, pos: int) -> str:
    """Theme of the enclosing CSS/Dart block, not a 200-character lookbehind (a prior `.dark` block must not taint `:root`)."""
    brace = text.rfind("{", 0, pos)
    if brace == -1:
        window = text[max(0, pos - 80):pos]
    else:
        prev = text.rfind("}", 0, brace)
        window = text[prev + 1:brace]
    return "dark" if _DARK_NEAR.search(window) else "default"


def _binds_role(token_key: str, role: str) -> bool:
    if token_key in (role, "color" + role):
        return True
    if len(token_key) <= len(role) or not token_key.endswith(role):
        return False
    prefix = token_key[: -len(role)]
    # `--on-primary` and `--color-on-primary` / `colorOnPrimary` must not bind `colors.primary`
    return prefix not in _CONTRAST_PREFIXES and not any(prefix.endswith(p) for p in _CONTRAST_PREFIXES)


def check_token_drift(root: Path, fm: dict) -> tuple[list[Issue], str | None]:
    colors = fm.get("colors", {})
    design_hex = {k: v for k, v in colors.items() if isinstance(v, str) and HEX.fullmatch(v)} if isinstance(colors, dict) else {}
    if not design_hex:
        return [], "NOT APPLICABLE: DESIGN.md front matter has no hex colours to compare"
    token_hex: set[str] = set()
    named: list[tuple[str, str, str]] = []  # (token key, hex, theme default|dark)
    aliases: list[tuple[str, str, str]] = []  # (role, token, theme) from `primary: ColorTokens.brandPrimary700`
    files = 0
    issues: list[Issue] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
        for fn in filenames:
            rel = (Path(dirpath) / fn).relative_to(root).as_posix()
            if fn.endswith((".css", ".scss", ".dart", ".ts")) and TOKEN_FILE.search(rel):
                try:
                    text = (Path(dirpath) / fn).read_text(encoding="utf-8", errors="ignore")
                    token_hex |= _hex_set(text)
                    for m in re.finditer(r"--([\w-]+)\s*:\s*(#[0-9a-fA-F]{3,8})\b", text):
                        named.append((_key(m.group(1)), _norm_hex(m.group(2)), _theme_at(text, m.start())))
                    for m in re.finditer(r"\b(\w+)\s*[=:]\s*Color\(\s*0[xX][fF]{2}([0-9a-fA-F]{6})\s*\)", text):
                        named.append((_key(m.group(1)), m.group(2).lower(), _theme_at(text, m.start())))
                    aliases += [(_key(m.group(1)), _key(m.group(2)), _theme_at(text, m.start()))
                                for m in re.finditer(r"\b([a-z]\w*)\s*:\s*[A-Z]\w*\.(\w+)", text)]
                    files += 1
                except OSError as exc:
                    issues.append(Issue(rel, 0, "DS-TOKEN-DRIFT", "error", f"token source unreadable, drift cannot be judged: {exc}"))
    if issues:
        return issues, None
    if not files:
        return [], "NOT APPLICABLE: no token source files found to compare against"
    if not token_hex:
        return [], "NOT APPLICABLE: token sources define no hex colours (oklch/hsl); compare with `designmd export` instead"
    by_token = {n: h for n, h, _t in named}
    named += [(role, by_token[tok], theme) for role, tok, theme in aliases if tok in by_token]
    for name, v in sorted(design_hex.items()):
        norm = _norm_hex(v)
        role = _key(name)
        default_scoped = [h for n, h, t in named if _binds_role(n, role) and t == "default"]
        any_scoped = [h for n, h, t in named if _binds_role(n, role)]
        preferred = default_scoped or any_scoped  # DESIGN.md records one hex: compare light/default, not a dark value that hides it
        if preferred:
            if set(preferred) != {norm}:
                issues.append(Issue("DESIGN.md", 0, "DS-TOKEN-DRIFT", "error",
                                    f"colors.{name} {v} differs from the token(s) named for that role {sorted(set(preferred))}: drift, the human decides the direction"))
        elif norm not in token_hex:
            issues.append(Issue("DESIGN.md", 0, "DS-TOKEN-DRIFT", "error",
                                f"colors.{name} {v} is not defined in any token source ({files} file(s) read): drift, the human decides the direction"))
    return issues, None


def cited_exceptions(root: Path) -> tuple[set[str], list[Issue]]:
    out: set[str] = set()
    problems: list[Issue] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
        for fn in filenames:
            if fn.endswith((".dart", ".ts", ".tsx", ".html", ".css", ".scss", ".js", ".jsx")):
                try:
                    out |= {m.group(1).upper() for m in CITE.finditer((Path(dirpath) / fn).read_text(encoding="utf-8", errors="ignore"))}
                except OSError as exc:
                    problems.append(Issue(fn, 0, "DS-EXCEPTION", "error", f"unreadable file, exception citations cannot be checked: {exc}"))
    return out, problems


def find_cli(root: Path) -> list[str] | None:
    env = os.environ.get("DESIGNMD_BIN")
    cands = [env] if env else [str(root / "node_modules/.bin/designmd"), shutil.which("designmd") or ""]
    for c in cands:
        if c and os.path.isfile(c) and os.access(c, os.X_OK):
            return [c]
    return None


def cli_lint(root: Path, design: Path) -> tuple[list[Issue], str]:
    cli = find_cli(root)
    if not cli:
        return [], "NOT RUN: designmd CLI not found (install the pinned @google/design.md or set DESIGNMD_BIN)"
    try:
        proc = subprocess.run([*cli, "lint", "--format", "json", str(design)], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return [Issue("DESIGN.md", 0, "DS-DESIGN-MD-FORMAT", "error", f"designmd CLI could not run: {exc}")], "RAN"
    if proc.returncode not in (0, 1):  # documented: 0 clean/warnings, 1 errors, 2 unreadable; anything else is untrusted
        return [Issue("DESIGN.md", 0, "DS-DESIGN-MD-FORMAT", "error",
                      f"designmd CLI exited {proc.returncode} (expected 0 or 1): result not trusted")], "RAN"
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return [Issue("DESIGN.md", 0, "DS-DESIGN-MD-FORMAT", "error", f"designmd CLI output is not JSON (exit {proc.returncode})")], "RAN"
    if not isinstance(data, dict) or not isinstance(data.get("findings"), list) or not isinstance(data.get("summary"), dict):
        return [Issue("DESIGN.md", 0, "DS-DESIGN-MD-FORMAT", "error",
                      "designmd CLI output lacks the documented {findings: [...], summary: {...}} shape: result not trusted")], "RAN"
    issues: list[Issue] = []
    for f in data["findings"]:
        if not isinstance(f, dict):
            issues.append(Issue("DESIGN.md", 0, "DS-DESIGN-MD-FORMAT", "error", "designmd CLI finding is not an object: result not trusted"))
            continue
        sev, rule = f.get("severity"), f.get("rule", "")
        if sev == "error" or rule == "contrast-ratio" or (sev == "warning" and not rule):
            # a rule-less warning is the CLI's "could not parse" signal (e.g. an unquoted `: ` in the front matter)
            issues.append(Issue("DESIGN.md", 0, "DS-DESIGN-MD-FORMAT", "error", f"{rule}: {f.get('message', '')} ({f.get('path', '')})"))
        elif sev == "warning":
            issues.append(Issue("DESIGN.md", 0, "DS-DESIGN-MD-FORMAT", "warning", f"{rule}: {f.get('message', '')}"))
    if proc.returncode == 1 and not any(i.severity == "error" for i in issues):
        issues.append(Issue("DESIGN.md", 0, "DS-DESIGN-MD-FORMAT", "error", "designmd CLI exited 1 without an error finding"))
    return issues, "RAN"


def run_all(root: Path, design: Path, deps: set[str]) -> tuple[list[Issue], list[str]]:
    """All DESIGN.md rules for a project. Returns (issues, notes). A note starting `NOT RUN` caps the verdict at PARTIAL."""
    text = design.read_text(encoding="utf-8")
    block, body = split_front_matter(text)
    fm = parse_front_matter(block)
    issues = check_motion_decision(body, deps)
    cited, unreadable = cited_exceptions(root)
    issues += unreadable
    issues += check_exceptions(body, cited)
    issues += check_contrast(fm)
    drift, note = check_token_drift(root, fm)
    issues += drift
    notes = [f"DS-TOKEN-DRIFT {note}"] if note else []
    comps = fm.get("components")
    skipped = sum(1 for i in issues if i.rule == "DS-CONTRAST" and i.severity == "warning")
    if not (isinstance(comps, dict) and comps):
        notes.append("DS-CONTRAST NOT APPLICABLE: DESIGN.md front matter has no components (older structure or omitted)")
    elif skipped:
        notes.append(f"DS-CONTRAST NOT APPLICABLE: {skipped} component pair(s) not evaluated (non-hex, unresolved or unparsed colour)")
    cli_issues, status = cli_lint(root, design)
    issues += cli_issues
    if status.startswith("NOT RUN"):
        notes.append(f"DS-DESIGN-MD-FORMAT {status}")
    return issues, notes


# ---------------------------------------------------------------- selftest (positive, negative, mutation)

GOOD_MOTION = (
    "## Motion & Micro-interaction\nNative/CSS by default.\n"
    "- Lottie: decision: adopt, decorative only; rationale: celebration illustration; state source: none (static timeline); "
    "reduced motion: static first frame\n"
)
GOOD_EXC = (
    "## Do's and Don'ts\n### Exceptions\n"
    "| ID | Requirement | Scope | Rationale and risk | Owner | Approved by | Expires / review |\n|---|---|---|---|---|---|---|\n"
    "| EX-1 | Use vendor chrome for the map | map screen | third-party widget constraint | Design lead | Product owner | 2099-01-01 |\n"
)
GOOD_FM = (
    "version: alpha\nname: T\ncolors:\n  primary: \"#1A1C1E\"\n  surface: \"#FFFFFF\"\n"
    "components:\n  button:\n    backgroundColor: \"{colors.primary}\"\n    textColor: \"{colors.surface}\"\n"
)


def selftest() -> int:
    fails: list[str] = []

    def expect(name: str, issues: list[Issue], rule: str, want: bool) -> None:
        got = any(i.rule == rule and i.severity == "error" for i in issues)
        if got != want:
            fails.append(f"{name}: expected {'a' if want else 'no'} {rule} error, got {[i.message for i in issues] or 'none'}")

    saved_env = {k: os.environ.get(k) for k in ("DESIGNMD_BIN", "DESIGN_CHECK_TODAY")}
    os.environ["DESIGN_CHECK_TODAY"] = "2026-12-05"
    # DS-ANIM-DECISION: negative, positive, mutations (each field removed, engine merely named, rejected)
    expect("anim: complete record passes", check_motion_decision(GOOD_MOTION, {"lottie"}), "DS-ANIM-DECISION", False)
    expect("anim: no section fails", check_motion_decision("## Colors\nx\n", {"lottie"}), "DS-ANIM-DECISION", True)
    expect("anim: engine merely named fails", check_motion_decision("## Motion\nNative/CSS; Lottie decorative only.\n", {"lottie"}), "DS-ANIM-DECISION", True)
    for field in ("decision: adopt, ", "rationale: celebration illustration; ", "state source: none (static timeline); ", "reduced motion: static first frame"):
        expect(f"anim mutation: drop `{field.strip()[:14]}`", check_motion_decision(GOOD_MOTION.replace(field, ""), {"lottie"}), "DS-ANIM-DECISION", True)
    expect("anim mutation: decision reject", check_motion_decision(GOOD_MOTION.replace("decision: adopt", "decision: reject"), {"lottie"}), "DS-ANIM-DECISION", True)
    expect("anim: other engine still undecided", check_motion_decision(GOOD_MOTION, {"lottie", "rive"}), "DS-ANIM-DECISION", True)
    expect("anim: no dependency, nothing to decide", check_motion_decision("## Colors\n", set()), "DS-ANIM-DECISION", False)
    for engine, label in (("threejs", "Three.js"), ("threejs", "three"), ("flutter_animate", "Flutter Animate"),
                          ("ng-motion", "NG Motion"), ("omnedia", "NGXUI"), ("omnedia", "**@omnedia/ngx-marquee**")):
        expect(f"anim: record labelled {label}", check_motion_decision(GOOD_MOTION.replace("Lottie:", f"{label}:"), {engine}),
               "DS-ANIM-DECISION", False)
    expect("anim: a mention in another record is not a record",
           check_motion_decision(GOOD_MOTION.replace("celebration illustration", "lighter than threejs"), {"threejs"}),
           "DS-ANIM-DECISION", True)
    rejected = GOOD_MOTION.replace("decision: adopt", "decision: reject").replace("celebration illustration", "threejs covers it")
    expect("anim: a rejected neighbour's mention is not borrowed",
           check_motion_decision(rejected + GOOD_MOTION[GOOD_MOTION.index("- Lottie:"):].replace("Lottie:", "threejs:"), {"threejs"}),
           "DS-ANIM-DECISION", False)
    for engine in ENGINES[2:]:
        expect(f"anim: {engine} without a record", check_motion_decision(GOOD_MOTION, {engine}), "DS-ANIM-DECISION", True)
        expect(f"anim: {engine} with a record", check_motion_decision(GOOD_MOTION.replace("Lottie:", f"{engine}:"), {engine}),
               "DS-ANIM-DECISION", False)
    # DS-EXCEPTION
    expect("exc: valid register passes", check_exceptions(GOOD_EXC, {"EX-1"}), "DS-EXCEPTION", False)
    expect("exc mutation: expired", check_exceptions(GOOD_EXC.replace("2099-01-01", "2020-01-01"), set()), "DS-EXCEPTION", True)
    expect("exc mutation: no owner", check_exceptions(GOOD_EXC.replace("Design lead", ""), set()), "DS-EXCEPTION", True)
    expect("exc mutation: no approver", check_exceptions(GOOD_EXC.replace("Product owner", ""), set()), "DS-EXCEPTION", True)
    expect("exc mutation: waives WCAG", check_exceptions(GOOD_EXC.replace("Use vendor chrome", "Skip WCAG contrast"), set()), "DS-EXCEPTION", True)
    expect("exc mutation: duplicate id", check_exceptions(GOOD_EXC + "| EX-1 | b | c | dddd | eee | fff | 2099-01-01 |\n", set()), "DS-EXCEPTION", True)
    expect("exc: marker cites a missing row", check_exceptions(GOOD_EXC, {"EX-9"}), "DS-EXCEPTION", True)
    expect("exc: no register and no citation is clean", check_exceptions("## Colors\n", set()), "DS-EXCEPTION", False)
    # reviewer-driven mutations (placeholders, adjacent engines, numbered headings, wider waivers)
    rive_next = GOOD_MOTION.replace("- Lottie: decision", "- Lottie: considered\n- Rive: decision")
    expect("anim mutation: Lottie does not borrow the next engine's fields", check_motion_decision(rive_next, {"lottie"}), "DS-ANIM-DECISION", True)
    expect("anim mutation: TBD placeholders fail", check_motion_decision(
        "## Motion\n- Lottie: decision: TBD; rationale: TBD; state source: TBD; reduced motion: TBD\n", {"lottie"}), "DS-ANIM-DECISION", True)
    expect("anim: numbered Motion heading is found", check_motion_decision(GOOD_MOTION.replace("## Motion", "## 7. Motion"), {"lottie"}), "DS-ANIM-DECISION", False)
    old_exc = GOOD_EXC.replace("2099-01-01", "2020-01-01")
    expect("exc mutation: numbered heading still checked", check_exceptions(old_exc.replace("### Exceptions", "### 6. Exceptions"), set()), "DS-EXCEPTION", True)
    expect("exc mutation: EX rows outside a recognised section fail", check_exceptions(old_exc.replace("### Exceptions", "### Waivers"), set()), "DS-EXCEPTION", True)
    expect("exc: `Approver` header is accepted", check_exceptions(GOOD_EXC.replace("Approved by", "Approver"), set()), "DS-EXCEPTION", False)
    expect("exc mutation: expiry never fails", check_exceptions(GOOD_EXC.replace("2099-01-01", "never"), set()), "DS-EXCEPTION", True)
    expect("exc mutation: waiving contrast fails", check_exceptions(GOOD_EXC.replace("Use vendor chrome", "Text contrast 3:1 on promo"), set()), "DS-EXCEPTION", True)
    expect("exc mutation: waiving the focus ring fails", check_exceptions(GOOD_EXC.replace("Use vendor chrome", "Drop focus ring"), set()), "DS-EXCEPTION", True)
    expect("exc mutation: register without a Requirement column fails", check_exceptions(GOOD_EXC.replace("| Requirement |", "| Rule waived |"), set()), "DS-EXCEPTION", True)
    expect("exc mutation: owner TBD fails", check_exceptions(GOOD_EXC.replace("Design lead", "TBD"), set()), "DS-EXCEPTION", True)
    expect("exc mutation: approver TBD fails", check_exceptions(GOOD_EXC.replace("Product owner", "TBD"), set()), "DS-EXCEPTION", True)
    for waived in ("No alt text on photos", "Omit Semantics labels", "32px tap targets", "Skip authentication on the export"):
        expect(f"exc mutation: waiving `{waived}` fails", check_exceptions(GOOD_EXC.replace("Use vendor chrome", waived), set()), "DS-EXCEPTION", True)
    expect("exc: a plain layout exception still passes", check_exceptions(GOOD_EXC.replace("Use vendor chrome", "13px legacy spacing on the map"), set()), "DS-EXCEPTION", False)
    for field, junk in (("rationale: celebration illustration", "rationale: TBD later"), ("state source: none (static timeline)", "state source: ---"),
                        ("reduced motion: static first frame", "reduced motion: ...")):
        expect(f"anim mutation: junk value `{junk}`", check_motion_decision(GOOD_MOTION.replace(field, junk), {"lottie"}), "DS-ANIM-DECISION", True)
    # DS-CONTRAST
    inline = parse_front_matter("colors:\n  primary: \"#CCCCCC\"\n  surface: \"#FFFFFF\"\ncomponents:\n  button: {backgroundColor: \"{colors.primary}\", textColor: \"{colors.surface}\"}\n")
    expect("contrast mutation: inline-map component is still judged", check_contrast(inline), "DS-CONTRAST", True)
    commented = parse_front_matter(GOOD_FM.replace('backgroundColor: "{colors.primary}"', 'backgroundColor: "{colors.primary}" # cta').replace('"#1A1C1E"', '"#CCCCCC"'))
    expect("contrast mutation: trailing comment does not hide the pair", check_contrast(commented), "DS-CONTRAST", True)
    unevaluated = check_contrast(parse_front_matter("colors:\n  a: \"#CCCCCC\"\ncomponents:\n  button:\n    backgroundColor: rgba(0,0,0,0.5)\n    textColor: \"{colors.a}\"\n"))
    if not any(i.rule == "DS-CONTRAST" and i.severity == "warning" for i in unevaluated):
        fails.append("contrast: a non-hex pair must be reported as not evaluated")
    fm = parse_front_matter(GOOD_FM)
    expect("contrast: AA pair passes", check_contrast(fm), "DS-CONTRAST", False)
    bad = parse_front_matter(GOOD_FM.replace('"#1A1C1E"', '"#CCCCCC"'))
    expect("contrast mutation: light background fails", check_contrast(bad), "DS-CONTRAST", True)
    if abs(contrast("#000000", "#FFFFFF") - 21.0) > 0.01:
        fails.append("contrast formula: black on white must be 21:1")
    # DS-TOKEN-DRIFT
    tmp = Path(tempfile.mkdtemp(prefix="dmc-")).resolve()
    try:
        (tmp / "lib/design_system/tokens").mkdir(parents=True)
        (tmp / "lib/design_system/tokens/color_tokens.dart").write_text("const a = Color(0xFF1A1C1E); const b = Color(0xFFFFFFFF);\n", encoding="utf-8")
        issues, note = check_token_drift(tmp, fm)
        expect("drift: matching tokens pass", issues, "DS-TOKEN-DRIFT", False)
        (tmp / "lib/design_system/tokens/color_tokens.dart").write_text("const a = Color(0xFF1A1C1F); const b = Color(0xFFFFFFFF);\n", encoding="utf-8")
        issues, note = check_token_drift(tmp, fm)
        expect("drift mutation: one channel differs", issues, "DS-TOKEN-DRIFT", True)
        # per-role: the primary hex still exists under another role, so set membership alone would pass
        css = tmp / "src" / "tokens.css"
        css.parent.mkdir(parents=True, exist_ok=True)
        (tmp / "lib/design_system/tokens/color_tokens.dart").write_text("const a = Color(0xFF1A1C1E); const b = Color(0xFFFFFFFF);\n", encoding="utf-8")
        css.write_text(":root { --primary: #1A1C1E; --surface: #FFFFFF; --sidebar-primary: #1A1C1E; }\n", encoding="utf-8")
        issues, _ = check_token_drift(tmp, fm)
        expect("drift per-role: matching named tokens pass", issues, "DS-TOKEN-DRIFT", False)
        css.write_text(":root { --primary: #1A1C1F; --surface: #FFFFFF; --sidebar-primary: #1A1C1E; }\n", encoding="utf-8")
        issues, _ = check_token_drift(tmp, fm)
        expect("drift per-role mutation: --primary drifts while another role keeps the hex", issues, "DS-TOKEN-DRIFT", True)
        (tmp / "lib/design_system/tokens/color_tokens.dart").write_text("", encoding="utf-8")  # CSS-only for theme/contrast-prefix cases
        css.write_text(":root { --primary: #123456; --surface: #FFFFFF; } .dark { --primary: #1A1C1E; --surface: #111111; }\n", encoding="utf-8")
        issues, _ = check_token_drift(tmp, fm)
        expect("drift theme: a dark --primary cannot hide a drifted :root --primary", issues, "DS-TOKEN-DRIFT", True)
        css.write_text(":root { --primary: #1A1C1E; --surface: #FFFFFF; } .dark { --primary: #EEEEEE; --surface: #111111; }\n", encoding="utf-8")
        issues, _ = check_token_drift(tmp, fm)
        expect("drift theme: a different dark --primary is not compared to the single DESIGN.md hex", issues, "DS-TOKEN-DRIFT", False)
        css.write_text(":root { --color-brand: #1A1C1E; --on-primary: #FFFFFF; --surface: #FFFFFF; }\n", encoding="utf-8")
        issues, _ = check_token_drift(tmp, fm)
        expect("drift contrast-prefix: --on-primary does not bind colors.primary", issues, "DS-TOKEN-DRIFT", False)
        css.write_text(":root { --on-primary: #1A1C1E; --primary: #FFFFFF; --surface: #FFFFFF; }\n", encoding="utf-8")
        issues, _ = check_token_drift(tmp, fm)
        expect("drift contrast-prefix mutation: --on-primary must not satisfy a drifted --primary", issues, "DS-TOKEN-DRIFT", True)
        css.write_text(":root { --sidebar-primary: #1A1C1E; --surface: #FFFFFF; }\n", encoding="utf-8")
        issues, _ = check_token_drift(tmp, fm)
        expect("drift contextual suffix: --sidebar-primary still binds colors.primary", issues, "DS-TOKEN-DRIFT", False)
        css.write_text(":root { --color-primary: #1A1C1E; --color-on-primary: #FFFFFF; --surface: #FFFFFF; }\n", encoding="utf-8")
        issues, _ = check_token_drift(tmp, fm)
        expect("drift namespaced contrast-prefix: --color-on-primary does not bind colors.primary", issues, "DS-TOKEN-DRIFT", False)
        css.write_text(":root { --md-sys-color-on-primary: #FFFFFF; --md-sys-color-primary: #1A1C1E; --surface: #FFFFFF; }\n", encoding="utf-8")
        issues, _ = check_token_drift(tmp, fm)
        expect("drift md-sys contrast-prefix: --md-sys-color-on-primary does not bind colors.primary", issues, "DS-TOKEN-DRIFT", False)
        css.write_text(".dark { --primary: #EEEEEE; --surface: #111111; } :root { --primary: #1A1C1E; --surface: #FFFFFF; }\n", encoding="utf-8")
        issues, _ = check_token_drift(tmp, fm)
        expect("drift theme: a preceding .dark block does not taint a matching :root", issues, "DS-TOKEN-DRIFT", False)
        css.unlink()
        dart = tmp / "lib/design_system/tokens/color_tokens.dart"
        dart.write_text("const colorPrimary = Color(0xFF1A1C1E); const colorOnPrimary = Color(0xFFFFFFFF); const surface = Color(0xFFFFFFFF);\n", encoding="utf-8")
        issues, _ = check_token_drift(tmp, fm)
        expect("drift dart contrast-prefix: colorOnPrimary does not bind colors.primary", issues, "DS-TOKEN-DRIFT", False)
        dart.write_text("", encoding="utf-8")
        # Flutter: the ColorScheme argument form and the alias form (`primary: ColorTokens.brandPrimary700`) are per-role too
        dart = tmp / "lib/design_system/tokens/color_tokens.dart"
        dart.write_text("const x = ColorScheme(primary: Color(0xFF1A1C1E), onPrimary: Color(0xFF999999));\nconst y = Color(0xFF1A1C1E); const z = Color(0xFFFFFFFF);\n", encoding="utf-8")
        issues, _ = check_token_drift(tmp, fm)
        expect("drift flutter: ColorScheme(primary: Color(..)) matching passes", issues, "DS-TOKEN-DRIFT", False)
        dart.write_text("const x = ColorScheme(primary: Color(0xFF999999));\nconst y = Color(0xFF1A1C1E);\n", encoding="utf-8")
        issues, _ = check_token_drift(tmp, fm)
        expect("drift flutter mutation: ColorScheme primary drifts while the hex exists elsewhere", issues, "DS-TOKEN-DRIFT", True)
        dart.write_text("const brandPrimary700 = Color(0xFF999999);\nconst brandInk = Color(0xFF1A1C1E);\nfinal s = ColorScheme(primary: ColorTokens.brandPrimary700);\n", encoding="utf-8")
        issues, _ = check_token_drift(tmp, fm)
        expect("drift flutter mutation: alias form `primary: ColorTokens.x` resolves and drifts", issues, "DS-TOKEN-DRIFT", True)
        dart.write_text("const brandPrimary700 = Color(0xFF1A1C1E); const z = Color(0xFFFFFFFF);\nfinal s = ColorScheme(primary: ColorTokens.brandPrimary700);\n", encoding="utf-8")
        issues, _ = check_token_drift(tmp, fm)
        expect("drift flutter: alias form matching passes", issues, "DS-TOKEN-DRIFT", False)
        dart.write_text("const a = oklch(0.2 0 0);\n", encoding="utf-8")
        issues, note = check_token_drift(tmp, fm)
        if issues or not (note or "").startswith("NOT APPLICABLE"):
            fails.append(f"drift: non-hex tokens must be NOT APPLICABLE, got {issues} {note}")
        # DS-DESIGN-MD-FORMAT: no CLI -> NOT RUN (never a pass); fake CLI -> findings mapped
        design = tmp / "DESIGN.md"
        design.write_text("---\n" + GOOD_FM + "---\n# D\n", encoding="utf-8")
        os.environ["DESIGNMD_BIN"] = str(tmp / "absent")
        issues, status = cli_lint(tmp, design)
        if not status.startswith("NOT RUN") or issues:
            fails.append(f"cli: missing CLI must be NOT RUN with no issues, got {status} {issues}")
        fake = tmp / "fake-designmd"
        payload = {"findings": [{"severity": "warning", "rule": "contrast-ratio", "message": "low", "path": "components.x"},
                                {"severity": "warning", "rule": "orphaned-tokens", "message": "unused"}], "summary": {}}
        fake.write_text(f"#!/bin/sh\necho '{json.dumps(payload)}'\nexit 0\n", encoding="utf-8")
        fake.chmod(0o755)
        os.environ["DESIGNMD_BIN"] = str(fake)
        issues, status = cli_lint(tmp, design)
        if status != "RAN":
            fails.append(f"cli: fake CLI should run, got {status}")
        expect("cli: contrast-ratio warning blocks", issues, "DS-DESIGN-MD-FORMAT", True)
        if not any(i.severity == "warning" and "orphaned" in i.message for i in issues):
            fails.append("cli: other warnings must stay warnings")
        ruleless = {"findings": [{"severity": "warning", "message": "front matter not parsed", "path": ""}], "summary": {}}
        fake.write_text(f"#!/bin/sh\necho '{json.dumps(ruleless)}'\nexit 0\n", encoding="utf-8")
        issues, _ = cli_lint(tmp, design)
        expect("cli mutation: a rule-less warning (unparsed front matter) blocks", issues, "DS-DESIGN-MD-FORMAT", True)
        fake.write_text("#!/bin/sh\necho 'not json'\nexit 0\n", encoding="utf-8")
        issues, _ = cli_lint(tmp, design)
        expect("cli mutation: unparseable output is an error, not a pass", issues, "DS-DESIGN-MD-FORMAT", True)
        fake.write_text("#!/bin/sh\necho '{\"findings\":[],\"summary\":{}}'\nexit 1\n", encoding="utf-8")
        issues, _ = cli_lint(tmp, design)
        expect("cli mutation: exit 1 without a finding still fails", issues, "DS-DESIGN-MD-FORMAT", True)
        fake.write_text("#!/bin/sh\necho '{\"findings\":[],\"summary\":{}}'\nexit 3\n", encoding="utf-8")
        issues, _ = cli_lint(tmp, design)
        expect("cli mutation: unexpected exit code 3 is not trusted", issues, "DS-DESIGN-MD-FORMAT", True)
        for label, body in (("empty object", "{}"), ("array", "[]"), ("findings not a list", '{"findings":1,"summary":{}}')):
            fake.write_text(f"#!/bin/sh\necho '{body}'\nexit 0\n", encoding="utf-8")
            issues, _ = cli_lint(tmp, design)
            expect(f"cli mutation: {label} output is rejected", issues, "DS-DESIGN-MD-FORMAT", True)
        fake.write_text("#!/bin/sh\necho '{\"findings\":[],\"summary\":{}}'\nexit 0\n", encoding="utf-8")
        issues, _ = cli_lint(tmp, design)
        expect("cli: clean run passes", issues, "DS-DESIGN-MD-FORMAT", False)
    finally:
        for key, val in saved_env.items():  # never clobber the caller's environment (the gate runs this first)
            if val is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = val
        shutil.rmtree(tmp, ignore_errors=True)
    if fails:
        for f in fails:
            print(f"  FAIL {f}")
        print(f"design_md_checks selftest FAIL ({len(fails)})")
        return 2
    print("design_md_checks selftest PASS")
    return 0


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    print("usage: design_md_checks.py --selftest (library for check-design-system.py)", file=sys.stderr)
    sys.exit(2)
