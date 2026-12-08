---
name: flutter-edge-ai
description: "Use when deciding D0–D5 placement for Google AI Edge, LiteRT, LiteRT-LM, MediaPipe Tasks, Gemma or EmbeddingGemma local models, AICore or Gemini Nano, Apple Foundation Models, hybrid local/cloud intelligence, on-device specialized ML (image classification, object detection, OCR, local embeddings), model quantization (quantize), hardware acceleration, on-device model benchmark, local LLM model lifecycle, or Flutter on-device speech-to-text / STT / local transcription / on-device voice input (flutter_edge_ai_speech, speech_to_text, Whisper, Moonshine, Parakeet, VAD). Triggers: Google AI Edge, LiteRT, LiteRT-LM, MediaPipe, Gemma, EmbeddingGemma, AICore, Foundation Models, hybrid intelligence, local inference, on-device LLM, on-device ML, quantization, quantize, benchmark, Model Explorer, speech-to-text, STT, local transcription, on-device voice input, flutter_edge_ai_speech, speech_to_text, Whisper, Moonshine, Parakeet, VAD."
allowed-tools: Read, Grep, Glob
metadata:
  triggers: Google AI Edge, LiteRT, LiteRT-LM, MediaPipe, Gemma, EmbeddingGemma, AICore, Gemini Nano, Foundation Models, hybrid intelligence, local inference, on-device LLM, on-device ML, quantization, quantize, benchmark, Model Explorer, model lifecycle, speech-to-text, STT, local transcription, on-device voice input, flutter_edge_ai_speech, speech_to_text, Whisper, Moonshine, Parakeet, VAD
  related-skills: flutter-mobile, ai-playbook, ai-decision-record, flutter-security-expert, accessibility-audit, ai-chat, eval-guide, voice-ai-development
  domain: frontend
  role: specialist
  scope: implementation
  output-format: document
last-reviewed: "2026-12-07"
---

## Iron Law

**NO LOCAL LLM UNTIL D0–D2 ARE INSUFFICIENT, AND NEVER LET THE MODEL AUTHORIZE EGRESS.** Default is deterministic code (D0). The D3 package trio is a **candidate**. Three predicates, never collapsed:

1. **Describe** the trio and the skip-hash fact. Description is not install permission.
2. **Execute in this repo only** after **this repo** hashes the **linked** native files on every debug and release build (prebuilt, platform cache, or extract; include `StreamProxy`), using the **platform** cache root and treating package `native/litert_lm/prebuilt/` as an archive-hash skip. Emptying `~/.cache/litertlm_dart` on macOS is not a clean cache. A green disposable fixture does **not** authorize install here or in any other repo. Status of that control: **NOT IMPLEMENTED** in this toolkit and in product CI. A `/tmp` fixture-local hook (isolated `PUB_CACHE`, no skip-hash) plus post-build Mach-O/ELF **section** identity of the bundled loadables is **not** app CI and does **not** replace the published hook.
3. **Qualify** only after compile (F22) and the named device/backend matrix (F4, F2) have actually been run. “House-compatible” and “production-qualified” stay unclaimed until then.

Do not `flutter pub add` these packages, run Native Assets hooks, or download `.litertlm` weights from this skill.

# Flutter edge placement

Optional, task-activated. Placement letters **D0–D5** are architectural alternatives — not playbook blast-radius 0–5, not engineering T0–T3, not autonomy A0–A4.

## When to load

Load after `/ai-decision-record` when the task names: Google AI Edge, LiteRT, LiteRT-LM, MediaPipe, Gemma or EmbeddingGemma local, Flutter Edge AI, OS-managed foundation models, hybrid local/cloud AI, on-device specialized ML, model quantization, hardware acceleration, model lifecycle, local-inference security/performance, or Flutter on-device speech-to-text / STT / local transcription / on-device voice input (`flutter_edge_ai_speech`, `speech_to_text`, Whisper, Moonshine, Parakeet, VAD).

A valid outcome is **D0 — do not add AI**. Speech-to-text does **not** require an LLM.

## When not to load

Ordinary UI, navigation, Riverpod, SQLite FTS, calculations, validation, offline **sync** without inference, backend-only / Firebase AI only, web-only, routine Flutter tests, docs-only. Audio **playback**, narration, TTS-only, or backend-only transcription (no local Flutter runtime) → not this skill (`voice-ai-development` owns cloud STT/TTS). Cloud streaming chat UI without on-device runtime → `ai-chat` + D4 owners, not this implementation path.

## Load map

Do **not** load every reference on every activation. Load the speech reference only when the task has a speech-recognition requirement.

| Task | Read |
|------|------|
| Every activation | Iron Law, then [reference/ai-deployment-decision.md](reference/ai-deployment-decision.md). Stop if D0. |
| D1 LiteRT / MediaPipe / conversion / D3 pins | [reference/litert-gemma-architecture.md](reference/litert-gemma-architecture.md) |
| Download, quantization, accelerators, devices | [reference/model-lifecycle-and-device-guardrails.md](reference/model-lifecycle-and-device-guardrails.md) |
| Tools, injection, tensor validation, evals | [reference/security-and-evaluation.md](reference/security-and-evaluation.md) |
| On-device / OS / hybrid speech-to-text | [reference/speech-to-text-selection.md](reference/speech-to-text-selection.md) — then security/lifecycle rows the STT task actually needs |

App structure, Riverpod, Maestro: `flutter-mobile`. Tokens/a11y: `design-system`, `accessibility-audit`. Necessity/G1–G24: `ai-playbook`. Do not copy those checklists here.

## Placement (one screen)

```
D0 Deterministic → D1 specialized ML → D2 OS-managed FM
 → D3 app-managed local LLM → D4 cloud → D5 hybrid (app policy, not the model)
```

Anti-patterns: local LLM for search/filter/rules; treating airplane-mode as automatic D3; bundling GB weights in git/assets; silent cloud fallback (including silent cloud STT); treating app-side batch chunking as native streaming; imposing a 5 s session cap on Parakeet `transcribeStream`; `maxTokens` as reply length; simulator as physical GPU proof; `dart run skills get --all`; enabling every `flutter_edge_ai_*` engine.

## D3 candidate status (2026-12-07)

Provisional pins **when an ADR selects D3** (do not add in this toolkit or by default in `/scaffold-flutter-app`):

- `flutter_edge_ai` **2.8.0** (community facade; no engine alone)
- `flutter_edge_ai_litertlm` **1.23.0** (depends on `litertlm_dart: 0.20.1` exact, `flutter_edge_ai >=2.7.0 <2.9.0`)
- `litertlm_dart` **0.20.1** (Native Assets hook → GitHub `DenisovAV` tag `native-v0.20.1`)

Google owns LiteRT-LM **v0.20.1** (Apache-2.0). Flutter bindings are **community**, not Google-published. `litertlm` 0.0.14 (`yangyuan`) is not an official Google binding. `flutter_gemma` is discontinued.

**NOT APPROVED for execution** in any repo that has not satisfied predicate 2 **in that repo**. Published hook SHA-256 still applies only to a **fresh archive download**; cached/prebuilt skip-hash **HIGH** remains upstream. A fixture-local hook is **not** a production-repo fix. A scoped disposable Flutter fixture (same pins, isolated `PUB_CACHE`, fixture-local hook + post-build section identity) produced macOS Flutter CPU and Metal GPU rows with `LiteRtLmEngine(backendFallback: false)` and `activeBackend` recorded. Android arm64 **compile**, APK ELF section identity, and R8/minify passed. Emulator inference is **BLOCKED**: the 2 GiB figure is AVD **RAM** (`MemTotal` 2012188 kB); the 2.4 GiB E2B file can sit on guest disk, but `litert_lm_engine_create` **SIGABRT**s in `LiteRtCreateCompiledModel`. A dedicated 8 GiB ARM64 AVD could not boot on this host (userdata preallocation). iOS arm64 simulator **compile** and framework section identity passed; sim **CPU** inference **PASS** via an APFS clonefile into sandbox Documents (host `/tmp` is still not the runtime path; not a second full copy). Physical Android/iOS remain **BLOCKED**. None of that authorizes this toolkit, a scaffold, or a product app. See architecture and security references.

## Owners (do not duplicate)

| Concern | Owner |
|---------|--------|
| Feature folders, Riverpod 3, `material_ui`, Maestro | `flutter-mobile` |
| AI vs not, G1–G24 | `ai-playbook` + `/ai-decision-record` |
| Streaming chat UX | `ai-chat` |
| WCAG, download/progress live regions | `accessibility-audit` |
| Storage / pinning / privacy | `flutter-security-expert` |
| Native E2E | Maestro primary (`testing-tool-selection.md`) |
| Cloud agents | `agentic-ai-dev` / `google-adk` (not required for D3) |
| Cloud / backend STT, TTS, voice agents | `voice-ai-development` (not this skill) |
| OS STT permissions / `speech_to_text` pin | `flutter-native-capabilities.md` (**7.5.0** RETAIN) |

Fine-tuning, local RAG, multi-engine ONNX/llama, GenUI+LLM, GPU_ARTISAN, NPU user-defines: **advanced / opt-in**, not baseline. Speech engine choice is the conditional STT reference, not “enable every engine”.

## `/next` and `/verify`

Plans that touch on-device AI name placement **D#**. `/verify` Flutter block is unchanged: instructional tests ≠ inference. Missing device = **BLOCKED** / **NOT RUN**, never Playwright-as-native.

Reviewers after D1–D5 implementation: `ai-security-reviewer`, `flutter-security-expert`, `accessibility-auditor`, `riverpod-reviewer`, `code-reviewer`.

## Verify

```bash
python3 .claude/skills/writing-skills/scripts/check-skill-spec.py --dir .claude/skills \
  --prompt "Add LiteRT-LM Gemma local inference with a model lifecycle" \
  --expect flutter-edge-ai --forbid angular-spa,react-spa
python3 .claude/skills/writing-skills/scripts/check-skill-spec.py --dir .claude/skills \
  --prompt "Add LiteRT image classification in Flutter" \
  --expect flutter-edge-ai --forbid angular-spa,react-spa
python3 .claude/skills/writing-skills/scripts/check-skill-spec.py --dir .claude/skills \
  --prompt "Add a Riverpod provider and a widget test for the Flutter login screen" \
  --expect flutter-mobile --forbid flutter-edge-ai
python3 .claude/skills/writing-skills/scripts/check-skill-spec.py --dir .claude/skills \
  --prompt "Add a Riverpod provider for Flutter SQLite FTS search" \
  --expect flutter-mobile --forbid flutter-edge-ai
python3 .claude/skills/writing-skills/scripts/check-skill-spec.py --dir .claude/skills \
  --prompt "Add on-device speech-to-text in Flutter with flutter_edge_ai_speech Whisper Tiny" \
  --expect flutter-edge-ai --forbid angular-spa,react-spa
python3 .claude/skills/writing-skills/scripts/check-skill-spec.py --dir .claude/skills \
  --prompt "Add Deepgram streaming STT to the FastAPI worker" \
  --forbid flutter-edge-ai
python3 .claude/skills/writing-skills/scripts/check-skill-spec.py --dir .claude/skills \
  --prompt "Play just_audio narration in a Flutter widget" \
  --expect flutter-mobile --forbid flutter-edge-ai
bash .claude/scripts/check-context-budget.sh --strict
```

- [ ] ADR records placement D0–D5 (or N/A with reason)
- [ ] D0 chosen unless D1–D5 justified; STT does not imply D3
- [ ] No D3 or speech packages installed from this skill; no model/native downloads
- [ ] No claim of physical-device or GPU evidence without a named backend and device class
- [ ] Model is not egress authority at any D#; local-only opens no socket; cloud code absent = NOT IMPLEMENTED
- [ ] No silent cloud STT fallback; `onDevice: true` is not offline proof
