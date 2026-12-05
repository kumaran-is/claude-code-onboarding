# DESIGN.md Governance

A project's `DESIGN.md` is the canonical, human-readable design contract for every UI target it ships (phone, tablet, web; light and dark). The toolkit never ships brand values: it ships the procedure for finding, reading, applying and checking the project's own. Universal rules (accessibility, truthful state, engineering quality) come from the toolkit and cannot be waived by a design preference; identity (palette, type, density, illustration, motion personality, approved components) comes from DESIGN.md.

## 1. Discovery (every UI task, before writing code)

1. Look for `DESIGN.md` at the repository root, then `docs/DESIGN.md`, then `design/DESIGN.md`. The first hit is canonical. Copies inside `.worktrees/`, `worktrees/`, `node_modules/` or a package folder are not authoritative; a second copy is a drift finding, never a second source.
2. `python3 .claude/scripts/check-design-system.py --root .` prints the canonical path (or that it is missing) before its findings.
3. Read ONLY the sections the task touches (`grep -n '^#' DESIGN.md`); never load the whole file "just in case". Follow links from those sections to supplementary standards only for the parts you change.
4. Inspect the token code that implements the sections you read (§2) and the shared components that already solve the job. Reuse before creating.
5. Apply, then validate: run the gate, the project's contrast/golden tests if present, and the async transition tests for any data screen.

## 2. Precedence (one ordered list)

| Rank | Source | Role |
|---|---|---|
| 1 | Legal, security, platform accessibility and user-safety requirements | Never waived by a design decision or an exception |
| 2 | Token code that renders (Flutter `ThemeData` + `ThemeExtension`s; web CSS variables in the Tailwind `@theme` / daisyUI theme / shadcn `:root` + `.dark` block) | The values that actually render. Implements DESIGN.md |
| 3 | DESIGN.md token front matter | Generated from rank 2 or checked against it in CI, in the direction the project declares (§4 `Authority and platforms`); never hand-edited to disagree |
| 4 | DESIGN.md prose (rules, recipes, component contracts, screen decisions) | Usage rules and intent |
| 5 | Supplementary standards DESIGN.md links | Detail for one domain; never override DESIGN.md |
| 6 | Wireframes, mocks, acceptance criteria | Own WHAT the screen shows; DESIGN.md owns HOW. Map a mock's raw value to the closest token |
| 7 | Toolkit defaults (`ui-standards-tokens`, scaffolds) | Only when the project has no authority for that value; report as "toolkit default, not project-approved" |

Disagreement between ranks 2–5 is a **drift finding**: report both citations and stop for that value. Never resolve it silently in either direction, and never "fix" DESIGN.md to match code (or code to match DESIGN.md) without the human's decision. A project MAY declare the generation direction (token code → DESIGN.md, or DESIGN.md → export → token code); an undeclared direction means "stop and ask".

## 3. Missing, incomplete or older-format DESIGN.md

| Situation | Behaviour |
|---|---|
| Existing project, no DESIGN.md | Flag it once ("no canonical DESIGN.md: following existing token code; toolkit defaults are unapproved"). Do not block. Follow existing tokens and components; invent no palette, type scale or spacing scale |
| New project from a `/scaffold-*` command | The scaffold writes the §5 template with every value marked `status: toolkit-default`. It never overwrites an existing DESIGN.md |
| Existing DESIGN.md in an older structure (`## Tokens`, `## Icons`, `## States`, `## Refresh`, `## Screens`, `## Gap policy` at top level) | Fully supported: the gate and the route-parity script keep reading those headings. Never rewrite the file. If the human wants the canonical structure, propose the heading moves in §7 as a diff for approval |
| The task needs a value DESIGN.md does not define (gap) | Reuse the closest documented rule or token; if none fits, STOP and ask; propose the DESIGN.md addition first, code second |
| Non-UI work | Not applicable: never block backend, data or infra work on DESIGN.md |

Never invent brand values (colours, fonts, logos, product names, illustrations). A missing value is a question, not a creative opportunity.

## 4. What DESIGN.md governs

Each domain gets one invariant sentence in DESIGN.md; detail lives in the linked standard or the toolkit reference. Rules, hooks and messages name tokens by reference and never restate values. Minimum decisions to record: brand personality and voice · platforms and minimum devices · colour roles (light/dark pairs; brand identity separated from accessible action colours) · typography (licence, delivery, fallbacks, semantic scale, numeric formatting) · spacing, density, shape and breakpoints · icon provider and registry · component tiers, owners and variants · async/cache/refresh policy per screen · motion tokens and engine rule · accessibility bar · high-risk action safeguards · quality budgets, tests and exceptions with owners. **Hybrid stacks** (for example Angular daisyUI plus Spartan, or Flutter plus a web client): DESIGN.md names ONE owning library per interaction pattern (dialog, select, tooltip, toast, table); two libraries serving the same pattern, or a custom copy of an owned pattern, is a drift finding.

## 5. Template for a new project (Google Labs DESIGN.md-compatible)

Front matter uses only the official keys (`version: alpha`, `name`, `description`, `colors`, `typography`, `rounded`, `spacing`, `components`, optional `omitted`; no `motion:` key: `designmd` 0.4.0 reports `token-like-ignored` for it, so motion durations and easing live in the `## Motion & Micro-interaction` prose); quote colours and `{token.refs}`; each top-level key appears once. Body headings are the ten canonical `##` sections in this order (a section may be omitted only through `omitted:`); everything else the toolkit needs is a `###` subsection, never a competing `##`. Scaffolds fill front matter and tables from the generated token files (rank 2), never from memory, and mark each value `status: toolkit-default` until approved.

```markdown
---
version: alpha
name: <app name>
description: "<one line, quoted: an unquoted `: ` makes the front matter unparseable>"
colors: {}          # generated from the token code; roles light/dark, status: toolkit-default
typography: {}
rounded: {}
spacing: {}
components: {}
---

# DESIGN.md — <app name>

## Overview
Audience, primary tasks, personality, voice.
### Authority and platforms
Owner · version · platforms (Flutter / Angular / React) · token generation direction (`code → DESIGN.md` | `DESIGN.md → export → code`) · applicability: dark mode, offline, personalization, haptics — each `supported` or `not applicable: <reason>`.

## Colors
Roles, pairs, brand identity vs action colours, status colours with their non-colour cue.
## Typography
Families, licence/delivery, fallbacks, roles, numeric/tabular rules, minimum sizes.
## Layout
Grid, density modes, breakpoints, safe areas, reading widths.
### Screens
| id | route | purpose |  (route parity gate; legacy top-level `## Screens` is still read)
## Elevation & Depth
## Shapes
## Motion & Micro-interaction
Native/CSS by default; name any animation runtime here before adding its package; reduced motion collapses durations.
## Voice & Content Strategy
Tone, terminology, capitalisation, error/empty/status copy.
### Localization
Locales, RTL, text expansion, formats.
## Components
Shared library path, tiers (line-1 `// Tier:`), owners per interaction pattern (one owner each), variants and states.
### Icons
One family via one wrapper; sizes; decorative icons hidden.
### States
The async-state contract (`interaction-contracts.md` §6b); per-screen deviations.
### Refresh decisions
| Screen | Source | Strategy | Accessible equivalent |
## Do's and Don'ts
### Accessibility bar
WCAG 2.2 AA; contrast 4.5:1 text, 3:1 large text and UI; targets ≥ 24 CSS px floor, 44 px web / 48 dp Flutter house; 200% text; reduced motion.
### Gap policy
No token fits → stop and propose a DESIGN.md change first.
### Exceptions
Register (§6).
### Change log
```

## 6. Exceptions register (owner, scope, approval, expiry)

A line-level literal keeps the existing marker (`ignore-design: <reason of 12+ characters>` on the hit line or the line above). A structural or recurring exception (a component library owner, a vendor widget, a deferred state, a gate rule disabled for a path; never a contrast, focus, target-size or other WCAG requirement) goes in `### Exceptions`:

| ID | Requirement | Scope (files/screens) | Rationale and risk | Owner | Approved by | Expires / review |
|---|---|---|---|---|---|---|

A marker may cite its row (`ignore-design: EX-3 vendor chrome`). Rules: narrow scope beats weakening the rule; an exception can never waive a legal, security, safety or WCAG requirement, and a lint warning waiver is not a WCAG waiver; five or more markers in one file mean the design system needs extending; expired rows are removed or re-approved at review. `DS-EXCEPTION` (`check-design-system.py`) checks unique ids, owner, approver, an ISO expiry that is not in the past, that no row waives a legal, security, safety or accessibility requirement, and that every `ignore-design: EX-n` cites an existing row.

## 7. Upgrading an existing DESIGN.md (propose, never rewrite)

1. Read the file; list which canonical sections exist, which top-level headings are non-canonical, and which front-matter keys are unknown.
2. Print a proposed diff only: move `## Tokens` content into front matter plus `## Colors/Typography/Layout/Shapes`; `## Icons`, `## States`, `## Refresh` → `### Icons`, `### States`, `### Refresh decisions` under Components; `## Screens` → `### Screens` under Layout; `## Accessibility`, `## Gap policy` → `###` under Do's and Don'ts. Keep every project-specific value and sentence; add nothing invented.
3. Apply only after the human approves; run the validators in §8; compare against the previous file.
4. Idempotent: running the proposal on an already-canonical file yields an empty diff. Never touch a project's tokens in this step.

## 8. Validation (version-pinned CLI, never a silent pass)

- Tool: `@google/design.md` (alpha format; the lint/diff/export commands were verified against its 0.4.0 documentation: `lint`, `diff OLD NEW`, `export --format css-tailwind|json-tailwind|dtcg`, `spec --rules`). Pin the exact version in the project's lockfile (`npm i -D @google/design.md@<version>`); verify the binary name on install (`npx --no-install` form) before scripting it.
- Contrast, section-order and unknown-key findings are **warnings**: the CLI exiting 0 is not an approval. Treat contrast and unresolved design warnings as blocking for design approval, triage the rest, and report format validity, design approval and production readiness separately.
- Verified on 0.4.0 (isolated install): bins `design.md` and `designmd`; `lint --format json` exits 0 with warnings, 1 on errors, 2 when the file is unreadable; a failing text/background pair appears as a `contrast-ratio` warning that the gate treats as blocking; exporter formats `json-tailwind|css-tailwind|tailwind|dtcg`. The gate finds the CLI via `DESIGNMD_BIN`, `node_modules/.bin/designmd`, then `PATH`.
- Missing CLI → the check is `NOT RUN`, never PASS: the gate prints `PARTIAL (NOT RUN: DS-DESIGN-MD-FORMAT)`, and `--require-designmd-cli` (CI, pre-PR) turns it into a BLOCKED failure. The CLI checks component text pairs only: contrast of every text/background pair in both themes, focus rings and non-text UI stays a runtime test.
- Export drift: lint → regenerate → compare with the committed token output → component/contrast tests → visual and accessibility review → approve. Exports feed Tailwind v4 CSS or DTCG; Flutter `ThemeExtension` code needs a project-specific generator or manual mapping; no two-way hand edits.
- `@`-references inside DESIGN.md are whole inline-code spans resolved from the DESIGN.md directory; no leading `/`, no escape from the root; a broken one is a finding.

## 9. Drift checks a project should run in CI (project-owned)

- Token drift: front matter equals values exported from token code (or the reverse, per declared direction).
- Name existence: every component, widget key and path DESIGN.md names exists in code.
- Contrast: a test that reads the live theme for BOTH modes and asserts each text/background pair (not a hand-maintained list).
- Co-change: a PR that changes token or shared-component files also changes DESIGN.md, or states why not.
- The toolkit gate: `python3 .claude/scripts/check-design-system.py --root . [--require-design-md] [--require-designmd-cli]`.
