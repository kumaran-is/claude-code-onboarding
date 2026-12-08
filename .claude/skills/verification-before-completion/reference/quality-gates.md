# Quality gates, spec conformance and confidence levels

Owner of the per-workflow completion checklists and the research-claim confidence format. The always-loaded `.claude/rules/verification-and-reporting.md` keeps the **Feature / PR Gate**, the review severity policy and the evidence rules; everything below loads when you verify that kind of work. If ANY gate item is NO, do not declare done: state which items are open.

## Spec conformance (when a plan or spec exists for the feature)

```
- Completeness: All WHEN/THEN scenarios from spec covered? [YES/NO — list uncovered]
- Correctness: Behavior matches spec intent, not just "code exists"? [YES/NO — evidence]
- Coherence: Design decisions from plan reflected in code structure? [YES/NO — evidence]
- Constraints: All non-functional requirements met? [YES/NO — list violated]
```

Skip this when no spec or plan document exists for the feature.

## Confidence levels on research claims

Every non-trivial claim from an external source (web search, MCP docs, code analysis, library behavior) carries an explicit level.

```
[HIGH] The `useEffect` cleanup function runs before the next effect and on unmount.
       Source: React docs (MCP-verified this session, react.dev/reference/react/useEffect)

[MEDIUM] This pattern should work with NestJS 12.x — the `@Module()` API hasn't changed
         in v10→v11 based on changelog review, but I haven't run it against this specific version.

[LOW] I believe this package supports tree-shaking, but I haven't verified the bundle output.
     You should confirm with `npm run build -- --stats` before relying on it.
```

| Level | Meaning | Requires |
|---|---|---|
| **HIGH** | MCP/docs verified this session, or tested with tool output | a source (file:line, MCP URL, or tool output in the same response) |
| **MEDIUM** | Adjacent knowledge, changelog review, or strong prior | a reason ("based on X", "changelog shows Y") |
| **LOW** | Best guess, memory-based, or not verified | an action item ("verify with Z before relying on this") |

Never present a LOW claim as HIGH (confabulation). If you cannot assign at least MEDIUM, say "I don't know" and propose how to find out.

## Architecture gate

- [ ] ADR (Architecture Decision Record) created for the key tech choice
- [ ] `architect` agent or `/design-architecture` command was used
- [ ] API contracts defined before implementation starts
- [ ] No circular dependencies introduced

## Database schema gate

- [ ] Migration is reversible (has both up and down)
- [ ] Indexes defined for expected query patterns
- [ ] `postgresql-database-reviewer` agent verdict = **SAFE TO APPLY** (running it and proceeding with open issues does not pass this gate)
- [ ] No direct table drops without explicit human approval

## UI / design system gate

- [ ] No hardcoded colors — all colors use theme tokens (Flutter: `colorScheme`, Angular: daisyUI semantic)
- [ ] No raw spacing values — all spacing uses semantic tokens (Flutter: `AppSpacing`, Angular: Tailwind scale)
- [ ] No inline TextStyles — all typography uses theme text styles
- [ ] Target size >= 24×24 CSS px (WCAG 2.2 AA); house standard 48dp (Flutter) / 44px (web)
- [ ] Project `DESIGN.md` sections read (or its absence reported); no invented brand values
- [ ] `/lint-design-system` exits 0 (tier on line 1, shared components presentational, one icon family)
- [ ] Exception markers (`// ignore-design: [reason]`) reviewed and justified

## Release / merge gate

Run `/review-code`, `/audit-security` and `/design-architecture` yourself with the Skill tool. Merging stays a human action.

- [ ] `/review-code` verdict = **APPROVE** (NEEDS_REVIEW requires written justification in PR; BLOCK = hard block)
- [ ] `/audit-security` verdict = **APPROVED** — Lock Document exists at `docs/approvals/security-YYYY-MM-DD-<commit>.md` (no file = audit was not run or failed; `/ship-check` will block without it)
- [ ] CLAUDE.md tech stack versions still accurate
- [ ] No TODOs or stub implementations in changed files
