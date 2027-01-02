# Changelog

All notable changes to this project are documented here.
Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Upgrading

Follow README "Upgrade, roll back, uninstall". New since the last entry: `auto_merge` in `.claude/lifecycle.json` (absent means disabled; existing projects need no change), `on-hold` and `release-hold` labels now keep an issue out of selection, and the install copies `.claude/hookify/`.

### Added

- **Verification in CI.** `deployment-ci-cd/reference/verification-ci.md`: one required job that runs the local gate
  runner on each pull request, after a secret scan of the whole change. The kit's own workflow now selects its jobs
  with the same selector and always reports one required check.
- **Safe upgrades.** `sync-toolkit.py` adds and updates only files a project never changed, reports conflicts, deletes
  nothing and records the kit version in `.claude/toolkit-lock.json`. Dry run unless `--apply`.
- **Verification evidence from real runs.** `review_state.py run` executes the gates impact selection names and records
  `verify` from their exit codes, with tool versions; `stamp write verify --mode pre-pr` is now refused. A gate with no
  recipe, tool or lockfile is BLOCKED.
- **Security review by impact.** `security-reviewer` is no longer added to every change. It is required (and enforced
  by the review evidence) for any source, dependency, pipeline, prompt or instruction file, for unknown impact and for
  releases; plain docs, styles, images, tests and presentational components are exempt.
  `review_state.py security-review` says which applies.
- **Narrower impact selection.** Docs-only changes run only the doc reference check, and toolkit-only changes (`.claude/`,
  `CLAUDE.md`, `.mcp.json`) no longer select application suites. Stylesheets, lockfiles, Prisma schemas and Java
  resources select their owning package; Maven and Python dependents are found, and the selector lists `components`
  while iterating (at PR time only with `"component_scoping": true`). Projects can place other file types with
  `impact_paths`. Both keys live in `.claude/lifecycle.json` on the integration branch. The frozen comparison also
  covers the default branch, so a branch cannot choose an empty base.
- **Review evidence follows the worktree.** A session can enter a lane to verify, review and open its PR; the PR gate
  reads the evidence of the worktree holding the head branch, at the revision on `origin`. With the kit on, only a plain
  `gh pr create` / `gh pr merge` from a clean, pushed worktree passes: other forms are now refused. A quoted `<<X` or a
  continued line no longer hides a `gh` command from the gate.
- **One approval path and board updates.** Plan approval plus the PR merge covers routine design and scope decisions: no approval files or approval-only PRs (the security Lock Document and high-risk sign-offs are unchanged). `board.py` moves a card on a configured GitHub Project and reads it back.
- **Frontend technology guidance.** The design gate now treats Flutter Animate, NG Motion, `@omnedia/*`, `three`, React Three Fiber and `ogl` like Lottie and Rive (shared wrapper and a DESIGN.md Motion record). A record must start with its engine name. New: a selection order for screens and components, AVIF/WebP image rules, ISC as an allowed license, and a `@lucide/angular` pin for daisyUI mode.
- **Automatic team routing.** With Agent Teams on, a named agent call is now refused unless its `description` starts with `team:` (reviewers always), so a teammate is only ever started on purpose. Claude chooses the mode. References to `TeamCreate` and `TeamDelete` are gone.
- **Parallel `/next --auto`.** The coordinator picks up to 3 ready stories with no shared files (`check-next-auto.py --group`); they are planned and built at the same time, one worktree each, and still verified, merged and capped one story at a time in the coordinator. In an unattended run a worktree accepts edits and commits only after its own `plan-challenger` review, bound to that worktree and branch.
- **Parallel waves and subagents-first.** `/next --wave N` orders a wave with `lanes.py plan` (dependencies and shared files) and runs each group in its own worktree and PR; "merged" resumes it. Bundled flags such as `-fH` no longer hide another head from the PR gate. Dismissing a finding needs its own reason, and a HIGH or CRITICAL needs `--decision`.
- **Faster, safer verification.** Impact selection now follows Dart package dependents by name (pub workspaces) and transitively, and adds an `nx affected` gate when `nx.json` exists. `/verify` stops at a failing cheap check and runs independent stacks concurrently; `with-lock.py` serialises devices and other one-at-a-time resources across worktrees; `setup-worktree.py` installs a new worktree from its lockfiles. Optional `non_impacting` Markdown folders in `.claude/lifecycle.json` keep `verify` evidence valid.
- `/next --auto`: opens a pull request once verification and review are current. A target branch that sets `"auto_merge": "enabled"` lets `lifecycle.py auto-merge` merge a qualified one (`auto_merge_checks` names the checks that must succeed, `[]` for a repository without CI); anything sensitive waits for a person. Fixture-tested, not run against a live repository.
- `reconcile-blockers.py` (release blocked issues after verified merges) and `lanes.py` (registered parallel lanes, Git-checked handoffs, conservative cleanup).
- `brand-assets` skill, and conditional first-use, navigation, offer and growth references.


### Changed

**Fewer approval prompts for routine work**
- Editing the path-scoped stack rules (`flutter-engineering`, `genui-a2ui`, `polyglot-monorepo`, `python-backend`, `typescript-node-backend`, `web-frontend`) and the scripts of skills that no hook, gate or workflow uses no longer asks. Security and process rules, new rule files and all of `.claude/scripts/` still do.

**Worktrees in one place**
- `/worktree-sync` creates worktrees under `.claude/worktrees/` (ignored by git), not beside the repository, so Claude Code can enter them without an approval prompt. Existing projects add `/.claude/worktrees/` to `.gitignore`; existing sibling worktrees keep working.
- The testing-tool lint, verification stack detection, Alembic parity, doc references, UX traceability, monorepo discovery and the `/autoresearch` Python score no longer read other worktrees as part of the checkout. Neither do the `/ship-check` greps.
- `lifecycle.py finish` removes finished registered lanes, including squash-merged ones that `gh` confirms; it keeps a branch that another worktree holds instead of failing.

**Guard gaps closed**
- Abbreviated `--no-verify` is denied. `git push --force`, remote branch deletion, `git add --force` of secret names or broad paths, and a `switch`/`checkout` that brings in different guard files now ask.
- Linked worktrees use the same tiers as the main checkout: guard files in a worktree outside the project now ask, and ordinary files under `.claude/worktrees/` no longer do.
### Added

**Embedded and IoT (first part: runnable scaffolding)**
- `/scaffold-iot`: creates an edge gateway, a virtual device and a local MQTT broker in a new or existing repository, plus an integration test when all three are present. Dry run unless applied; a differing file is a conflict and nothing is written; repeat runs change nothing. Folders and the MQTT topic prefix are configurable through `iot.config.mk`. Also runs without Claude Code (`scaffold_iot.py`).
- `/iot-doctor`: read-only detection of embedded and IoT technologies and missing tools.
- Skills `iot-edge`, `iot-connectivity` and `iot-testing`, with their templates.
- Versioned telemetry contract with valid and invalid fixtures.
- Gateway (Python 3.14, SQLite) that stores before it acknowledges, rejects conflicting duplicates and limits rows per device.
- Mosquitto 2.1.4, pinned by digest, loopback only, with per-device topic rules and client ids bound to user names.
- Registry of the 25 embedded capability ids with a validator (`check-iot-traceability.py`) and a generated [matrix](docs/plans/2026-12-29-iot-traceability.md).

**Embedded and IoT (second part: firmware guidance and hardware safety)**
- Skills `iot-firmware`, `iot-hardware-sensors` and `iot-security` (guidance; no firmware was built or run).
- Agents `firmware-engineer` and `firmware-reviewer`, and a path-scoped firmware rule.
- `pre-bash-hardware-guard.py`: denies common flash, erase, eFuse, provisioning and OTA commands and asks before ambiguous ones such as `make flash`. Existing projects add its `PreToolUse` entry to `.claude/settings.json`; `/iot-doctor` reports when it is missing. It reads command text only and is not a sandbox.
- `/verify` covers the IoT make targets and reports hardware as NOT RUN.

**Embedded and IoT (third part: ESP32-S3 starter and emulation)**
- `/scaffold-iot` profile `esp32-firmware`: ESP-IDF 6.1.1 starter (FreeRTOS, ESP-MQTT) with a simulated sensor, a portable domain component, pinned components and image digest.
- `make iot-esp32-test` (host, sanitizers, contract check), `iot-esp32-build`, `iot-esp32-emulate` (QEMU; with the gateway and broker, real MQTT delivery) and optional `iot-esp32-espemu`.
- Hardware test record template with a completeness checker, and reference enrollment rejection fixtures.

**Not yet included:** TLS, device provisioning, an OTA service, signed images, secure boot, a real sensor driver, and scaffolds for other chips or frameworks. Nothing here has run on physical hardware, Linux hosts or hosted CI.

## [1.0.0] - 2026-11-27

### Added

**Stacks and scaffolds**
- Java 25 / Spring Boot 4.2, NestJS 12 and Python FastAPI: skills, scaffolds and reviewers.
- React 19.3 SPA path (`react-spa`, `/scaffold-react-app`): Vite 8, Tailwind CSS 4.3, shadcn/ui, React Router 8, TanStack Query 5.
- Angular UI modes: daisyUI 5.8.2 (default), Spartan UI 1.10.1, or hybrid.
- TypeScript MCP server scaffold (`/scaffold-mcp-server`) for SDK v2 and protocol 2026-07-28.
- Polyglot monorepo support (native-only, Melos, Nx, or Nx + Melos) with graph audit and fixture checks.

**Flutter and mobile**
- Flutter engineering pack: path-scoped rules, Maestro-only Android/iOS E2E, offline reliability, localization, mobile security.
- `flutter-edge-ai` skill: D0–D5 on-device and hybrid placement (LiteRT, MediaPipe, speech-to-text). Candidate packages are documented, not approved for runtime.
- Dart MCP 1.2.2 closed-loop engineering (DTD-gated reload, diagnosis-only analysis), Widget Previewer, modern Dart patterns, human-gated `package:skills` 1.0.6.
- Runtime accessibility review (read-only inspector over widget, semantics and native trees).
- Mobile Next MCP and Mobilewright alongside Maestro, which stays the primary native E2E tool.

**AI engineering**
- AI lifecycle: playbook, threat-model attack classes, eval validators, RAG response contract, PromptOps and governance records.
- RAG contract for `framework=auto|google-adk|llamaindex|langchain`, plus a `llamaindex` skill.
- Deterministic-first solution selection for runtime AI features (`ai-playbook`, `ai-decision-record`, `architect`, `agentic-ai-reviewer`, `/next` planning, AI-DLC compatibility table):
  - Rules, classical algorithms, specialized ML, OCR and STT come before an LLM; a single call or fixed workflow comes before an agent.
  - An agent records the simpler alternatives and a baseline comparison, each value marked measured, estimated or planned.
  - Applies to runtime AI features only and adds no approval prompt.
  - Guardrail G5 gains a no-progress stop: one bounded automatic recovery, then `HUMAN_REVIEW_REQUIRED`.
- Enterprise AISEC controls across skills, agents, rules and workflows.

**Workflow and tooling**
- `/next` engineering loop (optional `--auto` / `--fix-loop`) and `/test-partner`.
- `/next` lifecycle (`.claude/scripts/lifecycle.py`): trusted-base sync, per-issue claim, plan approval on every interactive run, lessons applied in the same PR, PR creation, SHA-bound approved merge, post-merge finish and bounded `--continue`.
- `/setup-aidlc` to install official AWS AI-DLC; dual-mode `/startup-design` (standalone, or bound to AI-DLC Ideation/Inception files).
- Playwright Test Agents as conditional `/next` specialists for Angular/React. `/verify` still runs `playwright test`.
- Design-system gate (`DESIGN.md`), WCAG 2.2 AA checklist and A2UI 1.0 generative-UI contract.
- Modern Web Guidance 1.0.3 through a restricted local launcher (no plugin install, no unpinned `@latest`).
- Skill-routing evals and harness self-checks (`check-skill-spec.py`); description collisions fail `lint-skills`.
- Path-scoped rules so stack details load only when matching files are in play.
- More MCP servers: Google Cloud, Firebase, App Store Connect, Google Play, Stitch, Terraform, Spartan UI, mobile-mcp, Weaviate.
- Toolkit CI: `toolkit-lint`, actionlint, SHA-pinned GitHub Actions, Dependabot, Agent Skills spec checks.

### Changed

- **Versions:** Node.js 26.14.0 LTS, Maestro 2.13.0, MCP Inspector 2.18.0. Stack targets: Java 25, Spring Boot 4.2, NestJS 12.6, TypeScript 6.0, FastAPI 0.165, LangChain 1.5.2, LangGraph 1.2.24, Google ADK 2.15.1, Angular 22.3, Tailwind CSS 4.3.5, Flutter 3.50 / Dart 3.14, PostgreSQL 18 + pgvector 0.8, A2UI 1.0.
- **Gates:** `/verify` and `/ship-check` run only the stacks the diff can reach, and `/verify` does not authorize a pull request. `/next --auto` needs an independent plan review per story and hands you the pull-request command instead of opening it.
- **Browser testing:** Playwright CLI for interactive work, `@playwright/test` for regression, Chrome DevTools MCP for performance. Flutter device E2E stays on Maestro.
- **Reviewers:** stack reviewers are read-only; `spring-boot-reviewer` replaces `spring-reactive-reviewer`. Reviewer reports are recorded as evidence, and a report with no finding lines is sent back once.
- **Control-plane changes** are approved at a prompt instead of installed as patches: routine files (skills, agents, commands, CI workflows, Makefiles) are edited directly unless a change grants permissions or weakens a check; settings, hooks, scripts, MCP trust, rules, `CLAUDE.md` and gate files ask; approval documents and `.git/config` stay denied. The hook installer applies the same rules to onboarded projects.
- **RAG commands** route by the selected framework instead of LangChain-or-custom.
- **Docs:** README is now a landing page. Procedures moved from `docs/workflows/` into matching skills. Always-loaded rules are shorter and stack details load on demand.
- Publishing wireframes is a command you run yourself; Claude prepares and validates the files.

### Fixed

- `/startup-design` decision tree, evidence recording and AI-DLC bind/handoff gates.
- Angular CLI-first scaffolding; async errors now surface instead of failing silently.
- React design-gate sources and a visible error page when a route chunk fails to load.
- TypeScript skill examples compile on 6.0.3; NestJS config uses a single env schema; Node 26 Docker images are digest-pinned.
- Java Boot 4.2 MVC and WebFlux references (security, tests, Boot 3 leftovers).
- Python `/verify`, Alembic parity and hook false positives.
- pgvector filtered-HNSW traps, Weaviate v4 `vector_config`, RAG citation and tenant isolation.
- Agentic recursion limits, fail-closed guardrails, ADK session `await`s and eval statistics.
- Flutter auth boot maps a stream error to `unavailable` (retryable), not `signedOut`.
- MCP contract-test fixture pins transitive `cross-spawn` 7.1.1.
- Frozen verification compares against the integration branch instead of selecting nothing on a committed tree.
- `/next --auto`: no fallback onto another person's issue, interrupted runs resume, a merge is recorded only with proof.

### Security

- **MCP:** packages pinned; tokens come from environment variables, not process arguments; Dart MCP `read_package_uris` accepts `package:` URIs only; OAuth resource-server guidance added.
- **Permissions:** removed project allow rules that let `git` commands write files; no project allow rules or default permission mode remain. Merge, hard reset, restore-from-ref and Firebase deploy ask first. Shell and protected-file guards hardened.
- **Secrets and logs:** shared secret-pattern scanners, nested `.env` deny, least-privilege permission examples, PII-in-logs advisories for Python and TypeScript, and Python settings that hide secrets in validation errors.
- **AI gates fail closed:** skipped or errored checks never count as a pass.
- **Approvals:** a merge must name the reviewed commit and always asks (`--admin`/`--auto` denied); git commands that bring in approval-tier files ask; nested `claude` runs that override permissions or settings are denied; bypass mode is disabled. Unattended runs can add an OS sandbox (`control_plane_paths.py --headless-settings`).
- **Samples:** database test samples create and drop only their own database; the agent sample reads its database password from the environment.
- Web XSS and model-output sanitization advisory. PCI DSS notes are marked non-normative; consult the official standard.
- `nx init` still requires `CC_NX_INIT=1`; `nx configure-ai-agents` is blocked.

### Removed

- `docs/workflows/` (content moved into skills).
- `/aidlc` (use `/setup-aidlc` and the official AWS project).
- The browser-automation MCP server (web automation is Playwright CLI).
- Overlapping hooks, replaced by parse-based bash guards and targeted advisories.
- Four commands that duplicated skills: `iterate-pr`, `test-partner`, `fixing-accessibility`, `rag-review`. The skills keep the slash names.
- Automatic loading of the `three-dart-*` skills (unsupported; manual use only).

[1.0.0]: https://github.com/kumaran-is/claude-code-onboarding/compare/develop...feat/flutter-mobile-engineering-best-practices
