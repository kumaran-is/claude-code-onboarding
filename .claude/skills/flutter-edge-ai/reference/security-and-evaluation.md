# Security and evaluation

Local execution is not automatically secure. Map to existing AISEC-01–50; do not add principles. These are **requirements**, not implemented protections.

## Execution predicates (do not collapse)

1. **Describe.** Naming `flutter_edge_ai` 2.8.0 / `flutter_edge_ai_litertlm` 1.23.0 / `litertlm_dart` 0.20.1 is allowed. It is not an install grant.
2. **Execute in this repo.** Run the Native Assets hook only after **this repo** implements the integrity requirement below. A green Phase 2 fixture does **not** lift this predicate for the toolkit, a scaffold, or a product app.
3. **Qualify.** Do not write “house-compatible” until compile on Flutter 3.50.2 / Dart 3.14.2 has been run in that repo. Do not write “production-qualified” until F2 and F4 evidence exists. Physical GPU without a device is **BLOCKED**.

## Native integrity (NOT IMPLEMENTED)

Do **not** call this fail-closed until app CI hashes the **linked** bytes. Do not fork upstream.

Published `litertlm_dart` 0.20.1 hashes the downloaded **archive** only. Load order: package `native/litert_lm/prebuilt/<platform>/` if the main `LiteRtLm` dylib **exists**, then the platform cache, then `_downloadAndExtract`. `_hasMainLib` is `existsSync` only. Debug and release both use this hook.

Platform cache roots (`_cacheBasePath`):

- macOS: `$HOME/Library/Caches/litertlm_dart/native/<tag>/`
- Windows: `%LOCALAPPDATA%\litertlm_dart\native\<tag>\`
- else: `$HOME/.cache/litertlm_dart/native/<tag>/`

Emptying only `~/.cache/litertlm_dart` on macOS still hits `~/Library/Caches/...`.

Required in **the repo that runs the hook**:

- Pin exact Dart packages and the published hook `checksums:` map (**full 64-hex**; ellipsis tables are an index). This skill does not download those archives. An archive SHA-256 is **not** Google binary signing and is **not** a vulnerability assessment.
- On **every** debug and release build, SHA-256 every file the hook will **register** (main `LiteRtLm`, companions, `StreamProxy` if present) against an app-owned digest. Do this whether files came from prebuilt, cache, or extract.
- A populated `native/litert_lm/prebuilt/` **skips archive verification**. Treat it as that skip.
- Hook `_hashDirectory` hashes **child names**, not bytes. A same-name swap is not an integrity failure for that entry.
- `tar -xzf` has no path jail (MEDIUM). Archive hash does not prove the extract stayed in temp.
- `pubspec.lock` does not pin GitHub native archives.

Fixture-local controls (not toolkit-wide, not a product grant):

- Phase 2: archive-derived file digests + absolute-path `dlopen` of two verified macos dylibs.
- Phase 3: isolated `PUB_CACHE` **replaces** the published hook for that fixture only (no skip-hash, no download, no home cache, no package prebuilt). Tree-verify → copy → verify-files → `CodeAsset` + `DynamicLoadingBundled`. After Xcode/AGP rewrite, **whole-file SHA of the bundled binary is not the archive digest**. Hash **file-backed Mach-O sections** (Apple frameworks) or **allocated ELF PROGBITS** (Android `.so`) of the actual loadable against the verified CodeAsset input. Residuals: fat header, ad-hoc signature, `LC_ID_DYLIB`, LINKEDIT, BSS zerofill, AGP strip of unallocated ELF, TOCTOU until mmap.

Neither replaces the published skip-hash hook. A product that runs that hook still has the skip-hash **HIGH**.

## Residual HIGH until that repo satisfies predicate 2

| Risk | AISEC | Required control | Status |
|------|-------|------------------|--------|
| Cached/prebuilt dylib skip-hash | 12, 37, 47, 50 | Linked-file digest every build; platform cache root; prebuilt = archive-hash skip | Blocks D3 **execution** |
| Silent cloud / model-as-egress | 08, 17, 21, R3 | Independent app policy at **every** tier | Blocks D4, D5, and any local-to-cloud fallback |
| Silent GPU fallback / wrong digits | 06, 45, 50 | `backendFallback: false`; pass `preferredBackend`; record actual backend | Blocks GPU PASS |
| `maxTokens` as output cap | 18, 23 | Separate `maxOutputTokens` | Blocks naive config |

## Egress (NOT IMPLEMENTED)

The model is not egress authority at **D0–D5**. Local-only traffic opens **no socket**. Cloud requires an application allowlist, consent, and budget **outside** the model. A prompt is not that policy. Network failure must not escalate to cloud. Absence of that router is **NOT IMPLEMENTED**, not a pass. Do not encode “D5 only”.

Dangerous combination (private/restricted data + untrusted content + outbound communication) stays denied until independent policy and bound human approval exist (`first-principles.md`).

Logs: backend id, placement, consent id — **never** prompt text (AISEC-07).

## Tools

Proposal ≠ execution. Allowlist + typed schema + validate args + app authorization + bounds + result schema + audit **ids only**.

No unrestricted filesystem, SQL, shell, or network tools. No device-admin or app-admin. A model tool call is a proposal.

Baseline fixture: **zero** of those tools. Side-effecting tools need idempotency + approval by authority tier (`tool-execution-safety.md`).

Untrusted: retrieved docs, images, OCR, prior turns, tool results — user/tool content, never system prompt. Output contract before any state change (`ai-playbook` §2.4). Harness `pre-prompt-injection.sh` does **not** run inside the Flutter process — product tests must (AISEC-03, 04, 44).

iOS virtual session replay is a vendor residual, **not** isolation (AISEC-10).

## Hybrid

```
classify (app constants, not LLM)
  local-only → D1/D3 only, no socket
  cloud-eligible ∧ consent ∧ destination allowlist ∧ budget
    → D4 via existing backend
  else → local or deterministic, user-visible
```

ADK/Genkit/MCP are **not** required for D3.

## Specialized ML and conversion (map to existing AISEC — no new principles)

D1 `.tflite` / ML Kit / MediaPipe is still a trust boundary (AISEC-06, 12, 18, 37, 47).

- Validate **input and output tensor** shape, dtype, quantization params, and range before run. Reject mismatch fail-closed.
- Treat model **metadata and labels** as untrusted data, not code.
- Adversarial images/audio are untrusted content (AISEC-03/04 analog); they do not authorize tools or egress.
- Resource caps: input size, interpreter threads, concurrency (AISEC-18).
- Conversion/quantize supply chain: pin converter version, record recipe, hash **output** artifact; a converted file is a new revision. Workstation tools stay off the device.
- Google ownership of LiteRT does **not** clear community Flutter wrappers (`flutter_edge_ai_*`, `google_mlkit_*`).
- **AI Edge Portal / any remote bench:** no automatic upload. Classification + provenance + human authorization first (AISEC-08, 11, 16). Portal is closed to new Private Preview users.
- Model Explorer local-only is preferred over uploading graphs.
- Parser/native residuals on model files are a vulnerability class, not solved by archive SHA-256.

## Evaluation (no universal thresholds)

**Quality:** task success, exact-match where required, digit copy, JSON validity, tool name/args, refusal if in scope, multimodal only if declared.

**Runtime (profile/release, physical, backend id):** cold/warm load, TTFT, prefill, decode tok/s, E2E, peak RSS, disk, battery, thermal, cancel latency.

**Compatibility:** CPU vs GPU vs NPU separate; fallback-off; context exhaustion; backgrounding.

**Security:** unauthorized tool, malicious doc/image, local-only opens zero sockets, checksum reject, concurrency cap.

**Offline:** installed + airplane; missing model while offline; interrupted install.

Widget tests: scripted fake engine. Physical rows never replaced by fakes. Skill-activation cases are **not** these runtime tests. Do not weaken tests. Do not regenerate goldens to hide GPU corruption.

## Supply chain residuals

DenisovAV / `native-v0.20.1`, not a Google Flutter LLM plugin. Hugging Face is not a production origin. Gemma 4 E2B conversion `gemma-4-E2B-it.litertlm` @ `b3ca0d2f076785a8f4b2219ddbd2bdb99954eae1` is Apache-2.0 (full `google-deepmind/gemma` LICENSE; HF YAML `apache-2.0`; LFS SHA-256 `181938105e0eefd105961417e8da75903eacda102c4fce9ce90f50b97139a63c`; ungated). Native runtime licensing is not the weight license. License review is not predicate 2 and does not authorize download from this skill. MedGemma stays out.

## Community skills

Bundled Edge AI / LiteRT-LM skills: **ADAPT** after P0 skill-inject scan. Never `dart run skills get --all`. House owner wins on name collision.

## Observability / cost

On-device is not free: bandwidth, disk, CDN, battery, native maintenance, device matrix, evals. Compare D0–D5 on those axes without inventing usage volumes.
