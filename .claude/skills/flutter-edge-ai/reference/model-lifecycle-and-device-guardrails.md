# Model lifecycle and device guardrails

Applies when placement is D1–D5. D3 install is **not authorized** in the toolkit, a scaffold, or any other repo until that repo satisfies predicate 2.

## Manifest (product app)

Fields: model id, immutable revision, format, version, expected bytes, SHA-256, signature/provenance if any, compatible runtime versions, backends, capabilities, SPDX license, origin **allowlist**, rollback id.

Production origin: org GCS / artifact registry / Firebase Storage with matching IAM. Hugging Face = **dev-only**. OS-managed D2: no app-shipped foundation weights.

Product `.gitignore`: `*.litertlm`, `*.gguf`, `*.task`, `*.tflite` weights (not a toolkit hook). `git add -f` is not solved by PreToolUse.

## Download and install

- Disclose **user-visible size** before fetch
- Wi-Fi preference; **explicit** cellular consent (UIUX-67)
- Disk preflight: final + temp
- Resumable; reject checksum mismatch; atomic move; rollback; delete; eviction
- Interrupted download ≠ installed
- Unsupported device: skip download, typed `Unavailable`
- Accessibility: progress, cancel, retry, insufficient-storage — `accessibility-audit` + `ai-chat` live regions; `Semantics(identifier:)`

Never bundle multi-GB models in assets. Do not invent a universal store size cap.

## Backend identification

Record: requested backend, **actual** backend, fallback reason, capability, and the **activation type actually used**.

API names (0.20.1 / 1.23.0 / 2.8.0 — re-check pins):

- Flutter facade (`flutter_edge_ai_litertlm`): request `preferredBackend`; actual `activeBackend`; qualify with `LiteRtLmEngine(backendFallback: false)` **and** pass `preferredBackend`. Fallback-off with no `preferredBackend` still attempts **GPU**.
- Plain Dart (`litertlm_dart` `Engine.create`): one attempt, internal fallback off. Request `EngineConfig.backend`; actual after success is `Engine.backend` (no separate `activeBackend` getter).

CPU after a GPU request is a **CPU** row. NPU is never inferred from native ads — matching compiled bundle + opt-in flag + SoC. macOS Metal GPU PASS is a **desktop** row, never mobile GPU/NPU.

Do not merge these GPU failure classes:

- Gemma 4 FP16 digit-copy (`gpuActivationFor` switches Gemma 4 on GPU to **float32** when `maxNumTokens > 2048`). A context above 2048 is an FP16 measurement **only when float16 actually ran**.
- Adreno work-group / float32 failures (distinct defect).
- OpenCL `<uses-native-library required="false">` load failure (third class).

Low-RAM: float16 may be required; then forbid numeric-copy tasks or use CPU.

## Context and output budgets

| Budget | Control |
|--------|---------|
| Total window | `maxTokens` / `maxNumTokens` (KV). Qualification records the **resolved** window. |
| CPU/GPU floor | A value **below 1024 is raised to 1024**. This is not a ceiling. |
| Default if omitted | Non-Apple GPU may be **cut to 4096** when the bundle declares more (`liteRtLmDefaultContextTokens`). Model-card 32k is not that window. |
| Prompt + multimodal | count images/audio (`maxNumImages`) |
| History | session isolation; cap turns |
| Generated | `maxOutputTokens` (thinking included) |
| Exhaustion | typed ContextFull; no silent trim |
| Session RSS | `maxConcurrentSessions`; dispose |
| NPU | compiled `cache_length` |

Application cancellation if the runtime path cannot hard-cap output (native work may continue until stop is acknowledged).

## Device classes (never infer)

| Class | Use |
|-------|-----|
| Host compile / `pub get` | Pins resolve |
| iOS Simulator **arm64** | CPU smoke only (`ios_sim_arm64` archive). Host `/tmp` is not the simulator FS; provision into sandbox Documents (clonefile OK). |
| iOS Simulator x86_64 | Published hook: no CodeAsset; build may succeed; **dlopen at first use**. Fixture-local hook fail-closes unless `EXCLUDED_ARCHS` drops x86_64. |
| Android emu **arm64** | Compile/CPU smoke if **RAM** holds the working set; 2 GiB `hw.ramSize` **BLOCK**s E2B at `LiteRtCreateCompiledModel` even when guest disk holds the file. Airplane-after-install is a separate row. |
| Android emu x86_64 | No CodeAsset; build may succeed; **dlopen at first use** |
| Desktop | Desktop row, not mobile evidence |
| Android/iOS **physical** | CPU/GPU with fallback off and `preferredBackend` set |
| Production SKU list | Named devices |

Playwright / Flutter web ≠ native. Missing hardware: **BLOCKED** / **NOT RUN**.

## Runtime lifecycle

Cancel, dispose native engine/session, `ref.mounted` after await. Do **not** wipe model cache on timeout (same as credentials: only on explicit rejection). Backgrounding: fixture `AppLifecycleListener` cancels on inactive and disposes on detach — not physical-device proof. One owner for keyboard/safe-area (`flutter-engineering`).

## Native build notes (version-specific — re-check)

Do not freeze workaround snippets as eternal standards. Re-read the **pinned** package.

- Android plugin id `dev.flutterberlin.flutter_gemma` **stays**. Consumer ProGuard is dontwarn-only: a **release minify** build is a qualification row; debug is not that proof.
- Add a Material compatibility bridge **only if** analyze reports a legacy `package:flutter/material.dart` import.
- iOS: code-sign FFI dylibs.
- 16 KB Android page size is a hook comment (`max-page-size=16384`), not a house measurement.

## Optimization (measured, never mandated)

LiteRT Quantizer (post-training; recipes such as weight-only / dynamic / static INT8). Dynamic is the usual CPU/GPU starting point; static often for NPU and needs calibration data. Selective / mixed-precision / blockwise exist for accuracy recovery.

Require **before/after** size, latency, peak RSS, and a task golden. Do not mandate INT8, float16, or float32. Preserve Gemma GPU numerical rules above: a short-prompt digit copy is **not** long-context GPU proof. Conversion + quantize ≠ every-accelerator support.

**Model Explorer** (`developers.google.com/edge/model-explorer`): local or Colab graph visualization. Dev tool, not a runtime, not an upload path.

## Hardware / NPU (opt-in)

| Path | When | Default |
|------|------|---------|
| CPU | Always a qualification row | On |
| GPU (`CompiledModel` / Metal / requested GPU) | `activeBackend` proves it | Off until measured |
| Qualcomm HTP via `flutter_litert` | Named SoC + vendor runtime **app-provided** | Off |
| Google Tensor SDK Beta | Pixel Tensor **G5/G6**, AOT on Linux x86_64, signup | Off; not in `flutter_litert` NPU table |
| MediaTek / Exynos | LiteRT docs; not in `flutter_litert` 4.3.0 | Off |

Do not add NPU Maven/QAIRT, Tensor SDK, or `gpu_artisan` by default. Unsupported device → typed `Unavailable`, skip download.

## Benchmark evidence classes (do not collapse)

| Class | Proves | Does not prove |
|-------|--------|----------------|
| Vendor bench | Vendor claim | Our SKU |
| AI Edge Portal | Remote Android fleet if **authorized** | Closed to new Private Preview users; not auto-upload |
| Desktop / simulator / emulator | That class only | Physical GPU/NPU/battery/thermal |
| Physical profile/release | Named device + backend | Other SKUs |
| Production telemetry | Field | Lab golden |

Cold/warm init, TTFT (LLM), latency, tok/s, peak RSS, model bytes, runtime cache, cancel latency are separate rows. Desktop tok/s is not a phone SLA.

## Offline evidence classes (do not collapse)

| Class | Proves | Does not prove |
|-------|--------|----------------|
| Application policy | Dart DENY of cloud / missing-model-offline | Isolation |
| Observed local file load | Inference used a local artifact | Zero host sockets |
| Process sandbox | That invocation | Host-wide egress |
| Emulator/simulator airplane | OS network-off behaviour | Physical radio |

Do not disable the developer-machine firewall to manufacture zero egress.

## Thermal / battery

Bound workloads; user-visible degradation; no invented tok/s SLA. Vendor benches (e.g. S26 Ultra) are **vendor claims**. Physical battery/thermal: **BLOCKED** without the device.
