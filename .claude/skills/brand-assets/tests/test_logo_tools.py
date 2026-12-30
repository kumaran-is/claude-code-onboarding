"""Standard-library tests: python3 -m unittest discover -s .claude/skills/brand-assets/tests"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import socket
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
SKILL = Path(__file__).resolve().parents[1]
FIXTURES = SKILL / "tests" / "fixtures"
LOGOS = FIXTURES
sys.path.insert(0, str(SKILL / "scripts"))

import export_variants  # noqa: E402
import render_png  # noqa: E402
import sheets  # noqa: E402
from svg_audit import audit, main as audit_main  # noqa: E402

LIGHT, DARK = FIXTURES / "symbol-light.svg", FIXTURES / "symbol-dark.svg"


def run(main, *args) -> int:
    errors = io.StringIO()
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(errors):
        code = main([str(a) for a in args])
    if code and "renderer failed" in errors.getvalue():
        sys.__stderr__.write(errors.getvalue())  # otherwise a CI failure shows only the exit code
    return code


def codes(name: str, level: str = "FAIL", **kwargs) -> set[str]:
    return {f["code"] for f in audit(FIXTURES / name, **kwargs) if f["level"] == level}


def has_browser() -> bool:
    return render_png.find_browser() is not None


class AuditTest(unittest.TestCase):
    def test_valid_fixture_has_no_findings(self):
        self.assertEqual(audit(FIXTURES / "valid.svg", (256, 256)), [])
        self.assertEqual(run(audit_main, FIXTURES / "valid.svg"), 0)

    def test_each_invalid_fixture_fails_with_its_code(self):
        expected = {
            "invalid-structure.svg": "unreadable-or-unsafe",
            "entity.svg": "unreadable-or-unsafe",
            "missing-viewbox.svg": "missing-viewbox",
            "bad-viewbox.svg": "bad-viewbox",
            "embedded-raster.svg": "embedded-raster",
            "live-text.svg": "live-text",
            "script.svg": "executable-content",
            "event-handler.svg": "executable-content",
            "external-href.svg": "external-reference",
            "external-css.svg": "external-reference",
            "broken-reference.svg": "broken-reference",
        }
        for name, code in expected.items():
            with self.subTest(name):
                self.assertIn(code, codes(name))
                self.assertEqual(run(audit_main, FIXTURES / name), 1)

    def test_case_namespace_and_nested_css_tricks_fail(self):
        bodies = ('<SCRIPT>alert(1)</SCRIPT>', '<use xmlns:x="urn:x" x:href="https://example.invalid/a.svg"/>',
                  '<style><g/>@import "https://example.invalid/a.css";</style>',
                  '<rect style="background:image-set(\'https://example.invalid/a.png\' 1x)"/>',
                  '<rect cursor="url(https://example.invalid/c.cur), auto"/>')
        with tempfile.TemporaryDirectory() as tmp:
            for body in bodies:
                with self.subTest(body):
                    path = Path(tmp, "x.svg")
                    path.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10">{body}</svg>')
                    self.assertTrue([f for f in audit(path) if f["level"] == "FAIL"])

    def test_complexity_and_tiny_detail_warn_without_failing(self):
        with tempfile.TemporaryDirectory() as tmp:
            points = "".join(f"L{i % 200 + 10} {(i * 7) % 200 + 10}" for i in range(450))
            busy = Path(tmp, "complex.svg")
            busy.write_text(
                f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256"><title>t</title><path d="M0 0{points}Z"/></svg>'
            )
            for path, code in ((busy, "complex"), (FIXTURES / "tiny-detail.svg", "tiny-detail")):
                with self.subTest(code):
                    findings = audit(path)
                    self.assertIn(code, {f["code"] for f in findings if f["level"] == "WARN"})
                    self.assertEqual([f for f in findings if f["level"] == "FAIL"], [])
                    self.assertEqual(run(audit_main, path), 0)

    def test_wrong_platform_dimensions_fail(self):
        self.assertIn("wrong-dimensions", codes("valid.svg", expect_size=(1024, 1024)))

    def test_oversized_and_non_utf8_input_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            big, wide = Path(tmp, "big.svg"), Path(tmp, "wide.svg")
            big.write_bytes(b" " * 1_000_001)
            wide.write_bytes('<svg xmlns="http://www.w3.org/2000/svg"/>'.encode("utf-16"))
            for path in (big, wide):
                self.assertEqual({f["code"] for f in audit(path)}, {"unreadable-or-unsafe"})

    def test_sample_symbols_pass_and_live_text_fails(self):
        for path in (LIGHT, DARK):
            self.assertEqual([f for f in audit(path) if f["level"] == "FAIL"], [])
        wordmark = audit(FIXTURES / "live-text.svg")
        self.assertEqual({f["code"] for f in wordmark if f["level"] == "FAIL"}, {"live-text"})


class ExportTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def hashes(self, out: Path) -> dict[str, str]:
        return {str(p.relative_to(out)): hashlib.sha256(p.read_bytes()).hexdigest() for p in out.rglob("*") if p.is_file()}

    def test_svg_export_is_deterministic_and_keeps_masters(self):
        before = self.hashes(LOGOS)
        for name in ("a", "b"):
            self.assertEqual(run(export_variants.main, LIGHT, "--dark", DARK, "--out", self.dir / name), 0)
        self.assertEqual(self.hashes(self.dir / "a"), self.hashes(self.dir / "b"))
        self.assertEqual((self.dir / "a/symbol-color.svg").read_bytes(), LIGHT.read_bytes())
        self.assertEqual(self.hashes(LOGOS), before)

    def test_mono_keeps_geometry_and_drops_tile(self):
        run(export_variants.main, LIGHT, "--out", self.dir / "out")
        black = (self.dir / "out/symbol-mono-black.svg").read_text()
        self.assertIn("M22 30H40L50 52L60 30H78L58 72H42Z", black)
        self.assertNotIn('rx="30"', black)
        self.assertNotIn("#FFFFFF", black)
        self.assertEqual([f for f in audit(self.dir / "out/symbol-mono-black.svg") if f["level"] == "FAIL"], [])

    def test_mono_repaints_style_class_rules(self):
        source = self.dir / "css.svg"
        source.write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><style>'
            ".a{fill:#ff0000;/*x*/ stroke : #00ff00 !important}.b{/*y*/fill:#123456}.c{fill:none}"
            '</style><path class="a b c" d="M1 1H9V9Z"/></svg>'
        )
        css = export_variants.serialize(export_variants.mono(export_variants.load_svg(source)[1], "#000000")).decode()
        for colour in ("#ff0000", "#00ff00", "#123456"):
            self.assertNotIn(colour, css)
        self.assertIn(".c{fill:none}", css)

    @unittest.skipUnless(has_browser(), "NOT RUN: no Chromium-based browser installed")
    def test_html_input_runs_no_script_and_reaches_no_address(self):
        listener = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(listener.close)
        port = listener.getsockname()[1]
        shots = []
        for name, script in (("plain", ""), ("scripted", "<script>document.body.style.background='red'</script>")):
            page = self.dir / f"{name}.html"
            page.write_text(f'<body style="background:#00f">{script}<img alt="" src="http://127.0.0.1:{port}/x">')
            self.assertEqual(run(render_png.main, page, "--out-dir", self.dir, "--size", "64"), 0)
            shots.append((self.dir / f"{name}-64.png").read_bytes())
        self.assertEqual(shots[0], shots[1])
        listener.settimeout(0.5)
        with self.assertRaises(TimeoutError):  # nothing ever connected
            listener.accept()

    def test_refuses_source_directory_unsafe_source_and_foreign_folder(self):
        self.assertEqual(run(export_variants.main, LIGHT, "--out", LOGOS / "out"), 1)
        self.assertFalse((LOGOS / "out").exists())
        self.assertEqual(run(export_variants.main, FIXTURES / "script.svg", "--out", self.dir / "x"), 1)
        (self.dir / "keep.txt").write_text("mine")
        self.assertEqual(run(export_variants.main, LIGHT, "--out", self.dir), 1)

    def test_missing_renderer_is_not_run(self):
        missing = render_png.RendererUnavailable("none")
        with mock.patch.object(render_png, "find_renderer", side_effect=missing):
            status = run(export_variants.main, LIGHT, "--out", self.dir / "o", "--platforms")
            self.assertEqual(status, render_png.NOT_RUN)
            self.assertEqual(run(render_png.main, LIGHT, "--out-dir", self.dir), render_png.NOT_RUN)
        manifest = json.loads((self.dir / "o/manifest.json").read_text())
        self.assertEqual(manifest["platform_png"], "NOT RUN")

    @unittest.skipUnless(has_browser(), "NOT RUN: no Chromium-based browser installed")
    def test_platform_export_sizes_alpha_and_determinism(self):
        for name in ("a", "b"):
            self.assertEqual(run(export_variants.main, LIGHT, "--out", self.dir / name, "--platforms"), 0)
        out = self.dir / "a"
        self.assertEqual(self.hashes(out), self.hashes(self.dir / "b"))
        expected = {
            "ios/AppIcon-1024.png": (1024, 1024, 2),
            "android/mipmap-xxxhdpi/ic_launcher_foreground.png": (432, 432, 6),
            "android/mipmap-mdpi/ic_launcher.png": (48, 48, 6),
            "web/apple-touch-icon.png": (180, 180, 2),
            "web/favicon-16.png": (16, 16, 6),
        }
        for path, info in expected.items():
            self.assertEqual(export_variants.png_info((out / path).read_bytes()), info, path)
        self.assertEqual((out / "web/favicon.ico").read_bytes()[:6], b"\x00\x00\x01\x00\x03\x00")


class SheetTest(unittest.TestCase):
    def test_tokens_come_from_design_md_or_are_placeholders(self):
        with tempfile.TemporaryDirectory() as tmp:
            design = Path(tmp, "DESIGN.md")
            self.assertEqual(sheets.tokens(design), sheets.PLACEHOLDER)
            names = ("neutral", "surface", "on-surface", "muted", "divider")
            block = "".join(f"  {name}: '#123456'\n" for name in names)
            design.write_text(f"---\ncolors:\n{block}colors-dark:\n{block}---\n")
            self.assertEqual(sheets.tokens(design)["dark"]["muted"], "#123456")
            design.write_text("---\ncolors:\n  neutral: '#123456'\n---\n")
            with self.assertRaises(ValueError):
                sheets.tokens(design)

    def test_concept_sheet_has_sizes_checkpoint_and_escapes_notes(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp, "c.html")
            self.assertEqual(run(sheets.main, "concept", LIGHT, "--notes", "<script>x</script>", "-o", out), 0)
            text = out.read_text()
        for expected in ("16px", "32px", "64px", "CHECKPOINT", "&lt;script&gt;"):
            self.assertIn(expected, text)
        self.assertNotIn("<script>", text)


if __name__ == "__main__":
    unittest.main()
