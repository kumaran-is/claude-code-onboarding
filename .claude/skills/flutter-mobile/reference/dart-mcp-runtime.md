# Dart MCP runtime — capability matrix and closed-loop Flutter engineering

Canonical local Flutter/Dart runtime and analysis server: **`dart_mcp_server` 1.2.2** (BSD-3-Clause, Dart authors).  
Provisioning: `.mcp.json` must launch `dart run dart_mcp_server@1.2.2` (not unpinned `dart mcp-server`).  
Verified this session: `dart mcp-server --version` and `dart run dart_mcp_server@1.2.2 --version` both print `1.2.2` on Dart 3.14.2. Do not use dart-lang/ai `1.2.3-wip`.

House stack is unchanged: Riverpod 3, Freezed, Dio, GoRouter, `material_ui`, mocktail, Maestro-primary E2E. Official cookbook defaults (ChangeNotifier, `package:http`, mockito, Flutter Driver) are **REJECT**.

Live tool names and schemas are from Dart MCP **1.2.2** `tools/list` this session. Do not invent `get_widget_tree` / `launch_app` / `get_health` as top-level tools (those names appear in stale official skills). Widget tree: `widget_inspector` command `get_widget_tree`. Launch: `/scaffold-flutter-app` then `flutter run` / XcodeBuildMCP `build_run_sim` — **not** MCP `launch_app`.

Instructional policy is **not** a deterministic argument-level control. Server `--disable` is the boundary for high-risk tools. Agent `tools:` is a second, coarser filter. `--force-roots-fallback` is deprecated/hidden upstream and is **not** a control; do not pass it.

Enforcement tiers: **server-disable** (`-x`) · **keep-off** (default-off, do not `--enable`) · **instructional** (enabled; arguments not stripped by the server).

---

## 1. Capability matrix (1.2.2, this process)

| Tool | Default | Capability | Enforcement | House policy |
|---|---|---|---|---|
| `analyze_files` | on | Read diagnostics; **source mutation if `applyFixes: true`** (LSP `workspace/applyEdit` writes files). Live `readOnlyHint` is **true** and is a lie for that path | **argument-deny** (human-applied `check-dart-mcp-tool-args.sh` after allowlist+hash) | Diagnosis only. Omitted/`false` allowed; `true` and non-boolean denied. `/verify` owns `flutter analyze` exit code. Host deny is `check-dart-mcp-tool-args.sh` via PreToolUse. Cursor does not independently enforce that hook; native Claude Code lifecycle is NOT RUN unless verified on that host |
| `lsp` | on | Read (hover, signatureHelp, resolveWorkspaceSymbol) | instructional | Allowed: hover / signatureHelp / symbol search. No other commands exist |
| `dtd` | on | Session-state (`connect`/`disconnect`); lists local DTD URIs. Loopback `ws`/`wss` only in the server; no cwd binding | **argument-deny** for `connect` URI host; **instructional** for cwd match | Host deny: `connect` only `ws`/`wss` to `127.0.0.1` / `localhost` / `[::1]`. Cwd must still be this app (or `/tmp` fixture) — not encoded in the URI. No production VM |
| `hot_reload` | on | Application-state mutation (UI/code swap, optional `clearRuntimeErrors`) | **argument-deny** for `clearRuntimeErrors: true`; `appUri` instructional | After a **batched** `lib/` source change, authorized local debug app only. Do not clear the error buffer via reload |
| `hot_restart` | on | Application-state mutation (resets state, applies const/globals) | instructional | When `initState`, `main()`, provider signatures, or global/static init change. Not a clean rebuild |
| `get_runtime_errors` | on | Read (optional `clearRuntimeErrors` mutates the buffer) | **argument-deny** for `clearRuntimeErrors: true`; retrieve is allowed | Retrieve then diagnose. Do not paste secrets/PII from frames into logs or prompts |
| `widget_inspector` | on | Read tree/selection; `set_widget_selection_mode` mutates inspector UI | **argument-deny** for `set_widget_selection_mode`; get tree/selection allowed | Prefer `get_widget_tree` with `summaryOnly: true` |
| `pub_dev_search` | on | Network (pub.dev) | instructional | Read-only package search |
| `read_package_uris` | on | Read dependency source | **argument-deny** for non-`package:` schemes (including `file:` and `package-root:`) and secret-like paths after bounded percent-decode; remaining package-access is **not** a complete ACL | Preferred way to read `package:` lib sources. Host deny: `check-dart-mcp-tool-args.sh`. Secret-name filtering does not authorize which packages a caller may read. Native Claude Code PreToolUse is NOT RUN on Cursor |
| `roots` | on | Session-state (add/remove project roots); accepts any URI | **server-disable** | `-x roots`. Analysis uses client-supplied workspace roots only |
| `pub` | on | **Dependency mutation** (`add`/`remove`/`upgrade` plus get/deps/outdated). One tool, not per-subcommand | **server-disable** | Use Bash `flutter pub add pkg:x.y.z` with exact pins |
| `vm_service` | on | Privileged runtime (`callMethod` = arbitrary isolate RPC) | **server-disable** | Never production VM URIs |
| `rip_grep_packages` | on | Read search; **may download** `microsoft/ripgrep-prebuilt` | **server-disable** | Use `Grep` + `read_package_uris` |
| Driver-extension MCP tap/scroll tool | default-on upstream | Device/UI mutation | **server-disable** (category) | Never enable. Maestro owns native E2E |
| `create_project` | off | Source + process | keep-off | `/scaffold-flutter-app` only |
| `dart_fix` | off | Source mutation (`dart fix --apply`) | keep-off | — |
| `dart_format` | off | Source mutation | keep-off | `/verify` format gate |
| `run_tests` | off | Process | keep-off | `flutter test` per package for exit codes |
| `launch_app` / `stop_app` / `list_devices` / `list_running_apps` / `get_app_logs` | off | Process / device | keep-off | `flutter run`, XcodeBuildMCP |
| `get_active_location` | off | Read editor cursor | keep-off | — |

`readOnlyHint` is **not** enforcement. Verify the implementation (this table) and server `--disable`.

`read_package_uris` host deny is URI-scheme restriction (`package:` only) plus secret-name filtering after bounded percent-decode. It is not OS isolation and not a complete ACL over package contents. Cursor does not independently enforce Claude Code PreToolUse.

---

## 2. Closed-loop workflow

Use for Flutter **runtime** defects (overflow, red screen, wrong widget, semantics). Skip for backend-only, docs, or rules with no running app — then static `/verify` is enough and runtime is **NOT RUN**.

**Max 3 diagnose→fix→reload cycles.** Then escalate (3-attempt hard stop).

1. **Scope** — feature, files, what “fixed” means (one runtime assertion + one test).
2. **Inspect** — architecture (`data/domain/presentation`), Riverpod types, existing tests.
3. **Analyze** — `analyze_files` with `applyFixes` omitted/false on the package root `file:` URI. Also run `flutter analyze` from that package for the gate.
4. **Reproduce** — approved launch: `cd` the app (never `flutter run -t` from a Melos root). Android: `flutter run -d <emulator-id>`. iOS: XcodeBuildMCP `build_run_sim`. Record the device id. Do not wipe emulators.
5. **DTD** — `dtd` `listDtdUris` → pick the URI whose working dir is this app → `connect`. If none: **NOT RUN** (runtime), continue with analyze + tests. Do not connect a URI whose cwd is `$HOME` or another repo.
6. **Runtime evidence** — `get_runtime_errors`; `widget_inspector` `get_widget_tree` `summaryOnly: true`.
7. **Diagnose** — layout → [flutter-layout-constraints.md](flutter-layout-constraints.md); a11y → accessibility-audit; state → riverpod-patterns.
8. **Smallest source change** — tokens, `material_ui`, no secrets. Batch related edits.
9. **Reload** — `hot_reload` for `build()` / widget tree; `hot_restart` for `initState` / `main` / globals / Riverpod provider signature. Full `flutter run` restart when native (`AndroidManifest`, Info.plist, pubspec assets) or codegen output changed. Clean rebuild when Gradle/Pods/SwiftPM changed. **Never** treat reload success as the fix.
10. **Re-inspect** — errors gone; widget/semantics show the intended UI.
11. **Tests** — affected `flutter test` from the package root (happy + the failure that reproduced the bug).
12. **Gates** — `/verify` for the stack; Maestro for native UI. Missing device = **BLOCKED**, not PASS.

Hot reload is **not** after every file edit. Skip comments-only, docs, `test/`-only, missing DTD, unauthorized sessions.

---

## 3. Analysis: MCP vs CLI

`analyze_files` talks to the analysis server (plugins / `riverpod_lint` when configured). `dart analyze` / `flutter analyze` use the same analysis server plugins when `analysis_options.yaml` declares them.

Verified on Flutter 3.50.2 / Dart 3.14.2 / `riverpod_lint` 3.2.0 (disposable `/tmp/cc_option_e_app`, `plugins: riverpod_lint: 3.2.0`): both `flutter analyze` (exit 1) and `dart analyze` (exit 2) reported `missing_provider_scope` on `runApp` without `ProviderScope`. **CLI does detect this analyzer plugin.** Do not claim otherwise. Use MCP `analyze_files` in the agent loop with client-supplied roots (the `roots` **tool** is `-x` disabled; the MCP roots *capability* is how the client registers the package). **Always** keep package-scoped `flutter analyze` as the `/verify` exit-code gate.

Exit-code note: `flutter analyze` exited 1 and `dart analyze` exited 2 on the same three issues (2 warnings + 1 info). Treat either non-zero as FAIL for `/verify`; do not equate the two codes.

---

## 4. Privacy

Runtime errors, widget trees and inspector dumps can contain user copy, tokens, or PII. Summarize (`error.type`, widget type, file:line). Do not paste full trees into prompts, traces, or CHANGELOG.

---

## 5. Official names that must not be copied

| Stale official skill text | Actual 1.2.2 |
|---|---|
| `launch_app` as the explore step | Off by default; house forbids enabling it |
| `get_widget_tree` as a top-level tool | `widget_inspector` + `command: get_widget_tree` |
| `tap` / `enter_text` / `get_health` MCP | never Dart MCP; Maestro / Mobilewright |
| `dart-fix-runtime-errors` skill | Body is static analysis — do not load it |

Provenance: dart_mcp_server 1.2.2 README tool table; live schemas this session; dart-lang/skills `20cd17c` (do not use the older agent-plugins dart-\* mirror).
