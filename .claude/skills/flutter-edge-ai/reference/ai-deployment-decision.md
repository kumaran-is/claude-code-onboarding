# D0–D5 placement

Not risk, autonomy, or maturity. Record as its own field on `/ai-decision-record`. Default **D0**.

| D# | Wins when | Typical stack | Offline | Egress |
|----|-----------|---------------|---------|--------|
| **D0** Deterministic | Rules, filter, SQLite FTS, calculate, validate, thresholds | Dart, Drift/SQLite, existing sync queue | Full | None |
| **D1** Specialized ML | OCR, detect, classify, embed, ASR | `flutter_litert` 4.3.0 (Google, TFLite — **not** an LLM), ML Kit plugins | If model on device | None |
| **D2** OS-managed FM | OS version + SKU actually expose the FM | AICore / Gemini Nano; Apple Foundation Models; community `foundation_models` / builtin engines **per product** | Device-dependent | OS policy |
| **D3** App-managed local LLM | Privacy + offline + quality bar **and** D0–D2 fail | Candidate trio in `SKILL.md` — **not execution-approved** | After verified install | **None.** Local-only opens no socket. A D3 failure must not become cloud. |
| **D4** Cloud | Reasoning, evals, centralized governance | `firebase_ai`, house API, ADK if agents justified | None | Independent app allowlist + consent + budget. **NOT IMPLEMENTED** until that code exists. |
| **D5** Hybrid | Mix with **application** policy | D1/D3 + D4 | Degraded local | Same independent policy. Model is never egress authority. |

## Decision dimensions

Complete on the ADR (no universal numeric SLA): business value, task complexity, reasoning quality, offline, privacy/residency, device coverage, download size, disk, peak RSS, latency, battery/thermal, opex, model governance, security, maintenance, accessibility, fallback.

Process: `ai-playbook` fast triage → ADR (why D0 is insufficient) → this skill only for D1–D5 mobile work.

## Anti-patterns

- Local LLM for search, filter, sort, or business rules
- “Must work on a plane” ⇒ D3
- Multi-GB weights in Flutter assets or git
- Selecting `litertlm` 0.0.14 because a video said “official”
- Enabling every `flutter_edge_ai_*` engine “for flexibility”
- Silent cloud fallback; model-approved egress
- GPU-to-CPU fallback reported as GPU
- `maxTokens` as reply length
- Simulator/emulator as physical-device proof
- ADK/Genkit/MCP required for a local summarizer
- Fine-tune as the first quality fix
- Mixing Gemma 3 Terms with Gemma 4 Apache-2.0

## ADR addition — question 27 (do not fold into Q5)

Q5 already holds three vocabularies (T0–T3, A0–A4, blast-radius 0–5). **Placement D0–D5 is question 27**, plus one output-template field. Update the “26 questions” verify lines to 27. Do not put package pins in `ai-decision-record`.

**Placement D0–D5** (or N/A: not a mobile/on-device feature). If D3+: smallest model, license SPDX, origin (not Hugging Face in production), device classes in scope, hybrid consent. If D0: stop.

## Thirty principles → owners

Guidance (G) here; app code (A) and tests (T) in the product. Enforcement is not a new always-loaded rule.

| # | Principle | Owner | This skill |
|---|-----------|--------|------------|
| 1 Necessity | `ai-playbook` | D0 default |
| 2 Placement | this file | D0–D5 |
| 3 Opt-in deps | `package-evaluation` | no scaffold default |
| 4 Provenance | `package-evaluation` (pointer) + this skill | community vs Google |
| 5 Exact pins | this skill (`litert-gemma-architecture.md`) | trio + lockfile; `package-evaluation` does not restate the pins |
| 6 Smallest model | playbook §2.9 | E2B before E4B |
| 7 License | ADR | SPDX per artifact |
| 8 Integrity | AISEC-12, 37, 47 | linked-file digest every build |
| 9 Origin | this + DGP | org registry |
| 10 Cellular consent | UIUX-67, a11y | size disclosed |
| 11 Storage | offline-cache skill | preflight |
| 12 Lifecycle | lifecycle ref | atomic install |
| 13 Device class | `flutter-verification` | matrix |
| 14 Backend id | lifecycle ref | `activeBackend` |
| 15 Numerical | eval-guide | per-backend goldens |
| 16 Context | lifecycle ref | vs output cap |
| 17 Optimization | — | measured, not mandated |
| 18 Resources | AISEC-18 | engine cap |
| 19 Lifecycle | `flutter-engineering` | cancel/dispose |
| 20 Perf | — | physical profile/release |
| 21 Battery | — | representative SKU |
| 22 Offline | flutter-offline-* | airplane after install |
| 23 Privacy | DGP, AISEC-21 | no silent egress |
| 24 Tools | `tool-execution-safety` | Dart allowlist |
| 25 Injection | AISEC-03/04 | app tests; not harness hook |
| 26 Hybrid | G9 / R3 | app policy |
| 27 A11y | `accessibility-audit`, `ai-chat` | progress/cancel |
| 28 Eval | `eval-guide` | fake engine + device |
| 29 Observability | `ai-observability` | backend id, no prompts |
| 30 Fine-tune | playbook §2.9 | DEFER |

Do not clone the 50 AISEC / 70 UIUX / 43 enterprise / 55 mobile lists.
