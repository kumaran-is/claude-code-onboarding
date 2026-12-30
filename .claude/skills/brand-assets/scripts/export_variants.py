#!/usr/bin/env python3
"""Derive variants from an approved symbol without redrawing it.

Writes colour, mono black and mono white SVGs, and with --platforms the web,
Android and iOS PNG sets. manifest.json records the source hash and every output
hash, with no timestamps, so the same input and renderer give the same files.

The source and its directory are never written. Exit codes: 0 done, 1 error,
3 PNG export NOT RUN (SVG variants are still written).
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
import struct
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from render_png import NOT_RUN, RendererUnavailable, render_svg  # noqa: E402
from svg_audit import SVG_NS, UnsafeSvg, audit, load_svg, local, view_box  # noqa: E402

BLACK, WHITE = "#000000", "#FFFFFF"
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def serialize(root: ET.Element) -> bytes:
    ET.register_namespace("", SVG_NS)
    return ET.tostring(root, encoding="utf-8") + b"\n"


def tile_of(root: ET.Element) -> ET.Element | None:
    """The full-canvas background rectangle, when the artwork has one."""
    box = view_box(root)
    if box is None:
        return None
    for child in root:
        if local(child.tag) == "rect":
            size = (child.get("x", "0"), child.get("y", "0"), child.get("width"), child.get("height"))
            try:
                if tuple(float(v) for v in size) == box:
                    return child
            except (TypeError, ValueError):
                continue
    return None


def mono(root: ET.Element, color: str) -> ET.Element:
    """One-colour glyph on transparency: drop the tile, repaint, keep geometry."""
    result = copy.deepcopy(root)
    tile = tile_of(result)
    if tile is not None:
        result.remove(tile)
    if result.get("fill") != "none":
        result.set("fill", color)
    for element in result.iter():
        if local(element.tag) == "style" and element.text:
            # <style> rules outrank the attributes set below, so their colours are repainted too.
            css = re.sub(r"/\*.*?\*/", "", element.text, flags=re.S)
            element.text = re.sub(
                r"(^|[{;])(\s*(?:fill|stroke)\s*:)(?!\s*none\b)[^;}]+", rf"\g<1>\g<2>{color}", css, flags=re.I
            )
        for name in ("fill", "stroke"):
            if element.get(name, "none") != "none":
                element.set(name, color)
        if element.get("style"):
            element.set("style", re.sub(r"(fill|stroke)\s*:(?!\s*none\b)\s*[^;]+", rf"\1:{color}", element.get("style")))
    return result


def square_tile(root: ET.Element) -> ET.Element:
    """Square tile corners, for platforms that apply their own mask."""
    result = copy.deepcopy(root)
    tile = tile_of(result)
    if tile is None:
        raise ValueError("platform icons need a full-canvas tile rectangle in the source")
    tile.attrib.pop("rx", None)
    tile.attrib.pop("ry", None)
    return result


def inset(root: ET.Element, fraction: float) -> ET.Element:
    """Scale the artwork about the canvas centre (adaptive-icon safe zone)."""
    x, y, width, height = view_box(root)
    result = copy.deepcopy(root)
    group = ET.Element(f"{{{SVG_NS}}}g")
    cx, cy = x + width / 2, y + height / 2
    group.set("transform", f"translate({cx:g} {cy:g}) scale({fraction:.6f}) translate({-cx:g} {-cy:g})")
    for child in list(result):
        result.remove(child)
        group.append(child)
    result.append(group)
    return result


def png_chunks(data: bytes):
    offset = len(PNG_MAGIC)
    while offset < len(data):
        (length,) = struct.unpack(">I", data[offset : offset + 4])
        yield data[offset + 4 : offset + 8], data[offset + 8 : offset + 8 + length]
        offset += 12 + length


def png_info(data: bytes) -> tuple[int, int, int]:
    """(width, height, colour type); colour type 2 is RGB, 6 is RGBA."""
    if not data.startswith(PNG_MAGIC):
        raise ValueError("not a PNG")
    header = next(body for kind, body in png_chunks(data) if kind == b"IHDR")
    width, height, _, color_type = struct.unpack(">IIBB", header[:10])
    return width, height, color_type


def remove_alpha(data: bytes) -> bytes:
    """Re-encode an opaque 8-bit RGBA PNG as RGB (App Store icons carry no alpha)."""
    width, height, color_type = png_info(data)
    if color_type == 2:
        return data
    if color_type != 6:
        raise ValueError(f"unsupported PNG colour type {color_type}")
    raw = zlib.decompress(b"".join(body for kind, body in png_chunks(data) if kind == b"IDAT"))
    stride, previous, rows = width * 4, bytearray(width * 4), bytearray()
    for line in range(height):
        start = line * (stride + 1)
        method, row = raw[start], bytearray(raw[start + 1 : start + 1 + stride])
        for i in range(stride):
            left = row[i - 4] if i >= 4 else 0
            up, corner = previous[i], previous[i - 4] if i >= 4 else 0
            if method == 1:
                row[i] = (row[i] + left) & 255
            elif method == 2:
                row[i] = (row[i] + up) & 255
            elif method == 3:
                row[i] = (row[i] + (left + up) // 2) & 255
            elif method == 4:
                guess = left + up - corner
                nearest = min((left, up, corner), key=lambda v: abs(guess - v))
                row[i] = (row[i] + nearest) & 255
        if any(alpha != 255 for alpha in row[3::4]):
            raise ValueError("icon has transparent pixels; cannot remove the alpha channel")
        previous = row
        rgb = bytearray(width * 3)
        rgb[0::3], rgb[1::3], rgb[2::3] = row[0::4], row[1::4], row[2::4]
        rows += b"\x00" + rgb

    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return PNG_MAGIC + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(bytes(rows), 9)) + chunk(b"IEND", b"")


def ico(pngs: list[bytes]) -> bytes:
    """favicon.ico container holding PNG images."""
    offset = 6 + 16 * len(pngs)
    head, body = struct.pack("<HHH", 0, 1, len(pngs)), b""
    for data in pngs:
        width, height, _ = png_info(data)
        head += struct.pack("<BBBBHHII", width % 256, height % 256, 0, 0, 1, 32, len(data), offset + len(body))
        body += data
    return head + body


def platform_files(root: ET.Element, name: str, browser: str | None, tmp: Path) -> dict[str, bytes]:
    square = square_tile(root)
    foreground = inset(mono(root, WHITE), 66 / 108)
    # path -> (artwork, pixel size, strip alpha)
    jobs = {f"web/favicon-{size}.png": (root, size, False) for size in (16, 32, 48)}
    jobs["web/apple-touch-icon.png"] = (square, 180, True)
    jobs.update({f"web/icon-{size}.png": (root, size, False) for size in (192, 512)})
    jobs["web/icon-maskable-512.png"] = (inset_on_tile(square), 512, True)
    for density, scale in (("mdpi", 1), ("hdpi", 1.5), ("xhdpi", 2), ("xxhdpi", 3), ("xxxhdpi", 4)):
        jobs[f"android/mipmap-{density}/ic_launcher.png"] = (root, round(48 * scale), False)
        jobs[f"android/mipmap-{density}/ic_launcher_foreground.png"] = (foreground, round(108 * scale), False)
    jobs["android/play-store-512.png"] = (square, 512, True)
    jobs["ios/AppIcon-1024.png"] = (square, 1024, True)

    files: dict[str, bytes] = {}
    for path, (art, size, opaque) in jobs.items():
        source, target = tmp / "art.svg", tmp / "art.png"
        source.write_bytes(serialize(art))
        render_svg(source, target, size, size, browser)
        data = target.read_bytes()
        files[path] = remove_alpha(data) if opaque else data
    files["web/favicon.ico"] = ico([files[f"web/favicon-{size}.png"] for size in (16, 32, 48)])
    icons = [{"src": f"icon-{s}.png", "sizes": f"{s}x{s}", "type": "image/png"} for s in (192, 512)]
    icons.append({"src": "icon-maskable-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"})
    files["web/manifest.webmanifest"] = (json.dumps({"name": name, "icons": icons}, indent=2) + "\n").encode()
    return files


def inset_on_tile(square: ET.Element) -> ET.Element:
    """Full-bleed tile with the glyph kept inside the 80% maskable safe zone."""
    result = inset(square, 0.8)
    group = result[-1]
    tile = tile_of(square)
    for child in list(group):
        if local(child.tag) == "rect" and child.attrib == tile.attrib:
            group.remove(child)
            result.insert(0, child)
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("symbol", type=Path, help="approved symbol SVG (light)")
    parser.add_argument("--dark", type=Path, help="approved dark symbol SVG")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--name", default="App")
    parser.add_argument("--platforms", action="store_true", help="also render web, Android and iOS PNGs")
    parser.add_argument("--browser")
    args = parser.parse_args(argv)

    out = args.out.resolve()
    sources = [p for p in (args.symbol, args.dark) if p]
    try:
        for source in sources:
            if out == source.resolve().parent or source.resolve().parent in out.parents:
                raise ValueError("--out must not be inside the source directory")
            failures = [f for f in audit(source) if f["level"] == "FAIL"]
            if failures:
                raise ValueError(f"{source} fails the audit: {failures[0]['code']}: {failures[0]['message']}")
        if out.exists() and any(out.iterdir()) and not (out / "manifest.json").is_file():
            raise ValueError("--out is not empty and was not created by this tool")

        root = load_svg(args.symbol)[1]
        files = {
            "symbol-color.svg": args.symbol.read_bytes(),
            "symbol-mono-black.svg": serialize(mono(root, BLACK)),
            "symbol-mono-white.svg": serialize(mono(root, WHITE)),
        }
        if args.dark:
            files["symbol-dark.svg"] = args.dark.read_bytes()
        not_run = ""
        if args.platforms:
            try:
                with tempfile.TemporaryDirectory() as tmp:
                    files.update(platform_files(root, args.name, args.browser, Path(tmp)))
            except RendererUnavailable as error:
                not_run = str(error)

        for path, data in files.items():
            target = out / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        manifest = {
            "name": args.name,
            "sources": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sources},
            "outputs": {path: hashlib.sha256(data).hexdigest() for path, data in files.items()},
            "platform_png": "NOT RUN" if not_run else ("generated" if args.platforms else "not requested"),
        }
        (out / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    except (UnsafeSvg, ValueError, RuntimeError, OSError, subprocess.SubprocessError) as error:
        sys.stderr.write(f"ERROR: {error}\n")
        return 1
    sys.stdout.write(f"{len(files)} files and manifest.json in {out}\n")
    if not_run:
        sys.stderr.write(f"NOT RUN (PNG export): {not_run}\n")
        return NOT_RUN
    return 0


if __name__ == "__main__":
    sys.exit(main())
