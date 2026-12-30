# Universal UX principles (UIUX-01…40, brand-free)

Load this for visual, layout, onboarding, form, copy or personalization work on Flutter, Angular or React. Principles are defaults, not numeric quotas: accessibility, security, platform conventions and the product's DESIGN.md win over an aesthetic default. Evidence column: **R** reviewer judgement (`ui-standards-expert`), **M** manual or device check, **T** test fixture, **G** deterministic gate. Subjective craft stays R/M; never claim it from a lint score. Record each applicable ID as PASS, FAIL, PARTIAL, BLOCKED, NOT RUN or NOT APPLICABLE with a reason.

## 12 always-on rules (apply to every UI task)

1. Name the user's dominant task and next action; keep critical information and warnings visible. 2. Remove decoration, competing actions and duplicate controls. 3. Make controls recognizable, accessible and predictable. 4. Acknowledge input immediately; motion answers the user and has a reduced-motion path. 5. Keep usable content; design real cold-loading, empty, error and partial states. 6. Align optically; use coherent type, spacing and shape roles. 7. Measure real contrast; never colour alone. 8. Reuse approved tokens and components; keep the brand. 9. Adapt to content, input, locale and task density. 10. Protect work; never misstate authoritative state. 11. Cut friction without cutting privacy, consent, authorization or safety. 12. Verify affected journeys and negative states with real evidence; keep human approval.

## Which principles to load (task → IDs)

| Task | IDs |
|---|---|
| Visual, layout, marketing | 1–17, 23–26, 28, 30, 37–40, 44–46 |
| Shared components or tokens | 13–14, 17–18, 23–25, 41–49 (`atomic-decision-tree.md`, `token-governance.md`) |
| Mobile interaction | 21–24, 31–36, 49, 58 (`flutter-mobile/reference/flutter-design-polish.md`) |
| Forms, onboarding, search, checkout | 15–16, 18–24, 26–27, 30, 50, 55, 59–66, 68 |
| Async reads, offline, refresh, pagination | 5–6, 18–21, 28, 36, 50–58 (`interaction-contracts.md` §6b–6d) |
| AI or generative UI | 18–20, 23, 50, 57, 61, 64, 67–69 (`trust-safety-ai.md`) |
| Data-heavy operations | 17–19, 30, 37–40, 50–62, 69–70 (Platform principles 37–40) |

## Visual and interaction craft

- **01 Hierarchy.** One dominant task per decision context (equally necessary actions in complex flows are grouped, not ranked artificially). Same size and weight everywhere is a defect; safety-critical information is never demoted; do not duplicate a destination already in persistent navigation with a FAB or empty-state CTA. *Evidence:* R, M (squint test: is the next action found in seconds?).
- **02 Restraint.** Add an effect only if it improves meaning, affordance, hierarchy or brand. Prefer grouping and whitespace to nested cards, borders and badges; decorative imagery stays out of dense or high-risk flows. *R* (remove-redundant-chrome pass).
- **03 Affordance.** Interactive things look interactive without relying on colour alone; every control has applicable default, hover, focus-visible, pressed, selected, disabled and busy states; filled buttons are for emphasis, not every action. *R, T (focus and state fixtures).*
- **04 Micro-interaction.** Acknowledge a tap at once; never delay acknowledgement or a canonical update for animation; durations and easing are DESIGN.md tokens (simple feedback ≈ 100–200 ms is a typical range, not a gate); hit area, focus and reading position stay stable; shared-element and spring motion only when it improves continuity; delight is budgeted against latency, battery and attention. *T (reduced-motion fixture), R.*
- **05–06 Skeleton, empty.** Contract lives in `interaction-contracts.md` §6b. Skeleton only for a perceptible cold read with predictable geometry; neutral placeholders (never invented chart trends). Empty states distinguish zero results, filtered-empty, offline-no-cache and error; add a CTA only when useful and not already one tap away.
- **07 Optical alignment.** Align text baselines, icon centres and repeated controls by recipe in shared components; nudge glyphs (play triangles, chevrons) by documented 1–2 unit offsets, never by arbitrary layout margins. *M (check at device scale).*
- **08 Contrast.** Text 4.5:1, large text 3:1, necessary UI and focus ≥ 3:1, measured on real foreground/background pairs in both themes including hover, disabled, focus, error, overlays, transparency and every relevant gradient position. No AAA claim without evidence. *T, G (pairs from live tokens).* Mechanics: `token-governance.md`, `accessibility-audit`.
- **09 One accent.** Restrained neutral base plus one intentional action accent is the default; distinct accessible status colours and approved brand variation are allowed; the brand hue need not be the CTA hue; no feature-local opacity hacks. *R.*
- **10 Type scale.** Small coherent semantic roles (display, headline, title, body, label, caption, numeric); a ~1.25 ratio and five sizes are starting points, not caps; script-aware fallbacks; bundle fonts where offline-critical; tabular figures for aligned numbers; check clipping and compact leading; never blanket-clamp text scaling or freeze text heights. *G (DS-TYPE), T (large-text).*
- **11 Grid.** Use the product's declared grid (4-unit baseline with 8-unit rhythm is a good default); fine offsets are optical corrections only; atoms own internal padding, parents own sibling gaps, shells own screen insets; no raw constants or call-site token arithmetic. *G (DS-SPACING), R.*
- **12 Whitespace and density.** Space expresses grouping and task density, not a multiplier. Reading and discovery surfaces may be spacious; frequent comparison uses compact or dense modes; density is a product-level policy and never shrinks hit areas or text below accessible sizes. *R.*

## Structure and cognition

- **13 Tokens, 14 consistency.** Tokens: `token-governance.md`. Reuse the existing control; add a variant only when its meaning differs; test existing consumers when a shared component changes.
- **15 Progressive disclosure.** Essentials first; advanced options behind labelled controls with explicit expanded state and predictable focus; prices, consequences, safety warnings and consent decisions stay visible. *R, M.*
- **16 Cognitive load.** Prioritize the current task; group related information; default plus one optional choice instead of a multi-field puzzle; one job per screen (split a kitchen-sink surface rather than adding a panel); defaults, filters and the first list rows reflect the current task, not an archive. Shared grammar with varying density by audience, not a different visual language. Measure task success with representative users when material. *R, M.*
- **17 Adaptive layouts.** Recompose by container size, input modality, orientation and window or fold posture, not device names; adapt columns, navigation and outer insets instead of scaling every control (list-detail panes on wide screens); test narrow, wide, landscape, split-screen and resizable windows where supported. Platform detail: Platform principles 31–40. *T, M.*
- **18 Complete states.** §6b model: exclusive primary surface plus orthogonal modifiers; mutations and pagination modelled separately; no single overloaded loading flag. *T (transition matrix).*
- **19 Error prevention and recovery.** Contract: `interaction-contracts.md` §2 and §6d. *T.*
- **20 Immediate feedback, 21 context, 22 navigation.** See `interaction-contracts.md` §4, §6d. Preserve drafts, filters, selection and scroll by stable identity; clear private state on account change; destinations keep stable labels and a selected state; search keeps query and results on return; suggestions are keyboard- and screen-reader-selectable.

## Access, language, performance, people

- **23 Accessible interaction, 24 target size, 25 themes.** `accessibility-audit` and `ui-standards-tokens` own the checks. Announce loading once per region and meaningful completion or failure once; decorative placeholders are silent; reflow first, justify any scaling limit with evidence. Separate glyph size from hit area (24 px glyph in a 48 dp area). Light and dark keep semantic meaning, type roles and spacing; never invert colours algorithmically; charts, imagery, overlays and third-party controls join theme switching; one theme controller. *M, T.*
- **26 Microcopy.** Say what happened, what it means and what to do next; plain, outcome-based verbs consistent across flows (errors, consent, checkout); accessible names contain the visible label; no raw IDs, enums or HTTP errors; real ETA, duration or effort only when known (show time/steps/size when a wait routinely exceeds a few seconds); define voice, terminology and capitalization in DESIGN.md. *R, T (copy fixtures).*
- **27 Onboarding.** One first success; optional setup skippable; no blocking tour; ask only what is not reliably known; request each permission in context with one sentence of why and a denial path; preserve progress. *M.*
- **28 Perceived performance.** Show visible content first, reserve media dimensions, defer noncritical work, add no artificial delay; define time-to-useful-content, interaction, memory, frame and bundle budgets per product and measure them on representative devices and degraded networks; lab results are not field proof; frequent low-risk tasks aim for few steps (about three) with an explicit confirm kept for irreversible actions (principle 61). *M, T.*
- **29 Personalization.** Consented, trustworthy context only; provide a useful default and a way to correct, reset or opt out; never infer authorization or sensitive attributes. See `trust-safety-ai.md` §2.
- **30 Internationalization.** `i18n-rtl-intl.md`: externalized strings, ICU plurals, locale formats, script fonts, long-text and pseudo-locale pass, RTL and bidi numbers, directional icons only mirrored where directional. *T, G (Flutter l10n scripts).*

## Platform principles (31–40)

Mobile (31–36) applies to Flutter Android/iOS, evidenced on a real device or simulator with Maestro; a browser or resized viewport is never evidence. Web (37–40) applies to Angular and React, evidenced with Playwright (and Chrome DevTools MCP for performance). Implementation detail: `flutter-mobile/reference/flutter-design-polish.md` (Mobile platform UX), `angular-spa/reference/angular-ui-tables.md` §F and `accessibility-checklist.md`, `react-spa/reference/accessibility-and-i18n.md` and `performance.md`.

- **31 Thumb reach.** Frequent actions sit within comfortable reach while respecting safe areas, task context and large text; offer a natural alternative for users who cannot reach the lower area; no fixed thumb-zone percentages. *M (one-handed device review in supported orientations).*
- **32 Platform-adaptive.** Shared brand tokens, native back, system controls, keyboard, focus, scroll physics, sheet dismissal and accessibility gestures; do not force identical controls on iOS and Android. *T (platform behaviour tests), M.*
- **33 Gestures.** Gestures enhance, never gate: every gesture action has a labelled control or an accessibility action, and never conflicts with system back, scroll or assistive gestures. *T (gesture-alternative test).*
- **34 Haptics.** A small vocabulary (selection, confirmation, warning) for meaningful events; respects system settings and silent mode; never the only feedback; no celebratory feedback before confirmed success. *M (preference and fallback check).*
- **35 Edge-to-edge.** Decorative content may extend under system bars; interactive content respects safe areas, cutouts, keyboard insets and bar contrast; one owner (the shell) for each inset so none is applied twice; a focused field and the primary action stay reachable with the keyboard open. *T, M (insets and keyboard).*
- **36 Offline resilience.** Where supported: useful degraded functionality, honest offline and pending-sync status, non-destructive refresh, queued writes with idempotency, account-bound cache (`interaction-contracts.md` §6b–6d, `flutter-offline-*.md`). *T, M.*
- **37 Responsive composition.** Fluid layout (Grid/Flexbox, container queries where supported, content-driven breakpoints); no unintended horizontal scroll at 320 CSS px or 200–400% zoom; reflow, focus and semantic order survive every layout; test small, large and resizable surfaces. *T (viewport and container screenshots).*
- **38 Keyboard-first.** Native semantic controls, logical tab order, visible focus not hidden by sticky UI, dialog trap with Escape and focus return to the opener, keyboard alternatives to pointer and drag actions. *T (keyboard, focus and return-focus test).*
- **39 Performance-first rendering.** Optimize images and fonts, lazy-load routes, defer non-critical components, reserve media dimensions; measure layout shift, interaction responsiveness and rendering with lab and (where available) field data, not framework choice. *T, M.*
- **40 Responsive density.** Choose comfortable, compact or dense by task and user, coordinated across type, spacing and row tokens, never by shrinking hit areas or text. Tables keep headers, sort, selection, units and comparison context, with a detail view on narrow screens; charts use honest scales, labels with unit, period and denominator, distinct states for missing, zero and stale values, non-colour cues and an accessible summary or data alternative. *T (large-text and data views), R.*
