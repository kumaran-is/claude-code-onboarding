# Flutter layout constraints and overflow diagnosis

Use when `RenderFlex overflowed`, unbounded height/width, `ParentDataWidget` errors, nested scrollables, keyboard insets, or text-scale overflow. Tokens and `material_ui` still apply — no raw `Colors`, no magic spacing. A preview or resized browser is **not** native evidence. Screen changes after a layout fix still run the MFRI score in `mfri-scoring.md` first.

Adapted from official `flutter-fix-layout-issues` / `flutter-build-responsive-layout` (flutter/agent-plugins `ff6d472`, BSD-3-Clause) and rewritten for this kit. Official skill bodies never named MCP tools; this file uses Dart MCP **1.2.2** names.

## Constraint rule

Constraints go down. Sizes go up. Parent sets position.

## Error → fix

| Signature | Cause | Fix |
|---|---|---|
| Vertical viewport was given unbounded height | `ListView`/`GridView` in a `Column`/`Row` with unbounded main axis | `Expanded` (flex parent) or a bounded `SizedBox`/`ConstrainedBox`. Prefer `ListView` in `Expanded`, not `shrinkWrap: true` as a default (cost) |
| InputDecorator unbounded width | `TextField` in a `Row` | Wrap the field in `Expanded`/`Flexible` |
| RenderFlex overflowed | Child bigger than parent | `Expanded`/`Flexible` + wrapping `Text`; or allow scroll. Check 200% text scale |
| Incorrect use of ParentData widget | `Expanded` not under `Flex`; `Positioned` not under `Stack` | Move the widget to the required parent |
| RenderBox was not laid out | Cascade | Ignore; fix the first unbounded/overflow error above it |
| Nested scrollables | `ListView` inside `ListView` | Inner: `shrinkWrap: true` + `NeverScrollableScrollPhysics`, or one `CustomScrollView` + slivers |
| Keyboard covers fields | Two owners of `viewInsets` | One owner: `MediaQuery.viewInsetsOf` or a single `Scaffold` that resizes. See UIUX-31–36 |
| Safe area double-padded | AppBar + nested `SafeArea` | One owner per edge |
| Overflow at large text | Fixed-height rows | `maxLines` + ellipsis or wrap; test `TextScaler.linear(2)` on 320 dp |

`Flexible` is `FlexFit.loose` (child may be smaller than leftover space). `Expanded` is `FlexFit.tight` (child must fill leftover space). Flex factors are **ints**.

## Closed-loop (layout)

1. Launch the app on the authorized emulator/simulator.
2. `dtd` `listDtdUris` → `connect` (app working dir only).
3. `get_runtime_errors` — copy the **first** layout exception, not “RenderBox was not laid out”.
4. `widget_inspector` `get_widget_tree` `summaryOnly: true` — find the Flex/scrollable.
5. Apply the table fix with `AppSpacing` / `Theme.of(context).colorScheme` / `textTheme`.
6. Batch edits → `hot_reload` (UI-only) → re-read errors (expect empty) → widget test for the constraint.
7. Keyboard cases: also pump `viewInsets`; do not hot-reload native keyboard flags.

Reload success is not proof. Proof = no runtime exception + test (or Maestro if it is a device inset bug).

## Responsive (token-safe)

- Break on **constraints**, not `Platform` or orientation alone: `LayoutBuilder` and `MediaQuery.sizeOf`.
- One width scale from `DESIGN.md` / `AppSpacing`. Do not copy official `600.0` literals unless that token exists in the project.
- Phone: single column. Wider: `Row` with a bounded sidebar (`ConstrainedBox`). Grids: `SliverGridDelegateWithMaxCrossAxisExtent` with a token max extent.
- Do not lock orientation to “fix” overflow.
- 48 dp minimum targets (house); 200% text; both brightnesses.

## Official anti-patterns (do not import)

- `Colors.teal` / `Padding(padding: EdgeInsets.all(8.0))` in examples — use tokens.
- `package:flutter/material.dart` — use `material_ui`.
- Treating Widget Previewer or a desktop window resize as Android/iOS evidence.
