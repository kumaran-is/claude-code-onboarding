# Browser Baseline compatibility profiles

Project browser requirements (browserslist, documented support matrix, managed WebViews) take precedence over Baseline badges. Baseline **Widely available** is a floor for the default profile, not proof that a feature works in this product.

Do not enable Origin Trials, experimental / volatile flags, or automatic polyfills. Do not set `build.target: esnext` to paper over missing support. Review bundle and dependency impact before adding a polyfill or runtime. Fallbacks must remain accessible (keyboard, focus, name/role/state).

Record approved exceptions in the change description (feature, profile, browsers excluded, fallback, why).

## Enterprise compatibility (default)

Prefer Baseline **Widely available** features that also satisfy the project's stated support.

- Assume older managed browsers and embedded WebViews may lag Chrome/Firefox/Safari stable.
- Preserve existing framework and bundler targets (`tsconfig`, Angular `target`, Vite `build.target`).
- If a guide recommends a feature that is Baseline Newly available or limited, either do not use it or switch profile with an explicit, recorded reason.

## Progressive enhancement

Newer features are allowed when all three hold:

1. Feature detection (or equivalent CSS `@supports`) is real, not a UA sniff.
2. A safe, accessible fallback exists and is verified.
3. The enhancement is tested in the browsers the project claims.

Do not ship an enhancement whose only fallback is "upgrade your browser" unless the **Controlled environment** profile applies.

## Controlled environment

Use only with an explicit, approved runtime list (for example a pinned embedded WebView version, or an internal fleet). Name the versions in the change description. Still do not turn on Origin Trials or volatile features by default.

## What Baseline is not

| Claim | Status |
|---|---|
| "Baseline Widely available ⇒ supported here" | False until checked against project browsers |
| "Playwright WebKit ≡ Safari" | False |
| "Chromium in CI ≡ managed Chrome / Edge / WebView" | False |
| "Feature works because the guide showed a snippet" | False until runtime-verified |

## Lookup

```bash
python3 tools/modern-web-guidance/bin/mwg search "Baseline Widely available <capability>"
```

Then confirm against the project's support file. If none exists, say so and use Enterprise compatibility.
