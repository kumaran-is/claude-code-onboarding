# Security — governed Modern Web Guidance launcher

This wrapper is a **policy filter**, not an OS sandbox and not a substitute for
Claude Code PreToolUse. Cursor does not independently enforce Claude Code hooks.
Native Claude Code lifecycle for this launcher is **NOT RUN** unless verified
in a Claude Code session.

## Threats this wrapper addresses

| Threat | Control |
|---|---|
| Floating `@latest` / plugin install | Exact `1.0.3` pin; `install`/`update`/`uninstall` rejected |
| Origin Trials / volatile features | `set-allow-*` rejected |
| Unknown flags ignored by 1.0.3 `strict: false` | Wrapper validates full argv |
| Default scan of toolkit / secrets | Explicit path; no `.` default; no cwd fallback. `MWG_SCAN_ROOT` is not an approval token: `/`, `$HOME`, temp root, and any path that contains the toolkit are refused |
| Denied names | Applied to the target path **and its direct children** (`.git`, `.claude`, `node_modules`, `.env*`). Not a recursive content filter of the whole tree |
| Symlink escape | `resolve(strict=True)` + `relative_to` the approved root. Nested hops that leave the root are rejected |
| Telemetry (Clearcut, default-on in 1.0.3) | `DISABLE_TELEMETRY=1` forced; `NODE_OPTIONS` dropped in the child env |
| File logging | `ENABLE_FILE_LOGGING` unset (binary treats only `true` as on) |
| Query exfiltration | Heuristic reject of leading `/` `~`, `..` tokens, and a small credential/path regex. Not a complete PII filter |
| Retrieved JS as instructions | Child `TMPDIR` is a private `mkdtemp` removed after the process; spill files are data; do not execute |

## Threats this wrapper does **not** address

- Direct execution of `node_modules/.../modern-web.mjs` (telemetry default-on)
- Missing `tools/mobile-testing/bin/node` (shared resolver; `mwg` then exits 127)
- Arbitrary `Shell` / `Bash` from the agent
- Recursive filtering of every file inside an authorized scan directory
  (tracked symlink-to-outside remains an upstream `fs.open` residual)
- MCP registration (this tool is not an MCP server; `.mcp.json` must stay unchanged)
- Network isolation of the Node process (search/list/retrieve are offline-capable
  source behavior after `npm ci`; that is not deterministic network isolation)
- Agent edits of this directory when Cursor does not run Claude Code PreToolUse
  (path hooks are not OS isolation). `tools/modern-web-guidance/` is a
  control-plane PREFIX: `check-control-plane-edit.py` denies Write/Edit.
  Humans edit these files in the IDE or apply a reviewed patch from a human
  terminal. Do not use agent Shell as a bypass.

## Provisioning

```bash
cd tools/modern-web-guidance
npm ci --ignore-scripts
```

`ignore-scripts` is also set in `.npmrc`. Lifecycle scripts in the 1.0.3 tarball
must be reviewed on each pin bump. Zero runtime npm dependencies does not prove
absence of bundled code.

## Integrity

Confirm `package-lock.json` records:

`sha512-X9X/4ML15R05w8kYqc29x8h2ctlKqczLQOeTULnPIM5gTpvuYi0shE4jq1NAsMgJmQaZNX/2HAgXpjcjafIOrg==`

and `python3 tools/modern-web-guidance/bin/mwg --selftest` exits 0.

`npm audit signatures` (2026-12-06, this lockfile) verified the npm registry
signature and a Sigstore SLSA Provenance v1 attestation for 1.0.3. Bundled
third-party code inside the tarball remains UNRESOLVED. See NOTICE.

## Residual risk

Agents with unrestricted shell can bypass the wrapper. Treat that as a host
permission issue, not a defect in argv validation.
