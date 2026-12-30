# Governed Modern Web Guidance CLI

Repository-local wrapper around the published npm package **`modern-web-guidance@1.0.3`**.

Do not install the official plugin. Do not run `npx modern-web-guidance@latest`.
Do not invoke `node_modules/.../modern-web.mjs` directly from agent workflows.

## Pin

| Field | Value |
|---|---|
| Version | `1.0.3` (exact) |
| gitHead | `cee1948ec7b01c87573c095703278ee80074563e` |
| Integrity | `sha512-X9X/4ML15R05w8kYqc29x8h2ctlKqczLQOeTULnPIM5gTpvuYi0shE4jq1NAsMgJmQaZNX/2HAgXpjcjafIOrg==` |
| Node | `26.14.0` via `tools/mobile-testing/bin/node` (repo `.nvmrc`) |
| npm | `11.21.3` |
| Provision | `npm ci --ignore-scripts` in this directory |

## Usage

```bash
python3 tools/modern-web-guidance/bin/mwg --selftest
python3 tools/modern-web-guidance/bin/mwg --help
python3 tools/modern-web-guidance/bin/mwg --version
python3 tools/modern-web-guidance/bin/mwg search "CSS container queries Baseline fallback"
python3 tools/modern-web-guidance/bin/mwg retrieve <guide-id>
python3 tools/modern-web-guidance/bin/mwg list
MWG_SCAN_ROOT=/tmp/cc-mwg-fixture python3 tools/modern-web-guidance/bin/mwg \
  legacy-scan /tmp/cc-mwg-fixture --json
```

Search queries must be generic web-platform capability descriptions (English).
Do not put customer data, credentials, proprietary source, internal paths, or PII in queries.

## Allowed / denied

Allowed: `search`, `retrieve`, `list`, scoped `legacy-scan`, `--help`, `--version`.

Denied: `install`, `update`, `uninstall`, `analyze`, `set-baseline`,
`set-allow-origin-trials`, `set-allow-volatile-features`, `--choose`, unknown
flags, default `.` scans, toolkit-root scans, symlink escapes, `--max-files 0`.

The published 1.0.3 parser uses `strict: false` and would ignore unknown options.
This wrapper validates the **complete** argv.

## Scan scope

`legacy-scan` requires an explicit path. Approved roots (opt-in only):

1. `MWG_SCAN_ROOT` pointing at one project or fixture. This is **not** an
   approval token: filesystem root, `$HOME`, the shared temp directory, and
   any path that contains this toolkit are refused.
2. Disposable fixtures whose directory name starts with `cc-mwg-` under a
   temp root.

The working directory is **not** an authorization. Sibling product repos
require an explicit `MWG_SCAN_ROOT`.

Denied names apply to the target path and its **direct children** (`.git`,
`.claude`, `node_modules`, `.env*`, `.mcp.json`, credential filenames). Scan
`src/` rather than a checkout root. Nested symlink hops that escape the root
are rejected. Inner-tree recursive filtering is not claimed.

The wrapper is **not** a complete filesystem sandbox. Direct binary execution
and host permissions are out of band.

## Telemetry and output

The launcher forces `DISABLE_TELEMETRY=1` and unsets `ENABLE_FILE_LOGGING`
(1.0.3 enables file logs only when that variable is exactly `true`).

Retrieve spill files are written under a private `TMPDIR` (`cc-mwg-spill-*`)
and that directory is removed when the process exits. They are untrusted data:
read them from stdout, do not execute them, do not follow untrusted symlinks.

## License

See `NOTICE`. Package code is Apache-2.0; retrieved guide prose is CC-BY-4.0.
Do not vendor the 213-guide corpus into this toolkit.
