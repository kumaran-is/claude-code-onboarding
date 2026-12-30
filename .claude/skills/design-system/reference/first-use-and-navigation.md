# First-use flows and navigation (conditional)

Load only when an approved story changes a welcome, tour, setup or first-value flow, or navigation and information architecture. An unrelated story loads neither. This concerns the product's end users, not installing a developer tool. Choose the few patterns that solve the actual problem; none is mandatory, and an adequate flow is a successful "no change". Visual and accessibility rules stay with `design-system` and `accessibility-audit`.

## Decision brief (in the story or plan)

User and outcome; required and optional steps; chosen pattern IDs or NONE with rejected alternatives; permissions and providers; state, error and return flow; owning screen or story; success measure and tests.

## First-use patterns

| ID | Pattern | Accept only when |
|---|---|---|
| ONB-01 | Outcome-first welcome | A real product promise and useful primary action; no empty marketing or long splash |
| ONB-02 | Progressive disclosure | Necessary steps only, truthful progress, Back/Skip where authorized |
| ONB-03 | Value demonstration | Real or clearly labeled sample; never an invented outcome |
| ONB-04 | Personalization | Only inputs that change the experience, with defaults or skip and a retention rule |
| ONB-05 | Agency | Guest or direct entry, or mandatory identity, as approved; real prerequisites explained |
| ONB-06 | Role and capability adaptation | Account or tenant role, locale, access and connectivity; no unapproved promises |
| ONB-07 | Trust | Original brand and substantiated proof |
| ONB-08 | Just-in-time permission | Why before the system prompt; deny, defer, restrict, revoke and recheck; approved fallback; never bypass or simulate approval |
| ONB-09 | Setup and status | Real prerequisites, idempotent registration or pairing, retry, explicit partial, error and timeout states |
| ONB-10 | First meaningful value | A verified useful result; "set up" is distinct from "activated" and from "unverified" |
| ONB-11 | Persistence and replay | Draft separate from committed state, resume after process death, account isolation, replay without resetting data |
| ONB-12 | Accessible adaptive UI | Tokens and semantics, keyboard, safe areas, large text, reduced motion |
| ONB-13 | Optional commerce | Only if approved (`offer-and-paywall-patterns.md`); no forced premium continuation |
| ONB-14 | Measurement | Activation and time to first value from approved data (`titan-methodology/reference/growth-retention-acquisition.md`) |

Returning users are not forced through the first-use flow. Offline or unknown is never shown as success.

Test: guest and required identity; permission allow, deny, defer and revoked; interrupted and resumed flow; duplicate submission; stale or corrupted draft; sample distinct from real value.

## Navigation and information architecture

Match navigation to task frequency, hierarchy and viewport. No fixed tab count, no universal sidebar, no new router.

| Pattern | Use only if |
|---|---|
| Bottom bar / tabs | Few stable, frequent peer destinations |
| Stack / back | Hierarchy or focused detail |
| Contextual overflow | Secondary actions; never hide essential navigation |
| Profile / settings hub | Infrequent utilities, privacy, help, account |
| Modal sheet / dialog | A brief bounded choice, not alternate navigation |
| Modal drawer | A broader hierarchy that direct navigation cannot serve |
| Rail / persistent sidebar | Enough width and frequent destinations or a real workspace hierarchy |
| List/detail or support pane | Related tasks benefit from simultaneous context |
| Minimal chrome | A focused task with an accessible exit |

Record sidebar YES, NO or DEFER with the route inventory and the simpler alternatives rejected.

Keep: deep links cold and warm (allowlisted parameters, current role, tenant and entitlement; safe fallback for stale or unauthorized links, no open redirect), back stack and native or predictive Back, selected tab, scroll, filters and drafts across resize and rotation, focus and modal state, account switching. One canonical route model and selected state; visible labels; selection not by color alone.

Test: compact and wide, resize and restore, unauthorized deep link, offline, account switch, keyboard and screen reader route announcement. A browser viewport is not native evidence (`.claude/rules/testing-tool-selection.md`).
