# Visual audit scoring and AI-slop detection

Owner of the 10-dimension design score and the generic-AI-UI patterns. The score is an advisory design summary, never a ship verdict.

## Visual audit: 10 dimensions

Score each 0–10 with a file:line example and a concrete fix.

1. **Color consistency**: theme tokens (`bg-primary`, `colorScheme.primary`) or hardcoded hex?
2. **Typography hierarchy**: clear h1 > h2 > h3 > body > caption via `textTheme.*` or the Tailwind scale, or raw sizes scattered?
3. **Spacing rhythm**: consistent 4/8/16 scale via `AppSpacing.*` or the Tailwind numeric scale, or raw values that break the grid?
4. **Component consistency**: similar elements share one component, or one-off inline implementations?
5. **Responsive behavior**: fluid across breakpoints (Tailwind `sm:`/`md:`/`lg:`, `LayoutBuilder`/`MediaQuery`)?
6. **Dark mode**: complete theme coverage through semantic tokens, or half-done with hardcoded light values?
7. **Animation**: purposeful (entrance, state change, feedback), or gratuitous scroll-triggered motion?
8. **Accessibility signals**: contrast ≥ 4.5:1 / 3:1 in both themes, visible focus, targets ≥ 24 px (house 44 px / 48 dp), labels on interactive elements. A design score only; verdicts come from `accessibility-auditor`.
9. **Information density**: cluttered or too sparse; empty states meaningful rather than blank or raw `null`?
10. **Polish**: hover (web), loading, error and micro-transition states present and consistent?

Total / 100: **≥ 80** minor polish only (not a ship verdict: a score never proves usability, accessibility or conformance, and any open BLOCK/HIGH finding, failed gate or BLOCKED/NOT RUN check caps readiness regardless of score) · **60–79** polish pass needed before release · **< 60** redesign required, do not ship. For each dimension below 7, file the file:line violation and the fix using the stack's token or pattern.

## AI slop detection

Flag generic AI-generated UI with exact file:line and the replacement.

| Pattern | Replacement |
|---|---|
| Purple-to-blue gradient as primary background | Brand colour tokens (`colorScheme`, `bg-primary`); gradients only for deliberate decorative surfaces |
| Glass-morphism cards with no semantic purpose (`backdrop-blur`, `BackdropFilter` on every card) | Solid surface tokens; blur only for modal overlays where focus isolation is the intent |
| Excessive border-radius on data tables and code blocks | `AppRadius.*` on cards and buttons; `rounded-none`/`rounded-sm` on data-dense surfaces |
| Scroll-triggered animation on every section | Entrance animation only for the hero or key CTAs; see `flutter-design-polish.md` and `animations.md` |
| Generic centered hero (title, subtitle, two buttons over a gradient) | Brand-specific layout, real imagery, one focused CTA |
| Inter/Roboto/Space Grotesk as the only fonts, same hierarchy everywhere | A display typeface for headings and a deliberate scale with size AND weight contrast |
| Symmetrical 3-column icon-title-body feature grid | Vary rhythm; real screenshots or illustrations; break the grid for emphasis |
| Shadow stacking (`shadow-lg` inside `shadow-md` inside `shadow-sm`; 3+ `BoxShadow` layers) | One elevation token per surface level |
