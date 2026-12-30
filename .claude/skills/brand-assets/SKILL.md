---
name: brand-assets
description: "Logo and brand identity work: design, critique, redesign, wordmark, app icon, launcher icon, favicon, logo variants and lockups, SVG logo validation and export. Use when a task creates, judges, changes or exports brand artwork. Not for general UI, icon sets, design tokens, theming, charts or motion."
metadata:
  triggers: logo, logo design, logo critique, brand identity, wordmark, brand mark, app icon, launcher icon, favicon, logo variants, lockup, SVG logo audit
  related-skills: design-system, flutter-mobile, angular-spa, react-spa, accessibility-audit
  domain: frontend
  role: specialist
  scope: design
  output-format: document
  last-reviewed: "2026-12-30"
---

# Brand assets

## Iron Law

```
APPROVED ARTWORK IS NEVER REDRAWN, RECOLOURED OR OVERWRITTEN WITHOUT THE BRAND OWNER'S EXPLICIT AUTHORIZATION.
NO VISUAL CLAIM WITHOUT A RENDER YOU LOOKED AT.
```

## Authorities

Read, never copy, and never define a second palette: the project's `DESIGN.md` (colour roles, sizes, lockup, clear
space), its approved logo masters and any brand brief. If they are missing or disagree, say so and ask; do not invent
a brand. UI placement, tokens and accessible labels stay with `design-system`.

## Modes

| Request | Mode | Read | Writes production assets? |
|---|---|---|---|
| New mark for an approved need | Design | `design-process.md` | Only after selection and approval |
| Judge a mark | Critique | `design-process.md` | No |
| Refine or replace an identity | Redesign | `design-process.md` | Only with explicit authorization |
| Sizes or formats of an approved mark | Assets | `delivery.md` | Only the files the task names |
| Lockups, clear space, sub-brands, usage | System | `delivery.md` | No; DESIGN.md changes need approval |

Say which mode you are in. A request to "improve the logo" is Critique until a redesign is asked for. A project with
no brand work in scope loads none of this.

## Design and Redesign workflow

1. Brief: fill `templates/brief.md`. State assumptions instead of inventing facts.
2. Read the authorities; list category clichés.
3. Word map, mark types, then 8-12 one-sentence concepts.
4. Score with `templates/concept-evaluation.md`; keep the three strongest and most different.
5. Build three SVGs in one colour (`references/svg-and-optics.md`).
6. Audit, render, **look**, refine. Repeat at least once.
7. Concept sheet with a recommendation.
8. **CHECKPOINT: stop.** Show the sheet and wait for the owner's selection. A subagent reports the sheet and stops.
9. After approval: colour from DESIGN.md roles, lockups, then export.

Assets mode on an approved mark skips steps 1-8.

## Tools

Python 3 standard library only. From the repository root:

```bash
S=.claude/skills/brand-assets/scripts
python3 $S/svg_audit.py mark.svg [--expect-size 1024x1024] [--json]
python3 $S/sheets.py concept a.svg b.svg c.svg --names A B C --notes "..." "..." "..." --recommend 1 -o <dir>/concept.html
python3 $S/sheets.py preview light.svg --dark dark.svg -o <dir>/preview.html --png <dir>/preview.png
python3 $S/render_png.py mark.svg --size 512 --out-dir <dir>
python3 $S/export_variants.py light.svg --dark dark.svg --out <dir> [--platforms]
python3 -B -m unittest discover -s .claude/skills/brand-assets/tests
```

- Audit exit 1 means a FAIL to fix. WARN is a judgement: fix it or say why it stays.
- Exit 3 means **NOT RUN**: no renderer. Never call visual validation passed.
- Open every PNG with Read before describing it. Sheet contexts are mock-ups, not evidence from the application.
- Work in the scratchpad or a folder the task names; concepts never go into application folders.

## Red flags - stop and fix

- Generic clichés (Wi-Fi arcs, leaves, bolts, circuit nodes, shields, upward arrows) used by default.
- Status colours in a mark; gradients or shadows rescuing a weak form; detail under 1/48 of the canvas.
- Live `<text>` or raster data in a master; changing paths only to silence a warning.
- "Looks good" without a render; "original" or "cleared" without the owner's legal search.

## References

| File | Read when |
|---|---|
| `references/design-process.md` | Design, Redesign, Critique |
| `references/svg-and-optics.md` | Drawing or reviewing SVG |
| `references/delivery.md` | Export, platform adapters, governance |
| `NOTICE.md` | Upstream attribution |
