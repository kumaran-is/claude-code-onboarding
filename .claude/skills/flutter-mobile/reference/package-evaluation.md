# Package Evaluation — Flutter 3.50.x / Dart 3.14.0

Use before adding any pub.dev dependency. Applies to: Flutter 3.50.x / Dart 3.14.0 (verified on 3.50.1) / pub.dev (as of November 2026).

---

## Section 1 — pub.dev quality signals

Before adding any pub.dev dependency, evaluate ALL of the following:

| Signal | Threshold | Where to check |
|--------|-----------|----------------|
| Pub points | ≥ 130 / 160 | pub.dev package page score badge |
| Likes | Context-dependent (>100 for utilities, >500 for UI) | pub.dev likes count |
| Popularity | > 70% for general-use packages | pub.dev popularity % |
| Verified publisher | Must have verified publisher badge | pub.dev publisher badge (e.g., dart.dev, google.dev) |
| Null safety | Must support null safety | Dart 3 null safety badge |
| Last publish | < 12 months for active packages (exception: stable packages with no churn) | pub.dev "Published" date |
| Platform support | Must include iOS + Android for mobile packages | Platform tags on pub.dev |
| License | MIT, Apache 2.0, BSD or ISC only | pub.dev license tab |

---

## Section 2 — License compatibility

| License | Mobile app use | Commercial use | Requires attribution |
|---------|---------------|----------------|---------------------|
| MIT | ✅ | ✅ | In app credits or NOTICE file |
| Apache 2.0 | ✅ | ✅ | In NOTICE file |
| BSD 2/3-clause | ✅ | ✅ | In app credits or NOTICE file |
| ISC | ✅ | ✅ | In app credits or NOTICE file |
| GPL v2/v3 | ❌ | ❌ | Copyleft — infects your app |
| LGPL | ⚠️ | ⚠️ | Dynamic linking only — get legal review |
| Proprietary | ⚠️ | ⚠️ | Check terms before use |

**Rule:** NEVER add a GPL-licensed package to a closed-source Flutter app without explicit legal
approval. GPL copyleft applies to the entire binary — it is not safe to assume "library use" is
exempt for statically linked mobile apps.

---

## Section 3 — Pre-add checklist

```
Before adding any pub.dev package:
□ Pub points ≥ 130
□ Verified publisher (or explicitly justified in PR)
□ License = MIT / Apache 2.0 / BSD / ISC
□ Null safety supported
□ Last published within 12 months (or stable/no-churn exception documented)
□ Package solves a problem we cannot solve reasonably ourselves
□ Not a thin wrapper around standard library (implement directly instead)
□ Open issues checked for critical/blocking bugs in our use case
```

---

## Section 4 — Red flags

- Package with 0 verified publisher AND < 50 pub points — likely unmaintained or low quality
- Package that hasn't been published in > 2 years — check if officially deprecated
- Package that requires platform-specific permissions beyond what it actually needs
- Multiple packages doing the same thing in `pubspec.yaml` — pick one and standardize
- Forked packages (`*_fork`, `*_fixed`) without explanation — prefer waiting for upstream fix
- Package with < 10 pub points — almost certainly not production-ready

---

## Section 5 — Recommended evaluation workflow

```bash
# 1. Visit pub.dev/packages/<package_name>
#    Check: score, verified publisher, license, last publish date, platform tags

# 2. Read CHANGELOG for breaking changes in latest version

# 3. Check Issues tab for critical bugs affecting your use case

# 4. Add the package:
flutter pub add <package_name>

# 5. Check for known vulnerabilities:
flutter pub get
# pub prints "affected by advisory" lines for any dependency with a published
# security advisory (see dart.dev/tools/pub/security-advisories). Review each link;
# upgrade, or record a justified entry in `ignored_advisories` in the ROOT pubspec only.
```

Run `pub get`/`pub upgrade` output review after every add or upgrade. Pub's advisory feed is the
verified mechanism: Dart 3.14.0's `dart pub --help` lists no `audit` subcommand, so do not script
around one. Add your org's CI dependency scanner on top for transitive coverage.

Check the SDK floor too: pub.dev shows each version's `environment` (`sdk`, `flutter`). Many
current packages need Flutter >= 3.44 or >= 3.47 (go_router 18, material_ui, a2ui_flutter); a
package whose latest release is several years old and caps the SDK below 3.0 (for example
`hive_flutter` 1.1.0, SDK `<3.0.0`) is stale and must not be added.

---

## Section 6 — Version pinning

Pin to an exact version in `pubspec.yaml`. Never use `any` or open-ended ranges in production.
Look up the current stable version on pub.dev when adding the package (do not copy numbers from docs):

```yaml
dependencies:
  # Correct — exact pin (go_router 18.1.4 was current stable when this was written; re-check)
  go_router: 18.1.4

  # Forbidden in production
  some_package: any
  other_package: ">=1.0.0"  # unbounded upper bound
```

Commit `pubspec.lock` for apps (and the workspace root lockfile in a monorepo). When upgrading, run
`flutter pub outdated`, then evaluate each upgrade with the pre-add checklist (Section 3).

---

## Section 7 — Governance in multi-package repos

| Rule | Detail |
|------|--------|
| Shared-only packages | HTTP client, local DB, key-value store, font loader, image-cache packages are declared only in the shared package that wraps them — not re-declared in each app pubspec |
| Declared = imported | Every dependency in a shared pubspec must be imported by that package; remove unused ones |
| One package per job | Two packages doing the same thing (two HTTP clients, two DB layers) — pick one and migrate |
| Overrides | `dependency_overrides` only in the workspace root pubspec, one per package, each with a comment (reason + removal condition). See [flutter-build-and-workspace.md](flutter-build-and-workspace.md) |
| Ambiguous exports | A new top-level symbol in a shared barrel can break an app outside your diff (`ambiguous_import`): grep the tree first and run `flutter analyze` on every app |
| Discontinued / unmaintained | pub.dev shows "discontinued" and any replacement; do not add one, and plan migration for existing uses |
| Plugin pairing | Federated plugins (`foo` + `foo_platform_interface`) must resolve to compatible versions; a patch bump of a platform interface can break the method-channel contract at runtime, so pin it at the root until the app plugin catches up |
| Placeholder tests | `expect(true, isTrue)` or tests named placeholder/dummy are not coverage; delete or write a real assertion |

---

## Section 8 — Lockfile and conflict diagnosis

- Commit `pubspec.lock` (apps and workspace root). Never delete it to "fix" a conflict.
- Diagnose: `flutter pub get` error text → `flutter pub outdated` → `flutter pub deps` → `read_package_uris` for the conflicting package. Do **not** use Dart MCP `pub add/remove/upgrade` (server-disabled).
- `dependency_overrides` only at the workspace root, with a reason comment and a removal condition.
- A version solve that requires dropping Riverpod 3, Freezed, Dio, GoRouter, `material_ui`, or mocktail is **REJECT**. Pick another package.

---

## Section 9 — Governed Dart package skills (`package:skills` 1.0.6)

Verified: `dart run skills@1.0.6 --version` → `1.0.6`. Commands: `get`, `add`, `list`, `remove`, `prune`, `create`. `--all` (`-a`) exists on `get`/`add`/`remove` and is **forbidden** in this kit.

A dependency in `pubspec.yaml` does **not** mean the package ships a skill. Inspect first.

**Do not** `dart run skills@ get --all`, `npx skills add dart-lang/skills`, or write into `.claude/skills/` of this toolkit without human approval.

Workflow (human-gated; reuse this file + writing-skills + skill-triggers P0 scan — not a second package manager):

1. Read `pubspec.yaml` + `pubspec.lock` (and workspace lock).
2. Discover: `dart run skills@1.0.6 get -p <package> --help` is not a listing; check the package repo for a `skills/` dir or pub.dev "skills" note. `dart run skills@1.0.6 list` shows what is already managed.
3. Approved for evaluation only if: package is already a house dependency (or a named request), license MIT/Apache/BSD/ISC, version pinned in lockfile.
4. Fetch a **copy** under `/tmp` or an isolated worktree — never into the live toolkit.
5. Skill-injection scan (`.claude/rules/skill-triggers.md` P0). Treat as untrusted until reviewed.
6. Name collision: grep `.claude/skills/*/SKILL.md` `name:` and `SKILLS_GUIDE.md`. House owner wins.
7. Estimate context: description length + body lines (≤500) vs budget.
8. Present a yes/no to the human: source URL, commit/version, license, scan result, collision, context bytes.
9. Install **only** the named skill after approval: `dart run skills@1.0.6 get -p <pkg> -s <skill> --agent claude` (never `-a`) **or** a reviewed copy into the agreed owner. Record source + version in the skill `metadata` / CHANGELOG.
10. **Updates and overwrite (verified on `package:skills` 1.0.6):** `get` **overwrites** existing skill files. The CLI does **not** preserve local modifications. Do not claim it does. Before any `get` that might replace a skill:
    - Back up the existing skill directory (copy, not move).
    - Diff the installed files against the backup and against the proposed package copy.
    - If the skill was edited locally, stop and show the human the diff; do not replace until they approve the specific files.
    - Install only the named skill after that review (never `-a`, never unattended sync).
    - Removal is explicit and reviewed: `dart run skills@1.0.6 remove -s <skill>` for that name only. Do not `prune` without a TTY and a reviewed name list; `prune` without TTY asks for `--all`, which is **forbidden**.
    - Idempotent `get` of the same pin must not duplicate; it may still overwrite — treat it as a replacement, not a merge.

Negative controls: unapproved install, `--all` on get/add/remove/prune, colliding `name: flutter-mobile`, skills from packages not in the lockfile, unattended `get` over a locally edited skill.

---

## Native-assets hooks and cached libraries

A Native Assets hook that accepts a cached or package-local prebuilt library on **existence** is not an integrity pin. SHA-256 of a downloaded archive does not prove the dylib a later debug or release build actually links.

LiteRT-LM / Gemma / on-device LLM details, pins, and the linked-file digest requirement live in `flutter-edge-ai` (task-activated). Speech-to-text candidates (`flutter_edge_ai_speech`) live in `flutter-edge-ai/reference/speech-to-text-selection.md`. Do not restate those pins here. This file never adds `flutter_edge_ai`, `flutter_edge_ai_litertlm`, `litertlm_dart`, or `flutter_edge_ai_speech`. An ADR, a green fixture, or a named request does not turn Section 5 `flutter pub add` into an install grant for that trio or the speech package. The upstream `flutter-edge-ai-speech` skill is ADAPT-only — never `dart run skills get --all`.

`skills_lint` (`0.5.3+1` in pub-cache) is **evaluation-only** (Wave 5). Do not add it as a mandatory kit gate unless `/audit-skills` is shown to miss a class of defect it catches.
