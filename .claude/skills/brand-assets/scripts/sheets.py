#!/usr/bin/env python3
"""Concept comparison and preview sheets as self-contained HTML.

  sheets.py concept a.svg b.svg c.svg --names A B C --notes "..." "..." "..." --recommend 1 -o c.html
  sheets.py preview symbol.svg --dark symbol-dark.svg -o preview.html

Canvas colours come from the front matter of the project's DESIGN.md (--design, default ./DESIGN.md). Without
one, neutral placeholder greys are used and the sheet says so; no brand palette is kept here.
Contexts are mock-ups, not application screenshots. --png also screenshots the sheet.
Exit codes: 0 written, 1 error, 3 --png NOT RUN.
"""

from __future__ import annotations

import argparse
import html
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from export_variants import BLACK, WHITE, mono, serialize, tile_of  # noqa: E402
from render_png import NOT_RUN, RendererUnavailable, data_uri, find_renderer, screenshot  # noqa: E402
from svg_audit import UnsafeSvg, load_svg  # noqa: E402

DESIGN = Path("DESIGN.md")
PLACEHOLDER = {
    "light": {"neutral": "#F4F4F5", "surface": "#FFFFFF", "on-surface": "#18181B", "muted": "#52525B", "divider": "#D4D4D8"},
    "dark": {"neutral": "#18181B", "surface": "#27272A", "on-surface": "#F4F4F5", "muted": "#A1A1AA", "divider": "#3F3F46"},
}
LADDER = (16, 24, 32, 64, 128, 256)
WIDTH = 1200


def tokens(design: Path = DESIGN) -> dict[str, dict[str, str]]:
    """{'light': {...}, 'dark': {...}} hex colours from the DESIGN.md front matter; placeholders without the file."""
    if not design.is_file():
        return PLACEHOLDER
    result: dict[str, dict[str, str]] = {"light": {}, "dark": {}}
    mode = None
    for line in design.read_text(encoding="utf-8").split("\n---", 1)[0].splitlines():
        if not line.startswith(" "):
            mode = {"colors:": "light", "colors-dark:": "dark"}.get(line.strip())
            continue
        match = re.match(r"  ([\w-]+): '(#[0-9A-Fa-f]{6})'", line)
        if mode and match:
            result[mode][match.group(1)] = match.group(2)
    missing = [k for k in ("neutral", "surface", "on-surface", "muted", "divider") if k not in result["light"] or k not in result["dark"]]
    if missing:
        raise ValueError(f"{design} lacks colour tokens: {', '.join(missing)}")
    return result


def image(svg: bytes, size: int, label: str = "") -> str:
    return f'<img src="{data_uri(svg)}" height="{size}" alt="{html.escape(label)}">'


def panel(colors: dict[str, str], title: str, body: str) -> str:
    return (
        f'<div class="panel" style="background:{colors["neutral"]};color:{colors["on-surface"]};'
        f'border-color:{colors["divider"]}"><small style="color:{colors["muted"]}">{title}</small>'
        f'<div class="row">{body}</div></div>'
    )


def bar(colors: dict[str, str], svg: bytes, size: int, text: str) -> str:
    return (
        f'<span class="bar" style="background:{colors["surface"]};border-color:{colors["divider"]}">'
        f"{image(svg, size)}<b>{text}</b></span>"
    )


def section(light: Path, dark: Path | None, palette: dict, heading: str, note: str, ladder=LADDER) -> str:
    root = load_svg(light)[1]
    color = light.read_bytes()
    day, evening = palette["light"], palette["dark"]
    black, white = serialize(mono(root, BLACK)), serialize(mono(root, WHITE))
    if dark:
        night, night_title = dark.read_bytes(), "Actual sizes (dark)"
    elif tile_of(root) is None:
        night, night_title = white, "Actual sizes (dark) - white, no dark variant supplied"
    else:
        night, night_title = color, "Actual sizes (dark) - same artwork, no dark variant supplied"
    sizes = "".join(f"<figure>{image(color, s)}<figcaption>{s}px</figcaption></figure>" for s in ladder)
    contexts = (
        bar(day, color, 22, "App bar 22dp")
        + bar(day, color, 32, "Web header 32px")
        + bar(day, color, 16, "Browser tab 16px")
        + f'<figure class="clip" style="border-radius:50%">{image(color, 72)}</figure>'
        + f'<figure class="clip" style="border-radius:22%">{image(color, 72)}</figure>'
    )
    return (
        f"<section><h2>{html.escape(heading)}</h2><p>{html.escape(note)}</p>"
        + panel(day, "Primary and actual sizes (light)", image(color, 160, heading) + sizes)
        + panel(evening, night_title, "".join(image(night, s) for s in (160, 64, 32, 16)))
        + panel(day, "One colour: black (engraving, print)", image(black, 96) + image(black, 32) + image(black, 16))
        + panel(evening, "Reversed: white", image(white, 96) + image(white, 32) + image(white, 16))
        + panel(day, "Mock contexts: Flutter app bar, Angular header, favicon, icon masks", contexts)
        + "</section>"
    )


def page(title: str, sections: list[str], footer: str) -> str:
    return (
        '<!doctype html><meta charset="utf-8">'
        f"<title>{html.escape(title)}</title><style>"
        f"body{{margin:0;padding:24px;width:{WIDTH - 48}px;font:14px system-ui;background:#fff;color:#111}}"
        ".columns{display:flex;gap:16px;align-items:flex-start}section{flex:1;min-width:0}"
        ".panel{border:1px solid;border-radius:12px;padding:10px;margin:8px 0}"
        ".row{display:flex;flex-wrap:wrap;gap:14px;align-items:center;margin-top:8px}"
        "figure{margin:0;text-align:center}figcaption{font-size:10px}.clip{overflow:hidden;width:72px;height:72px}"
        ".bar{display:flex;gap:8px;align-items:center;padding:8px 12px;border:1px solid;border-radius:10px}"
        f'</style><h1>{html.escape(title)}</h1><div class="columns">{"".join(sections)}</div>'
        f"<p>{html.escape(footer)}</p>"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("kind", choices=("concept", "preview"))
    parser.add_argument("files", nargs="+", type=Path)
    parser.add_argument("--dark", type=Path, help="dark artwork (preview only)")
    parser.add_argument("--names", nargs="+")
    parser.add_argument("--notes", nargs="+")
    parser.add_argument("--recommend", type=int, help="1-based recommended concept")
    parser.add_argument("-o", "--out", type=Path, required=True)
    parser.add_argument("--png", type=Path, help="also screenshot the sheet to this file")
    parser.add_argument("--height", type=int, default=1500, help="screenshot height")
    parser.add_argument("--browser")
    args = parser.parse_args(argv)
    try:
        palette = tokens()
        concept = args.kind == "concept"
        names = args.names or [p.stem for p in args.files]
        notes = args.notes or [""] * len(args.files)
        if len(names) != len(args.files) or len(notes) != len(args.files):
            raise ValueError("--names and --notes need one value per file")
        sections = [
            section(
                path,
                None if concept else args.dark,
                palette,
                name + ("  (recommended)" if args.recommend == index else ""),
                note,
                (16, 32, 64) if concept else LADDER,
            )
            for index, (path, name, note) in enumerate(zip(args.files, names, notes), 1)
        ]
        footer = (
            "CHECKPOINT: pick a direction. No colour identity or asset kit is produced before approval. "
            "Not a trademark clearance."
            if concept
            else "Mock-ups for review only; not application, device or print verification."
        )
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(page(f"Logo {args.kind} sheet", sections, footer), encoding="utf-8")
        sys.stdout.write(f"{args.out}\n")
        if args.png:
            kind, tool = find_renderer(args.browser)
            if kind != "browser":
                raise RendererUnavailable("sheets need a Chromium-based browser")
            args.png.parent.mkdir(parents=True, exist_ok=True)
            screenshot(tool, args.out, args.png, WIDTH, args.height)
            sys.stdout.write(f"{args.png}\n")
    except RendererUnavailable as error:
        sys.stderr.write(f"NOT RUN: {error}\n")
        return NOT_RUN
    except (UnsafeSvg, ValueError, RuntimeError, OSError) as error:
        sys.stderr.write(f"ERROR: {error}\n")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
