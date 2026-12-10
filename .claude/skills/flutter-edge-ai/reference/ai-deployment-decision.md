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

## Google AI Edge → placement (retrieved 2026-12-06)

Google AI Edge is the **ecosystem**. This skill is the Flutter integration framework. A docs URL is not package ownership. Instructional mapping is not executable qualification.

| Capability | Class | D# | Flutter path | Disposition |
|------------|-------|----|--------------|-------------|
| LiteRT runtime | Google-owned runtime; Google-published plugin | D1 | `flutter_litert` **4.3.0** (`google.dev`, `google-ai-edge/flutter_litert`) | **ADAPT** — candidate for specialized ML; not a scaffold default; not an LLM |
| MediaPipe Tasks | Google-owned task APIs | D1 | Native Android/iOS SDK or platform channel. No Google Flutter Tasks package found | **ADAPT** — prefer a matching `google_mlkit_*` task when it exists; else native/channel |
| ML Kit plugins | Community wrapping Google ML Kit | D1 | `google_mlkit_*` `flutter-ml.dev` | **ADAPT** after `package-evaluation`; not `google.dev` |
| LiteRT-LM | Google-owned LLM runtime | D3 | Community `flutter_edge_ai_*`; Google Flutter page still names discontinued `flutter_gemma` | **RETAIN** candidate trio; skip-hash HIGH blocks published-hook execution |
| EmbeddingGemma | Google model; LiteRT-LM embeddings | D1 | Same D3 Flutter path **or** LiteRT embedding API — pick one engine | **DEFER** install until ADR; do not add a second LLM stack |
| AICore / Gemini Nano / Apple FM | OS-managed | D2 | Per-OS product APIs | **REUSE** |
| Google Tensor SDK | Hardware-specific **Beta** | D1/D3 NPU | Pixel Tensor G5/G6 AOT; Linux x86_64 workstation. `flutter_litert` NPU is Qualcomm HTP only today | **DEFER** default; **REJECT** as a scaffold dep |
| LiteRT Torch / Quantizer / Model Explorer | Developer tooling | n/a | Conversion workstation, not a Flutter dep | **ADAPT** guidance; **REJECT** as app dependencies |
| AI Edge Portal | Remote Android fleet benchmark | n/a | Private Preview **closed to new users** (docs). Uploads need classification + human auth | **DEFER**; never auto-upload |
| AI Edge Gallery | Experimental reference app | n/a | Research only; untrusted scripts | **RETAIN** as example; **REJECT** copy into toolkit |
| `llamadart`, extra `flutter_edge_ai_*`, YOLO plugins | Third-party | — | — | **REJECT** as default; ADR if a named requirement exists now |

Do not force Google AI Edge when D0, another qualified stack, or D2 satisfies the need.

## D1 task → simplest qualified path

Do not add a multi-engine abstraction. One implementation per requirement.

| Requirement | Prefer | Not first |
|-------------|--------|-----------|
| Image classify / detect / segment with a `.tflite` | `flutter_litert` `CompiledModel` + tensor contract tests | Local LLM |
| OCR, barcode, face, pose when ML Kit covers it | Matching `google_mlkit_*` | Custom LiteRT unless quality/offline/size fails |
| MediaPipe-only graph | Native Tasks SDK via one platform channel | A second Dart ML framework |
| Local embeddings / semantic search | Embedding model on D1; SQLite/FTS remains D0 | Gemma chat |
| Audio classify / specialized ASR | D0 typed input first; then [speech-to-text-selection.md](speech-to-text-selection.md) (OS `speech_to_text` or candidate local ASR). STT does not require an LLM | D3 as transcript polish only |
| Time-series anomaly / PdM | Small classifier on D1; **safety actuation stays D0** | LLM “advice” as a control |
| Offline technician notes | D3 only if D0/D1/D2 fail the quality bar | Automatic D3 |

## Application examples (architecture only — do not modify those repos)

- **Property Harbor:** equipment photos → D1 classify/detect; OCR → D1; technician-note summary → D3 only if justified; approved offline retrieval → D1 embeddings + existing search. Controls stay D0.
- **Volery:** sensor anomaly / PdM → D1; optional technician assistance → D3. Equipment actuation stays deterministic and independently authorized.
- **DharmaScroll:** navigation and offline reading → D0. Optional future local semantic search → D1. Phase 1 does not need a local LLM.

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
