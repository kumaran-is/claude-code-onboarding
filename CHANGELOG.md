# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [1.0.0] - 2026-11-27

### Added

- Flutter edge-AI skill (`flutter-edge-ai`) for D0–D5 on-device and hybrid placement (Google AI Edge, LiteRT, LiteRT-LM, MediaPipe), including optional speech-to-text guidance. D3 packages and `flutter_edge_ai_speech` remain documented candidates, not a runtime approval.
- Modern Web Guidance 1.0.3 via a restricted local launcher. Official plugin and unpinned `@latest` installs are not used.
- Dart MCP 1.2.2 closed-loop Flutter engineering (DTD-gated reload; diagnosis-only analysis).
- Task-aware layout, Widget Previewer, modern Dart patterns, and a human-gated `package:skills` 1.0.6 workflow.
- Runtime accessibility review (read-only inspector; widget, semantics, native, and assistive-technology trees).
- Mobile Next MCP and Mobilewright CLI/Test alongside Maestro as the primary Flutter native E2E tool.
- Skill-routing evals and harness self-checks (`check-skill-spec.py`). Description collisions fail `lint-skills`.
- Optional skill anatomy (rationalizations, red flags, verify evidence) on TDD, code-reviewer, and systematic-debugging.
- Three-framework RAG contract (`framework=auto|google-adk|llamaindex|langchain`) on the existing RAG lifecycle, plus a `llamaindex` skill.
- `/next` engineering loop (optional `--auto` / `--fix-loop`) and `/test-partner`.
- `/setup-aidlc` to install official AWS AI-DLC.
- Dual-mode `/startup-design`: standalone product brief, or bind to AI-DLC Ideation/Inception files.
- React 19.3 SPA path (`react-spa`, `/scaffold-react-app`) with Vite 8, Tailwind CSS 4.3, shadcn/ui, React Router 8, and TanStack Query 5.
- TypeScript MCP server scaffold (`/scaffold-mcp-server`) for SDK v2 and protocol 2026-07-28.
- Polyglot monorepo architecture (native-only, Melos-only, Nx-only, or Nx + Melos), with graph audit and isolated fixture checks.
- Flutter engineering pack: path-scoped rules, Maestro-only Android/iOS E2E, offline reliability, localization, and mobile security.
- Angular UI modes: daisyUI 5.8.2 (default), Spartan UI 1.10.1, or hybrid.
- Official UI skills: daisyUI, Spartan UI, shadcn/ui, and Angular developer (MIT).
- Playwright Test Agents as conditional `/next` specialists for Angular/React. `/verify` still runs `playwright test`.
- Design-system gate (`DESIGN.md`), WCAG 2.2 AA checklist, and A2UI 1.0 generative-UI contract.
- Python FastAPI, Java 25 / Spring Boot 4.2, and NestJS 12 skills, scaffolds, and reviewers.
- AI lifecycle: playbook, threat-model classes, eval validators, RAG response contract, PromptOps, and governance records.
- Path-scoped rules so stack details load only when matching files are in play.
- Additional MCP servers for Google Cloud, Firebase, App Store Connect, Google Play, Stitch, Terraform, Spartan UI, mobile-mcp, and Weaviate.
- Toolkit CI: `toolkit-lint`, actionlint, SHA-pinned GitHub Actions, Dependabot, and Agent Skills spec checks.
- Enterprise AISEC controls in skills, agents, rules, and workflows.

### Changed

- Node.js 26.14.0 LTS and Maestro 2.13.0 across toolkit tooling.
- MCP Inspector pinned to 2.18.0 (`--cli`).
- MCP TypeScript SDK 2.4.0 and Python `mcp` 2.3.0 capability guidance (existing pins unchanged).
- Stack targets: Java 25, Spring Boot 4.2, Node 26.14, NestJS 12.6, TypeScript 6.0, FastAPI 0.165, LangChain 1.5.2, LangGraph 1.2.24, Google ADK 2.15.1, Angular 22.3, Tailwind CSS 4.3.5, Flutter 3.50 / Dart 3.14, PostgreSQL 18 + pgvector 0.8, A2UI 1.0.
- RAG commands route by selected framework instead of LangChain-or-custom only.
- `/verify` and `/ship-check` run gates for stacks the diff can reach. `/verify` does not authorize a pull request.
- Browser testing uses Playwright CLI for interactive work, `@playwright/test` for regression, and Chrome DevTools MCP for performance. Flutter device E2E stays on Maestro.
- README rewritten as a landing page with current stack badges.
- Procedures moved from `docs/workflows/` into matching skills.
- Always-loaded rules shortened; stack details load on demand.
- Stack reviewers are read-only. `spring-boot-reviewer` replaces `spring-reactive-reviewer`.
- Reviewer reports are recorded as evidence in every session; a report without finding lines is sent back once.
- `/next --auto` requires an independent plan review per story, and hands you the pull-request command instead of opening it.
- Publishing wireframes is a command you run yourself; Claude prepares and validates the files.
- Deterministic-first AI solution selection extended in `ai-playbook`, `ai-decision-record`, `architect`, `agentic-ai-reviewer`, `/next` planning and the AI-DLC compatibility table. Rules, classical algorithms, specialized ML, OCR and STT come before an LLM, and a single call or fixed workflow before an agent. An agent records the simpler alternatives and a baseline comparison, marked measured, estimated or planned. It applies to runtime AI features only and adds no approval prompt. Guardrail G5 gains a lack-of-progress stop: one bounded automatic recovery, then `HUMAN_REVIEW_REQUIRED`.

### Fixed

- `/startup-design` dual-mode decision tree, evidence recording, and AI-DLC bind/handoff gates.
- Angular CLI-first scaffolding; async errors now surface instead of failing silently.
- React design-gate sources and a visible error page on route-chunk load failure.
- TypeScript skill examples compile on TypeScript 6.0.3.
- NestJS config owned by a single env schema; Node 26 Docker images are digest-pinned and lockfile-driven.
- Java Boot 4.2 MVC and WebFlux references (security, tests, Boot 3 leftovers).
- Python `/verify`, Alembic parity, and hook false positives.
- pgvector filtered-HNSW traps, Weaviate v4 `vector_config`, and RAG citation/tenant isolation.
- Agentic recursion limits, fail-closed guardrails, ADK session `await`s, and eval statistics.
- Flutter auth-boot maps a stream error to `unavailable` (retryable), not `signedOut`.
- MCP contract-test fixture pins transitive `cross-spawn` 7.1.1.

### Security

- Dart MCP `read_package_uris` host deny: `package:` URIs only.
- MCP packages pinned; tokens via environment variables, not process arguments.
- Shared secret-pattern scanners; nested `.env` deny; least-privilege permission examples.
- AI asset gates fail closed (skipped or errored checks never count as pass).
- PII-in-logs advisories for Python and TypeScript; Python settings hide secrets in validation errors.
- MCP OAuth resource-server guidance; web XSS/model-output sanitization advisory.
- Removed project allow rules that let `git` commands write files; no project allow rules or default permission mode remain.
- Merge, hard reset, restore-from-ref and Firebase deploy tools ask first; shell and protected-file guards hardened.
- Database test samples create and drop only their own database; the agent sample takes its database password from the environment.
- PCI DSS notes are marked non-normative: consult the official standard.
- `nx init` still requires `CC_NX_INIT=1`. `nx configure-ai-agents` is blocked on this kit.

### Removed

- `docs/workflows/` — content moved into skills.
- `/aidlc` — use `/setup-aidlc` and the official AWS project.
- Browser Use MCP is no longer configured — web automation is Playwright CLI.
- Retired overlapping hooks in favor of parse-based bash guards and targeted advisories.
- Four commands that duplicated skills (`iterate-pr`, `test-partner`, `fixing-accessibility`, `rag-review`); the skills keep the slash names.
- `three-dart-*` skills no longer load automatically (unsupported; manual use only).

[1.0.0]: https://github.com/kumaran-is/claude-code-onboarding/compare/develop...feat/flutter-mobile-engineering-best-practices
