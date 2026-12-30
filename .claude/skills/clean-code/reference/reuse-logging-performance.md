# Reuse, abstraction threshold, logging and performance standards

Owner of the detail behind `.claude/rules/code-standards.md` (DRY, Rule of Three, Logging, Performance). The rule keeps the one-line statements; load this when deciding whether to extract, what to log, or how to approach a performance claim.

## DRY enforcement

Before writing ANY code: (1) does this logic exist in shared/common utilities? If yes, import it. (2) will another module need it? If yes, create it in shared utilities first. Forbidden: inline utility logic when a shared version exists; duplicating logic across files.

| Metric | Target | Action |
|---|---|---|
| File size | ~400–500 lines | Extract when hard to navigate |
| Duplicate code blocks | 0 | Extract to shared |
| Inline utilities | 0 | Move to shared |

## Rule of Three: when to abstract

| Occurrences | Action |
|---|---|
| 1 use | Inline: no abstraction |
| 2 uses | Accept the duplication: abstracting now is premature |
| 3+ uses | Create a shared utility/service: the pattern is proven |

Why: at 1–2 uses you are guessing the interface; at 3 the correct abstraction is usually obvious. Exception: a shared utility already under 50 lines and used consistently may be extracted at 2 uses (not required). Review check before approving a new helper, service or base class: "Is this abstraction backed by 3+ actual use cases today?" If not, inline it.

## Logging standards

- Structured: every log carries context (user type, action, timestamp). Centralized: one logging utility. Leveled: debug, info, warn, error.
- Log all error conditions with full context, and sync operations (start, success, failure).
- NEVER log sensitive data (passwords, tokens, PII).
- No `print()` or `console.log` in production code (hard STOP in `first-principles.md` Layer 1).

## Performance

Never optimize without evidence: profile first (Chrome DevTools for Angular/React, Flutter DevTools for mobile, JProfiler/VisualVM for Java, `EXPLAIN ANALYZE` and index checks for queries). Correct first, then profile, then optimize the proven bottleneck. Quantify: "Reduced load time from 1200 ms to 400 ms", not "made it faster". Measure before and after, or do not optimize.

**Budgets before building.** For each UI target record the numbers a change must not exceed (for example cold start, p95 frame or interaction time, initial JS or app size, p95 API latency) in the project's own docs, then measure them on a representative low-end profile rather than the developer machine: a low-RAM Android device or emulator, or Chrome DevTools with 4x CPU and Slow 4G throttling. A budget without a measured number on that profile is NOT RUN, not PASS.
