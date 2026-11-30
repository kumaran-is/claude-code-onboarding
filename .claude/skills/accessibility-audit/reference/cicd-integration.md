# CI/CD Accessibility Integration

GitHub Actions workflows for automated accessibility testing. Add to existing pipelines — do not create a standalone workflow unless the project has no existing CI.

## Angular — Add to Existing CI Pipeline

Add the scan tools as pinned devDependencies once, so `npm ci` installs them from the lockfile and CI never downloads an unpinned package (verified latest stable 2026-11-29):

```bash
npm i -D -E pa11y-ci@5.0.0 wait-on@9.5.1 serve@14.2.8
```

Add these steps to your existing Angular GitHub Actions workflow (after `ng build --configuration=production`). They scan the built `dist/` output, not a dev server:

```yaml
# In your existing .github/workflows/ci.yml — add these steps after build

      - name: Serve the production build for a11y scan
        # Angular 22 application builder output: dist/<project>/browser; -s = SPA fallback to index.html
        run: npm exec --no -- serve -s dist/<project>/browser -l 4200 &
        working-directory: ./frontend  # adjust to your Angular app path

      - name: Wait for the static server
        run: npm exec --no -- wait-on http://localhost:4200 --timeout 60000
        working-directory: ./frontend

      - name: Run axe accessibility scan
        run: npm run test:a11y
        working-directory: ./frontend
        # Requires: package.json script "test:a11y": "playwright test e2e/a11y.spec.ts"
        # The spec uses .withTags(['wcag2a','wcag2aa','wcag21a','wcag21aa','wcag22aa']) (angular-a11y-automated.md §1)

      - name: Run pa11y-ci scan
        run: npm exec --no -- pa11y-ci --config .pa11yci.json
        working-directory: ./frontend

      - name: Upload a11y report
        uses: actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9  # v7.0.2
        if: failure()
        with:
          name: a11y-report-${{ github.run_number }}
          path: frontend/a11y-report/
          retention-days: 14

      - name: Stop static server
        if: always()
        run: kill $(lsof -t -i:4200) || true
```

**Required package.json scripts:**
```json
{
  "scripts": {
    "test:a11y": "playwright test e2e/a11y.spec.ts --reporter=html --output=a11y-report"
  }
}
```

**Required .pa11yci.json** (Angular routes to audit):
```json
{
  "defaults": {
    "standard": "WCAG2AA",
    "runners": ["axe"],
    "threshold": 0,
    "timeout": 30000,
    "wait": 2000
  },
  "urls": [
    "http://localhost:4200",
    "http://localhost:4200/orders",
    "http://localhost:4200/dashboard"
  ]
}
```

## Flutter — Add to Existing CI Pipeline

Add these steps to your existing Flutter GitHub Actions workflow:

```yaml
# In your existing .github/workflows/flutter-ci.yml — add these steps

      - name: Run accessibility widget tests
        run: flutter test test/accessibility/ --reporter=expanded

      - name: Run integration accessibility tests (Android emulator)
        uses: reactivecircus/android-emulator-runner@a421e43855164a8197daf9d8d40fe71c6996bb0d # v2.38.0
        with:
          api-level: 33
          script: |
            flutter drive \
              --driver=test_driver/integration_test.dart \
              --target=integration_test/a11y_test.dart \
              -d emulator-5554

      - name: Upload accessibility test results
        uses: actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9  # v7.0.2
        if: failure()
        with:
          name: flutter-a11y-results-${{ github.run_number }}
          path: test/accessibility/
          retention-days: 14
```

## Standalone Accessibility Workflow (Optional)

Only create this if the project has no existing CI. Otherwise, add to existing workflow above.

```yaml
# .github/workflows/accessibility.yml
name: Accessibility Audit

on:
  pull_request:
    paths:
      - 'frontend/src/**'
      - 'lib/**'  # Flutter source

jobs:
  a11y-angular:
    # Scoped by `on.pull_request.paths` above; `pull_request.changed_files` is a count, not a list of paths.
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1  # v7.0.1

      - name: Setup Node.js
        uses: actions/setup-node@949feb2413d6458794dcd2491c4babbbce0c15c1  # v7.1.0
        with:
          node-version: '26'  # Angular 22 / React 19 web stack: Node 26 LTS
          cache: 'npm'
          cache-dependency-path: frontend/package-lock.json

      - name: Install dependencies
        run: npm ci
        working-directory: ./frontend

      - name: Build Angular app
        run: npx ng build --configuration=production
        working-directory: ./frontend

      - name: Install Playwright browsers
        run: npx playwright install --with-deps chromium
        working-directory: ./frontend

      - name: Serve the build and run axe scan
        # pa11y-ci, wait-on and serve are pinned devDependencies (see the Angular section above)
        run: |
          npm exec --no -- serve -s dist/<project>/browser -l 4200 &
          npm exec --no -- wait-on http://localhost:4200 --timeout 60000
          npm run test:a11y
        working-directory: ./frontend

      - name: Run pa11y-ci
        run: npm exec --no -- pa11y-ci --config .pa11yci.json
        working-directory: ./frontend

      - name: Upload report
        uses: actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9  # v7.0.2
        if: always()
        with:
          name: angular-a11y-report
          path: frontend/a11y-report/
          retention-days: 14

  a11y-flutter:
    # Scope with `on.pull_request.paths` (e.g. 'lib/**', 'test/**', 'pubspec.*');
    # `pull_request.changed_files` is a count, not a list of paths.
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1  # v7.0.1

      - name: Setup Flutter
        uses: subosito/flutter-action@1a449444c387b1966244ae4d4f8c696479add0b2 # v2.23.0
        with:
          flutter-version: '3.50.1'
          channel: 'stable'

      - name: Install dependencies
        run: flutter pub get

      - name: Run accessibility widget tests
        run: flutter test test/accessibility/ --reporter=expanded

      - name: Analyze (zero issues; catches deprecated a11y APIs such as textScaleFactor)
        run: flutter analyze
```

## Gate: Fail PR on Any Violation

Both jobs use `--threshold 0` (pa11y) and `expect(results.violations).toEqual([])` (axe): any automated violation fails the PR.

**Do not merge PRs with automated accessibility failures.** A green gate means "no automated violations" only. It is not WCAG 2.2 AA conformance: the manual checks in `wcag22-checklist.md` §4 are still required and are recorded as PASS / FAIL / NOT RUN.
