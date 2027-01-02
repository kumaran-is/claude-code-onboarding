# Verification in CI (the same selection as local)

One GitHub Actions job runs `review_state.py run --mode pre-pr`, the command used locally, so CI and `/verify pre-pr`
cannot disagree about which gates a change needs. It fails when a selected gate fails or cannot run. It starts from an
empty evidence state, so nothing stale is reused.

**Make it binding.** Save the workflow as `.github/workflows/verify.yml`, then set the `Verification (required)` check
as required in branch protection. Do not add `paths:` or `branches-ignore:` filters: a required check that never reports
blocks the merge, and a skipped job counts as passing.

**What it does not cover.** Security and instruction review are reviewer and human evidence, not CI gates. A pull
request can edit the kit or this workflow, so require code owner review for `.claude/`, `.github/` and `git-hooks/`.
A gate that needs a device (Maestro) is BLOCKED on a hosted runner: add the device step or run that job where one exists.

**Secrets.** Commit `git-hooks/pre-commit-secrets.sh` (the local pre-commit scan); the job runs it over every commit of
the pull request, so a secret added and then removed still fails it: rotate the secret and rewrite the branch.

**Release pull requests.** The gates compare with the integration branch and, through `VERIFY_BASE_SHA`, with the pull
request's own base, so a `develop` to `main` pull request verifies what it brings in.

**Toolchains.** Keep the setup steps your project needs and delete the rest. A missing tool is BLOCKED, never skipped.
Node projects need `.nvmrc` and npm lockfiles: the web and Node gates run `npm audit`, so pnpm is not supported here.
Add the ones your gates use that are not listed (Terraform, actionlint, browsers: `npx playwright install --with-deps`).

```yaml
name: Verify
on:
  pull_request:
    types: [opened, synchronize, reopened, edited]  # edited: a retargeted pull request is checked again
  merge_group:

permissions:
  contents: read

concurrency:
  group: verify-${{ github.ref }}
  cancel-in-progress: true

jobs:
  verify:
    name: Verification (required)
    runs-on: ubuntu-24.04
    timeout-minutes: 45
    env:
      VERIFY_BASE_SHA: ${{ github.event.pull_request.base.sha || github.event.merge_group.base_sha }}
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          fetch-depth: 0  # the selector compares with the integration branch; a shallow clone would select everything
          persist-credentials: false

      - name: Secret scan of the whole change
        run: bash git-hooks/pre-commit-secrets.sh --range "$VERIFY_BASE_SHA"

      - if: hashFiles('**/package-lock.json', '!.claude/**') != ''  # the kit ships lockfiles of its own
        uses: actions/setup-node@949feb2413d6458794dcd2491c4babbbce0c15c1 # v7.1.0
        with:
          node-version-file: .nvmrc
      - if: hashFiles('**/uv.lock', '!.claude/**') != ''
        uses: astral-sh/setup-uv@1db35dd8eee11c5894872e0b383ae6c406cf738d # v10.4.0
        with:
          version: "0.13.9"
      - if: hashFiles('**/pom.xml') != ''
        uses: actions/setup-java@d1374f8ac74474200d16ef8ecee22c7ae7a51880 # v6.3.0
        with:
          distribution: temurin
          java-version: "25"
      - if: hashFiles('**/pubspec.lock') != ''
        uses: subosito/flutter-action@1a449444c387b1966244ae4d4f8c696479add0b2 # v2.23.0
        with:
          channel: stable

      - name: Install from the lockfiles
        run: python3 .claude/scripts/setup-worktree.py

      - name: Run the selected gates
        run: python3 .claude/scripts/review_state.py run --mode pre-pr --force
```

A separate test or lint workflow that repeats a selected gate is a duplicate: delete it, or keep only what this job does
not do (release builds, deploys, device runs). Path filters stay fine on workflows that are not required checks.
