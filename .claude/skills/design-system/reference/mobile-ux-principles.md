# Mobile UX principles (brand-free)

Generic rules for Flutter, Angular and React. Product names, personas and brand language do not belong here. Machine enforcement is the design gate plus the async/refresh contracts; the rest is review (`ui-standards-expert`). Pre-flight: `design-system/SKILL.md`.

Status: **applied** has a statement elsewhere in the toolkit; **here** is newly stated in this file (the 13 that were missing, plus the reusable form of role-aware density).

| # | Principle | Where |
|---|---|---|
| 1 | Remove before adding (no extra chrome, no nested cards) | `SKILL.md` pre-flight |
| 2 | One quality bar; do not copy other apps | `SKILL.md` AI-slop table |
| 3 | The primary task and the next action are obvious; progressive disclosure for the rest | **here** |
| 4 | Do fewer things well; one screen, one job | **here** |
| 5 | Shared visual grammar; density and actions may vary by audience (not product-specific roles) | **here** |
| 6 | Prioritise what matters now; demote the rest | **here** |
| 7 | Minimise effort safely: frequent low-risk tasks in ≤3 taps, with a confirm when the action is irreversible | **here** |
| 8 | Safety and truth beat conversion; no false success | `interaction-contracts.md` |
| 9 | Fold complexity into simple decisions (defaults, sensible grouping, one choice at a time) | **here** |
| 10 | Never re-ask what the product already knows | `accessibility-auditor` (redundant entry) |
| 11 | Onboarding is frictionless: one first success, skippable extras, no tour that blocks the task | **here** |
| 12 | One-handed use; primary actions in the thumb zone | `mobile-design/reference/touch-psychology.md` |
| 13 | Simple navigation; no duplicate CTA for a destination already in persistent nav | `SKILL.md` |
| 14 | Glanceable status; never colour alone | `token-governance.md` |
| 15 | Reduce anxiety while waiting (stall copy, no fake progress) | `interaction-contracts.md` §6b |
| 16 | No false urgency (fake scarcity, countdown theatre, blocking nags) | **here** |
| 17 | Reuse before inventing | `design-md-governance.md` |
| 18 | Visual chunking over chrome | `SKILL.md` |
| 19 | Desirability without decoration | `SKILL.md` |
| 20 | Illustration is intentional; operational flows stay chrome-free | `token-governance.md` (Lottie decorative only) |
| 21 | Immediate feedback; optimistic UI only when reversible | `interaction-contracts.md` |
| 22 | Motion must earn its place | `token-governance.md` |
| 23 | Respect native behaviour (system back, share sheet, OS search) | `flutter-mobile/SKILL.md` |
| 24 | Protect in-progress work: drafts survive backgrounding, rotation and a killed process until the user discards them | **here** |
| 25 | Offline-first: cached content stays usable | `interaction-contracts.md` |
| 26 | Degraded networks: slow ≠ offline; timeout ≠ failure | `interaction-contracts.md` |
| 27 | Optimistic only when safe | `interaction-contracts.md` |
| 28 | Canonical state owns the lifecycle | `interaction-contracts.md` |
| 29 | Never trade truth for speed | `interaction-contracts.md` |
| 30 | Skeletons for a cold read of a known layout | `interaction-contracts.md` §6b |
| 31 | Design every state | `ui-standards-expert` |
| 32 | Purposeful empty states | `interaction-contracts.md` |
| 33 | Concise human copy; no enums or UUIDs | `interaction-contracts.md` |
| 34 | Show time and effort (duration, steps remaining, payload size) when the wait is long | **here** |
| 35 | Accessibility, 200% text | `accessibility-audit` |
| 36 | Never colour alone | `token-governance.md` |
| 37 | Dynamic text reflow | `SKILL.md` |
| 38 | Forms usable with the keyboard open | `SKILL.md` |
| 39 | One destructive-action pattern | `interaction-contracts.md` |
| 40 | Consistent bulk selection (same select-all, range and overflow pattern on every list that supports it) | **here** |
| 41 | Safe areas and system UI | `SKILL.md` |
| 42 | Light and dark are equal | `token-governance.md` |
| 43 | Responsive, not device-specific | `interaction-contracts.md` |
| 44 | Secure re-authentication | `flutter-security-hardening.md` |
| 45 | Privacy-aware surfaces | `flutter-security-client-trust.md` |
| 46 | Ask for a permission in context, at the moment of need, with a reason; never on first launch as a bundle | **here** |
| 47 | Deep links land on current truth (reload canonical state; never trust the payload) | **here** (generic remainder) |
| 48 | AI transparency without theatre | `interaction-contracts.md` |
| 49 | Action recoverability (Undo where reversible) | `interaction-contracts.md` |
| 50 | Interruptible: every long or generated task exposes Stop/Cancel and leaves partial work | **here** |
| 51 | Auditable state changes: consequential writes are attributable (who/what/when) in the product's own record, not only in logs | **here** |
| 52 | Localisation beyond translation | `i18n-rtl-intl.md` |
| 53 | Performance is UX | `code-standards.md` |
| 54 | Eliminate small annoyances (scroll reset, clear-then-refetch) | `interaction-contracts.md` |
| 55 | Micro-consistency: hierarchy, one radius scale, optical alignment | `token-governance.md` |

## Newly stated rules (review; not a gate)

Each rule below is now carried in full by a universal reference; the mobile-specific reading is kept here.

| Rule | Now in |
|---|---|
| Primary task dominant; one job per screen; shared grammar with varying density; prioritise now; simple decisions (default plus one optional choice) | `ux-principles-core.md` 01, 16 |
| Few taps (a default for frequent low-risk actions, not a universal cap); irreversible or high-cost actions keep an explicit confirm | `ux-principles-core.md` 28, `trust-safety-ai.md` §1 |
| Frictionless first success; permission in context with one sentence of why (never a first-launch bundle) | `ux-principles-core.md` 27, `trust-safety-ai.md` §2 |
| No false urgency (no fake stock counts, countdown theatre or blocking nags) | `trust-safety-ai.md` §4 (63) |
| Protect in-progress work: drafts survive backgrounding, configuration change and process death until discarded | `interaction-contracts.md` §6d (lifecycle recovery) |
| Show time and effort when a wait routinely exceeds a few seconds; determinate only with a real measure | `ux-principles-core.md` 26, `interaction-contracts.md` §6b |
| Consistent bulk selection (select-all, range, overflow, exit) | `trust-safety-ai.md` §4 (70) |
| Deep links reload truth: the payload is an identifier, not trusted content | `trust-safety-ai.md` §3 (66) |
| Interruptible work: Stop/Cancel on uploads, exports, generated text, long syncs; partial output stays unless discarded | `trust-safety-ai.md` §5 (67) |
| Auditable writes: money, access, identity and user-visible records store actor, action and time in the product's own history | `trust-safety-ai.md` §4 (69) |
