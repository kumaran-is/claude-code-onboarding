#!/usr/bin/env python3
"""Render SVG (or a local HTML sheet) to PNG with tools already on the machine.

Order: --browser PATH, a Playwright-downloaded headless shell, an installed Chrome or
Chromium, then macOS `sips` (SVG only). Nothing is installed or downloaded.

Exit codes: 0 rendered, 1 bad input or renderer failure, 3 NOT RUN (no renderer).
"""

from __future__ import annotations

import argparse
import base64
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from svg_audit import SVG_NS, UnsafeSvg, load_svg, view_box  # noqa: E402

NOT_RUN = 3
MAX_SIDE = 4096
CSP = (
    b'<!doctype html><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" '
    b"content=\"default-src 'none'; img-src data:; style-src 'unsafe-inline'\">"
)


class RendererUnavailable(RuntimeError):
    """No installed tool can render; visual validation is NOT RUN."""


def find_browser() -> str | None:
    caches = [Path.home() / "Library/Caches/ms-playwright", Path.home() / ".cache/ms-playwright"]
    shells = [
        found
        for cache in caches
        for found in cache.glob("chromium_headless_shell-*/*/*headless*shell")
        if found.is_file()
    ]
    if shells:
        return str(max(shells, key=lambda p: int(re.search(r"headless_shell-(\d+)", str(p)).group(1))))
    mac = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
    if mac.is_file():
        return str(mac)
    # google-chrome first: Ubuntu 24.04 lets the packaged build start its sandbox, not an unpacked chromium.
    return next(filter(None, map(shutil.which, ("google-chrome", "chromium", "chromium-browser"))), None)


def find_renderer(browser: str | None = None) -> tuple[str, str]:
    """Return (kind, executable); kind is 'browser' or 'sips'."""
    if browser:
        if not Path(browser).is_file():
            raise RendererUnavailable(f"--browser {browser} does not exist")
        return "browser", browser
    found = find_browser()
    if found:
        return "browser", found
    sips = shutil.which("sips")
    if sips:
        return "sips", sips
    raise RendererUnavailable("no headless Chromium, Chrome or macOS sips found; rendering is NOT RUN")


def screenshot(browser: str, page: Path, out: Path, width: int, height: int) -> None:
    out = out.resolve()
    out.unlink(missing_ok=True)
    with tempfile.TemporaryDirectory() as profile:
        # The page may be an untrusted .html file: its copy runs no script and loads only inline data.
        guarded = Path(profile) / "guarded.html"
        guarded.write_bytes(CSP + page.read_bytes())
        command = [
            browser,
            "--headless",
            "--disable-gpu",
            "--hide-scrollbars",
            "--force-device-scale-factor=1",
            "--default-background-color=00000000",
            # The resolver rule alone lets IP literals through, so everything, loopback included,
            # goes to a proxy that is not there.
            "--host-resolver-rules=MAP * ~NOTFOUND",
            "--proxy-server=http://127.0.0.1:9",
            "--proxy-bypass-list=<-loopback>",
            f"--user-data-dir={profile}",
            f"--window-size={width},{height}",
            f"--screenshot={out}",
            guarded.resolve().as_uri(),
        ]
        result = subprocess.run(command, capture_output=True, text=True, timeout=90, check=False)
    if result.returncode or not out.is_file():
        raise RuntimeError(f"renderer failed ({result.returncode}): {result.stderr.strip()[-400:]}")


def data_uri(svg_bytes: bytes) -> str:
    # An <img> context runs no script and loads no external resource.
    return "data:image/svg+xml;base64," + base64.b64encode(svg_bytes).decode("ascii")


def render_svg(svg: Path, out: Path, width: int, height: int | None = None, browser: str | None = None) -> str:
    """Render one SVG at exact pixel size; return the renderer kind used."""
    _, root = load_svg(svg)
    box = view_box(root)
    if height is None:
        height = round(width * box[3] / box[2]) if box else width
    if not (0 < width <= MAX_SIDE and 0 < height <= MAX_SIDE):
        raise ValueError(f"size {width}x{height} is outside 1..{MAX_SIDE}")
    kind, tool = find_renderer(browser)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        if kind == "browser":
            page = Path(tmp) / "page.html"
            page.write_text(
                '<!doctype html><body style="margin:0;background:transparent">'
                f'<img style="display:block" width="{width}" height="{height}" src="{data_uri(svg.read_bytes())}">',
                encoding="utf-8",
            )
            screenshot(tool, page, out, width, height)
        else:
            # sips rasterises at the intrinsic size, so set it on a temporary copy.
            root.set("width", str(width))
            root.set("height", str(height))
            ET.register_namespace("", SVG_NS)
            sized = Path(tmp) / "sized.svg"
            sized.write_bytes(ET.tostring(root))
            subprocess.run(
                [tool, "-s", "format", "png", str(sized), "--out", str(out)],
                capture_output=True,
                timeout=90,
                check=True,
            )
    return kind


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("files", nargs="*", type=Path, help="SVG files, or one .html sheet")
    parser.add_argument("--out-dir", type=Path, default=Path("."))
    parser.add_argument("--size", type=int, default=512, help="width in pixels")
    parser.add_argument("--height", type=int, help="height in pixels (default follows the viewBox)")
    parser.add_argument("--browser", help="path to a Chromium-based executable")
    parser.add_argument("--which", action="store_true", help="print the renderer and exit")
    args = parser.parse_args(argv)
    try:
        if args.which:
            sys.stdout.write(" ".join(find_renderer(args.browser)) + "\n")
            return 0
        args.out_dir.mkdir(parents=True, exist_ok=True)
        for source in args.files:
            out = args.out_dir / f"{source.stem}-{args.size}.png"
            if source.suffix.lower() == ".html":
                kind, tool = find_renderer(args.browser)
                if kind != "browser":
                    raise RendererUnavailable("HTML sheets need a Chromium-based browser; rendering is NOT RUN")
                screenshot(tool, source, out, args.size, args.height or args.size)
            else:
                kind = render_svg(source, out, args.size, args.height, args.browser)
            sys.stdout.write(f"{out} ({kind})\n")
    except RendererUnavailable as error:
        sys.stderr.write(f"NOT RUN: {error}\n")
        return NOT_RUN
    except (UnsafeSvg, RuntimeError, ValueError, OSError, subprocess.SubprocessError) as error:
        sys.stderr.write(f"ERROR: {error}\n")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
