#!/usr/bin/env python3
"""Audit logo SVGs. FAIL = deterministic defect; WARN = a judgement for a human.

The input is untrusted: DTDs, entities, non-UTF-8 encodings and oversized files are
rejected before the XML parser sees them. No file or network reference is followed.

Exit codes: 0 no FAIL (warnings allowed), 1 at least one FAIL, 2 usage error.
A clean report is not evidence of design quality or originality.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.dont_write_bytecode = True

SVG_NS = "http://www.w3.org/2000/svg"
MAX_BYTES = 1_000_000
MAX_ELEMENTS = 5_000
MAX_DEPTH = 64
MAX_ANCHORS = 400
MAX_COLORS = 4
UNSAFE_ELEMENTS = {"script", "foreignObject", "iframe", "animate", "animateTransform", "animateMotion", "set", "a"}
TEXT_ELEMENTS = {"text", "tspan", "textPath"}
SHAPES = {"path", "rect", "circle", "ellipse", "line", "polyline", "polygon"}
NUMBER = r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"


class UnsafeSvg(ValueError):
    """The file must not be processed further."""


def local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def load_svg(path: Path) -> tuple[str, ET.Element]:
    """Return (source text, root), or raise UnsafeSvg."""
    with open(path, "rb") as handle:
        data = handle.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise UnsafeSvg(f"larger than {MAX_BYTES} bytes")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise UnsafeSvg(f"not UTF-8: {error.reason}") from error
    if "\x00" in text:
        raise UnsafeSvg("contains NUL bytes (only UTF-8 is accepted)")
    declared = re.match(r"\s*<\?xml[^>]*?encoding\s*=\s*['\"]([^'\"]+)['\"]", text)
    if declared and declared.group(1).lower() not in ("utf-8", "us-ascii"):
        raise UnsafeSvg(f"declares encoding {declared.group(1)}; only UTF-8 is accepted")
    if re.search(r"<!\s*(DOCTYPE|ENTITY)", text, re.IGNORECASE):
        raise UnsafeSvg("contains a DOCTYPE or ENTITY declaration")
    if "<?xml-stylesheet" in text:
        raise UnsafeSvg("loads an external stylesheet (xml-stylesheet)")
    try:
        root = ET.fromstring(text.encode("utf-8"))
    except ET.ParseError as error:
        raise UnsafeSvg(f"invalid XML: {error}") from error
    count, stack = 0, [(root, 1)]
    while stack:
        element, depth = stack.pop()
        count += 1
        if count > MAX_ELEMENTS or depth > MAX_DEPTH:
            raise UnsafeSvg(f"more than {MAX_ELEMENTS} elements or nesting deeper than {MAX_DEPTH}")
        stack.extend((child, depth + 1) for child in element)
    if root.tag != f"{{{SVG_NS}}}svg":
        raise UnsafeSvg(f"root element is not <svg> in {SVG_NS}")
    return text, root


def view_box(root: ET.Element) -> tuple[float, float, float, float] | None:
    parts = re.split(r"[\s,]+", (root.get("viewBox") or "").strip())
    try:
        x, y, width, height = (float(part) for part in parts)
    except ValueError:
        return None
    if not all(math.isfinite(v) for v in (x, y, width, height)) or width <= 0 or height <= 0:
        return None
    return x, y, width, height


def path_boxes(d: str) -> tuple[int, list[tuple[float, float]]]:
    """Anchor count and the approximate (width, height) of each subpath.

    Control points are included and arcs are padded by their radii, so sizes are upper
    bounds: a subpath reported as tiny really is tiny.
    """
    arity = {"M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "S": 4, "Q": 4, "T": 2, "A": 7, "Z": 0}
    anchors, subpaths, points = 0, [], []
    x = y = start_x = start_y = 0.0
    for command, body in re.findall(r"([MLHVCSQTAZmlhvcsqtaz])([^MLHVCSQTAZmlhvcsqtaz]*)", d):
        upper, relative = command.upper(), command.islower()
        values = [float(v) for v in re.findall(NUMBER, body)]
        if upper == "Z":
            x, y = start_x, start_y
            continue
        size = arity[upper]
        for index in range(0, len(values) - size + 1, size):
            chunk = values[index : index + size]
            base_x, base_y = (x, y) if relative else (0.0, 0.0)
            if upper == "M" and index == 0:
                subpaths.append(points)
                points = []
            if upper == "H":
                x = base_x + chunk[0]
            elif upper == "V":
                y = base_y + chunk[0]
            elif upper == "A":
                end_x, end_y = base_x + chunk[5], base_y + chunk[6]
                rx, ry = abs(chunk[0]), abs(chunk[1])
                points += [(min(x, end_x) - rx, min(y, end_y) - ry), (max(x, end_x) + rx, max(y, end_y) + ry)]
                x, y = end_x, end_y
            else:
                pairs = [(base_x + chunk[i], base_y + chunk[i + 1]) for i in range(0, size, 2)]
                points += pairs
                x, y = pairs[-1]
            if upper == "M" and index == 0:
                start_x, start_y = x, y
            points.append((x, y))
            anchors += 1
    subpaths.append(points)
    boxes = [
        (max(p[0] for p in s) - min(p[0] for p in s), max(p[1] for p in s) - min(p[1] for p in s))
        for s in subpaths
        if s
    ]
    return anchors, boxes


def _number(element: ET.Element, name: str) -> float:
    match = re.match(NUMBER, (element.get(name) or "").strip())
    return float(match.group()) if match else 0.0


def audit(path: Path, expect_size: tuple[int, int] | None = None) -> list[dict[str, str]]:
    findings: list[dict[str, str]] = []

    def add(level: str, code: str, message: str) -> None:
        finding = {"level": level, "code": code, "message": message}
        if finding not in findings:
            findings.append(finding)

    try:
        _, root = load_svg(path)
    except (UnsafeSvg, OSError) as error:
        add("FAIL", "unreadable-or-unsafe", str(error))
        return findings

    box = view_box(root)
    if root.get("viewBox") is None:
        add("FAIL", "missing-viewbox", "no viewBox; the artwork will not scale predictably")
    elif box is None:
        add("FAIL", "bad-viewbox", f"viewBox is not four numbers with positive size: {root.get('viewBox')!r}")

    width, height = _number(root, "width"), _number(root, "height")
    if box and width and height and abs(width / height - box[2] / box[3]) > 0.01:
        add("WARN", "aspect-mismatch", "width/height and viewBox have different aspect ratios")
    if expect_size and (width, height) != expect_size:
        add("FAIL", "wrong-dimensions", f"width/height is {width:g}x{height:g}, expected {expect_size[0]}x{expect_size[1]}")

    ids, references = set(), []
    colors, stroke_widths = set(), set()
    anchors, tiny, has_title = 0, 0, False
    tiny_limit = max(box[2], box[3]) / 48 if box else 0.0

    for element in root.iter():
        name = local(element.tag)
        if element.get("id"):
            ids.add(element.get("id"))
        if name.lower() in {u.lower() for u in UNSAFE_ELEMENTS}:
            add("FAIL", "executable-content", f"<{name}> is not allowed in a logo")
        if name in TEXT_ELEMENTS:
            add("FAIL", "live-text", f"<{name}>: outline the lettering; fonts differ between machines")
        if name in ("image", "feImage"):
            add("FAIL", "embedded-raster", f"<{name}> in a vector master")
        if name in ("filter", "mask", "linearGradient", "radialGradient", "pattern"):
            add("WARN", "effect", f"<{name}>: check print, one-colour and renderer support")
        has_title = has_title or name == "title"

        css = "".join(element.itertext()) if name.lower() == "style" else ""
        links = ""  # url() may hide in any attribute
        for raw_key, value in element.attrib.items():
            key = local(raw_key)
            if key.lower().startswith("on"):
                add("FAIL", "executable-content", f"event handler attribute {key}")
            if key.lower() not in ("aria-label", "aria-description"):  # read aloud, never fetched
                links += f";{value}"
            if key.lower() == "href":
                if value.startswith("#"):
                    references.append(value[1:])
                elif value.strip().lower().startswith("javascript:"):
                    add("FAIL", "executable-content", "javascript: reference")
                else:
                    add("FAIL", "external-reference", f"href leaves the file: {value[:60]!r}")
            else:
                css += f";{key}:{value}" if key in ("style", "fill", "stroke", "filter", "mask", "clip-path") or key.startswith("marker") else ""
        if "\\" in css + links or "@import" in css.lower() or "image-set(" in (css + links).lower():
            add("FAIL", "external-reference", "CSS escape or @import in style")
        for target in re.findall(r"url\(\s*['\"]?([^)'\"]*)", css + links, re.IGNORECASE):
            if target.startswith("#"):
                references.append(target[1:])
            else:
                add("FAIL", "external-reference", f"url() leaves the file: {target[:60]!r}")
        colors.update(
            value.strip().lower()
            for value in re.findall(r"(?:fill|stroke)\s*:\s*([^;}]+)", css)
            if not value.strip().lower().startswith(("none", "url", "currentcolor"))
        )
        if element.get("stroke", "none") != "none" and element.get("stroke-width"):
            stroke_widths.add(element.get("stroke-width"))

        if name in SHAPES:
            sizes: list[tuple[float, float]] = []
            if name == "path":
                try:
                    count, sizes = path_boxes(element.get("d", ""))
                except (ValueError, IndexError):
                    add("FAIL", "bad-path", "path data cannot be parsed")
                    continue
                anchors += count
            elif name == "rect":
                anchors += 4
                sizes = [(_number(element, "width"), _number(element, "height"))]
            elif name == "circle":
                anchors += 4
                sizes = [(2 * _number(element, "r"),) * 2]
            elif name in ("polygon", "polyline"):
                anchors += len(re.findall(NUMBER, element.get("points", ""))) // 2
            tiny += sum(1 for w, h in sizes if 0 < max(w, h) < tiny_limit)

    for missing in sorted(set(references) - ids):
        add("FAIL", "broken-reference", f"#{missing} is referenced but not defined")
    if anchors > MAX_ANCHORS:
        add("WARN", "complex", f"{anchors} anchor points (over {MAX_ANCHORS}); simplify")
    if tiny:
        add("WARN", "tiny-detail", f"{tiny} shape(s) under 1/48 of the canvas; they vanish at small sizes")
    if len(colors) > MAX_COLORS:
        add("WARN", "many-colors", f"{len(colors)} colours (over {MAX_COLORS})")
    if len(stroke_widths) > 1:
        add("WARN", "stroke-consistency", f"mixed stroke widths: {', '.join(sorted(stroke_widths))}")
    elif stroke_widths:
        add("WARN", "stroke", "stroked geometry; check scaling, or expand strokes for cutting and engraving")
    if not has_title:
        add("WARN", "no-title", "no <title>; give the embedding element an accessible name")
    return findings


def parse_size(value: str) -> tuple[int, int]:
    match = re.fullmatch(r"(\d+)x(\d+)", value)
    if not match:
        raise argparse.ArgumentTypeError("use WIDTHxHEIGHT, for example 256x256")
    return int(match.group(1)), int(match.group(2))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("files", nargs="+", type=Path)
    parser.add_argument("--expect-size", type=parse_size, help="required width/height, e.g. 100x100")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    report = {str(path): audit(path, args.expect_size) for path in args.files}
    if args.json:
        sys.stdout.write(json.dumps(report, indent=2) + "\n")
    else:
        for path, findings in report.items():
            failures = sum(f["level"] == "FAIL" for f in findings)
            sys.stdout.write(f"{path}: {failures} FAIL, {len(findings) - failures} WARN\n")
            for finding in findings:
                sys.stdout.write(f"  {finding['level']} {finding['code']}: {finding['message']}\n")
    return 1 if any(f["level"] == "FAIL" for findings in report.values() for f in findings) else 0


if __name__ == "__main__":
    sys.exit(main())
