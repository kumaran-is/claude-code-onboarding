# Delivery and governance

Platform sizes change. Check the current Apple, Android and web specifications before replacing a production icon;
the script's sizes are a starting set, not a certification.

## Export

`export_variants.py <light> --dark <dark> --out <new dir> --platforms` writes colour, black, white and dark SVGs,
web favicons and manifest, Android launcher and adaptive foreground layers, iOS 1024 px without alpha, and
`manifest.json` (source and output SHA-256).

- Mono and foreground files drop the full-canvas tile; geometry is untouched.
- iOS, Play Store, touch and maskable icons square the tile corners so the platform masks it.
- The foreground places the canvas in the 66 of 108 dp safe zone. Compare under a mask before changing a shipped one.
- PNGs are reproducible on one machine and renderer. Review them after a renderer change.
- Wordmarks and lockups are not exported while they contain live text.

Never copy output over application assets unless the task asks for that file.

## Adapters (only for platforms the project ships)

- **Flutter:** one branded widget or asset entry point, not logo code across screens; take sizes from the project's
  DESIGN.md. Use `flutter_svg`, `flutter_launcher_icons` or `flutter_native_splash` only if already in `pubspec.yaml`
  or separately approved. Verify with goldens and Maestro on a device (`flutter-mobile`).
- **Angular / React:** ship static SVG files with reserved dimensions through `<img>` or inline template markup, in
  the existing assets folder. A linked mark has an accessible name; a mark beside its name is decorative. Never bypass
  framework sanitization or `innerHTML` an SVG string. Verify with Playwright in both themes (`browser-testing`).
- **Hardware and print:** use the one-colour mark. Ask for real dimensions, process and minimum line width.

## Governance

- Record where the approved masters live. Generated files trace to them through `manifest.json`; regenerate instead
  of hand-editing copies.
- Concepts stay experimental, outside production paths, until the brand owner selects them.
- Record who approved a change and when before any master changes.
- No third-party marks, logo libraries or unlicensed fonts in the repository. No trademark clearance is implied.
