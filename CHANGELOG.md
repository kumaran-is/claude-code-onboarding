# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [1.0.0] - 2026-11-27

Changes on `feat/flutter-mobile-engineering-best-practices` relative to `develop`.

### Added

- Optional **Flutter edge placement** skill (`flutter-edge-ai`): D0–D5 on-device / hybrid intelligence guidance covering Google AI Edge (LiteRT, LiteRT-LM, MediaPipe Tasks, conversion/quantization tooling). D0 default; D1 before D3. D3 package trio remains a candidate and **not approved for execution**. Instructional references record fixture-verified Flutter facade APIs, Native Assets section-identity versus the published skip-hash HIGH (fixture-local hook is not a production-repo fix), iOS Simulator arm64 CPU smoke (sandbox Documents clonefile), Android 2 GiB **RAM** emulator engine-create abort on E2B, R8/minify as a qualification row, no physical-device grant, and Maestro-primary native E2E. A green `/tmp` fixture does not authorize runtime install. Zero always-loaded growth; no new agents, commands, hooks, or MCP servers. Skill-routing evals add D1 LiteRT/MediaPipe/quantize positives and a backend-AI negative (25 cases).
- Governed Modern Web Guidance **1.0.3** (`tools/modern-web-guidance/bin/mwg`; integrity `sha512-X9X/4ML15R05w8kYqc29x8h2ctlKqczLQOeTULnPIM5gTpvuYi0shE4jq1NAsMgJmQaZNX/2HAgXpjcjafIOrg==`). Restricted launcher allows search/retrieve/list/scoped `legacy-scan` only; official plugin and `npx @latest` are not installed. Human-installed control-plane PREFIX `tools/modern-web-guidance/` denies agent Write/Edit of the launcher. `npm audit signatures` verified the npm registry signature and a Sigstore SLSA Provenance v1 attestation for 1.0.3; bundled third-party code inside the tarball remains unresolved. Shared skill `modern-web-guidance` with three Baseline profiles (Enterprise default), Angular 22 / React 19 adaptation, and closed-loop browser engineering (inspect real DOM then Playwright). Advisory `legacy-scan` is not a commit gate and is not a full web-quality audit.
- Closed-loop Flutter engineering on Dart MCP **1.2.2** (pinned `dart run dart_mcp_server@1.2.2`): capability matrix, server-disable of high-risk tools, DTD-gated hot reload/restart, `analyze_files` diagnosis-only. Host argument-deny for `applyFixes`, non-loopback DTD, inspector selection and error-buffer clear is a human-applied PreToolUse helper. Official plugin and 25 dart-* skills not installed.
- Task-aware layout, Widget Previewer, modern Dart pattern-matching, and human-gated `package:skills` 1.0.6 workflow (no `--all`; `get` overwrites local edits — backup, diff, and human-approve before replace).
- Runtime accessibility: auditor stays read-only with inspector MCP; four-tree distinction (widget / semantics / native / AT).
- Integrated Mobile Next MCP, Mobilewright CLI/Test and official agent skills alongside Maestro-primary native Flutter testing.
- Added locked mobile testing dependencies, device-aware execution and AISEC-compliant automation safeguards.
- Integrated enterprise AI security standards (AISEC-01–50) into existing skills, agents, rules and workflows.
- Added secure-by-default permissions, fail-closed MCP checks, control-plane safeguards, installer validation and security traceability.
- **Skill-routing evals** — owner-tagged cases, pairwise owner-outrank, and description-collision checks in `check-skill-spec.py` (related-skills and family prefixes skipped). Eighteen activation cases, including pasted-inline TDD/review/debug and Maestro vs Playwright. COLLISION ERROR fails `lint-skills`; WARN does not.
- **Harness self-checks** — workflow golden evals, in-memory skill ablation, papercut stubs, and opt-in skill-invocation telemetry (`CC_SKILL_TELEMETRY=1` only; prompts/args never stored).
- **Skill anatomy (optional)** — Common Rationalizations, Red Flags, and Verify evidence. Applied to TDD, code-reviewer, and systematic-debugging only. Rejected skill proposals go in an ADR (`Status: Rejected`); kit extras stay in `metadata`.
- **Three-framework RAG contract** — selectable `framework=auto|google-adk|llamaindex|langchain` on the existing `/rag-design` → `/scaffold-rag-pipeline` → `/rag-review` → `/rag-debug` → `/rag-eval-init` lifecycle. Deterministic selector: `.claude/skills/rag-architect/scripts/select_rag_framework.py`. Isolated fixtures: `run_rag_framework_fixtures.py` (Google ADK, LlamaIndex, LangChain, LlamaIndex retriever wrapped as an ADK tool payload). Custom Python stays a compatibility path, not a fourth choice.
- **`llamaindex` skill** — official `Document`/`Node`, `IngestionPipeline`, `VectorStoreIndex`, LiteParse vs approval-gated LlamaParse (`llama-cloud`, not deprecated `llama-parse`), and ADK retriever wrap without a second synthesizer.
- **`/next` engineering loop** — pick the next GitHub issue or local plan, implement, verify, and stop at a human merge gate. Optional experimental `/next --auto` coordination, a stricter `--fix-loop`, `/test-partner`, and verify summaries.
- **`/setup-aidlc`** — plan and, after approval, install official AWS AI-DLC (replaces the old `/aidlc` command).
- **Dual-mode `/startup-design`** — standalone G0–G10 from a product brief, or `--mode aidlc --bind-aidlc` to consume official AWS AI-DLC Ideation/Inception files (`aidlc/spaces/<space>/intents/<id>/`), run Stitch → `DESIGN.md` → prototype (G1–G5), and write `design/AIDLC_HANDOFF.md`. Construction stays `/aidlc`. `--approve-production` is refused in AI-DLC mode. AI-DLC remains optional and is never started from this command.
- **React 19.3 SPA path** — `react-spa` skill, builder agent, and `/scaffold-react-app` with Vite 8, Tailwind CSS 4.3, shadcn/ui (CLI 4.23.0, Base UI), React Router 8, TanStack Query 5, plus optional Next.js 16.4 App Router and React Router framework mode.
- **TypeScript MCP servers** — `/scaffold-mcp-server` for MCP TypeScript SDK v2 (`@modelcontextprotocol/server` 2.4.0, protocol 2026-07-28) with Streamable HTTP, auth, and observability references.
- **MONO-ARCH-001 polyglot architecture** — four explicit modes (native-only, Melos-only, Nx-only, Nx + Melos) with a copied spec at `docs/Nx_Melos_Polyglot_Monorepo_Architecture_Spec.md`. Discover recommends a mode and stops for human approval before `nx init`. Flutter, Angular, Python, Spring, and MCP scaffolds can join an existing language workspace. This kit does not register Nx MCP; enable it only in a product repo that already has `nx.json`.
- **Graph audit** — `audit_monorepo_graph.py` fail-closes on missing projects/edges, empty graphs, empty expect files, cached `deploy`/`migrate`/`release`/`docker-push`, cached generated OpenAPI, missing Flutter-bridge inputs, and Python projects listed without explicit edges (plugin name is not proof).
- **Isolated fixture matrix** — `run_fixture_matrix.py` runs real Melos 8.10.1 and Nx 24.1.0 in `$TMPDIR` (never this kit or product repos): Melos `--diff` + dependents, one Flutter Nx bridge, lockfile/toolchain cache invalidation (`package-lock.json`, `pnpm-lock.yaml`, `uv.lock`), Python/uv and `@nx/gradle` inferred-vs-explicit edges, and native uv/Gradle builds after Nx rollback.
- **Flutter engineering pack** — path-scoped engineering and verification rules; Maestro-only Android/iOS UI/E2E routing; offline reliability, localization, build, and mobile security references; Riverpod and silent-failure advisories.
- **Angular UI modes** — daisyUI 5.8.2 (default), Spartan UI 1.10.1, or hybrid, with CLI-first scaffolding and a UI-mode detector.
- **Official UI skills** — vendored daisyUI, Spartan UI, shadcn/ui, and Angular developer skills (MIT).
- **Playwright Test Agents in `/next`** — official Planner / Generator / Healer as conditional specialists for Angular/React journeys (`browser-testing/reference/playwright-test-agents.md`). `/verify` and CI still run `playwright test`. Healer never skips, `test.fixme`s, or weakens assertions to hide application bugs. This toolkit does not vendor the generated agents or add a `playwright-test` MCP server. `init-agents --loop=claude` **replaces** product `.mcp.json`; scaffold docs require backup then `merge-playwright-test-mcp.py`.
- **`/next` E2E quality contract** — Flutter/Maestro and Angular/React/Playwright share the same gates (plan coverage, update tests, run on a real device/browser, classify FAIL vs TEST_DEFECT vs SETUP/INFRA, never weaken assertions, independent review). `--scan-skip-delta` fail-closes on new `test.fixme` / `test.skip` and on Maestro `optional: true`. No Maestro Planner/Generator/Healer agents.
- **Design system gate** — `DESIGN.md` as the product contract: atomic tiers, tokens, contrast, exceptions, motion decisions, plus 70 UX principles and 43 enterprise rows as installed owner files. Traceability matrix generated from those files. Source playbooks are not shipped (S2).
- **Accessibility** — WCAG 2.2 AA checklist with i18n/RTL guidance for web and Flutter.
- **A2UI 1.0** — generative UI contract (v0.9.x compatibility path), catalog validator, contract reviewer, and scaffold/parity/validate commands.
- **Python FastAPI depth** — architecture, auth, sessions, Alembic safety, reliability/idempotency, asyncio, uv packaging, and CI/supply-chain/Docker references.
- **Java 25 / Spring Boot 4.2** — Spring MVC + virtual threads as the default, WebFlux when justified, Boot 4.2 skill, scaffold, and `spring-boot-reviewer`.
- **NestJS 12** — Fastify + Prisma 7 skill, agents, scaffold, and verify gate.
- **AI lifecycle** — playbook router (guardrails G1–G24), threat-model attack classes AC-01–AC-18, eval-program validators, RAG response contract, PromptOps / PromptRegistry, and governance records.
- **Path-scoped rules** — Flutter, Python, web frontend, Node/MCP, AI engineering, GenUI, and hook/gate authoring load only when matching files are in play.
- **MCP servers** — Google Cloud (Run, IAM, logging, monitoring, Pub/Sub, Cloud SQL, Storage), Firebase emulator/Firestore, App Store Connect, Google Play, Stitch, Terraform, Spartan UI, mobile-mcp, and Weaviate local.
- **Toolkit CI** — `toolkit-lint` workflow, actionlint, SHA-pinned GitHub Actions, Dependabot, and Agent Skills spec activation checks.

### Changed

- Optional **Flutter edge placement** speech-to-text extension (`flutter-edge-ai/reference/speech-to-text-selection.md`): D0–D5 mapping for on-device / OS / cloud / hybrid STT (D0 default; STT does not require an LLM). Documents published `flutter_edge_ai_speech` **0.7.2** as a candidate distinct from the house D3 pins (`flutter_edge_ai` 2.8.0 / `flutter_edge_ai_litertlm` 1.23.0 / `litertlm_dart` 0.20.1 — not auto-upgraded). Covers batch-window silent truncation, raw 16 kHz PCM, Silero VAD v6.3 segmentation, Parakeet `transcribeStream`/`flush`, English-only `language:` `ArgumentError`, OS `speech_to_text` 7.5.0 on-device preference ≠ offline, and Android arm64 minSdk 30. Instructional only — no package, model, or native install; skip-hash HIGH remains OPEN. Skill-routing evals add one STT positive and two negatives (28 cases). Zero always-loaded growth; no new agents, commands, hooks, or MCP servers.
- Standardized Node.js 26.14.0 LTS and Maestro 2.13.0 across applicable toolkit tooling and configuration.
- **MCP Inspector 2.16.0 → 2.18.0** (exact pin, `--cli`) on current copy-paste commands, including the previously unpinned Inspector line in `mcp-quality-standards.md`. Dated 2026-11-23 verification evidence stays on 2.16.0. Closes GHSA-2mr9-588x-f57x (C0/C1 terminal-control sequences). The Inspector CLI is the CI gate; the web UI is interactive and is not a gate. Inspector TUI issue #3135 remains open in 2.18.0 (unrelated to the CLI escape fix).
- **MCP TypeScript SDK 2.4.0 / Python `mcp` 2.3.0 capability guidance** (no SDK bump; pins already current): `x-mcp-header` string/integer/boolean only; valid JSON Schema `$id`/`$ref` URIs; 2025-era `structuredContent` without `{ result }` wrapping for `$ref` object schemas; optional client `scopeForRefresh`; Python `MCPServer(..., subscriptions=False)` for static catalogs; `max_sse_event_size` as a **client** SSE cap (default 1 MiB). Optional Skills-over-MCP (SEP-2640) instructional only — digest ≠ authorization; no experimental `SkillsExtension.attach`; harness skill loader unchanged. MCP Apps vs GenUI/A2UI vs ordinary UI routing in `a2ui-production-architecture.md` (do not install `ext-apps`). Scaffold Node `engines` / `.nvmrc` aligned to house **26.14.x**; Zod imports `zod/v4`.
- TDD, code-reviewer, and systematic-debugging descriptions now match inline snippets and pasted diffs; sibling skill names stay out of the trigger text.
- `/rag-design`, `/scaffold-rag-pipeline`, `/rag-review`, `/rag-debug`, `/rag-eval-init`, `rag-architect`, `rag-implementation-reviewer`, and `rag-review` now route by framework instead of “LangChain or custom Python”.
- Table/PDF parsing guidance prefers LiteParse locally and requires explicit approval before hosted LlamaParse.
- **Stack pins** (guidance and scaffolds now target):
  - Java 21 → **25 LTS**; Spring Boot 3.5.x → **4.2.x** (Spring Framework 7.1)
  - Node.js 24.14.x → **26.14.x**; NestJS 11.17.x → **12.6.x**; TypeScript 5.9.x → **6.0.x**
  - FastAPI 0.135.2 → **0.165.x**; LangChain 1.2.8 → **1.5.2**; LangGraph 1.0.7 → **1.2.24**; Google ADK 1.28.0 → **2.15.1** (`google-genai` 2.34.x for ADK; 3.x stays on a separate lock)
  - Angular 21.2.x → **22.3.x**; Tailwind CSS **4.3.5**
  - Flutter 3.41.x / Dart 3.10.9 → **Flutter 3.50.x / Dart 3.14.0** (`material_ui` instead of deprecated `package:flutter/material.dart`)
  - PostgreSQL **18** + pgvector **0.8**; A2UI v0.8 → **1.0**
- **`startup-design-to-code`** — optional manifest `mode` / `aidlc` bind fields; gate `--bind-aidlc`, `--handoff-aidlc`, `--intent`, `--rebind-aidlc`, `--g5`; skill-spec activation case `startup-aidlc-positive`. Aidlc mode is opt-in (user asked, or already in `/aidlc`) plus a real intent dir — an `aidlc/` folder alone stays standalone. Standalone production approval is unchanged.
- **Polyglot skill** — Melos kit pin **8.10.1** (`dart run melos`, no `melos.yaml`); Nx **24.1.0** task-based affected (`inputs` / `^default`, not project edges alone). Python and Java are not inferred from JS; they need explicit `implicitDependencies` (and a Gradle companion plugin for `@nx/gradle` inference). Git `base` comes from the repo (`origin/HEAD`, then the existing local default), never an assumed `main`.
- **Scaffolds and `/new-project`** — Flutter, Angular, Python, Spring, and MCP still join an existing language workspace; there is still no `/scaffold-monorepo`. `/design-architecture` and `/new-project` route monorepo questions through `polyglot-monorepo`.
- **`/verify` and `/ship-check`** — impact-aware (run gates for stacks the diff can reach); `/verify` no longer authorizes a PR; merge still needs independent review.
- **Browser testing** — Playwright CLI for interactive web work, `@playwright/test` for regression, Chrome DevTools MCP for performance; official Test Agents are product-repo `/next` specialists, not a second E2E engine; Flutter device E2E stays on Maestro.
- **Angular / React platform work** — material HTML/CSS/browser-API changes load `modern-web-guidance`, retrieve via `bin/mwg` (pin 1.0.3), adapt to house idioms, then closed-loop inspect + Playwright. Project `browserslist` wins over Baseline status. HMR, a green build, and a screenshot are not `/verify` PASS. Native dialog/popover keep existing overlay accessibility ownership.
- **README** — rewritten as a landing page with current stack badges, a short `/next` path, and `/startup-design` dual-mode (standalone vs AI-DLC).
- **Procedures** — former `docs/workflows/` guides live in the matching skills so agents load one source of truth.
- **Always-loaded context** — core rules shortened and canaried so every session stays under a documented budget; stack details load on demand.
- **Reviewers** — stack reviewers are read-only; `spring-boot-reviewer` replaces `spring-reactive-reviewer`; RAG review is a single `rag-implementation-reviewer`.
- **Command and agent frontmatter** — slash-command YAML matches official Claude Code format (`name:` and `paths:` stripped; invalid descriptions quoted).

### Fixed

- **`/startup-design` dual-mode** — one mode decision tree; tell the human to open `/aidlc` instead of invoking it; `--record-mcp` requires `--evidence-kind` (or `--evidence none|discovered|mocked`) and no longer defaults a mock to `discovered`; bind runs before init writes; a bound `aidlc` object locks production even if `mode` was edited. Writes refuse `--root` or destinations under `aidlc/`. Re-bind after G2+ `PASS` needs `--rebind-aidlc`. Product brief prefers `requirements.md`. G4 requires headings and token data. Handoff and G5 saves run the prototype contract first.
- Angular scaffolding is CLI-first (`ng new` / `ng generate`); exact version pins; async errors surface instead of failing silent.
- React reference sources and UI skill templates pass the design gate; route chunk load failures show an error page instead of a blank screen.
- TypeScript skill examples compile on TypeScript 6.0.3.
- NestJS config is owned by one env schema; Docker images for Node 26 are digest-pinned and lockfile-driven.
- Java Boot 4.2 references (security, tests, and Boot 3 leftovers) corrected for MVC and WebFlux.
- Python `/verify`, scaffold, Alembic parity, and hook false positives.
- pgvector filtered-HNSW / generic-plan traps, Weaviate v4 `vector_config`, and RAG citation/tenant-isolation guidance.
- Agentic AI recursion limits, fail-closed guardrails, ADK session `await`s, and eval rank/A-B statistics.
- Hooks fail closed on unreadable review evidence; runtime state lives under `.git/claude-state`, not the working tree.
- Flutter/web UI skills follow `DESIGN.md`; Playwright suites gate on executed tests, not empty passes.
- DESIGN.md token drift is per-role (contrast prefixes and a matching `.dark` value cannot hide a drifted `:root`); `--files` still runs DESIGN.md rules when a token source is listed; matrix Executed cells are `selftest-backed` only when fixtures exist.
- Flutter auth-boot maps a stream error to `unavailable` (retryable), not `signedOut`.
- MCP contract-test fixture pins transitive `cross-spawn` 7.1.1 (`GHSA-ghv9-86vm-4v8m`; Windows-only command injection in `@modelcontextprotocol/client` 2.4.0).

### Security

- Dart MCP `read_package_uris` host deny (`check-dart-mcp-tool-args.sh`): `package:` only; bounded percent-decode before secret-path match; remaining encodings after the decode cap, decoded control characters, and invalid UTF-8 fail closed. Secret-name filtering is not a complete ACL.
- Modern Web Guidance NOTICE/SECURITY.md: recorded verified 1.0.3 lockfile integrity, `npm audit --package-lock-only` with zero reported vulnerabilities, npm registry signature plus SLSA Provenance v1 via `npm audit signatures`, and the installed `tools/modern-web-guidance/` control-plane PREFIX. Bundled third-party code inside the tarball remains unresolved.
- Shared secret-pattern table for edit, prompt, and pre-commit scanners; nested `.env` deny; least-privilege permission examples.
- MCP servers pin packages and keep tokens in `${ENV_VAR}` / `env`, not process argv; Stripe MCP without a blanket `--tools` grant.
- Attack-class negative controls and AI asset gates fail closed (skipped/errored never counts as PASS).
- PII-in-logs advisories for Python and TypeScript; Python settings hide secrets in validation errors.
- MCP OAuth resource-server guidance; web XSS/model-output sanitization advisory; Flutter storage/privacy skill retained as the mobile reviewer.
- Raw `nx init` / `create-nx-workspace` still require `CC_NX_INIT=1`. `nx configure-ai-agents` is blocked on this kit even with that marker (it would rewrite `CLAUDE.md` / MCP). Fixture Nx installs are local `nx@24.1.0` with `npx --no-install`, not `npx --yes`.

### Removed

- **`docs/workflows/`** — content moved into skills (not dropped).
- **`/aidlc`** — use `/setup-aidlc` and the official AWS project.
- **Browser Use MCP** — web automation is Playwright CLI; the `browser-use` server is no longer registered.
- Retired hooks (`smart-suggest`, blackbox stop log, and several overlapping pre/post guards) in favor of parse-based bash guards and targeted advisories.

[1.0.0]: https://github.com/kumaran-is/claude-code-onboarding/compare/develop...feat/flutter-mobile-engineering-best-practices
