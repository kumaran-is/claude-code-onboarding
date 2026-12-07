# LiteRT / LiteRT-LM / Gemma architecture (candidates)

**Execution status:** D3 runtime **NOT APPROVED**. Instructional description is allowed. Installing packages or claiming house/production qualification is **per-repo** (predicates 2 and 3 in `SKILL.md`). A green fixture does not transfer. Conversion success is not accelerator qualification.

Google AI Edge (docs 2026-12-06): **LiteRT** = ML runtime (CPU/GPU/NPU). **LiteRT-LM** = LLM orchestration on LiteRT (KV, streaming, tools). **MediaPipe** = prebuilt task APIs. MediaPipe **LLM Inference** is maintenance-only — new LLM work uses LiteRT-LM.

Google-owned: `google-ai-edge/LiteRT-LM` **v0.20.1** Apache-2.0. Flutter LLM path is **community** (`DenisovAV/flutter_edge_ai`, MIT). Google Flutter LiteRT-LM page (updated **2026-06-01**) still names discontinued `flutter_gemma`.

## D1 vs D3 Flutter packages

| Package | Owner | Use |
|---------|-------|-----|
| `flutter_litert` **4.3.0** | Google (`google.dev`) | D1 `.tflite` / LiteRT Next `CompiledModel`. Bundled natives. Android Interpreter GPU removed in 4.0.0 — GPU is `CompiledModel`. NPU in this plugin: **Qualcomm HTP only**; MediaTek / Google Tensor / Exynos **not wired**. |
| `google_mlkit_*` | Community `flutter-ml.dev` wrapping Google ML Kit | D1 when the ML Kit task matches. Not a Google-published Flutter plugin. |
| D3 trio in Pins below | Community | LLM / `.litertlm` only |

Conversion (workstation, **not** a Flutter dependency): LiteRT converter (TF/JAX/Keras/PyTorch → `.tflite`); LiteRT Torch Generative API is **early/unstable** (CPU, Linux, ≥64 GiB RAM). Validate operators, tensor shape/dtype, preprocess/postprocess, and a numeric golden **after** convert. Unsupported ops fail closed. Do not assume the converted graph runs on GPU/NPU.

## Pins (when ADR = D3)

Exact in the **app** pubspec (house forbids carets):

```yaml
flutter_edge_ai: 2.8.0
flutter_edge_ai_litertlm: 1.23.0
litertlm_dart: 0.20.1
```

Pub archive SHA-256 (2026-12-06):

| Package | SHA-256 |
|---------|---------|
| `flutter_edge_ai` 2.8.0 | `20e01689d07e499977c4b11a05d7dcf139985bd5f86751fd5f25b94506b0fb11` |
| `flutter_edge_ai_litertlm` 1.23.0 | `1c5652acfd4c90333ca4884ef63429172ffca56612f50533b286f7aca5414d76` |
| `litertlm_dart` 0.20.1 | `6e0a6f674eace451f6fc3194a5e4a272b2a20f4f6552bee32c995b48e6e39be4` |

`flutter_edge_ai_litertlm` 1.23.0 → `litertlm_dart: 0.20.1` **exact**; `flutter_edge_ai: >=2.7.0 <2.9.0` (still pin 2.8.0). Core registers **no** engine: `LiteRtLmEngine()`. Install `.litertlm` with `fileType: ModelFileType.litertlm` (default is `.task`).

Publisher REST field was **null**; Dart MCP search reported `sashadenisov.dev` (**PARTIAL**). Do not claim a Google Flutter publisher.

Android plugin residue (`android/build.gradle` namespace/group `dev.flutterberlin.flutter_gemma`; consumer ProGuard is **dontwarn-only**):

1. The legacy namespace **stays**.
2. Release qualification includes an **R8/minify** build (debug does not apply those consumer rules).
3. Add `MaterialUiCompatibilityBridge` **only if** the analyzer reports a legacy Material import. `flutter_edge_ai` `lib/` does not import `package:flutter/material.dart`. The upstream example bridge is for agent demo/markdown, outside the D3 trio.

## Reject / defer

| Package | Action |
|---------|--------|
| `litertlm` 0.0.14 yangyuan | REJECT as default |
| `flutter_litert_lm` 0.3.0 | REJECT stale |
| `flutter_gemma` 1.11.4 | REJECT discontinued |
| Other `flutter_edge_ai_*` engines | DEFER unless ADR names them **now** |
| Direct `litertlm_dart` only | CLI/server Dart; Flutter UX needs the facade |

## Native hook (verified published 0.20.1)

Tag `native-v0.20.1` from `DenisovAV/flutter_edge_ai` releases (not `google-ai-edge` CI).

SHA-256 on the **downloaded archive** only. If package `native/litert_lm/prebuilt/<platform>/` or the **platform** cache already contains the main `LiteRtLm` dylib, download+hash is **skipped** (existence check). Cache roots: macOS `$HOME/Library/Caches/litertlm_dart/native/<tag>/`, Windows `%LOCALAPPDATA%\litertlm_dart\native\<tag>\`, else `$HOME/.cache/litertlm_dart/native/<tag>/`. Debug and release Native Assets both use this hook.

Archive SHA-256 pin is the published `litertlm_dart` 0.20.1 `hook/build.dart` `checksums` map (full 64-hex). Sizes (index only):

| Asset | Bytes |
|-------|------:|
| `litertlm-android_arm64.tar.gz` | 12381262 |
| `litertlm-ios_arm64.tar.gz` | 10062222 |
| `litertlm-ios_sim_arm64.tar.gz` | 10302428 |
| `litertlm-macos_arm64.tar.gz` | 13925003 |
| `litertlm-linux_x86_64.tar.gz` | 23648023 |
| `litertlm-linux_arm64.tar.gz` | 21640581 |
| `litertlm-windows_x86_64.tar.gz` | 80301025 |

No `android_x86_64` / `ios_sim_x86_64` checksums → hook returns **no CodeAsset**. The Dart **build can still succeed**; first use fails at **dlopen**. A green x86_64 build is neither support nor fail-closed proof. `tar -xzf` has no path jail (MEDIUM). NPU Maven/QAIRT and `gpu_artisan` are **opt-in user-defines** — default off; the model must not set them. Android 16 KB page size is a hook link comment (`max-page-size=16384`), not a house measurement.

Integrity (product, **NOT IMPLEMENTED**; not a kit hook): hash the **linked** files on every debug/release build (prebuilt, platform cache, or extract; include `StreamProxy`). Wipe the **platform** cache root (macOS `~/Library/Caches/litertlm_dart/native/<tag>/`, not only `~/.cache`). Populated `native/litert_lm/prebuilt/` skips archive hashing. Directory name-hash is not a digest. `pubspec.lock` does not pin native blobs. Fixture evidence does not authorize the toolkit, a scaffold, or a product app. Details: `security-and-evaluation.md`.

Backend identity, context vs output budgets, and device classes: `model-lifecycle-and-device-guardrails.md` (do not duplicate here).

## Gemma 4 artifacts (not downloaded by this skill)

Prefer one **official** LiteRT Community file. Do not download E2B and E4B for curiosity.

| File | Bytes (HF LFS) | Notes |
|------|----------------|-------|
| `gemma-4-E2B-it.litertlm` @ `b3ca0d2f076785a8f4b2219ddbd2bdb99954eae1` | 2588147712 | Generic CPU/GPU candidate; LFS oid `181938105e0eefd105961417e8da75903eacda102c4fce9ce90f50b97139a63c` |
| `*-gpu.litertlm` | ~2.01e9 | GPU_ARTISAN; needs `gpu_artisan: true` — out of baseline |
| NPU SoC files | ~3e9 | Matching SoC + user-define only |

Gemma **4** E2B conversion at that revision: Apache-2.0 (full `google-deepmind/gemma` LICENSE; HF YAML `apache-2.0`; ungated). Native runtime Apache-2.0 is not the weight license. Identity is not an install grant (predicate 2). Gemma **3 and earlier**: Gemma Terms — not interchangeable. MedGemma: out of baseline (health). FunctionGemma: consider later if tools-only quality is enough; mixed community conversions — do not pick a random fork.

Web `@litert-lm/core` CDN: out of mobile fixture scope.

## House integration

Riverpod 3, feature `data/domain/presentation`, Freezed sealed states (`Unavailable`, `Download`, `Ready`, `Generating`, `ContextFull`, `Error`). Domain port must not leak engine types. One engine registered. Do not add an agent framework because the model supports tools.

## Flutter facade (fixture-verified APIs — not a product grant)

A disposable `/tmp` Flutter app with the pins above used `LiteRtLmEngine(backendFallback: false)` and recorded `activeBackend`. That is **not** toolkit install permission and **not** a consuming-app grant.

- Request `preferredBackend`; qualify GPU only when `activeBackend` is GPU. CPU after a GPU request is a CPU row.
- KV window is `maxNumTokens` / `maxTokens`. Reply length is `maxOutputTokens`. Do not use one for the other.
- `automaticToolCalling: false` where the facade exposes it; the app allowlist authorizes tools. Unknown, invalid, unauthorized, and cloud tools are Dart DENY.
- Native Assets `@rpath` load is a different path from Phase 2 absolute-path `dlopen`. Published 0.20.1 still skip-hashes cache/prebuilt. Fixture-local isolated `PUB_CACHE` hook + Mach-O/ELF **section** identity of bundled loadables is not app CI.
- Whole-file SHA of Xcode frameworks / AGP-stripped `.so` is **not** the archive digest. Hash file-backed Mach-O sections or allocated ELF PROGBITS of the actual loadable.
- Widget/Maestro UI tests use a scripted fake engine. Runtime rows use real inference. Maestro is primary native E2E. Do not use browser Playwright as native proof.
- Android 2 GiB is AVD **RAM**, not disk. E2B can be provisioned on guest userdata; `litert_lm_engine_create` still **SIGABRT**s in `LiteRtCreateCompiledModel` on that class. A larger AVD is in scope only when host disk can preallocate its userdata. iOS simulator FS is not the host `/tmp` path — provision into sandbox Documents (APFS clonefile is not a second full copy). Simulator/emulator is not physical GPU/NPU. Physical Android/iOS remain **BLOCKED** until those devices exist.
- Desktop tok/s and short-prompt digit copy are host measurements. They do not set a phone SLA and do not close long-context GPU numerical defects.
