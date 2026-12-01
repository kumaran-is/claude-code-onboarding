---
name: design-system
description: "Cross-stack design-system router for Flutter, Angular and React: the project DESIGN.md (discovery, precedence, gaps), tokens, icons, motion, Atomic tiers and smart/dumb boundaries, the async-state standard (loading, skeleton, refresh, empty, error, offline) and i18n/RTL. Use when building or auditing any user-facing surface. Flutter token scales live in ui-standards-tokens; WCAG in accessibility-audit."
allowed-tools: Read, Glob, Grep, Write, Edit
metadata:
  triggers: DESIGN.md, design system, atomic design, tier, smart dumb, presentational, icon system, refresh strategy, pull to refresh, motion, Lottie, Rive, UI audit, design tokens, design review, design lint, visual consistency, theme compliance, design drift, loading state, skeleton, empty state, error state, offline state, i18n, localization, RTL, Intl
  related-skills: ui-standards-tokens, angular-spa, flutter-mobile, frontend-design, accessibility-audit, tailwind-patterns
  domain: frontend
  role: specialist
  scope: design
  output-format: document
last-reviewed: "2026-11-26"
---

## Iron Law

Read the project's DESIGN.md sections for the task before writing UI, never hardcode colors, spacing or typography, and run `/lint-design-system` (the `check-design-system.py` gate) before declaring any UI change complete.

# Design System — Unified Routing Hub

Single entry point for all design system enforcement across Flutter, Angular and React.

**When to use:** Any UI task — building screens, reviewing components, auditing design drift, or running design lint.

## Routing Table

Determine the stack from file context, then load the correct references:

```
What are you working on?
    |
    +-- Startup idea → Stitch screens → DESIGN.md → prototype → production
    |   → Load: startup-design-to-code skill; command `/startup-design` (do not skip to /scaffold-*)
    |
    +-- ANY UI task: find and read the project's DESIGN.md first (precedence, gaps, missing file)
    |   → Read: .claude/skills/design-system/reference/design-md-governance.md
    |
    +-- Shared components (tier, smart/dumb, slots, tone mapping)
    |   → Read: .claude/skills/design-system/reference/atomic-decision-tree.md
    |
    +-- Token authority per stack, icons, motion/animation engines
    |   → Read: .claude/skills/design-system/reference/token-governance.md
    |
    +-- Flutter (lib/**/*.dart, pubspec.yaml)
    |   |
    |   +-- Tokens (colors, spacing, typography, radius)
    |   |   → Read: .claude/skills/ui-standards-tokens/reference/ui-design-tokens.md
    |   |
    |   +-- Accessibility (semantics, focus, contrast)
    |   |   → Read: .claude/skills/ui-standards-tokens/reference/ui-accessibility-patterns.md
    |   |
    |   +-- Polish (animations, glassmorphism, theme extensions)
    |       → Read: .claude/skills/flutter-mobile/reference/flutter-design-polish.md
    |
    +-- Angular (src/app/**/*.ts|html|scss)
    |   |
    |   +-- FIRST: detect the UI mode → bash .claude/scripts/angular-ui-mode.sh detect <workspace>
    |   |   → Read: .claude/skills/angular-spa/reference/ui-mode-selection.md (modes, component owner per mode)
    |   |
    |   +-- Component styling, daisyui mode (daisyUI classes, semantic tokens)
    |   |   → Read: .claude/skills/angular-spa/reference/daisyui-v5-components.md
    |   |
    |   +-- Component styling, spartan / hybrid mode (Helm components, Spartan variables; hybrid ownership §4/§6)
    |   |   → Load the spartan skill + ui-mode-selection.md
    |   |
    |   +-- Tailwind config (spacing, breakpoints, CSS vars)
    |   |   → Read: .claude/skills/angular-spa/reference/tailwind-v4-config.md
    |   |
    |   +-- Conventions (design principles, form patterns)
    |   |   → Read: .claude/skills/angular-spa/reference/angular-conventions.md
    |   |
    |   +-- Animations (timing, keyframes, reduced motion)
    |   |   → Read: .claude/skills/angular-spa/reference/animations.md
    |   |
    |   +-- Tailwind 4 / daisyUI 5 patterns (themes, dark mode, layers, RTL utilities)
    |       → Read: .claude/skills/tailwind-patterns/SKILL.md
    |
    +-- React (src/**/*.tsx|jsx)
    |   |
    |   +-- Tokens, theming, shadcn/ui components (Tailwind 4, Base UI)
    |       → Read: .claude/skills/react-spa/reference/tailwind-shadcn.md
    |       → Load the shadcn skill (CLI, components.json, registry)
    |
    +-- Cross-stack (interaction contracts, states, i18n, accessibility, visual direction)
        |
        +-- Surface/interaction contracts (modals, forms, lists, toasts, navigation)
        |   → Read: .claude/skills/design-system/reference/interaction-contracts.md
        |
        +-- Loading / skeleton / empty / error / offline states (canonical standard)
        |   → Read: interaction-contracts.md §6b (+ §6b.1 framework mapping and transition tests)
        |
        +-- Refresh strategy per screen (background, automatic, realtime, pull-to-refresh, explicit, none)
        |   → Read: interaction-contracts.md §6c
        |
        +-- Screen / route ↔ DESIGN.md map (same-PR parity)
        |   → Read: .claude/skills/design-system/reference/screen-route-parity.md
        |   → Gate: python3 .claude/scripts/check-design-route-parity.py --root .
        |
        +-- i18n, l10n, RTL, Intl formatting
        |   → Read: .claude/skills/design-system/reference/i18n-rtl-intl.md
        |   → Flutter coverage gate: python3 .claude/scripts/check_l10n_hardcoded.py lib
        |
        +-- Accessibility (WCAG 2.2 AA, all stacks)
        |   → Load the accessibility-audit skill (reference/wcag22-checklist.md)
        |
        +-- Visual design direction (anti-patterns, typography philosophy)
        |   → Read: .claude/skills/frontend-design/reference/frontend-design-principles.md
        |
        +-- Mobile UX principles (55 generic rules; brand-free)
            → Read: .claude/skills/design-system/reference/mobile-ux-principles.md
```

## Before Writing UI — Pre-Flight

Answer before writing; a "no" means fix the plan first.

0. Which DESIGN.md sections govern this surface, and did I read them? (No DESIGN.md: say so, follow existing tokens, invent nothing.)
1. Does a shared component or screen already solve this? (Reuse before create.) New shared component: which tier, and is it presentational?
2. Are all values tokens, with no parallel one-off style?
3. Is every state designed? See the async-state contract in [interaction-contracts.md](reference/interaction-contracts.md) §6b (loading class, empty, error, offline, pending).
4. Does it show only truthful state (nothing reads as confirmed before the server confirms)?
5. Does it reflow at 200% text scale and with the keyboard open and system insets applied?
6. Does it look right in light and dark?
7. Any added chrome, duplicate CTA for a destination already in persistent navigation, or a card nested in a card?
8. Does motion earn its place? See the "Before you animate" gates in `.claude/skills/flutter-animations/SKILL.md`.
9. Would this only create churn? If the screen already meets the standard, say so; do not redesign for its own sake.
10. Does the surface follow the mobile UX checklist ([mobile-ux-principles.md](reference/mobile-ux-principles.md))?

## Design Rules — Hard Policy (Both Stacks)

These are non-negotiable. Hookify rules warn at write time (advisory: the write still happens); `check-design-system.py` (`/lint-design-system`, `/verify`) is the blocking check.

### Colors
- **NEVER** hardcode hex values (`#3b82f6`, `Color(0xFF...)`)
- **NEVER** use `rgb()`, `rgba()`, `hsl()`, `hsla()` literals
- **Flutter:** Use `Theme.of(context).colorScheme.*`; `Color.withOpacity` is deprecated — use `withValues(alpha: ...)`. State colours use `WidgetStateProperty`/`WidgetState` (`MaterialStateProperty` is deprecated). Import widgets from `package:material_ui/material_ui.dart` (Flutter >= 3.47)
- **Angular:** Use the UI mode's semantic tokens: daisyUI (`bg-primary`, `text-base-content`); Spartan / hybrid (`bg-primary`, `text-muted-foreground`; hybrid maps Spartan variables onto daisyUI's theme)
- **React:** Use shadcn semantic tokens (`bg-primary`, `text-muted-foreground`) from `src/index.css`

### Spacing
- **NEVER** use raw numeric spacing in Flutter (`EdgeInsets.all(16)`) or arbitrary values on the web (`p-[13px]`, `style="margin: 12px"`)
- **Flutter:** Use `AppSpacing.xs/sm/md/lg/xl/xxl`
- **Web:** Tailwind 4 numeric utilities (`p-4`, `gap-2`, `mt-6`) are the token scale (multiples of `--spacing`); use them or daisyUI component spacing

### Typography
- **NEVER** use raw font sizes (`TextStyle(fontSize: 14)`, `text-[14px]`)
- **Flutter:** Use `Theme.of(context).textTheme.*`
- **Angular:** Use Tailwind typography scale (`text-sm`, `text-lg`, `text-xl`)

### Forms
- **NEVER** use an input without a form binding or without a visible, associated label
- **Web:** daisyUI 5 form classes (`fieldset`, `label`, `input`, `select`, `validator`) plus a form binding (`formControlName`, `[formField]` (Signal Forms, stable in Angular 22), `ngModel`, or the React form library). daisyUI 4 names (`form-control`, `label-text`, `*-bordered`) emit no CSS in v5
- **Flutter:** Use shared form field wrapper widgets

### Touch Targets
- **WCAG 2.5.8 (AA) floor:** 24×24 CSS px on every stack; below it is an accessibility failure
- **House / platform standard:** 44×44 CSS px web, 48×48 dp Flutter (Android guideline; iOS 44×44 pt). A miss that is still ≥ 24 px is a design finding, not a WCAG failure
- Full policy: `.claude/skills/accessibility-audit/reference/wcag22-checklist.md` §1

### Inline Styles
- **NEVER** use `style="..."` in Angular templates — use Tailwind utilities or SCSS
- **NEVER** use inline `Style` widgets in Flutter — use theme extensions

## Machine Enforcement

### Hookify Rules (warn on Write/Edit by Claude; advisory, never a gate)

| Rule | Stack | What It Catches |
|------|-------|-----------------|
| `hookify.design-no-hardcoded-colors-dart` | Flutter | `Color(0xFF...)`, `Colors.blue` |
| `hookify.design-no-raw-spacing-dart` | Flutter | `EdgeInsets.all(16)`, `SizedBox(height: 8)` |
| `hookify.design-no-raw-textstyle-dart` | Flutter | `TextStyle(fontSize: N)` |
| `hookify.design-no-hex-angular` | Web (Angular, React) | `bg-[#...]`, `color: #...`, `rgb()`/`hsl()`/`oklch()` literals (token/theme stylesheets excluded) |
| `hookify.design-no-raw-spacing-angular` | Web (Angular, React) | arbitrary `p-[13px]`, `gap-x-[1.1rem]`, inline `style="margin: 12px"` (numeric `p-4` is allowed: it is the scale) |
| `hookify.design-no-raw-typography-angular` | Web (Angular, React) | `text-[14px]`, `font-[...]`, `font-size: N` |
| `hookify.design-no-raw-form-inputs` | Angular | `<input>`/`<select>`/`<textarea>` without `formControl`, `formField` or `ngModel` (checkbox, radio, file and button types allowed) |
| `hookify.design-tier-comment-{dart,angular,react}` | All | shared-library component written without a line-1 `// Tier: Atom\|Molecule\|Organism` (full-file writes) |
| `hookify.design-presentational-imports` | All | shared-library component importing state, data access or feature code |

Dart rules skip token-definition files (`tokens/`, `theme/`, `typography/`, `app_colors.dart`, `*_theme.dart`); web rules skip `*token*`/`*theme*` stylesheets.

All rules respect `ignore-design: <reason>` markers on the same line or the line above; the reason is required. Label association is an accessibility check, not a regex check: use the `accessibility-auditor` agent.

### Lint Commands

| Command | Scope |
|---------|-------|
| `/lint-design-system` | Runs `python3 .claude/scripts/check-design-system.py --root .` (blocking gate, all three stacks; selftest first) |
| `dart analyze` | Flutter static analysis |
| `ng lint` | Angular static analysis |

### Quality Gate

Before declaring any UI work done, these must pass (from `verification-and-reporting.md`):

- [ ] No hardcoded colors — all colors use theme tokens
- [ ] No raw spacing values — all spacing uses semantic tokens
- [ ] No inline TextStyles — all typography uses theme text styles
- [ ] Touch targets ≥ 24×24 CSS px everywhere (WCAG 2.5.8); house standard ≥ 48 dp Flutter / 44 px web
- [ ] Every async region implements the §6b state matrix (cold loading, cached refresh, empty, error with and without data, offline)
- [ ] `/lint-design-system` run with zero violations
- [ ] Screen/route map updated in the same PR when a named screen was added, removed or renamed (`check-design-route-parity.py`; N/A if the repo has no map yet)
- [ ] Exception markers (`// ignore-design: [reason]`) reviewed and justified
- [ ] Shared-library components carry a line-1 tier and are presentational; each data screen records its refresh strategy (§6c)

## Shared Component Documentation

Document every shared component with: its tier (Atom / Molecule / Organism), every state (default, hover, focus-visible, disabled, loading, error), both themes, 200 % text, one RTL rendering, and accessibility notes (name, role, keyboard). Structure is reviewed by the `design-system-reviewer` agent; accessibility by `accessibility-auditor`.

## Exception Policy

When a design rule must be violated intentionally:

1. Add inline marker: `// ignore-design: [short reason]` or `<!-- ignore-design: [reason] -->`
2. Reason must explain WHY (e.g., "platform-specific iOS styling", "third-party widget constraint"); the gate requires at least 12 characters
3. Exceptions are reviewed like code debt
4. Periodically audit: search for `ignore-design` and remove stale exceptions
5. If 5+ exceptions accumulate in one file → the design system may need extending, flag it

## Scope & Rationale

### What We Enforce

| Surface | Status | Rationale |
|---------|--------|-----------|
| **Logged-in app screens** (Flutter + Angular) | ENFORCED | Primary user experience — consistency here drives retention and trust |
| **Shared/reusable components** | ENFORCED | Foundation — drift here cascades everywhere |
| **Theme definitions** | ENFORCED | Single source of truth for tokens |

### What We Defer

| Surface | Status | Rationale |
|---------|--------|-----------|
| **Admin panels / internal tools** | DEFERRED | Lower user impact — enforce when dedicated redesign pass happens |
| **Legacy/migration pages** | DEFERRED | Will be replaced — enforce on new version only |
| **Marketing / landing pages** | DEFERRED | Often need custom creative direction that conflicts with app tokens |
| **Test files** | EXCLUDED | Test code can use raw values for assertion clarity |
| **Generated code** (`*.g.dart`, `*.freezed.dart`) | EXCLUDED | Machine-generated — not human-authored |

### File Path Scope

| Stack | Included | Excluded |
|-------|----------|----------|
| Flutter | `lib/` of every package/app | `test/`, `*.g.dart`, `*.freezed.dart`, token/theme files, build output |
| Angular | `src/` | `node_modules/`, `*.spec.ts`, token/theme stylesheets, CSS custom-property definitions, Spartan `libs/ui/` |
| React | `src/` | `*.test.tsx`, `*.stories.tsx`, `src/components/ui/` (shadcn, CLI-owned), CSS custom-property definitions |

## Visual Audit — 10-Dimension Scoring

Score the current UI across these 10 dimensions (0–10 each). For each dimension provide: score, specific file:line example, and a concrete fix.

1. **Color consistency** — Are colors using theme tokens (`bg-primary`, `colorScheme.primary`) or hardcoded hex values (`Color(0xFF3b82f6)`, `#3b82f6` in SCSS)?
2. **Typography hierarchy** — Clear h1 > h2 > h3 > body > caption scale using `Theme.of(context).textTheme.*` (Flutter) or Tailwind typography scale (`text-sm`, `text-lg`, `text-xl`) (Angular)? Or raw `TextStyle(fontSize: N)` / `text-[14px]` scattered throughout?
3. **Spacing rhythm** — Consistent 4px/8px/16px scale via `AppSpacing.*` (Flutter) or the Tailwind numeric scale (web)? Or raw `EdgeInsets.all(16)` / arbitrary `p-[13px]` that break the grid?
4. **Component consistency** — Do similar elements (buttons, cards, list items, form fields) use the same widget/component patterns, or are there one-off inline implementations?
5. **Responsive behavior** — Fluid across breakpoints? Angular: Tailwind `sm:`/`md:`/`lg:` breakpoints applied? Flutter: `LayoutBuilder` / `MediaQuery` used for adaptive layouts?
6. **Dark mode** — Complete theme coverage using `colorScheme` (Flutter) / daisyUI semantic tokens (Angular)? Or half-done with hardcoded light values that break in dark mode?
7. **Animation** — Purposeful (entrance transitions, state changes, feedback)? Or gratuitous scroll-triggered animations on every section that distract rather than guide?
8. **Accessibility signals** — Contrast ≥ 4.5:1 / 3:1 in both themes, visible focus states, targets ≥ 24 px (house 44 px / 48 dp), labels on interactive elements? This is a design score only; accessibility verdicts come from the `accessibility-auditor` agent.
9. **Information density** — Cluttered (too many competing elements) or too sparse (wasted space)? Empty states handled with meaningful UI rather than blank screens or raw `null` renders?
10. **Polish** — Hover states (Angular), loading states (`CircularProgressIndicator` / skeleton screens), error states (user-visible feedback), and micro-transitions present and consistent?

**Total score / 100.**
- **≥ 80** — Ship-ready. Minor issues only.
- **60–79** — Polish pass needed before release.
- **< 60** — Redesign required. Do not ship.

For each dimension scored below 7: file the specific file:line violation and state the concrete fix using the correct token or pattern for the stack.

## AI Slop Detection

Flag these patterns immediately — they signal generic AI-generated UI with no design intention. Each flag requires the exact file:line and the replacement pattern.

| Pattern | Signal | Replacement |
|---------|--------|-------------|
| Purple-to-blue gradient as primary background (`from-purple-500 to-blue-500`, `LinearGradient([Color(0xFF...purple), Color(0xFF...blue)])`) | Generic AI hero aesthetic | Use brand color tokens from `colorScheme` (Flutter) or daisyUI semantic `bg-primary` (Angular); gradients only for deliberate decorative surfaces |
| Glass morphism cards with no semantic purpose (`backdrop-blur`, `bg-white/10`, `BackdropFilter` on every card) | Trendy filler masking weak content hierarchy | Use solid surface tokens (`colorScheme.surface`, `bg-base-100`); reserve blur effects for modal overlays where focus isolation is the intent |
| Excessive border-radius on everything including data tables and code blocks (`rounded-2xl` on `<table>`, `BorderRadius.circular(24)` on list tiles) | Indiscriminate softening | Apply radius intentionally: cards and buttons use `AppRadius.*` tokens; data-dense surfaces (tables, code) use `rounded-none` or `rounded-sm` |
| Scroll-triggered animations on every section (`IntersectionObserver` on 10+ elements, `AnimationController` firing on every scroll event) | Cargo-culted engagement pattern | Use entrance animations only for primary hero or key CTAs; all other content renders immediately; see `flutter-design-polish.md` and `animations.md` for approved patterns |
| Generic centered hero: `[Big Title] [Subtitle] [Primary Button] [Secondary Button]` over gradient background | Uncustomized template output | Differentiate with brand-specific layout, real imagery or illustration, and a single focused CTA |
| Inter / Roboto / Space Grotesk as the only fonts with no display personality (same weight, same size hierarchy everywhere) | Default font stack, zero typographic intention | Add a display typeface for headings that matches brand tone; establish a deliberate type scale with size AND weight contrast between levels |
| Symmetrical 3-column feature card grid: icon + title + body, all equal height, all centered (`grid-cols-3`, `Column(children: [Icon, Text, Text])` × N) | The AI feature section template | Vary layout rhythm — mix wide + narrow cards, use real screenshots or illustrations instead of icons, break the grid for emphasis |
| Shadow stacking — `shadow-lg` on a container that already has `shadow-md`, nested inside `shadow-sm` (`BoxShadow` arrays with 3+ layers on the same widget) | Depth miscalculation, not intentional elevation | Use a single elevation token per surface level; Flutter: one `BoxShadow` per widget matching `colorScheme.shadow`; Angular: one daisyUI shadow utility per element |
