# UI Design Tokens

## Spacing Tokens
```dart
class AppSpacing {
  static const double xs = 4;
  static const double sm = 8;
  static const double md = 16;
  static const double lg = 24;
  static const double xl = 32;
  static const double xxl = 48;
}
```

## Radius Tokens
```dart
class AppRadius {
  static const double none = 0;
  static const double sm = 4;
  static const double md = 8;
  static const double lg = 16;
  static const double xl = 24;
  static const double full = 999;
}
```

## Size Tokens
```dart
class AppSize {
  static const double iconSm = 16;
  static const double icon = 24;
  static const double iconLg = 32;
  static const double touchTarget = 48;
  static const double avatar = 40;
  static const double avatarLg = 64;
}
```

## Theme Usage

### Colors
```dart
// Never
Color(0xFF2196F3)
Colors.blue

// Always
Theme.of(context).colorScheme.primary
Theme.of(context).colorScheme.onSurface
Theme.of(context).colorScheme.surfaceContainerHighest
```

### Typography
```dart
// Never
TextStyle(fontSize: 16, fontWeight: FontWeight.bold)

// Always
Theme.of(context).textTheme.titleMedium
Theme.of(context).textTheme.bodyLarge?.copyWith(
  fontWeight: FontWeight.bold,
)
```

## Responsive Breakpoints

| Breakpoint | Width | Layout |
|------------|-------|--------|
| Mobile | < 600px | Single column |
| Tablet | 600-1199px | Two columns |
| Desktop | >= 1200px | Multi-column |

```dart
class ResponsiveLayout extends StatelessWidget {
  @override
  Widget build(BuildContext context) {
    return LayoutBuilder(
      builder: (context, constraints) {
        if (constraints.maxWidth >= 1200) {
          return DesktopLayout();
        } else if (constraints.maxWidth >= 600) {
          return TabletLayout();
        }
        return MobileLayout();
      },
    );
  }
}
```

---

## Design Token Taxonomy (7 Categories)

Each category is shown with its Flutter (Dart) and Angular (Tailwind / UI-mode) equivalent.

### 1. Color Tokens (3-Tier Hierarchy)

```
Primitive → Semantic → Component
```

- **Flutter:** `ThemeData.colorScheme` exposes Material 3 color roles — `primary`, `onPrimary`, `secondary`, `surface`, `error`, `surfaceContainerHighest`, etc.
- **Angular:** no hand-written primitive/semantic CSS layer and no hex values; the workspace UI mode (`bash .claude/scripts/angular-ui-mode.sh detect`) names the one authority (`design-system/reference/token-governance.md` §1):
  - `daisyui`: role colours (`--color-primary`, `--color-base-100`…) live in `@plugin "daisyui/theme"` blocks in `src/styles.css` (`angular-spa/reference/daisyui-v5-components.md`); components use `bg-primary`, `text-base-content`.
  - `spartan`: the `:root` / `:root.dark` CSS variables `init --theme` writes, mapped in `@theme inline` (`angular-spa/reference/ui-mode-selection.md` §3); components use `bg-primary`, `text-muted-foreground`.
  - `hybrid`: daisyUI's theme owns the values and Spartan's variables are mapped onto it (`ui-mode-selection.md` §6).
- **Rule:** NEVER use primitive colors directly in components — always go through the semantic layer.

### 2. Spacing Tokens

- **Flutter:** `AppSpacing.xs/sm/md/lg/xl/xxl` (see above). All values follow a 4px base scale.
- **Angular (all UI modes):** no `--space-*` px variables; spacing is the Tailwind scale (`token-governance.md` §1). Tailwind 4: the scale is one multiplier, `@theme { --spacing: 0.25rem; }`, so `p-2` = 8px, `p-4` = 16px, `p-6` = 24px. Numeric utilities **are** the token scale. Never define `--spacing-xs/sm/md/lg/xl` inside `@theme`: Tailwind then compiles `max-w-md` to `max-width: var(--spacing-md)` and every `max-w-*` container collapses (verified, Tailwind 4.3.5). Details: `tailwind-patterns` §2.

### 3. Typography Tokens

- **Flutter:** `Theme.of(context).textTheme.*` — 15 roles from `displayLarge` down to `labelSmall`. Never use raw `TextStyle(fontSize: ...)`.
- **Angular (all UI modes):** the Tailwind type scale is the token set: `text-sm`/`text-base`/`text-lg`, `font-semibold`. Only the font families are app-defined, once, in `@theme` (`--font-sans`, `--font-mono`); no hand-written `--font-size-*` layer (`token-governance.md` §1). Never use hardcoded `px` font sizes in Angular component CSS.

### 4. Border & Radius Tokens

- **Flutter:** `AppRadius.sm/md/lg/xl/full` (see above).
- **Angular:** Tailwind radius utilities (`rounded-sm`, `rounded-md`, `rounded-lg`, `rounded-full`); no px `--radius-*` layer. Component radii belong to the UI-mode authority: daisyUI's `--radius-box` / `--radius-field` / `--radius-selector` in `@plugin "daisyui/theme"`, Spartan's `--radius` variable (`spartan/customization.md`; hybrid maps it to `--radius-box`, `ui-mode-selection.md` §6).

### 5. Shadow Tokens

- **Flutter:** `Theme.of(context).cardTheme.elevation` for card elevation, or `BoxShadow` via `ThemeData` extensions. Never hardcode `BoxShadow` values inline.
- **Angular:** Tailwind shadow utilities (`shadow-sm`, `shadow-md`, `shadow-xl`) and focus rings via `ring-*` on semantic colours (`focus-visible:ring-2 ring-primary`); no hand-written `--shadow-*` values.

### 6. Motion Tokens

- **Flutter:**
  ```dart
  const Duration fast   = Duration(milliseconds: 150);
  const Duration normal = Duration(milliseconds: 200);
  const Duration slow   = Duration(milliseconds: 300);
  ```
  Always respect `MediaQuery.disableAnimationsOf(context)` — skip or shorten animations when true. Start/stop looping
  controllers in `didChangeDependencies`, not in `build()`, because the setting can change while the screen is open.
- **Angular:** Tailwind transition utilities (`duration-150`, `duration-200`, `duration-300`, `ease-out`) and the `motion-safe:` / `motion-reduce:` variants (`motion-reduce:transition-none`) to honour `prefers-reduced-motion`.

### 7. Z-Index Tokens (Angular Only)

Flutter uses `Stack` and `Overlay` for layering — there are no z-index tokens.

Use Tailwind `z-*` utilities (`z-10` … `z-50`) and keep the layering order in one place; daisyUI and Spartan overlays (modal, dropdown, tooltip) already set their own stacking, so do not add a parallel `--z-*` scale.

---

## Token Naming Convention

Component token format (both platforms):

```
{component}-{property}-{variant?}-{state?}
```

| CSS Variable | Flutter equivalent |
|---|---|
| `--button-bg-primary` | `colorScheme.primary` |
| `--button-bg-primary-hover` | `colorScheme.primary.withValues(alpha: 0.9)` |
| `--input-border-color-focus` | `colorScheme.primary` |
| `--card-surface` | `colorScheme.surfaceContainerHighest` |

---

## Theme Switching

### Angular (per UI mode)

Light and dark values live in the mode's one token authority (`design-system/reference/token-governance.md` §1), never in a hand-written `:root[data-theme="dark"]` block:

| UI mode | Dark switch | Where the values live |
|---|---|---|
| `daisyui` | `data-theme` on `<html>` | `@plugin "daisyui/theme"` blocks (`angular-spa/reference/daisyui-v5-components.md` → Theme System) |
| `spartan` | `.dark` class on `<html>` | `:root` / `:root.dark` variables written by `init --theme` (`angular-spa/reference/ui-mode-selection.md` §3) |
| `hybrid` | `data-theme` drives both | daisyUI theme, Spartan variables mapped onto it (`ui-mode-selection.md` §6) |

### Flutter (ThemeData / brightness)

```dart
// import 'package:material_ui/material_ui.dart';  (Flutter >= 3.47; flutter/material.dart is deprecated)
const brandSeed = Color(0xFF1565C0); // ignore-design: the single brand seed

MaterialApp(
  themeMode: ThemeMode.system, // or .light / .dark
  theme: ThemeData(
    colorScheme: ColorScheme.fromSeed(seedColor: brandSeed),
  ),
  darkTheme: ThemeData(
    colorScheme: ColorScheme.fromSeed(
      seedColor: brandSeed,
      brightness: Brightness.dark,
    ),
  ),
)
```

---

## Theme Wiring Checklist — A Token That Reaches No Surface Is Not a Token

- Every token family must be consumed by the matching `ThemeData` sub-theme (`dialogTheme`, `inputDecorationTheme`, `snackBarTheme`, `bottomSheetTheme`, `cardTheme`, `appBarTheme`, button themes). An omitted sub-theme silently hands the surface back to Material defaults (e.g. the default dialog radius).
- In a theme, use the semantic alias (`radius.input`, `radius.dialog`), not a foundation step (`radius.medium`).
- Several theme text-style slots (e.g. `snackBarTheme.contentTextStyle`) replace Material's default rather than merge. A colour-only `TextStyle(color: ...)` there drops the type scale; build from `textTheme.<role>!.copyWith(...)`. Verify per slot against the SDK docs.
- Pin the wiring with a theme test that asserts the rendered property equals the token (never a literal) in light and dark, at a compact and a wide width.
- One canonical scale per token family. Never add a duplicate under another name or keep a "legacy" scale beside the canonical one; add the new token, migrate every caller and delete the old one in the same change.

## Semantic Colour, Shadow and Font Rules

- Use the scheme's error role for system/validation errors. Business-negative outcomes (overdue, declined) use a separate semantic token if the theme defines one. A neutral state (inactive, vacant) is neutral, not red.
- Amounts default to the normal on-surface colour; use positive/negative only when the meaning changes.
- Do not branch on `Theme.of(context).brightness` for colour values; tokens already resolve per theme. The one sanctioned branch is a map basemap style, at the component boundary.
- Chrome drawn over a photo, map or scrim uses a theme-invariant "on-scrim" colour; a normal `on-surface` role flips dark and vanishes on black.
- Dark theme: small-blur shadows are invisible on dark/OLED backgrounds. Define a floor (for example card blur >= 24, elevated >= 32) and assert it in the theme test.
- Fonts bundled in a separate package: every `TextStyle`/`TextTheme.apply` that sets `fontFamily` must also pass `package: '<pkg>'`, or the platform font renders silently (build green, typography wrong). Do not redeclare fonts in app pubspecs.
- Icons: wrap them in one app-level icon widget and one icon-button that guarantees a 48x48 hit area and requires a semantics label. Use "filled" weight only for active/selected states, and check a new glyph's fill variant on a device (regular and fill fonts can disagree at a codepoint).

## Accessibility: WCAG Contrast Requirements

| Context | Minimum ratio |
|---|---|
| Normal text (< 24 CSS px, or < 18.66 px bold) | 4.5:1 (1.4.3, AA) |
| Large text (≥ 24 CSS px = 18 pt, or ≥ 18.66 px = 14 pt bold) | 3:1 (1.4.3, AA) |
| UI components and graphics (input borders, icons, focus rings) | 3:1 (1.4.11, AA) |
| High-contrast theme target (WCAG AAA, 1.4.6) | 7:1 |

**daisyUI 5 secondary ("muted") text.** Opacity on `text-base-content` is a contrast decision. Measured with axe-core 4.14.1 `color-contrast` in Chromium against the default daisyUI 5.8.2 themes:

| Class | `base-100` light | `base-100` dark | `base-300` light |
|---|---|---|---|
| `text-base-content/40` | 2.52:1 FAIL | 3.56:1 FAIL | — |
| `text-base-content/50` | 3.4:1 FAIL | 4.73:1 pass | — |
| `text-base-content/60` | 4.66:1 pass | 6.16:1 pass | 4.39:1 FAIL |
| `text-base-content/70` | 6.56:1 pass | 7.91:1 pass | 6.11:1 pass |

`text-error` (default light theme) on `base-100` measures 2.87:1: **fails** for error text. Use body text with an "Error:" prefix, or a darker custom `--color-error`. The default dark theme passes.

Use `/60` as the floor on `base-100` and `/70` on `base-200`/`base-300` or any tinted surface. Lower opacities are fine only for decorative or disabled elements. Re-run the axe check for every custom theme, in light and dark.

Flutter: `ColorScheme.fromSeed` generates Material 3 tonal palettes designed to meet WCAG AA by default. Do not override role colors with arbitrary hex values — doing so breaks the contrast guarantees.
