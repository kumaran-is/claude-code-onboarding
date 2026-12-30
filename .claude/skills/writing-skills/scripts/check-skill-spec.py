#!/usr/bin/env python3
"""Agent Skills spec + activation eval (extends lint-skills /audit-skills).

One detector, not a second eval framework. Called by lint-skills.sh and
/audit-skills. Authoritative field constraints: https://agentskills.io/specification

Usage:
  check-skill-spec.py --dir DIR [--activation] [--machine] [--freshness]
  check-skill-spec.py --dir DIR --prompt TEXT --expect NAME [--forbid A,B]
  check-skill-spec.py --selftest

Exit: 0 ok, 1 spec or activation finding, 2 usage or broken selftest.
Stdlib only. Never installs plugins or vendors skills-ref.
"""

from __future__ import annotations

import re
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

SPEC_URL = "https://agentskills.io/specification"
NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
NAME_MAX = 64
DESC_MAX = 1024
LIFECYCLE = frozenset({"ACTIVE", "REVIEW_REQUIRED", "DEPRECATED", "ARCHIVED"})
# Indented keys that may follow a multi-line description (metadata.* in this library).
META_KEYS = frozenset(
    """
    triggers lifecycle related-skills scope role domain output-format source version
    risk date_added author upstream-version-label last-reviewed
    """.split()
)
MIN_ACTIVATE_HITS = 2
STOP = frozenset(
    """
    a an the and or for with when this that use using to of in on is it its be as
    at by from into also should activated covers patterns templates skill provides
    building create creating add adding write writing then than not if else
    before even including what looks shown across general after
    """.split()
)
# Shared product nouns that several stacks legitimately share; they must not
# decide activation on their own (React SPA vs Angular SPA).
GENERIC = frozenset(
    """
    spa route routes ui api test tests app apps application web client server
    query form forms auth service services code data user login endpoint rest
    tool tools schema schemas prototype idea design production screen screens
    component components provider providers model models hook hooks
    """.split()
)
# Shared first-hyphen families that legitimately share vocabulary.
FAMILY_PREFIXES = (
    "angular-",
    "daisyui-",
    "threejs-",
    "three-dart-",
    "gpd-",
    "asc-",
    "adk-",
    "rag-",
    "firebase-",
    "aws-",
    "gcp-",
    "sql-",
    "flutter-",
    "ui-",
    "java-",
    "python-",
    "nestjs-",
)
COLLISION_ERROR = 0.90
COLLISION_WARN = 0.75
COLLISION_MIN_UNION = 12

# Representative prompts for Flutter, Angular, React, Java, Python, AI/MCP, startup-design.
# owner: the skill that must outrank each must_not sibling (pairwise routing).
CASES: tuple[dict[str, object], ...] = (
    {
        "id": "flutter-positive",
        "prompt": "Add a Riverpod provider and a widget test for the Flutter login screen",
        "must": ("flutter-mobile",),
        "must_not": ("angular-spa", "react-spa", "java-spring-api", "flutter-edge-ai"),
        "owner": "flutter-mobile",
    },
    {
        "id": "angular-positive",
        "prompt": "Create an Angular 22 standalone component with signals and daisyUI",
        "must": ("angular-spa",),
        "must_not": ("react-spa", "flutter-mobile", "java-spring-api"),
        "owner": "angular-spa",
    },
    {
        "id": "react-positive",
        "prompt": "Add a React 19 SPA route with shadcn/ui and TanStack Query",
        "must": ("react-spa",),
        "must_not": ("angular-spa", "flutter-mobile", "java-spring-api"),
        "owner": "react-spa",
    },
    {
        "id": "java-positive",
        "prompt": "Write a Spring Boot 4.2 REST controller with virtual threads and JPA",
        "must": ("java-spring-api",),
        "must_not": ("python-dev", "nestjs-api", "flutter-mobile"),
        "owner": "java-spring-api",
    },
    {
        "id": "python-positive",
        "prompt": "Create a FastAPI endpoint with Pydantic v2 and SQLAlchemy async",
        "must": ("python-dev",),
        "must_not": ("java-spring-api", "flutter-mobile", "angular-spa"),
        "owner": "python-dev",
    },
    {
        "id": "mcp-positive",
        "prompt": "Scaffold a TypeScript MCP server with Fastify and Zod tool schemas",
        "must": ("mcp-builder",),
        "must_not": ("flutter-mobile", "java-spring-api", "startup-design-to-code"),
        "owner": "mcp-builder",
    },
    {
        "id": "ai-positive",
        "prompt": "Build a LangGraph agent with RAG retrieval and LangChain tools",
        "must": ("agentic-ai-dev",),
        "must_not": ("flutter-mobile", "java-spring-api", "angular-spa", "llamaindex"),
        "owner": "agentic-ai-dev",
    },
    {
        "id": "llamaindex-positive",
        "prompt": "Build a LlamaIndex IngestionPipeline with VectorStoreIndex and LiteParse",
        "must": ("llamaindex",),
        "must_not": ("flutter-mobile", "java-spring-api", "angular-spa"),
        "owner": "llamaindex",
    },
    {
        "id": "startup-positive",
        "prompt": "Turn this startup idea into DESIGN.md and a Google Stitch prototype",
        "must": ("startup-design-to-code",),
        "must_not": ("java-spring-api", "mcp-builder", "python-dev"),
        "owner": "startup-design-to-code",
    },
    {
        "id": "startup-aidlc-positive",
        "prompt": "Generate Stitch screens from our approved aidlc inception requirements",
        "must": ("startup-design-to-code",),
        "must_not": ("java-spring-api", "mcp-builder", "aws-aidlc-integration"),
        "owner": "startup-design-to-code",
    },
    {
        "id": "monorepo-positive",
        "prompt": "Should this polyglot monorepo use Melos, uv workspaces, npm workspaces, or Nx for affected builds?",
        "must": ("polyglot-monorepo",),
        "must_not": ("java-spring-api", "startup-design-to-code"),
        "owner": "polyglot-monorepo",
    },
    {
        "id": "mwg-positive",
        "prompt": "Search Modern Web Guidance for CSS container queries and Baseline Widely available fallbacks",
        "must": ("modern-web-guidance",),
        "must_not": ("flutter-mobile", "java-spring-api", "python-dev"),
        "owner": "modern-web-guidance",
    },
    {
        "id": "generic-negative",
        "prompt": "What is today's date in this repository?",
        "must": (),
        "must_not": (
            "flutter-mobile",
            "angular-spa",
            "react-spa",
            "java-spring-api",
            "python-dev",
            "mcp-builder",
            "agentic-ai-dev",
            "startup-design-to-code",
            "polyglot-monorepo",
            "modern-web-guidance",
            "flutter-edge-ai",
        ),
    },
    {
        "id": "wrong-stack-negative",
        "prompt": "Tune a PostgreSQL 18 index and a pgvector query",
        "must": (),
        "must_not": ("flutter-mobile", "angular-spa", "react-spa"),
    },
    {
        "id": "flutter-maestro-not-playwright",
        "prompt": "Write Maestro flows for the Flutter Android story reader E2E on a simulator",
        "must": ("flutter-mobile",),
        "must_not": ("browser-testing", "angular-spa", "react-spa", "modern-web-guidance", "flutter-edge-ai"),
        "owner": "flutter-mobile",
    },
    {
        "id": "next-issue-not-setup-aidlc",
        "prompt": "pick up next eligible GitHub issue",
        "must": ("next-issue",),
        "must_not": ("aws-aidlc-integration", "startup-design-to-code"),
        "owner": "next-issue",
    },
    {
        "id": "tdd-pasted-inline",
        "prompt": "Write a failing test for this inline snippet before changing it",
        "must": ("test-driven-development",),
        "must_not": ("code-reviewer", "systematic-debugging"),
        "owner": "test-driven-development",
    },
    {
        "id": "review-pasted-diff",
        "prompt": "Review this pasted diff before I merge it",
        "must": ("code-reviewer",),
        "must_not": ("test-driven-development", "systematic-debugging"),
        "owner": "code-reviewer",
    },
    {
        "id": "debug-inline-stack",
        "prompt": "what broke? here is the stack trace that started throwing",
        "must": ("systematic-debugging",),
        "must_not": ("test-driven-development", "code-reviewer"),
        "owner": "systematic-debugging",
    },
    {
        "id": "flutter-edge-ai-positive",
        "prompt": "Add LiteRT-LM Gemma local inference with a model lifecycle",
        "must": ("flutter-edge-ai",),
        "must_not": ("angular-spa", "react-spa", "ai-chat"),
        "owner": "flutter-edge-ai",
    },
    {
        "id": "flutter-edge-ai-d1-litert",
        "prompt": "Add LiteRT image classification in Flutter",
        "must": ("flutter-edge-ai",),
        "must_not": ("angular-spa", "react-spa"),
        "owner": "flutter-edge-ai",
    },
    {
        "id": "flutter-edge-ai-mediapipe",
        "prompt": "Add MediaPipe object detection to the Flutter app",
        "must": ("flutter-edge-ai",),
        "must_not": ("angular-spa", "react-spa"),
        "owner": "flutter-edge-ai",
    },
    {
        "id": "flutter-edge-ai-quantize",
        "prompt": "Quantize a LiteRT model for mobile and benchmark on-device",
        "must": ("flutter-edge-ai",),
        "must_not": ("angular-spa", "react-spa"),
        "owner": "flutter-edge-ai",
    },
    {
        "id": "flutter-offline-not-edge-ai",
        "prompt": "Add a Riverpod provider for Flutter SQLite FTS search",
        "must": ("flutter-mobile",),
        "must_not": ("flutter-edge-ai",),
        "owner": "flutter-mobile",
    },
    {
        "id": "flutter-backend-ai-not-edge",
        "prompt": "Add a FastAPI Gemini chat endpoint with LangGraph tools",
        "must": (),
        "must_not": ("flutter-edge-ai",),
        "owner": "agentic-ai-dev",
    },
    {
        "id": "flutter-edge-ai-stt-positive",
        "prompt": "Add on-device speech-to-text in Flutter with flutter_edge_ai_speech Whisper Tiny",
        "must": ("flutter-edge-ai",),
        "must_not": ("angular-spa", "react-spa"),
        "owner": "flutter-edge-ai",
    },
    {
        "id": "flutter-stt-backend-not-edge",
        "prompt": "Add Deepgram streaming STT to the FastAPI worker",
        "must": (),
        "must_not": ("flutter-edge-ai",),
        "owner": "voice-ai-development",
    },
    {
        "id": "flutter-audio-playback-not-stt",
        "prompt": "Play just_audio narration in a Flutter widget",
        "must": ("flutter-mobile",),
        "must_not": ("flutter-edge-ai",),
        "owner": "flutter-mobile",
    },
)


def die(msg: str, code: int) -> None:
    print(msg, file=sys.stderr)
    raise SystemExit(code)


def parse_frontmatter(text: str) -> dict[str, str]:
    if not text.startswith("---"):
        return {}
    rest = text[3:].lstrip("\n")
    end = rest.find("\n---")
    if end < 0:
        return {}
    data: dict[str, str] = {}
    pending: str | None = None
    acc: list[str] = []

    def flush() -> None:
        nonlocal pending, acc
        if pending is not None:
            data[pending] = " ".join(x for x in acc if x)
        pending = None
        acc = []

    for raw in rest[:end].splitlines():
        if pending is not None and (raw.startswith(" ") or raw.startswith("\t")):
            trig = re.match(r"^\s+triggers:\s*(.*)$", raw)
            if trig:
                flush()
                data["triggers"] = trig.group(1).strip().strip("\"'")
                continue
            life_indented = re.match(r"^\s+lifecycle:\s*(.*)$", raw)
            if life_indented:
                flush()
                data["lifecycle"] = life_indented.group(1).strip().strip("\"'")
                continue
            rel_indented = re.match(r"^\s+related-skills:\s*(.*)$", raw)
            if rel_indented:
                flush()
                data["related-skills"] = rel_indented.group(1).strip().strip("\"'")
                continue
            # Only a known metadata key ends the block; "  Note: ..." is prose.
            meta_key = re.match(r"^\s+([A-Za-z0-9_-]+):", raw)
            if meta_key and meta_key.group(1) in META_KEYS:
                flush()
                continue
            acc.append(raw.strip().strip("\"'"))
            continue
        flush()
        top = re.match(r"^(name|description):\s*(.*)$", raw)
        if top:
            key, val = top.group(1), top.group(2)
            pending = key
            if val in (">", "|", ""):
                acc = []
            else:
                acc = [val.strip().strip("\"'")] if val.strip() else []
            continue
        trig = re.match(r"^\s+triggers:\s*(.*)$", raw)
        if trig:
            data["triggers"] = trig.group(1).strip().strip("\"'")
            continue
        life = re.match(r"^\s+lifecycle:\s*(.*)$", raw)
        if life:
            data["lifecycle"] = life.group(1).strip().strip("\"'")
            continue
        rel = re.match(r"^\s+related-skills:\s*(.*)$", raw)
        if rel:
            data["related-skills"] = rel.group(1).strip().strip("\"'")
            continue
    flush()
    return data


def tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in STOP and len(t) > 1}


LAST_REVIEWED_RE = re.compile(
    r"^(?:[ \t]{0,2})last-reviewed:\s*[\"']?([0-9]{4}-[0-9]{2}-[0-9]{2}|[^\s\"']+)[\"']?\s*$",
    re.M,
)
SOURCE_RE = re.compile(r"^source:\s*[\"']?(.+?)[\"']?\s*$", re.M)
VENDOR_RE = re.compile(r"\b(?:official|vendored|upstream|generated|archived)\b", re.I)
FRESHNESS_DAYS = 180


def _frontmatter_block(text: str) -> str:
    if not text.startswith("---"):
        return ""
    rest = text[3:].lstrip("\n")
    end = rest.find("\n---")
    return rest[:end] if end >= 0 else ""


def freshness_findings(path: Path, text: str, today: date | None = None, modified: bool = False) -> list[tuple[str, str]]:
    """Return (level, message) pairs. Never auto-rewrites last-reviewed."""
    fm = _frontmatter_block(text)
    source = ""
    sm = SOURCE_RE.search(fm)
    if sm:
        source = sm.group(1).lower()
    vendor = bool(VENDOR_RE.search(source))
    m = LAST_REVIEWED_RE.search(fm)
    if not m:
        if vendor:
            return [("EXCEPTION", "vendor/archived skill has no last-reviewed")]
        msg = "missing last-reviewed"
        if modified:
            msg += " (file is new or modified)"
        return [("WARN", msg)]
    raw = m.group(1)
    try:
        reviewed = date.fromisoformat(raw)
    except ValueError:
        if vendor:
            return [("EXCEPTION", f"vendor/archived invalid last-reviewed {raw!r}")]
        return [("WARN", f"invalid last-reviewed {raw!r} (want YYYY-MM-DD)")]
    day = today or date.today()
    age = (day - reviewed).days
    if vendor and age > FRESHNESS_DAYS:
        return [("EXCEPTION", f"vendor/archived last-reviewed {raw} is {age}d old")]
    if age > FRESHNESS_DAYS:
        return [("WARN", f"last-reviewed {raw} is {age}d old (>{FRESHNESS_DAYS}d)")]
    return []


def git_modified_skill_paths(root: Path) -> set[str]:
    """Best-effort; empty if git is unavailable (do not fail the lint)."""
    try:
        out = subprocess.check_output(
            ["git", "-C", str(root), "diff", "--name-only", "HEAD"],
            stderr=subprocess.DEVNULL,
            text=True,
        )
        extra = subprocess.check_output(
            ["git", "-C", str(root), "ls-files", "--others", "--exclude-standard"],
            stderr=subprocess.DEVNULL,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return set()
    names = set()
    for line in (out + "\n" + extra).splitlines():
        p = line.strip()
        if p.endswith("SKILL.md"):
            names.add(p.replace("\\", "/"))
    return names


def load_skills(skills_dir: Path) -> list[dict[str, str]]:
    skills: list[dict[str, str]] = []
    for path in sorted(skills_dir.rglob("SKILL.md")):
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as exc:
            skills.append({"path": str(path), "error": f"unreadable: {exc}"})
            continue
        fm = parse_frontmatter(text)
        skills.append(
            {
                "path": str(path),
                "dir": path.parent.name,
                "name": fm.get("name", ""),
                "description": fm.get("description", ""),
                "triggers": fm.get("triggers", ""),
                "lifecycle": fm.get("lifecycle", ""),
                "related-skills": fm.get("related-skills", ""),
            }
        )
    return skills


def name_matches_directory(skill: dict[str, str], skills_root: Path | None) -> bool:
    name = skill.get("name") or ""
    directory = skill.get("dir") or ""
    if name == directory:
        return True
    # Nested plugin skills (e.g. daisyui/colors named daisyui-colors) keep a
    # namespaced name; the Agent Skills spec's "match parent directory" rule
    # applies to top-level skill folders.
    if not skills_root or not name.endswith("-" + directory):
        return False
    try:
        rel = Path(skill["path"]).parent.relative_to(skills_root)
    except ValueError:
        return False  # skill path is outside the scanned skills root
    return len(rel.parts) >= 2


def spec_findings(skill: dict[str, str], skills_root: Path | None = None) -> list[str]:
    if skill.get("error"):
        return [skill["error"]]
    out: list[str] = []
    name = skill.get("name") or ""
    desc = skill.get("description") or ""
    if not name:
        out.append("missing required field: name (Agent Skills spec)")
    else:
        if len(name) > NAME_MAX:
            out.append(f"name exceeds {NAME_MAX} characters (Agent Skills spec)")
        if not NAME_RE.fullmatch(name):
            out.append(
                "name must be lowercase alphanumeric with single hyphens, "
                "no leading/trailing/consecutive hyphen (Agent Skills spec)"
            )
        if not name_matches_directory(skill, skills_root):
            out.append(f"name {name!r} must match directory {skill.get('dir')!r} (Agent Skills spec)")
    if not desc.strip():
        out.append("missing required field: description (Agent Skills spec)")
    elif len(desc) > DESC_MAX:
        out.append(f"description exceeds {DESC_MAX} characters (Agent Skills spec)")
    life = (skill.get("lifecycle") or "").strip()
    if life and life not in LIFECYCLE:
        out.append(
            "metadata.lifecycle must be ACTIVE, REVIEW_REQUIRED, DEPRECATED, or ARCHIVED "
            "(omit for ACTIVE; never set from age alone)"
        )
    return out


def haystack(skill: dict[str, str]) -> set[str]:
    name = skill.get("name") or ""
    return tokens(" ".join((name.replace("-", " "), skill.get("description") or "", skill.get("triggers") or "")))


def overlap(prompt: str, skill: dict[str, str]) -> set[str]:
    return (tokens(prompt) & haystack(skill)) - GENERIC


def evaluate_case(
    case: dict[str, object],
    by_name: dict[str, dict[str, str]],
) -> dict[str, object]:
    prompt = str(case["prompt"])
    cid = str(case["id"])
    owner = str(case.get("owner") or "")
    must = [str(n) for n in list(case["must"])]
    if owner and owner not in must:
        must.append(owner)
    named = must + [str(n) for n in list(case["must_not"])]
    missing = [n for n in named if n not in by_name]
    if missing:
        return {"id": cid, "status": "SKIP", "detail": f"skills not in dir: {', '.join(missing)}"}
    fails: list[str] = []
    for name in must:
        hits = overlap(prompt, by_name[name])
        if len(hits) < MIN_ACTIVATE_HITS:
            fails.append(f"under-trigger {name} (overlap {sorted(hits) or 'none'})")
    for name in case["must_not"]:
        hits = overlap(prompt, by_name[str(name)])
        if len(hits) >= MIN_ACTIVATE_HITS:
            fails.append(f"over-trigger {name} (overlap {sorted(hits)})")
    if owner and owner in by_name:
        oh = len(overlap(prompt, by_name[owner]))
        for name in case["must_not"]:
            nh = len(overlap(prompt, by_name[str(name)]))
            if nh >= oh and nh >= MIN_ACTIVATE_HITS:
                fails.append(f"owner {owner} does not outrank {name} ({nh}>={oh})")
    if fails:
        return {"id": cid, "status": "FAIL", "detail": "; ".join(fails)}
    return {"id": cid, "status": "PASS", "detail": "activation/non-activation holds"}


def _related_names(skill: dict[str, str]) -> set[str]:
    raw = (skill.get("related-skills") or "").strip().strip("[]")
    names: set[str] = set()
    for part in re.split(r"[, ]+", raw):
        tok = part.strip().strip("\"'")
        if tok:
            names.add(tok)
    return names


def _family_prefix(name: str) -> str:
    for prefix in FAMILY_PREFIXES:
        if name.startswith(prefix):
            return prefix
    return ""


def collision_findings(skills: list[dict[str, str]]) -> list[tuple[str, str, str, str]]:
    """Description Jaccard. Skip related-skills and shared family prefixes."""
    named = [s for s in skills if s.get("name") and s.get("description")]
    out: list[tuple[str, str, str, str]] = []
    for i, left in enumerate(named):
        for right in named[i + 1 :]:
            a, b = left["name"], right["name"]
            fa, fb = _family_prefix(a), _family_prefix(b)
            if fa and fa == fb:
                continue
            if a in _related_names(right) or b in _related_names(left):
                continue
            ta = tokens(left["description"]) - GENERIC
            tb = tokens(right["description"]) - GENERIC
            union = ta | tb
            if len(union) < COLLISION_MIN_UNION:
                continue
            shared = ta & tb
            score = len(shared) / len(union)
            detail = f"jaccard {score:.2f} shared {sorted(shared)[:12]}"
            if score >= COLLISION_ERROR:
                out.append(("ERROR", a, b, detail))
            elif score >= COLLISION_WARN:
                out.append(("WARN", a, b, detail))
    return out


def write_skill(root: Path, name: str, description: str, triggers: str = "x, y") -> Path:
    d = root / name
    d.mkdir(parents=True, exist_ok=True)
    (d / "SKILL.md").write_text(
        "---\n"
        f"name: {name}\n"
        f'description: "{description}"\n'
        "metadata:\n"
        f"  triggers: {triggers}\n"
        "allowed-tools: Read\n"
        "---\n\n## Iron Law\n\nNo-op.\n",
        encoding="utf-8",
    )
    return d / "SKILL.md"


def selftest() -> int:
    fail = 0

    def check(label: str, cond: bool, detail: str = "") -> None:
        nonlocal fail
        if cond:
            print(f"  ok   {label}")
        else:
            fail += 1
            print(f"  FAIL {label} {detail}")

    bad_name = {"path": "x", "dir": "bad-name", "name": "Bad_Name", "description": "Use when handling PDFs.", "triggers": ""}
    check("positive: uppercase/underscore name fails spec", any("lowercase" in e for e in spec_findings(bad_name)))
    hyphen = {"path": "x", "dir": "-pdf", "name": "-pdf", "description": "Use when handling PDFs.", "triggers": ""}
    check("positive: leading hyphen name fails spec", any("hyphen" in e for e in spec_findings(hyphen)))
    dbl = {"path": "x", "dir": "pdf--x", "name": "pdf--x", "description": "Use when handling PDFs.", "triggers": ""}
    check("positive: consecutive hyphens fail spec", any("hyphen" in e for e in spec_findings(dbl)))
    mismatch = {"path": "x", "dir": "other", "name": "pdf-processing", "description": "Use when handling PDFs.", "triggers": ""}
    check("positive: name/directory mismatch fails spec", any("must match directory" in e for e in spec_findings(mismatch)))
    long_desc = {"path": "x", "dir": "pdf-processing", "name": "pdf-processing", "description": "x" * (DESC_MAX + 1), "triggers": ""}
    check("positive: description >1024 fails spec", any("1024" in e for e in spec_findings(long_desc)))
    missing = {"path": "x", "dir": "pdf-processing", "name": "", "description": "", "triggers": ""}
    check("positive: missing name and description fail spec", len(spec_findings(missing)) >= 2)
    good = {
        "path": "x",
        "dir": "pdf-processing",
        "name": "pdf-processing",
        "description": "Extract PDF text. Use when handling PDFs.",
        "triggers": "pdf, forms",
    }
    check("negative: spec-compliant name and description pass", spec_findings(good) == [])
    bad_life = dict(good)
    bad_life["lifecycle"] = "LIVE"
    check(
        "positive: invalid lifecycle fails spec",
        any("lifecycle" in e for e in spec_findings(bad_life)),
    )
    active = dict(good)
    active["lifecycle"] = "ACTIVE"
    check("negative: ACTIVE lifecycle passes", spec_findings(active) == [])
    check("negative: omitted lifecycle is ACTIVE", spec_findings(dict(good)) == [])
    for state in ("REVIEW_REQUIRED", "DEPRECATED", "ARCHIVED"):
        tagged = dict(good)
        tagged["lifecycle"] = state
        check(f"negative: {state} lifecycle passes", spec_findings(tagged) == [])
    fm_life = parse_frontmatter(
        "---\nname: pdf-processing\ndescription: Extract PDF text. Use when handling PDFs.\n"
        "metadata:\n  lifecycle: REVIEW_REQUIRED\n---\n# Body\n"
    )
    check(
        "negative: indented metadata.lifecycle parses",
        fm_life.get("lifecycle") == "REVIEW_REQUIRED",
        str(fm_life),
    )
    fm_rel = parse_frontmatter(
        "---\nname: pdf-processing\ndescription: Extract PDF text. Use when handling PDFs.\n"
        "metadata:\n  related-skills: code-reviewer, systematic-debugging\n---\n# Body\n"
    )
    check(
        "negative: indented metadata.related-skills parses",
        fm_rel.get("related-skills") == "code-reviewer, systematic-debugging",
        str(fm_rel),
    )

    fm = parse_frontmatter(
        '---\nname: mcp-builder\ndescription: >\n  Use when building MCP servers.\nmetadata:\n  triggers: MCP server, FastMCP\n---\n# Body\n'
    )
    check("negative: folded description and indented triggers parse", fm.get("name") == "mcp-builder" and "MCP" in fm.get("description", "") and "FastMCP" in fm.get("triggers", ""))
    plain = parse_frontmatter(
        "---\nname: mcp-builder\ndescription: Use when building MCP servers to\n"
        "  integrate TypeScript and Fastify.\nmetadata:\n  triggers: MCP server\n---\n# B\n"
    )
    check(
        "negative: plain multiline description keeps continuation lines",
        "TypeScript" in plain.get("description", "") and "Fastify" in plain.get("description", ""),
    )
    colon = parse_frontmatter(
        "---\nname: mcp-builder\ndescription: Use when building MCP servers.\n"
        "  Note: covers Fastify transports too.\nmetadata:\n  triggers: MCP server\n---\n# B\n"
    )
    check(
        "negative: indented 'Word:' prose line stays in the description",
        "Fastify transports" in colon.get("description", "") and colon.get("triggers") == "MCP server",
        str(colon),
    )

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        write_skill(
            root,
            "flutter-mobile",
            "Use when building Flutter screens, Riverpod providers, or widget tests.",
            "Flutter, Dart, Riverpod, widget test",
        )
        write_skill(
            root,
            "flutter-edge-ai",
            "Use when deciding D0-D5 placement for LiteRT-LM and Gemma local inference.",
            "LiteRT-LM, Gemma, local inference, on-device LLM",
        )
        write_skill(
            root,
            "java-spring-api",
            "Helps with apps.",
            "generic",
        )
        write_skill(
            root,
            "angular-spa",
            "Use when building Angular 22 standalone components with daisyUI.",
            "Angular, daisyUI, standalone",
        )
        write_skill(
            root,
            "react-spa",
            "Use when building React 19 SPA routes with shadcn/ui and TanStack Query.",
            "React, shadcn, TanStack Query",
        )
        skills = {s["name"]: s for s in load_skills(root) if s.get("name")}
        flutter = evaluate_case(CASES[0], skills)
        check(
            "negative: expected flutter-mobile activates on a Flutter prompt (vague sibling does not)",
            flutter["status"] == "PASS",
            str(flutter),
        )
        vague_java = evaluate_case(
            {"id": "java-positive", "prompt": CASES[3]["prompt"], "must": ("java-spring-api",), "must_not": ()},
            skills,
        )
        check(
            "positive: under-trigger detected when java-spring-api description is too vague",
            vague_java["status"] == "FAIL" and "under-trigger java-spring-api" in str(vague_java["detail"]),
        )
        over = dict(skills["angular-spa"])
        over["description"] = "Flutter Riverpod widget test Angular React Java Spring Boot everything"
        over["triggers"] = "Flutter, Riverpod, widget, test"
        mixed = dict(skills)
        mixed["angular-spa"] = over
        over_case = evaluate_case(CASES[0], mixed)
        check(
            "positive: over-trigger detected when Angular description matches a Flutter prompt",
            over_case["status"] == "FAIL" and "over-trigger angular-spa" in str(over_case["detail"]),
        )
        skipped = evaluate_case(CASES[4], skills)  # python-dev absent
        check("negative: missing case skills are SKIP not FAIL", skipped["status"] == "SKIP")
        ids = [str(c["id"]) for c in CASES]
        check("negative: 28 representative activation cases", len(ids) == 28)
        check("negative: flutter-maestro-not-playwright present", "flutter-maestro-not-playwright" in ids)
        check("negative: next-issue-not-setup-aidlc present", "next-issue-not-setup-aidlc" in ids)
        check("negative: tdd-pasted-inline present", "tdd-pasted-inline" in ids)
        check("negative: review-pasted-diff present", "review-pasted-diff" in ids)
        check("negative: debug-inline-stack present", "debug-inline-stack" in ids)
        check("negative: flutter-edge-ai-positive present", "flutter-edge-ai-positive" in ids)
        check("negative: flutter-offline-not-edge-ai present", "flutter-offline-not-edge-ai" in ids)
        check("negative: flutter-edge-ai-d1-litert present", "flutter-edge-ai-d1-litert" in ids)
        check("negative: flutter-backend-ai-not-edge present", "flutter-backend-ai-not-edge" in ids)
        check("negative: flutter-edge-ai-stt-positive present", "flutter-edge-ai-stt-positive" in ids)
        check("negative: flutter-stt-backend-not-edge present", "flutter-stt-backend-not-edge" in ids)
        check("negative: flutter-audio-playback-not-stt present", "flutter-audio-playback-not-stt" in ids)
        maestro = next(c for c in CASES if c["id"] == "flutter-maestro-not-playwright")
        check(
            "negative: maestro case must flutter-mobile not browser-testing",
            maestro["must"] == ("flutter-mobile",)
            and "browser-testing" in maestro["must_not"],
        )
        nxt = next(c for c in CASES if c["id"] == "next-issue-not-setup-aidlc")
        check(
            "negative: next-issue case forbids aws-aidlc-integration",
            nxt["must"] == ("next-issue",) and "aws-aidlc-integration" in nxt["must_not"],
        )
        check(
            "negative: maestro case is owner-tagged",
            maestro.get("owner") == "flutter-mobile",
        )
        check(
            "negative: next-issue case is owner-tagged",
            nxt.get("owner") == "next-issue",
        )
        tdd_case = next(c for c in CASES if c["id"] == "tdd-pasted-inline")
        check(
            "negative: tdd pasted case forbids review and debug",
            tdd_case["must"] == ("test-driven-development",)
            and "code-reviewer" in tdd_case["must_not"]
            and "systematic-debugging" in tdd_case["must_not"],
        )
        clone = dict(skills["angular-spa"])
        clone["description"] = skills["flutter-mobile"]["description"]
        clone["triggers"] = skills["flutter-mobile"]["triggers"]
        mixed_owner = dict(skills)
        mixed_owner["angular-spa"] = clone
        owner_fail = evaluate_case(CASES[0], mixed_owner)
        check(
            "positive: owner flutter-mobile does not outrank cloned angular-spa",
            owner_fail["status"] == "FAIL" and "outrank" in str(owner_fail["detail"]),
            str(owner_fail),
        )
        twins = [
            {
                "name": "alpha-skill",
                "description": (
                    "Use when extracting PDF invoices with OCR glyphs, "
                    "redacting watermarks, emitting XMP packets, "
                    "normalizing ICC profiles, and stitching fax bitmaps."
                ),
                "related-skills": "",
            },
            {
                "name": "beta-skill",
                "description": (
                    "Use when extracting PDF invoices with OCR glyphs, "
                    "redacting watermarks, emitting XMP packets, "
                    "normalizing ICC profiles, and stitching fax bitmaps."
                ),
                "related-skills": "",
            },
        ]
        twin_hits = collision_findings(twins)
        check(
            "positive: identical unrelated descriptions are collision ERROR",
            any(lv == "ERROR" for lv, *_ in twin_hits),
            str(twin_hits),
        )
        related = [
            dict(twins[0], **{"related-skills": "beta-skill"}),
            twins[1],
        ]
        check(
            "negative: related-skills skip collision ERROR",
            collision_findings(related) == [],
        )
        flow = [
            dict(twins[0], **{"related-skills": "[beta-skill, gamma-skill]"}),
            twins[1],
        ]
        check(
            "negative: YAML flow-sequence related-skills skip collision ERROR",
            collision_findings(flow) == [],
        )
        family = [
            {
                "name": "angular-spa",
                "description": twins[0]["description"],
                "related-skills": "",
            },
            {
                "name": "angular-ui-patterns",
                "description": twins[1]["description"],
                "related-skills": "",
            },
        ]
        check(
            "negative: shared family prefix is not a collision",
            collision_findings(family) == [],
        )

        rc_spec, spec_lines = run_scan(root, activation=False, machine=True)
        nested = root / "daisyui" / "colors"
        nested.mkdir(parents=True)
        (nested / "SKILL.md").write_text(
            "---\nname: daisyui-colors\ndescription: Use when theming daisyUI color tokens.\n---\n# X\n",
            encoding="utf-8",
        )
        nested_skill = {
            "path": str(nested / "SKILL.md"),
            "dir": "colors",
            "name": "daisyui-colors",
            "description": "Use when theming daisyUI color tokens.",
            "triggers": "",
        }
        check(
            "negative: nested plugin skill may use namespaced {parent}-{leaf} name",
            spec_findings(nested_skill, root) == [],
        )
        check("negative: spec-clean fixture dir has no spec findings", rc_spec == 0)
        # plant an invalid spec name beside valid YAML-ish content
        bad_dir = root / "broken"
        bad_dir.mkdir()
        (bad_dir / "SKILL.md").write_text(
            "---\nname: Bad_Name\ndescription: Use when handling nothing special here.\n---\n# X\n",
            encoding="utf-8",
        )
        rc_bad, bad_lines = run_scan(root, activation=False, machine=True)
        check(
            "positive: machine scan fails on Bad_Name",
            rc_bad == 1 and any("Bad_Name" in x or "lowercase" in x for x in bad_lines),
            "\n".join(bad_lines[:8]),
        )

    # Ad-hoc prompt API
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        write_skill(root, "flutter-mobile", "Use when building Flutter screens and Riverpod providers.", "Flutter, Riverpod")
        write_skill(root, "angular-spa", "Use when building Angular standalone components.", "Angular")
        skills = {s["name"]: s for s in load_skills(root) if s.get("name")}
        adhoc = evaluate_case(
            {
                "id": "adhoc",
                "prompt": "Add a Riverpod provider to the Flutter app",
                "must": ("flutter-mobile",),
                "must_not": ("angular-spa",),
            },
            skills,
        )
        check("negative: ad-hoc Flutter prompt activates flutter-mobile only", adhoc["status"] == "PASS", str(adhoc))
        rc_unknown, unknown_lines = run_scan(
            root,
            activation=True,
            machine=True,
            extra_case={"id": "adhoc", "prompt": "Add a Flutter screen", "must": ("no-such-skill",), "must_not": ()},
        )
        check(
            "positive: ad-hoc --expect of a skill not in --dir exits 2 (SKIP is not a pass)",
            rc_unknown == 2,
            f"rc={rc_unknown} " + " | ".join(x for x in unknown_lines if "adhoc" in x),
        )

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        today = date(2026, 11, 29)
        fresh = (
            "---\nname: fresh\ndescription: Use when testing freshness.\n"
            'last-reviewed: "2026-11-01"\n---\n# X\n'
        )
        stale = (
            "---\nname: stale\ndescription: Use when testing stale dates.\n"
            'last-reviewed: "2025-01-01"\n---\n# X\n'
        )
        missing = "---\nname: missing\ndescription: Use when testing missing dates.\n---\n# X\n"
        vendor = (
            "---\nname: vendor\ndescription: Use when testing vendor exception.\n"
            'source: "official (example)"\nlast-reviewed: "2025-01-01"\n---\n# X\n'
        )
        bad = (
            "---\nname: baddate\ndescription: Use when testing invalid dates.\n"
            "last-reviewed: not-a-date\n---\n# X\n"
        )
        check(
            "negative: recent last-reviewed is silent",
            freshness_findings(root / "a.md", fresh, today=today) == [],
        )
        check(
            "positive: stale last-reviewed WARNs",
            any(lv == "WARN" for lv, _ in freshness_findings(root / "b.md", stale, today=today)),
        )
        check(
            "positive: missing last-reviewed WARNs",
            freshness_findings(root / "c.md", missing, today=today)[0][0] == "WARN",
        )
        check(
            "negative: vendor stale is EXCEPTION not WARN",
            freshness_findings(root / "d.md", vendor, today=today)[0][0] == "EXCEPTION",
        )
        check(
            "positive: invalid date WARNs",
            freshness_findings(root / "e.md", bad, today=today)[0][0] == "WARN",
        )
        unofficial = (
            "---\nname: fork\ndescription: Use when testing unofficial source.\n"
            'source: "unofficial fork"\nlast-reviewed: "2020-01-01"\n---\n# X\n'
        )
        vendor_bad = (
            "---\nname: vendorbad\ndescription: Use when testing vendor invalid dates.\n"
            'source: "official"\nlast-reviewed: not-a-date\n---\n# X\n'
        )
        check(
            "negative: unofficial is not vendor EXCEPTION",
            freshness_findings(root / "f.md", unofficial, today=today)[0][0] == "WARN",
        )
        check(
            "negative: vendor invalid date is EXCEPTION",
            freshness_findings(root / "g.md", vendor_bad, today=today)[0][0] == "EXCEPTION",
        )

    print("selftest PASS" if fail == 0 else "selftest FAIL")
    return 2 if fail else 0


def run_scan(
    skills_dir: Path,
    activation: bool,
    machine: bool,
    extra_case: dict[str, object] | None = None,
    freshness: bool = False,
) -> tuple[int, list[str]]:
    skills = load_skills(skills_dir)
    if not skills:
        return 1, [f"ERROR: no SKILL.md under {skills_dir}"]
    lines: list[str] = []
    spec_fail = 0
    for skill in skills:
        findings = spec_findings(skill, skills_dir)
        rel = skill.get("path", "")
        if findings:
            spec_fail += 1
            for item in findings:
                if machine:
                    lines.append(f"SPEC\t{rel}\t{item}")
                else:
                    lines.append(f"FAIL spec {rel}: {item}")
        elif not machine:
            lines.append(f"PASS spec {skill.get('name') or rel}")
    act_fail = 0
    act_pass = 0
    act_skip = 0
    adhoc_skipped = False
    if activation:
        by_name = {s["name"]: s for s in skills if s.get("name")}
        cases = list(CASES)
        if extra_case:
            cases.append(extra_case)
        for case in cases:
            result = evaluate_case(case, by_name)
            status = str(result["status"])
            if status == "FAIL":
                act_fail += 1
            elif status == "PASS":
                act_pass += 1
            else:
                act_skip += 1
                if case is extra_case:
                    adhoc_skipped = True
            if machine:
                lines.append(f"ACTIVATION\t{status}\t{result['id']}\t{result['detail']}")
            else:
                lines.append(f"{status} activation {result['id']}: {result['detail']}")
        if act_pass + act_fail == 0 and extra_case is None:
            # All representative cases skipped (tiny fixture dir) — not a library eval.
            lines.append("ACTIVATION skipped (representative skills not in dir)")
    if freshness:
        git_root = skills_dir
        for _ in range(4):
            if (git_root / ".git").exists() or (git_root / ".git").is_file():
                break
            if git_root.parent == git_root:
                break
            git_root = git_root.parent
        modified = git_modified_skill_paths(git_root)
        today = date.today()
        for skill in skills:
            rel = skill.get("path") or ""
            try:
                text = Path(rel).read_text(encoding="utf-8")
            except OSError:
                lines.append(f"FRESHNESS\t{rel}\tWARN\tunreadable")
                continue
            rel_path = Path(rel).resolve()
            is_mod = any(rel_path == (git_root / m).resolve() for m in modified)
            for level, msg in freshness_findings(Path(rel), text, today=today, modified=is_mod):
                if machine:
                    lines.append(f"FRESHNESS\t{rel}\t{level}\t{msg}")
                else:
                    lines.append(f"{level} freshness {rel}: {msg}")
    coll_fail = 0
    coll_warn = 0
    for level, left, right, detail in collision_findings(skills):
        if level == "ERROR":
            coll_fail += 1
        else:
            coll_warn += 1
        if machine:
            lines.append(f"COLLISION\t{level}\t{left}\t{right}\t{detail}")
        else:
            lines.append(f"{level} collision {left} vs {right}: {detail}")
    rc = 1 if spec_fail or act_fail or coll_fail else 0
    if activation and extra_case is None and act_skip > 0 and (act_pass + act_fail) > 0:
        rc = 1
    if adhoc_skipped:
        # An ad-hoc --expect/--forbid naming a skill not in --dir evaluated nothing: usage error.
        rc = 2
    if not machine:
        lines.append(
            f"RESULT: spec_fail={spec_fail} activation_pass={act_pass} "
            f"activation_fail={act_fail} activation_skip={act_skip} "
            f"collision_fail={coll_fail} collision_warn={coll_warn} spec={SPEC_URL}"
        )
    return rc, lines


def main(argv: list[str]) -> int:
    if argv == ["--selftest"]:
        return selftest()
    skills_dir: Path | None = None
    activation = False
    machine = False
    freshness = False
    prompt = ""
    expect = ""
    forbid: tuple[str, ...] = ()
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--dir" and i + 1 < len(argv):
            skills_dir = Path(argv[i + 1])
            i += 2
            continue
        if a == "--activation":
            activation = True
            i += 1
            continue
        if a == "--machine":
            machine = True
            i += 1
            continue
        if a == "--freshness":
            freshness = True
            i += 1
            continue
        if a == "--prompt" and i + 1 < len(argv):
            prompt = argv[i + 1]
            i += 2
            continue
        if a == "--expect" and i + 1 < len(argv):
            expect = argv[i + 1]
            i += 2
            continue
        if a == "--forbid" and i + 1 < len(argv):
            forbid = tuple(x.strip() for x in argv[i + 1].split(",") if x.strip())
            i += 2
            continue
        die(
            "usage: check-skill-spec.py --dir DIR [--activation] [--machine] [--freshness] "
            "[--prompt TEXT --expect NAME [--forbid A,B]] | --selftest",
            2,
        )
    if skills_dir is None or not skills_dir.is_dir():
        die("usage: check-skill-spec.py --dir DIR [--activation] [--machine] | --selftest", 2)
    extra = None
    if prompt:
        if not expect and not forbid:
            die("--prompt requires --expect and/or --forbid", 2)
        extra = {
            "id": "adhoc",
            "prompt": prompt,
            "must": (expect,) if expect else (),
            "must_not": forbid,
        }
        activation = True
    rc, lines = run_scan(
        skills_dir, activation=activation, machine=machine, extra_case=extra, freshness=freshness
    )
    print("\n".join(lines))
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
