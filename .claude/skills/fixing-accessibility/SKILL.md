---
name: fixing-accessibility
description: Fix mode for known accessibility violations in web (Angular, React) or Flutter code — applies minimal, targeted fixes against the canonical WCAG 2.2 AA checklist in accessibility-audit. Use when a review, axe run or screen-reader test has already reported a specific violation to fix. For audits and test setup use accessibility-audit.
argument-hint: "[file]"
metadata:
  triggers: fix accessibility, fix a11y, fix aria, fix contrast, fix focus, fix target size, accessibility fix
  related-skills: accessibility-audit, angular-spa, flutter-mobile
  domain: accessibility
  role: specialist
  scope: implementation
  output-format: code
  last-reviewed: "2026-12-06"
---

## Iron Law

Fix only the reported violation. Never refactor unrelated code during an accessibility fix. Prefer native HTML or widget semantics over ARIA workarounds.

# Fixing Accessibility

Fix mode for the `accessibility-audit` skill. The checklist, severity scale, target-size policy and test tooling all live in `.claude/skills/accessibility-audit/reference/wcag22-checklist.md`. This skill does not keep a second copy.

## Invocation

**Request:** $ARGUMENTS

Load `accessibility-audit` first (canonical checklist).

- `/fixing-accessibility <file>`: detect the target (`*.dart` = Flutter; `*.html`, `*.component.ts`, `*.tsx`, `*.jsx`, `*.css`, `*.scss` = web), dispatch the `accessibility-auditor` agent (read-only) on the file, then fix each CRITICAL and HIGH finding with the process below. List MEDIUM and ADVISORY findings for the user.
- `/fixing-accessibility`: session mode. Before writing any interactive element, apply the checklist rows for accessible names, keyboard access, focus (route change, dialogs, focus not obscured), forms and errors, contrast and target size (≥ 24×24 CSS px is AA; 44 px web and 48 dp Android are house/platform recommendations), plus the 2.2 additions (dragging alternatives, redundant entry, accessible authentication).

Token compliance: run `/lint-design-system` alongside for the full UI gate.

## Process

1. Read the finding (file:line, criterion) and the file itself.
2. Look up the criterion row in the canonical checklist and apply its Web or Flutter column.
3. Make the smallest change that fixes it:
   - Prefer a native element (`<button>`, `<label for>`, `<dialog>` + `showModal()`, `fieldset/legend`) over ARIA.
   - Do not add ARIA when native semantics already solve the problem.
   - Do not migrate UI libraries unless asked.
4. Re-test the specific criterion: the axe rule in Playwright for web (tags include `wcag22aa`), the guideline matcher in `flutter test` for Flutter, or the manual check from checklist §4. Pick tools per target (`.claude/rules/testing-tool-selection.md`; Flutter device flows use Maestro). Show the command and its output. If you cannot run it, mark it NOT RUN.
5. Flutter remediations: smallest `Semantics` / target-size / contrast-token change via `flutter-mobile`. After a running-app fix, batched `hot_reload` then re-inspect semantics — not a conformance claim. Native tree (Maestro/Mobile Next) is separate from `meetsGuideline`.
6. For a fresh review of the change, dispatch the `accessibility-auditor` agent (read-only).

## Output

```
## Accessibility Fix: <file>
| Severity | SC | Line | Snippet | Fix | Re-test (command → result, or NOT RUN) |
Manual checks M1–M7: PASS / FAIL / NOT RUN
Result: no automated violations; manual checks required | FINDINGS | BLOCK
```

Never report "compliant" from automated results.
