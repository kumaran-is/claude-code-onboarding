# Node/TypeScript MCP Server — Setup and Configuration

Project setup for MCP servers on the **official MCP TypeScript SDK v2** (stable line, implements spec revision **2026-07-28** and still serves 2025-era clients). Covers packages, pinned versions, project layout, the two entry points (stdio and Streamable HTTP) and build/run.

> Verified 2026-11-23 against `@modelcontextprotocol/server@2.4.0`, `@modelcontextprotocol/client@2.4.0`, `@modelcontextprotocol/node@2.1.2`, `zod@4.6.7`, TypeScript 6.0.3 strict on Node 26.13.1 (first verified on TypeScript 5.9.3 + Node 24). Every `typescript` block in the `node-mcp-*` files was type-checked in a disposable project, and the behaviours described were exercised with a real SDK `Client` over stdio and Streamable HTTP. TypeScript 7.0 is deferred: `typescript-eslint` 8.74.0 supports `typescript` `>=4.8.4 <6.1.0`. Re-check versions with `npm view <pkg> version` before you start.

---

## SDK v1 vs v2 — which package

| | v2 (use for new work) | v1 (maintenance only) |
|---|---|---|
| Packages | `@modelcontextprotocol/server`, `@modelcontextprotocol/client` (+ optional `@modelcontextprotocol/node` / `express` / `fastify` / `hono` adapters) | single `@modelcontextprotocol/sdk` (1.32.x) |
| Protocol | 2026-07-28 ("modern") **and** 2024-10-07 … 2025-11-25 ("legacy") from one entry point | legacy only (`LATEST_PROTOCOL_VERSION` = `2025-11-25`) |
| Imports | package roots + subpaths (`@modelcontextprotocol/server/stdio`) | deep paths (`@modelcontextprotocol/sdk/server/mcp.js`) |
| Errors | `ProtocolError` / `ProtocolErrorCode` | `McpError` / `ErrorCode` |
| Tools | `registerTool(name, { inputSchema: z.object(...) }, handler)` | `registerTool` (the older `server.tool()` is `@deprecated`) |

Migrating v1 code: run `npx @modelcontextprotocol/codemod@2.4.0 v1-to-v2 .` at the package root, then `grep -rn '@mcp-codemod-error' .` and `tsc --noEmit`. The codemod rewrites imports, `server.tool()` → `registerTool`, raw-shape schemas → `z.object()`, `McpError` → `ProtocolError` (it warns that `ErrorCode` split into `ProtocolErrorCode` and `SdkErrorCode`), and swaps the dependency to a caret range (`"^2.4.0"`): re-pin with `npm i -E @modelcontextprotocol/server@2.4.0`. It leaves `await server.connect(new StdioServerTransport())` in place, which only serves 2025-era clients: a client pinned to 2026-07-28 failed with `ERA_NEGOTIATION_FAILED` (no `server/discover`). Wrap the registrations in a `createServer()` factory and call `serveStdio(createServer)` (HTTP: `createMcpHandler`). Verified 2026-11-23 on a v1 fixture: after that change the migrated server answered both a 2026-07-28 and a 2025-11-25 `Client`. Guide: https://ts.sdk.modelcontextprotocol.io/v2/migration/upgrade-to-v2.md

---

## Install (pinned)

```bash
npm pkg set type=module
npm i -E @modelcontextprotocol/server@2.4.0 zod@4.6.7 pino@10.4.0
npm i -E @modelcontextprotocol/node@2.1.2            # only if you serve HTTP on node:http
npm i -E -D typescript@6.0.3 tsx@4.23.15 @types/node@26.6.6 vitest@5.1.1
npm i -E -D @modelcontextprotocol/client@2.4.0       # tests drive the server through a real Client
```

- Import Zod as `import * as z from 'zod/v4'` — that is the form the SDK documents and the one these files were checked with.
- TypeScript 6 no longer auto-includes `@types/*`: keep `"types": ["node"]` in `tsconfig.json`.
- TypeScript 6 refuses `tsc file.ts` when a `tsconfig.json` is present (`TS5112`): type-check the project with `tsc -p .`, or add `--ignoreConfig` for a one-off file.

### tsconfig.json

```json
{
  "compilerOptions": {
    "target": "ES2023",
    "module": "NodeNext",
    "moduleResolution": "NodeNext",
    "strict": true,
    "noUncheckedIndexedAccess": true,
    "types": ["node"],
    "isolatedModules": true,
    "verbatimModuleSyntax": true,
    "outDir": "dist",
    "rootDir": "src",
    "sourceMap": true
  },
  "include": ["src/**/*.ts"]
}
```

### package.json scripts

```json
{
  "type": "module",
  "engines": { "node": ">=24" },
  "scripts": {
    "build": "tsc -p .",
    "typecheck": "tsc -p . --noEmit",
    "start:stdio": "node dist/stdio.js",
    "start:http": "node dist/http.js",
    "test": "vitest run"
  }
}
```

---

## Naming

- Server name: `{service}-mcp-server` (lowercase, hyphens, no version or date) — e.g. `orders-mcp-server`.
- Tool names: `snake_case`, prefixed with the service (`orders_list`, not `list`) so they do not collide when a host loads several servers. Tool names are case-sensitive and should stay within `A-Z a-z 0-9 _ - .` (spec 2026-07-28, *Tools → Tool names*).

---

## Project layout

```
orders-mcp-server/
├── src/
│   ├── server.ts        # createServer(): McpServer — registers tools/resources/prompts (no transport code)
│   ├── stdio.ts         # entry: serveStdio(createServer)
│   ├── http.ts          # entry: createMcpHandler(createServer) behind Host/Origin guards (+ auth, see security-core.md)
│   ├── tools/           # one file per domain; each exports register<Domain>Tools(server, deps)
│   ├── clients/         # typed upstream API clients (fetch + AbortSignal)
│   ├── config.ts        # zod-validated env, read once at startup — fail fast
│   └── logger.ts        # pino to stderr
├── test/                # vitest: drive createServer() through a real Client
└── tsconfig.json
```

Keep **one factory** (`createServer`) and two thin entry files. The factory must be cheap and side-effect free: v2 calls it once per stdio connection and **once per HTTP request**. Create pools, caches and API clients once at module scope and close over them.

For the 3-layer production layout (transport / protocol / business) see [production-deployment-structure.md](production-deployment-structure.md).

---

## Logger (stderr only)

On stdio, **stdout is the JSON-RPC channel** — a single stray `console.log` corrupts the stream. Log to stderr (fd 2) everywhere so the same code is safe on both transports.

```typescript
import { pino } from 'pino';

export const logger = pino({ level: process.env.LOG_LEVEL ?? 'info' }, pino.destination(2));
```

---

## Server factory

```typescript
import { McpServer } from '@modelcontextprotocol/server';
import * as z from 'zod/v4';

export function createServer(): McpServer {
  const server = new McpServer({ name: 'orders-mcp-server', version: '1.0.0' });

  server.registerTool(
    'orders_get_status',
    {
      title: 'Get order status',
      description: 'Return the fulfilment status of one order. Use when the user asks where an order is.',
      inputSchema: z.object({ order_id: z.string().regex(/^ord_\d{3,}$/).describe('Order id, e.g. ord_001') }),
      outputSchema: z.object({ order_id: z.string(), status: z.enum(['pending', 'shipped', 'delivered']) }),
      annotations: { readOnlyHint: true, openWorldHint: false },
    },
    async ({ order_id }) => {
      const output = { order_id, status: 'pending' as const };
      return { content: [{ type: 'text', text: JSON.stringify(output) }], structuredContent: output };
    },
  );

  return server;
}
```

`registerTool` / `registerResource` / `registerPrompt` are the only registration APIs to use. The low-level `Server` + `setRequestHandler('tools/list', …)` is for protocol-level work only (custom pagination of list results, custom methods) — see [node-mcp-patterns-advanced.md](node-mcp-patterns-advanced.md).

---

## Entry point: stdio (local, host-launched)

```typescript
import { McpServer } from '@modelcontextprotocol/server';
import { serveStdio } from '@modelcontextprotocol/server/stdio';
import { pino } from 'pino';

const logger = pino({}, pino.destination(2));

function createServer(): McpServer {
  return new McpServer({ name: 'orders-mcp-server', version: '1.0.0' });
}

const handle = serveStdio(createServer); // serves 2026-07-28 and 2025-era clients; pass { legacy: 'reject' } to refuse 2025 openings
logger.info('orders-mcp-server listening on stdio');

process.on('SIGTERM', () => {
  handle.close().catch((err: unknown) => {
    logger.error({ err }, 'stdio shutdown failed');
    process.exitCode = 1;
  });
});
```

When the host closes stdin the transport closes itself; in-flight requests are aborted.

## Entry point: Streamable HTTP (remote, many clients)

```typescript
import { createServer as createHttpServer } from 'node:http';
import { localhostHostValidation, localhostOriginValidation, toNodeHandler } from '@modelcontextprotocol/node';
import { createMcpHandler, McpServer } from '@modelcontextprotocol/server';
import { pino } from 'pino';

const logger = pino({}, pino.destination(2));
const port = Number(process.env.PORT ?? '3000');

function createServer(): McpServer {
  return new McpServer({ name: 'orders-mcp-server', version: '1.0.0' });
}

// One fresh McpServer per HTTP request; nothing is held between requests (no sessions).
const handler = createMcpHandler(createServer);
const nodeHandler = toNodeHandler(handler);
const validateHost = localhostHostValidation();
const validateOrigin = localhostOriginValidation();

const httpServer = createHttpServer((req, res) => {
  // createMcpHandler validates no Host/Origin and verifies no token: put both in front of it.
  if (!validateHost(req, res) || !validateOrigin(req, res)) return;
  if (req.url !== '/mcp') {
    res.writeHead(404).end();
    return;
  }
  void nodeHandler(req, res);
}).listen(port, '127.0.0.1', () => logger.info({ port }, 'listening on /mcp'));

process.on('SIGTERM', () => {
  handler
    .close()
    .then(() => httpServer.close())
    .catch((err: unknown) => {
      logger.error({ err }, 'http shutdown failed');
      process.exitCode = 1;
    });
});
```

- Bind `127.0.0.1` locally. Behind a load balancer bind `0.0.0.0` **and** pass an explicit allow-list (`hostHeaderValidation([...])` / `originValidation([...])`, or `createMcpFastifyApp({ host: '0.0.0.0', allowedHosts: [...] })`). The spec requires servers to validate `Origin` and answer an invalid one with `403`.
- Authentication (bearer verification, protected-resource metadata, scopes) is **not** done by `createMcpHandler`: see [security-core.md](security-core.md).
- Fastify instead of `node:http`: `createMcpFastifyApp()` from `@modelcontextprotocol/fastify@2.0.1` arms the Host/Origin checks by default; mount with `app.all('/mcp', (req, reply) => node(req.raw, reply.raw, req.body))`.

---

## SDK 2.4.0 schema and header rules

Verified against the **published** packages (`@modelcontextprotocol/server@2.4.0`, `mcp==2.3.0`). Do not copy GitHub `main`.

- **`x-mcp-header`.** Spec 2026-07-28: a property whose JSON Schema carries `x-mcp-header: "<RFC9110-token>"` is repeated by a Streamable HTTP client as `Mcp-Param-<token>`. The annotation **value is that token string**, not boolean `true`. Allowed property types are **string, integer, boolean** (`number` is forbidden). **Python `mcp==2.3.0`:** `MCPServer` raises `InvalidSignature` at registration for a non-string annotation or a `number` property (executable). **TypeScript `@modelcontextprotocol/server@2.4.0`:** `registerTool` does **not** reject invalid annotations (executable ACCEPT). Follow the spec anyway: a 2026-07-28 **Streamable HTTP** client MUST omit those tools from `tools/list`. A stdio/in-memory client may still list and call them. Use `z.int()` / `z.string()` / `z.boolean()`, never `z.number()`.
- **`$id` / `$ref`.** Prefer a valid URI or a JSON Pointer (`#/$defs/...`) for schema ids. Published 2.4.0 `registerTool` + `callTool` **accepted** Zod `.meta({ id: 'my_tool:output' })` (executable: `structuredContent` returned). Do not treat colon ids as a 2.4.0 registration gate. Underscores (`my_tool_output`) stay the safer default if a later Ajv/fast-uri tightening lands.
- **`outputSchema` + `structuredContent`.** Always return both `content` (JSON as text) and `structuredContent`. Executable on 2.4.0: modern (`2026-07-28`) and legacy (`2025-11-25`) both return `{ total: 350 }` with **no** `{ result }` wrapper for `z.object({ total: z.int() }).meta({ id: 'sum_cents_output' })`. Invalid input still yields `isError: true`. Compile-time output mismatch is **not** a gate in 2.4.0 ([node-mcp-patterns.md](node-mcp-patterns.md)).
- **Client OAuth `scopeForRefresh`.** Optional on `OAuthClientProvider` when the authorization server rejects a refresh without `scope` (Microsoft Entra ID `AADSTS90009`). Default refresh requests are unchanged. House MCP **servers** are resource servers and do not implement this; do not add token passthrough to “make refresh work”. Instructional only in this kit (no MCP client OAuth fixture).

---

## Skills over MCP (optional, SEP-2640)

Use this only when a product MCP server must **publish** a folder of skills (`SKILL.md` + referenced files) to an MCP host that already speaks `skills/list` / `skills/get`. Do **not** use it to load skills into this Claude Code / Cursor harness — that loader is unchanged.

**When:** a host (not this toolkit) should list and fetch versioned skill files from your server, with digest checks.

**When not:** ordinary tools/resources/prompts; application-owned GenUI/A2UI; installing skills into `.claude/skills/`; treating a remote `SKILL.md` as policy.

Stable 2.4.0 APIs (package root exports are unchanged; these live on subpaths):

| Side | Import | Use |
|---|---|---|
| Server catalog | `SkillsExtension` from `@modelcontextprotocol/server/ext/skills` | `SkillsExtension.load(...)`; `reload()` rescans |
| Server catalog (filesystem) | `loadSkills` from `@modelcontextprotocol/server/ext/skills/node` | Folder of skill folders, each with `SKILL.md` |
| Client | `SkillsClient` from `@modelcontextprotocol/client/ext/skills` | `list` / `get` / `read` with size + digest + frontmatter checks |

`SkillsExtension.attach(server)` is **`@experimental`** (wiring may change in a minor release). Do not call it in scaffolds, `/scaffold-mcp-server`, or production defaults. Prefer a host that already consumes `skills/list` without experimental attach, or wait for a stable attach.

Controls that are **not** optional:

- Skill body is **untrusted instruction** (same class as tool descriptions). Never insert it into a system prompt, never auto-install it, never treat it as authorization.
- A matching digest proves **integrity of those bytes**, not safety, provenance of the author, or permission to execute.
- Default catalog limits: skip invalid skills (or `strict: true` to fail the load); warn above **512 files** or **16 MiB** per skill (`SKILL_LIMITS`; overridable via `limits`). Clients re-check size and digest on `read`.
- Source provenance stays on the server you already trust (allowlist + fingerprint). A new skill-publishing server is still a new MCP server: do not add one to this toolkit to demonstrate the feature.
- Failure: skip/log invalid entries on the server (`SkillCatalogError` under `strict: true`; `reload()` keeps the old catalog if the rescan fails). On the client, `SkillsClient.read` throws `SkillVerificationError` for size, digest, or frontmatter mismatch — do not treat those bytes as verified.

This harness does **not** load remotely discovered skills. `session-mcp-governance.sh --approve` is unrelated.

---

## Build, run, inspect

```bash
npm run typecheck && npm run build
npx @modelcontextprotocol/inspector@2.18.0 --cli node dist/stdio.js --method tools/list
npx @modelcontextprotocol/inspector@2.18.0 --cli node dist/stdio.js --method tools/call --tool-name orders_get_status --tool-arg order_id=ord_001
npx @modelcontextprotocol/inspector@2.18.0 node dist/stdio.js      # web UI — interactive, not a CI gate. TUI issue #3135 remains open (unrelated to the CLI C0/C1 escape fix).
```

The Inspector **CLI** (`--cli`) exits non-zero when a call returns `isError: true` (verified on 2.16.0: exit 5; re-pin 2.18.0 for GHSA-2mr9-588x-f57x). Do not use the web UI as a gate. Full testing guidance: [node-mcp-advanced.md](node-mcp-advanced.md#testing-and-conformance).

---

## Register in Claude Code

Options go before the server name; for stdio, everything after `--` is the server command, passed untouched. `--scope project` (`-s project`) writes the shared `.mcp.json`; the default `local` scope keeps the entry private to you.

```bash
# stdio: your build, or a published package pinned to an exact version
claude mcp add --scope project --transport stdio orders -- node dist/stdio.js
claude mcp add --scope project --env API_KEY='${ORDERS_API_KEY}' --transport stdio orders-pkg \
  -- npx -y @scope/orders-mcp@1.4.2

# remote Streamable HTTP
claude mcp add --scope project --transport http orders-remote https://mcp.example.com/mcp

claude mcp list            # every server with its health status
claude mcp get orders      # one server's config
```

Keep at least one option (here `--transport`) between `--env` and the name: otherwise the CLI reads the name as another `KEY=value` pair and rejects it. Inside a session, `/mcp` shows status and runs authentication.

The same entries written directly in `.mcp.json`:

```json
{
  "mcpServers": {
    "orders-pkg": {
      "type": "stdio",
      "command": "npx",
      "args": ["-y", "@scope/orders-mcp@1.4.2"],
      "env": { "API_KEY": "${ORDERS_API_KEY}" }
    },
    "orders-remote": {
      "type": "http",
      "url": "${ORDERS_MCP_URL:-https://mcp.example.com}/mcp",
      "headers": { "Authorization": "Bearer ${ORDERS_TOKEN}" }
    }
  }
}
```

- `${VAR}` and `${VAR:-default}` expand in `command`, `args`, `env`, `url` and `headers`. Secrets always come from the environment, never literal values. An unset variable with no default is left unexpanded and `claude mcp list` warns.
- An entry with a `url` but no `type` is read as stdio, which is a configuration error: always set `type`.
- Pin exact package versions (`@1.4.2`), never `@latest`: an unpinned package can change between sessions.

After adding a server:

1. Run the scan-before-trust check in `.claude/rules/skill-triggers.md` §P0, add a row to the risk register (`.claude/skills/security-reviewer/reference/mcp-security.md` §7), then approve it with `bash .claude/hooks/session-mcp-governance.sh --approve` (allowlist and hash).
2. Add the server to the MCP lookup order in the `SKILL.md` of the skill that should use it (and to `CLAUDE.md` if it is cross-cutting), so Claude knows when to query it.

Verified 2026-11-24 against the Claude Code MCP docs (https://code.claude.com/docs/en/mcp).
