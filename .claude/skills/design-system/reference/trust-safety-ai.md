# Trust, safety, privacy and AI-transparent UI (UIUX-59…70)

Load for role-aware surfaces, forms and checkout, permissions, notifications, deep links, authentication, bulk actions, provenance and any AI or generative UI, on Flutter, Angular or React. The UI never replaces server authorization; the server is authoritative for every consequential action. Applicability is recorded per product (a product without AI, bulk actions or step-up auth marks those rows NOT APPLICABLE with the reason). Evidence: **T** test, **R** review, **M** manual.

## 1. Risk-proportional interaction (61, 55, 68)

| Risk | Examples | Policy |
|---|---|---|
| Low, reversible | filters, favourites, draft edits | Fast path, no extra confirm, local feedback, real undo where feasible |
| Moderate | profile or address save, publish | Clear errors, retained input, status and safe retry |
| High, irreversible | payment, approval, privilege grant, deletion, safety action | Show exact scope, items, amount, consequences and whether reversal is real; allow cancel before commitment; policy-required authentication; authoritative confirmation before success; duplicate protection |

- Minimize steps for frequent reversible tasks; do not stack confirmations on safe actions. Safety, consent and truth outrank conversion and tap counts. **T:** consequence-preview journey, duplicate-submit, failure and pending cases.
- **Optimism (55):** only for reversible, low-risk work with idempotency, a visible pending-sync label, replay and conflict handling; an outbox action is never "busy" forever. Consequential operations stay pending until the authoritative result; offline submission may remain pending with stated limits. **T:** risk and idempotency fixtures (a retried payment must not duplicate).
- **Undo (68):** offer Undo only when the operation is genuinely reversible and restoration is tested (including conflicts); irreversible actions get confirmation before execution; partial failures are explained and only safe items are retried; draft and focus survive. **T:** undo restores the real state; permanent delete shows no Undo.

## 2. Roles, input, personalization, privacy (59, 60, 29, 64)

- **Role-aware (59):** shared interaction grammar and components; prioritise each role's tasks and decision-critical data; hiding a control is UX, never authorization; never reveal restricted data. **T:** one scenario per role incl. denied direct access.
- **Context-aware input (60):** prefill or skip a question only when the context is authorized, reliable and fresh; confirm uncertain or consequential facts; always allow correction; never silently fill a doubtful value. **R:** redundant-question and correction review (WCAG 3.3.7).
- **Personalization (29):** consent-aware, with a useful default, visible controls to change, reset or opt out; personalization never implies permission. **M:** correction journey.
- **Privacy (64):** request permissions at the moment of explainable value, with a recovery path after denial; redact notification and lock-screen previews, toasts, analytics and logs; no sensitive fields in cached snapshots, screenshots or debug text; clear or segregate cache on account change. **T:** redaction and account-switch tests.

## 3. Authentication and links (65, 66)

- **Step-up (65):** follow the security policy; prefer platform-supported biometric or device authentication or an approved step-up flow, always with an accessible alternative, cancel and recovery; a biometric prompt alone is never authorization (the server decides); cancel or failure never bypasses authorization or traps the user. WCAG 3.3.8: allow paste and password managers. **T:** success, cancel, failure, fallback.
- **Deep links (66):** validate route, account and authorization; load current canonical state; the link or notification payload is an identifier, not trusted content; handle deleted, expired and inaccessible targets with a recovery screen and safe return context; re-check after sign-in or account switch. **T:** stale link, wrong account, unauthorized target.

## 4. Honest status, urgency, provenance, bulk actions (62, 63, 69, 70)

- **Status (62):** short human status with non-colour cues; distinguish local freshness from server truth; show ETA, progress or "next event" only when measured; announce meaningful changes once; never invent progress or diagnose the network. See `interaction-contracts.md` §6b.
- **No false urgency (63):** urgency only for a real deadline or risk that changes the action; no fabricated scarcity, countdown theatre, coercive notifications, deceptive defaults, forced continuity or obstructive cancellation; engagement is optional. Experiments need a hypothesis, success measure, privacy-aware instrumentation, accessibility/safety/consent guardrails and a stop condition. No punitive streak resets, guilt or fear prompts, variable-reward loops or autoplay added only to raise time spent; reminders are opt-in at a cadence the user chooses. Daily use is not a goal where the product's value is occasional. **R:** consent, urgency and experiment review.
- **Paywalls:** before consent, show the full price, currency and billing period, what renews and when, trial length and first charge date, and how to cancel; offer a visible dismissal wherever free access exists. Prices come from the store or provider, never hardcoded copy.
- **Provenance (69):** show authorized, human-readable actor, source, time and status where it builds trust; separate suggested from applied changes; no raw IDs or internal audit metadata; never invent attribution. Consequential writes (money, access, identity, user-visible records) are attributable in the product's own history, not only in logs. **R.**
- **Bulk (70):** one selection model per product: scope (visible, page or all matching) and count always shown, the same select-all/range/overflow/exit pattern on every list, cross-page behaviour defined, risk-proportional confirmation, item-level results ("8 archived, 2 failed") and retry for failures only, focus preserved. **T:** scope and partial-failure tests.

## 5. AI and generative UI (67)

- **Entry and labelling:** discoverable entry only where AI adds value; generated content is identified; the user can review, edit, correct or discard before consequential use; Stop/Cancel on every long or generated task, leaving partial work in place unless discarded.
- **States:** `suggestion → awaiting approval (if required) → tool pending → confirmed | failed | partial`, plus `submitted → thinking → streaming → done | stopped | failed` for output; advanced only by real events; generated text is never proof that a tool ran; no fake typing, fabricated percentages, invented confidence scores or exposed private reasoning; partial output survives a failure with safe retry; neutral preview skeleton only for predictable geometry.
- **Generated UI contract:** components and actions come from an allowlisted, validated schema; unsupported or unauthorized actions are rejected client-side and server-side; generated UI meets the same accessibility, state and authorization contracts; a static fallback keeps meaningful content. Catalog and renderer rules: `genui-contract` skill. **T:** partial stream, edit/cancel, authorized and unauthorized action.

## 6. Usability evidence (material journeys)

Name representative users and tasks, baseline task success, time on task and error/recovery rate; record method, sample and limits; set product-specific targets, never a universal conversion target. A journey with no research is `NOT RUN`, not PASS. Do not accept gains that weaken safety, accessibility, consent or truthful state.
