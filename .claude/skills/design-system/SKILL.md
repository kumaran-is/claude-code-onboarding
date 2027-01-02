---
name: design-system
description: "UI surfaces in Flutter, Angular, React: DESIGN.md, tokens, icons, motion, Atomic tiers, loading/empty/error states, i18n/RTL."
metadata:
  triggers: DESIGN.md, design system, atomic design, tier, smart dumb, presentational, icon system, refresh strategy, pull to refresh, motion, Lottie, Rive, UI audit, design tokens, design review, design lint, visual consistency, theme compliance, design drift, loading state, skeleton, empty state, error state, offline state, i18n, localization, RTL, Intl
  related-skills: ui-standards-tokens, angular-spa, flutter-mobile, frontend-design, accessibility-audit, tailwind-patterns
  domain: frontend
  role: specialist
  scope: design
  output-format: document
  last-reviewed: "2026-12-05"
---

## Iron Law

Read the project's DESIGN.md sections for the task before writing UI, never hardcode colors, spacing or typography, and run `/lint-design-system` (the `check-design-system.py` gate) before declaring any UI change complete.

# Design System — Unified Routing Hub

Single entry point for design-system enforcement across Flutter, Angular and React. Use it for any UI task: building screens, reviewing components, auditing drift, running design lint. Determine the stack from file context, then load only the references the task needs (`reference/` is relative to this skill).

## Routing

| Task | Load |
|---|---|
| Startup idea → Stitch → DESIGN.md → prototype → production | `startup-design-to-code` skill, `/startup-design` (never skip to `/scaffold-*`) |
| ANY UI task: find and read the project's DESIGN.md (precedence, gaps, missing file, exceptions, upgrades) | `reference/design-md-governance.md` |
| Shared components (tier, smart/dumb, slots, tone mapping) | `reference/atomic-decision-tree.md` |
| Tokens, icons, motion engines, contrast pairs, which technology for a screen or component | `reference/token-governance.md` |
| Hard policy per stack, hookify rules, UI gate, scope | `reference/enforcement-and-scope.md` |
| Async states, forms, lists, navigation, toasts | `reference/interaction-contracts.md` (§6b states, §6c refresh, §6d pagination/retry/realtime/lifecycle) |
| Hierarchy, density, type, copy, onboarding, platform UX (UIUX-01–40) | `reference/ux-principles-core.md` |
| Roles, privacy, step-up, deep links, risk-based confirm/undo, bulk actions, provenance, AI/generated UI (UIUX-59–70) | `reference/trust-safety-ai.md` |
| Screen/route ↔ DESIGN.md parity | `reference/screen-route-parity.md`; gate `python3 .claude/scripts/check-design-route-parity.py --root .` |
| Welcome, tour, setup, first value; navigation and information architecture (ONB-01–14) | `reference/first-use-and-navigation.md` (only when the story changes them) |
| Offers, paywalls, price display, entitlement states (PW-01–13) | `reference/offer-and-paywall-patterns.md` (only with an approved commercial model) |
| i18n, l10n, RTL, pseudo-locale | `reference/i18n-rtl-intl.md`; Flutter gate `python3 .claude/scripts/check_l10n_hardcoded.py lib` |
| Mobile UX principles (55 rules, brand-free, with a "where it lives" map) | `reference/mobile-ux-principles.md` |
| Design score and generic-AI-UI detection | `reference/visual-audit-and-slop.md` |
| Accessibility (WCAG 2.2 AA, all stacks) | `accessibility-audit` skill (`reference/wcag22-checklist.md`) |
| Visual direction (anti-patterns, typography philosophy) | `frontend-design/reference/frontend-design-principles.md` |
| Flutter tokens, accessibility, polish | `ui-standards-tokens/reference/ui-design-tokens.md`, `ui-accessibility-patterns.md`; `flutter-mobile/reference/flutter-design-polish.md` |
| Angular: FIRST `bash .claude/scripts/angular-ui-mode.sh detect <workspace>`, then `angular-spa/reference/ui-mode-selection.md`; daisyUI mode `daisyui-v5-components.md`; spartan/hybrid load the `spartan` skill; config `tailwind-v4-config.md`; conventions `angular-conventions.md`; motion `animations.md`; themes/dark mode `tailwind-patterns` skill | the `angular-spa/reference/` files named |
| React: tokens, theming, shadcn/ui (Tailwind 4, Base UI) | `react-spa/reference/tailwind-shadcn.md` + `shadcn` skill |

## Before Writing UI — Pre-Flight

Answer before writing; a "no" means fix the plan first.

0. Which DESIGN.md sections govern this surface, and did I read them? (No DESIGN.md: say so, follow existing tokens, invent nothing.)
1. Does a shared component or screen already solve this? (Reuse before create.) New shared component: which tier, and is it presentational?
2. Are all values tokens, with no parallel one-off style?
3. Is every state designed (interaction-contracts §6b: loading class, empty, error, offline, pending)?
4. Does it show only truthful state (nothing reads as confirmed before the server confirms)?
5. Does it reflow at 200% text scale and with the keyboard open and system insets applied?
6. Does it look right in light and dark?
7. Any added chrome, duplicate CTA for a destination already in persistent navigation, or a card nested in a card?
8. Does motion earn its place? ("Before you animate" gates: `flutter-animations` skill.)
9. Would this only create churn? If the screen already meets the standard, say so; do not redesign for its own sake.
10. Does the surface follow the mobile UX checklist (`mobile-ux-principles.md`) and, for the task, the principle references above?

## Hard constraints (details and per-stack forms: `reference/enforcement-and-scope.md`)

- NEVER hardcode colours, spacing or font sizes; use the stack's tokens. Every input has a form binding and a visible label. No inline `style`.
- Targets ≥ 24×24 CSS px (WCAG 2.5.8 floor); house 44 px web / 48 dp Flutter.
- Hookify rules warn at write time (advisory); `check-design-system.py` via `/lint-design-system` and `/verify` is the blocking check, and a green gate proves only what its rules detect, never usability or conformance.
- Exceptions: `ignore-design: <reason ≥ 12 chars>` on the hit line or the line above; structural exceptions go in the DESIGN.md `### Exceptions` register (`design-md-governance.md` §6). An exception never waives a legal, security, safety or WCAG requirement.
- Review: `design-system-reviewer` (tiers, slots), `ui-standards-expert` (tokens, states), `accessibility-auditor` (WCAG), `reality-checker` (executed evidence before merge).
