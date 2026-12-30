# Offers and paywalls (conditional, provider neutral)

Load only when the project has an **approved** commercial model and the story touches offers, paywalls, pricing display or entitlement states. No approved model: propose, build no billing. Provider APIs stay in `revenuecat` or `stripe`; no provider, tier, price or trial is implied here. Store and legal rules are checked against current official sources during implementation.

## Always

- Show real value first where it fits; say what is included, optional and hardware or platform dependent.
- Price, currency, period, renewal, trial or introductory terms, cancel and refund language before consent; full charge and next charge beside the action. A paid introductory period is not a free trial.
- Accessible dismissal and free or owned access where approved. Never gate safety information or already-owned features.
- No fake popularity, scarcity or countdown, hidden limits, blurred bait, obstructed cancellation, repeated offers after a decline, or targeting of distress.
- Entitlement comes from the backend or provider, verified and replay safe. Show pending, failed, cancelled, restored, refunded, revoked, expired, offline and unknown as what they are; never a false premium state or a duplicate charge. No secrets or raw receipts in analytics; no live purchases in tests.

## Patterns

Choose the few that remove real friction; record the IDs or NONE and the source of the offer data.

| ID | Pattern | Accept only when |
|---|---|---|
| PW-01 | Tier comparison | Real distinct offers, no decoy, full charge and term |
| PW-02 | Trial timeline | Real unlock, reminder and charge dates from eligibility; reminder only if built |
| PW-03 | Cost at decision | Today's and the first future charge with cadence and renewal |
| PW-04 | Personalization | A real configured result; no invented outcome or pressure |
| PW-05 | Bundle | Genuine combined benefit and like-for-like savings math |
| PW-06 | Credible evidence | Verified, permitted proof; no guarantees |
| PW-07 | Normalized price | Unit price secondary to the full amount and period |
| PW-08 | Value visual | Authentic demo or chart; no unsupported forecast |
| PW-09 | Segment or usage tiers | Approved eligibility, transparent alternatives, no double charge |
| PW-10 | Before / after with cost | Actual or labeled illustrative; "nothing due today" only if true |
| PW-11 | Free versus paid | Real catalog comparison, free continuation, expired and unknown states |
| PW-12 | Code redemption | User initiated, eligibility and expiry checked, idempotent, clear errors |
| PW-13 | Prepaid or metered units | Real-money price, unit math, balance, expiry, idempotent debit; no random reward or child-targeted pressure |

B2B seats and invoices, marketplaces, payouts and hardware billing only when approved.

Test: eligible and ineligible trial, selected product ID, pending, failed, duplicate webhook, restore, cancel, refund, revoke, offline price unavailable, accessible comparison. A mock purchase is not a transaction.
