# Speech-to-text selection (instructional)

Optional D0–D5 placement for **Flutter speech recognition**. Not a runtime upgrade. Do not `flutter pub add` speech packages, download models or natives, or run `dart run skills get --all` from this file. House D3 pins stay `flutter_edge_ai` **2.8.0** / `flutter_edge_ai_litertlm` **1.23.0** / `litertlm_dart` **0.20.1**. Cached/prebuilt skip-hash **HIGH** remains OPEN (`security-and-evaluation.md`). Instructional acceptance is not production qualification.

STT does **not** require an LLM. Map onto the existing 30 principles (`ai-deployment-decision.md`); add only speech-specific rows below.

Sources (2026-12-07; Context7 quota exceeded this session): pub.dev `flutter_edge_ai_speech` **0.7.2** + changelog; https://flutteredge.ai/docs/speech and `/docs/models`; pub.dev `speech_to_text` **7.5.0**; Android `SpeechRecognizer`; Apple Speech. Upstream `flutter-edge-ai-speech` skill is **ADAPT** only — do not install or duplicate it (`package-evaluation.md` §9).

## Placement (speech)

Default **D0**. Requirement-driven; no universal default model.

| D# | Speech meaning | Typical path | LLM? |
|----|----------------|--------------|------|
| **D0** | Keyboard, typed search, existing UI | Current Flutter input | No |
| **D1** | App-managed local ASR | Candidate `flutter_edge_ai_speech` after independent integrity/compat qualification | No |
| **D2** | OS-managed recognition | `speech_to_text` 7.5.0 (`flutter-native-capabilities.md`) wrapping Android `SpeechRecognizer` / Apple Speech | No |
| **D3** | Optional local LLM **polish** of an already-captured transcript | Existing D3 candidate trio — **not execution-approved** | Yes, after D0–D2 fail |
| **D4** | Cloud STT | Existing backend owners (`voice-ai-development`) | Optional |
| **D5** | Hybrid | **Application** policy + consent; model never chooses egress | Policy |

Do not replace an approved production streaming STT path without side-by-side qualification. Cloud fallback needs an approved data-egress policy and consent. Never silent switch to cloud. If strict offline cannot be proven, fail closed or offer typed input.

Generic scenarios (do not encode product architecture): optional consumer voice; offline short-form dictation; multilingual search; field-service transcription; continuous voice-first; privacy-critical speech.

## Verified package facts vs house pins

| Artifact | Latest published 2026-12-07 | House Edge AI pin | Disposition |
|----------|-----------------------------|-------------------|-------------|
| `flutter_edge_ai_speech` | **0.7.2** (MIT; `flutter_edge_ai ^2.8.0`, `flutter_edge_ai_litertlm ^1.23.1`, `litertlm_dart >=0.20.1+1 <0.20.2`) | not a house default | **candidate** — do not add from this skill |
| `flutter_edge_ai_litertlm` | **1.23.1** (`litertlm_dart ^0.20.1+1`) | **1.23.0** | Do **not** auto-upgrade |
| `litertlm_dart` | **0.20.1+1** (`native-v0.20.1-a`) | **0.20.1** | Do **not** auto-upgrade |
| Parakeet `transcribeStream`/`flush`; Silero VAD v6.3 | speech **0.7.0** | — | Newer speech/native need **independent** runtime integrity + compatibility before app adoption |
| `speech_to_text` | **7.5.0** (7.6.0-beta.4 exists) | **7.5.0** in native-capabilities | **RETAIN** |

Speech 0.7.2 is native FFI (Android **arm64-v8a**, **minSdk 30**). Web is a stub (`UnsupportedError`). Do not infer web STT from pub.dev platform badges. Do not assume x86_64 Android emulator compatibility.

## Engine candidates

Sizes are **documented INT8 (or native) model-file** sizes from flutteredge.ai/docs/models (2026-12-07). Tokenizer adds ~0.4–2.5 MB. File size ≠ installed footprint ≠ mapped memory ≠ anonymous memory ≠ peak process RSS. Author phone benches are **observations**, not house qualification.

| Candidate | Documented INT8 / native | Intended evaluation | Languages (package) | Notes |
|-----------|-------------------------:|---------------------|---------------------|-------|
| OS-native (`speech_to_text`) | No app-managed model | Short commands / lightweight voice | Device-installed locales | Session limits and cloud/on-device mix are **OS** policy |
| Moonshine Tiny | **52 MB** (f32 109 MB) | English short-form offline | English-only; `language:` → `ArgumentError` | Batch window **5 s** |
| Whisper Tiny | **41 MB** (f32 151 MB) | Lightweight multilingual | Whisper multilingual checkpoints (99 codes); `language` is **output** language | Batch window **30 s** |
| Whisper Base | **77 MB** (f32 290 MB listed, **not run** in registry) | Higher-capacity multilingual | Same as Tiny | Do not assume quality for every locale |
| Parakeet CTC 0.6B | **596 MB** (f32 2.35 GB) | Specialized **streaming** transcription | English-only; `language:` → `ArgumentError` | Batch window **5 s**; stream uses overlapping 5 s windows — **not** a 5 s session cap |
| Cloud STT | No local model | Streaming, broader languages, managed inference | Provider | D4; `voice-ai-development` |

Prefer smaller quantized files for **initial** mobile evaluation. Do not universally force a precision/backend. Record SPDX per **artifact** (package MIT ≠ model license). NPU speech builds: package **refuses**.

## Audio contract and silent truncation

`transcribe` / `transcribeStream` take **raw 16 kHz mono signed 16-bit little-endian PCM** (`Uint8List`), not a WAV container. A WAV or 48 kHz buffer is **not rejected** — it transcribes wrong. When extracting PCM from WAV, parse the `data` chunk; do not skip a fixed 44-byte header (iOS `FLLR` / `LIST` / `fact`).

| Model | Batch window | Over-length |
|-------|--------------|-------------|
| Moonshine | 5 s | **Silently truncated** |
| Parakeet (batch `transcribe`) | 5 s | **Silently truncated** |
| Whisper | 30 s | **Silently truncated** (40 s clip → first 30 s, no error) |
| Shorter than window | — | Zero-padded |

App requirements: validate duration before inference; segment covering **every** recorded sample; preserve order; merge with overlap handling; detect missing/duplicate segments; **no silent transcript truncation**. Regression fixtures: recordings **longer than** each model window. Batch window size ≠ streaming session duration. Application-side chunking of a batch API is **not** native streaming.

## Streaming vs batch

Capability: `recognizer.streaming != null` (Parakeet). Moonshine/Whisper: `streaming` is null; `transcribeStream` fails with `UnsupportedError` when listened to.

Parakeet (0.7.0+): `transcribeStream(pcm16kMono)` then `flush()` at VAD end-of-utterance. Updates: `confirmedDelta` (final), `unconfirmed` (may change), `endpoint`. `flush()` closes an utterance without ending the stream. One stream at a time; concurrent `transcribe` waits. Buffer cap `TranscribeStreamOptions.maxBufferedAudio` (default 10 s) then `SpeechStreamOverrunException`. `StreamingLatency.lowLatency` (window every 1.25 s) vs `balanced` (2.5 s). NPU builds do not stream. Stop/dispose the **app** recorder; `close()` the recognizer after cancel. A closed recognizer fails in-flight work through the returned `Future` (0.5.11+).

Do **not** apply Android OS-native ~5 s pause timeout (`speech_to_text` troubleshooting) to Parakeet streaming.

VAD (Silero v6.3, MIT, **1.25 MB** bundled asset, CPU isolate, native only): onset (`VadSpeechStart` after `minSpeech` 250 ms), end (`minSilence` 600 ms / `maxUtterance` 30 s / input end), `probabilities` per 32 ms frame. Keep pre-roll (`minSpeech + minSilence` + pad + one chunk) so short utterances are not lost. VAD **segments**; it does not turn Moonshine/Whisper into native streaming. `close()` a running detect stream → `StateError`.

## Language

Moonshine and Parakeet are English-only **and** reject `language:` with `ArgumentError` — including `'en'`. Do not pass `en` because the model hears English. Application locale validation ≠ model API arguments.

Whisper: per-call output code (`'en'`, `'de'`, `'uk'`; default `'en'`). Changes what the model **writes**, not what it hears: `'en'` on German audio **translates** to English, not an error. Unknown code → `ArgumentError`. `getActiveStt(language:)` retargets the process-wide singleton. Qualify the **app's** languages, accents, and vocabulary; multilingual weights are not acceptable quality for every locale.

## OS-native recognition and privacy

`speech_to_text` 7.5.0: short commands/phrases, not continuous dictation. Permissions: Android `RECORD_AUDIO` (+ `INTERNET` because recognition **may use remote services**); iOS `NSMicrophoneUsageDescription` + `NSSpeechRecognitionUsageDescription`. `SpeechListenOptions.onDevice` defaults **false**. `locales` / `localeId` are **installed** language packs, not a network-off proof.

Android: `isOnDeviceRecognitionAvailable` / `createOnDeviceSpeechRecognizer` are the strict on-device factory; ordinary `createSpeechRecognizer` may use a network service. `EXTRA_PREFER_OFFLINE` is a **preference**, not a guarantee. Android often ends a listen after a short pause (~5 s on tested devices) — that is an OS session constraint.

Apple Speech (`SpeechAnalyzer` / `SpeechTranscriber`, plus legacy `SFSpeechRecognizer`): on-device vs server is an OS/asset question (`AssetInventory`). A keyboard-dictation-like path may leave the device. Use a strict on-device API (`requiresOnDeviceRecognition` or the current equivalent) when the requirement **prohibits** network processing; then verify with airplane mode. Missing language assets → fail visible, do not download silently on cellular without consent.

Never treat `onDevice: true` as offline proof. Partial results are display-only until final. `listenFor` / `pauseFor` bound capture; no indefinite microphone. Cancel vs stop are distinct.

## Hardware and backends

Package-author Galaxy S23 observations (Adreno 740, 8 GB, **not** house evidence): Moonshine f32 GPU ~0.25 s/window, anonymous ~0.44–0.68 GB; CPU ~0.8 s / ~0.36 GB. Parakeet int8 CPU ~1.5 s / ~0.83 GB; f32 CPU ~2.4 s / ~2.4 GB; **f32 GPU does not load** (LMK during `getActiveStt`). At LiteRT default fp16, Moonshine f32 returned **NaN** on Adreno 740; the package requests fp32 for STT. INT8 GPU compile needs `litertlm_dart` **0.20.1+1** (status 3 before). Low-memory killer has stopped Parakeet int8 on 4 GB phones and on S23 GPU. Not run on iPhone. Prefer INT8 on CPU for first phone eval. Record `activeBackend`; CPU fallback is never GPU success. Battery/thermal: physical profile/release only.

## Speech-specific evaluation

Reuse principle 28 (`eval-guide`) and runtime rows in `security-and-evaluation.md`. Extra measures on **domain recordings** (hash-pinned): WER, CER, domain vocabulary, language/accent, noise and short utterances, time-to-first partial, finalization latency, real-time factor, sustained throughput, hallucinated/repeated phrases, missing/duplicate segments, interrupt/cancel, **window truncation**, mic/audio-session lifecycle. Widget tests: fake recognizer. Physical-device rows required before production runtime approval. Package docs and author WER are **not** that approval.

## Accessible voice UX

Owners: `accessibility-audit`, `design-system`, `ai-chat` (progress/cancel). Require visible recording state; accessible start/stop; permission-denial → Settings; model-download and offline status; **editable** transcript; cancel; error recovery; typed-input alternative; no indefinite capture; no silent audio upload. Transcripts are **untrusted input** (AISEC-03/04 analog). Do not log PCM, partials, or transcript text. Voice-originated commands pass deterministic validation and authorization **before** execution (`tool-execution-safety.md`). Haptics only after a confirmed result (`flutter-engineering` UIUX-31–36).

## Explicit exclusions

TTS, `VoiceSession` (STT→LLM→TTS), voice agents, model/native downloads, disposable apps, emulators, inference benches, D3/speech pin upgrades, `.mcp.json`, hooks, `--approve`.
