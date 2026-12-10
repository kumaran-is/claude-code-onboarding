# Hard policy, machine enforcement and scope

Owner of the non-negotiable design rules per stack, how they are enforced, and what is in or out of scope. Hookify rules warn at write time (advisory: the write still happens); `check-design-system.py` (`/lint-design-system`, `/verify`) is the blocking check. Exceptions: `design-md-governance.md` §6 (single owner).

## Hard policy (all stacks)

### Colors
- NEVER hardcode hex values (`#3b82f6`, `Color(0xFF...)`) or `rgb()`/`rgba()`/`hsl()`/`hsla()` literals.
- **Flutter:** `Theme.of(context).colorScheme.*`; `Color.withOpacity` is deprecated, use `withValues(alpha: ...)`. State colours use `WidgetStateProperty`/`WidgetState` (`MaterialStateProperty` is deprecated). Import widgets from `package:material_ui/material_ui.dart` (Flutter >= 3.47).
- **Angular:** the UI mode's semantic tokens: daisyUI (`bg-primary`, `text-base-content`); Spartan / hybrid (`bg-primary`, `text-muted-foreground`; hybrid maps Spartan variables onto daisyUI's theme).
- **React:** shadcn semantic tokens (`bg-primary`, `text-muted-foreground`) from `src/index.css`.

### Spacing
- NEVER raw numeric spacing in Flutter (`EdgeInsets.all(16)`) or arbitrary web values (`p-[13px]`, `style="margin: 12px"`).
- **Flutter:** `AppSpacing.xs/sm/md/lg/xl/xxl`. **Web:** Tailwind 4 numeric utilities (`p-4`, `gap-2`, `mt-6`) are the token scale (multiples of `--spacing`), or daisyUI component spacing.

### Typography
- NEVER raw font sizes (`TextStyle(fontSize: 14)`, `text-[14px]`). **Flutter:** `Theme.of(context).textTheme.*`. **Web:** the Tailwind typography scale (`text-sm`, `text-lg`, `text-xl`).

### Forms
- NEVER an input without a form binding or a visible, associated label.
- **Web:** daisyUI 5 form classes (`fieldset`, `label`, `input`, `select`, `validator`) plus a form binding (`formControlName`, `[formField]` (Signal Forms, stable in Angular 22), `ngModel`, or the React form library). daisyUI 4 names (`form-control`, `label-text`, `*-bordered`) emit no CSS in v5. **Flutter:** shared form field wrapper widgets.

### Touch targets
- WCAG 2.5.8 (AA) floor: 24×24 CSS px on every stack; below it is an accessibility failure. House / platform standard: 44×44 CSS px web, 48×48 dp Flutter (iOS 44×44 pt); a miss that is still ≥ 24 px is a design finding, not a WCAG failure. Full policy: `accessibility-audit/reference/wcag22-checklist.md` §1.

### Inline styles
- NEVER `style="..."` in Angular templates (use Tailwind utilities or SCSS) or inline `Style` widgets in Flutter (use theme extensions).

## Machine enforcement

### Hookify rules (warn on Write/Edit by Claude; advisory, never a gate)

| Rule | Stack | What it catches |
|---|---|---|
| `hookify.design-no-hardcoded-colors-dart` | Flutter | `Color(0xFF...)`, `Colors.blue` |
| `hookify.design-no-raw-spacing-dart` | Flutter | `EdgeInsets.all(16)`, `SizedBox(height: 8)` |
| `hookify.design-no-raw-textstyle-dart` | Flutter | `TextStyle(fontSize: N)` |
| `hookify.design-no-hex-angular` | Web (Angular, React) | `bg-[#...]`, `color: #...`, `rgb()`/`hsl()`/`oklch()` literals (token/theme stylesheets excluded) |
| `hookify.design-no-raw-spacing-angular` | Web (Angular, React) | arbitrary `p-[13px]`, `gap-x-[1.1rem]`, inline `style="margin: 12px"` (numeric `p-4` is allowed: it is the scale) |
| `hookify.design-no-raw-typography-angular` | Web (Angular, React) | `text-[14px]`, `font-[...]`, `font-size: N` |
| `hookify.design-no-raw-form-inputs` | Angular | `<input>`/`<select>`/`<textarea>` without `formControl`, `formField` or `ngModel` (checkbox, radio, file and button types allowed) |
| `hookify.design-tier-comment-{dart,angular,react}` | All | shared-library component written without a line-1 `// Tier: Atom\|Molecule\|Organism` (full-file writes) |
| `hookify.design-presentational-imports` | All | shared-library component importing state, data access or feature code |

Dart rules skip token-definition files (`tokens/`, `theme/`, `typography/`, `app_colors.dart`, `*_theme.dart`); web rules skip `*token*`/`*theme*` stylesheets. All rules respect `ignore-design: <reason>` on the same line or the line above (reason required). Label association is an accessibility check, not a regex check: use `accessibility-auditor`.

### Lint commands

`/lint-design-system` runs `python3 .claude/scripts/check-design-system.py --root .` (blocking, all three stacks, selftest first); `dart analyze` (Flutter); `ng lint` (Angular).

### UI gate (extends `verification-before-completion/reference/quality-gates.md` UI section)

- [ ] Tokens only for colour, spacing and type; touch targets ≥ 24×24 CSS px (house 48 dp / 44 px)
- [ ] Every async region implements the §6b state matrix (cold loading, cached refresh, empty, error with and without data, offline)
- [ ] `/lint-design-system` run with zero violations; exception markers reviewed
- [ ] Screen/route map updated in the same PR when a named screen was added, removed or renamed (`check-design-route-parity.py`; N/A if the repo has no map yet)
- [ ] Shared-library components carry a line-1 tier and are presentational; each data screen records its refresh strategy (§6c)

## Shared component documentation

Document every shared component with its tier (Atom / Molecule / Organism), every state (default, hover, focus-visible, disabled, loading, error), both themes, 200% text, one RTL rendering, and accessibility notes (name, role, keyboard). Structure is reviewed by `design-system-reviewer`; accessibility by `accessibility-auditor`.

## Scope

| Surface | Status | Rationale |
|---|---|---|
| Logged-in app screens (Flutter, Angular, React) | ENFORCED | Primary user experience |
| Shared/reusable components, theme definitions | ENFORCED | Foundation and single source of token truth |
| Admin panels / internal tools, legacy pages to be replaced, marketing pages | DEFERRED | Enforce on a dedicated redesign pass, on the new version only, or where creative direction conflicts with app tokens |
| Test files, generated code (`*.g.dart`, `*.freezed.dart`) | EXCLUDED | Raw values aid assertions; machine-authored |

| Stack | Included | Excluded |
|---|---|---|
| Flutter | `lib/` of every package/app | `test/`, `*.g.dart`, `*.freezed.dart`, token/theme files, build output |
| Angular | `src/` | `node_modules/`, `*.spec.ts`, token/theme stylesheets, CSS custom-property definitions, Spartan `libs/ui/` |
| React | `src/` | `*.test.tsx`, `*.stories.tsx`, `src/components/ui/` (shadcn, CLI-owned), CSS custom-property definitions |
