# UI/UX and engineering bar → toolkit homes

Do not copy design guidance into always-loaded rules. Apply it by routing to installed files; every row below resolves inside this toolkit.

| Topic | Toolkit home |
|---|---|
| North star and invariants (truthful state, accessibility, one source of authority) | `design-system/SKILL.md` pre-flight; `ux-principles-core.md` (12 always-on rules) |
| DESIGN.md authority, precedence, exceptions, upgrades | `design-md-governance.md` |
| Atomic Design, smart/dumb components | `atomic-decision-tree.md`; Angular `smart-dumb-components.md` |
| Truthful async UI (loading, empty, error, offline, pending) | `interaction-contracts.md` §6b |
| Refresh, pagination, realtime, lifecycle recovery | `interaction-contracts.md` §6c–6d |
| Journeys and screens | this skill G0/G2; `feature-forge` if a backlog is requested |
| Colour, type, space, icons, motion tokens | `token-governance.md`; Flutter `ui-standards-tokens` |
| Visual hierarchy, density, copy, onboarding (UIUX-01–40) | `ux-principles-core.md` |
| Accessibility | `accessibility-audit` + `accessibility-auditor` |
| Roles, privacy, step-up, deep links, bulk actions, AI/generated UI (UIUX-59–70) | `trust-safety-ai.md`; `web-security.md` for `/login` |
| Performance | `web-performance-optimization`; Flutter polish refs |
| Localization, RTL, pseudo-locale | `i18n-rtl-intl.md` |
| Framework and UI library scaffolds | `/scaffold-flutter-app`, `/scaffold-angular-app`, `/scaffold-react-app` |
| Definition of done and tests | `/verify`; Playwright vs Maestro per `testing-tool-selection.md` |
| Governance and review | `/lint-design-system`; `ui-standards-expert`; `design-system-reviewer` |
| Google Labs DESIGN.md format | this skill G4; https://github.com/google-labs-code/design.md |

Reviewers to dispatch (existing, do not create new ones): `ui-standards-expert`, `design-system-reviewer`, `accessibility-auditor`, `architect`, `code-reviewer`, `security-reviewer`, `riverpod-reviewer` (Flutter), `reality-checker` before merge of UI.
