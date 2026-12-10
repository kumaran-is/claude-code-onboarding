# A2UI Production Architecture

## Full Stack Architecture

```
Frontend (Angular / Flutter / React)
  A2UI renderer (@a2ui/angular)
  AG-UI or A2A client
  Trusted component catalog (client sends catalogId only — a2ui-security.md § Catalog Descriptions)
  validationConfig: STRICT_VALIDATION (SKILL.md § Security Defaults)
        ↓
Transport (SSE / WebSocket / HTTP streaming)
  AG-UI or A2A event protocol
        ↓
Agent Gateway
  AuthN/AuthZ, session state, tool routing, validation
        ↓
Agent Runtime
  ADK / LangGraph / custom orchestrator
        ↓
A2UI Validation (non-negotiable)
  Schema validation (Zod), catalog allowlist, retry loop back to LLM
  Optional: DSL → A2UI transform
        ↓
Observability + Evaluation
  Traces, tool call logs, UI generation success rate,
  validation failures, user action analytics
```

**The validation step is non-negotiable.** LLM-generated A2UI is not safe to render without it.

## AG-UI Transport Integration

A2UI messages travel inside AG-UI `ACTIVITY_SNAPSHOT` events:

```json
{
  "type": "ACTIVITY_SNAPSHOT",
  "messageId": "a2ui-surface-main",
  "activityType": "a2ui-surface",
  "replace": true,
  "content": {
    "a2ui_operations": [
      { "version": "v0.9", "createSurface": { "surfaceId": "main", "catalogId": "https://..." } },
      { "version": "v0.9", "updateComponents": { "surfaceId": "main", "components": [...] } }
    ]
  }
}
```

There is no single required way to embed A2UI in AG-UI — `ACTIVITY_SNAPSHOT` + `activityType: 'a2ui-surface'` is the common convention. The content key is `a2ui_operations`; CopilotKit's Angular renderer also accepted `operations` in 0.3.1 (SOURCE-PROVEN then; not re-checked on 0.6.0 / Angular 22.3). Each snapshot is cumulative for one surface (`replace: true`), so apply only the new tail and re-run the contract guard on every operation. Tested adapter: `canonical-catalog-angular.md` § AG-UI adapter; transport contract: `../../genui-contract/reference/ag-ui-transport.md`.

## Domain DSL Pattern

For complex domains or mid-tier models, don't ask the LLM to generate raw A2UI. Use a domain DSL:

```
LLM generates domain DSL (small, constrained vocabulary)
  ↓
Server transforms DSL → A2UI (deterministic, tested)
  ↓
Server validates A2UI (Zod schema check)
  ↓
Client renders
```

**When to use DSL vs direct A2UI:**

| Approach | When to use |
|----------|-------------|
| Direct A2UI | Strong models, simple catalogs, team comfortable with A2UI debugging |
| Domain DSL | Mid-tier models, complex domains, lower prompt failure rate required |

## Custom Catalog Patterns

### Component definition (v0.9 SDK)

> Zod version: `@a2ui/web_core@0.16.1` still depends on `zod@^3.25.76` (re-checked 2026-11-23). Install zod 3.25.76 as a direct exact dependency and author catalog schemas with that copy. A zod 4 override broke binding resolution in the Angular 22.3 sandbox, so do not mix versions. `@a2ui/angular@0.16.0` also exports `createComponentImplementation`, which keeps `allowedParents`/`allowedChildren` (enforced since 0.14.0) and avoids the `as unknown as` cast below; check its signature in the installed `.d.ts` before use. These two snippets are illustrative (not compiled).

*Not recompiled on Angular 22.3 (pre-22 snippet).*

```typescript
import { AngularComponentImplementation } from '@a2ui/angular/v0_9';
import { z } from 'zod/v3';

// Schema: allow concrete value OR data-model path binding
const pathBindingSchema = z.object({ path: z.string() }).strict();
const passengerOrPath = z.union([passengerSchema, pathBindingSchema]);

const milesProgressSchema = z.object({
  passenger: passengerOrPath.optional(),
}).strict();

const milesProgressEntry = {
  name: 'MilesProgress',
  component: MilesProgressComponent,
  schema: milesProgressSchema,
} as unknown as AngularComponentImplementation;
```

### Custom function (v0.9 SDK)

*Not recompiled on Angular 22.3 (pre-22 snippet).*

```typescript
import type { FunctionImplementation } from '@a2ui/web_core/v0_9';
import { z, type ZodTypeAny } from 'zod/v3';

export const formatIdImplementation = {
  name: 'formatId',
  returnType: 'string',
  schema: z.object({ value: z.number() }).strict() as unknown as ZodTypeAny,
  execute: (args: Record<string, unknown>) => {
    const { value } = z.object({ value: z.number() }).parse(args);
    return `P-${String(Math.max(0, Math.trunc(value))).padStart(4, '0')}`;
  },
} as unknown as FunctionImplementation;
```

### Registering custom components (v0.9)

`BasicCatalogBase` options `extraComponents` and `functions` are `@deprecated` (0.14.0; still deprecated in 0.16.0, `.d.ts` checked 2026-11-23). Build the catalog with the `AngularCatalog` constructor and `createComponentImplementation(api, componentClass)`; the API's zod schema is the per-component contract. Tested code: `canonical-catalog-angular.md`.

*Not recompiled on Angular 22.3 (pre-22 snippet).*

```typescript
import { AngularCatalog, createComponentImplementation } from '@a2ui/angular';
import { BASIC_FUNCTIONS } from '@a2ui/web_core/v0_9/basic_catalog';

export const createCustomCatalog = () =>
  new AngularCatalog(
    'https://catalogs.example.com/my-catalog/v1/catalog.json',
    '0.9',
    [createComponentImplementation(MilesProgressApi, MilesProgressComponent)],
    [...BASIC_FUNCTIONS.filter((fn) => ['required', 'email'].includes(fn.name)), formatIdImplementation],
  );
```

A field that accepts a literal or a `{ "path": "/..." }` binding is declared with the SDK's `Dynamic*` schemas (zod `.describe('REF:#/$defs/DynamicString')`), not with a wrapper helper; the binder resolves it to a reactive `BoundProperty`.

### Component input types (v0.9)

A catalog component extends `CatalogComponent<typeof Api>` (`@a2ui/angular@0.16.0`, tested on Angular 22.3), which supplies the `props`, `surfaceId`, `componentId` and `dataContextPath` inputs. Every prop arrives as a `BoundProperty` (read with `value()`). Bindings nested in arrays/objects arrive already resolved. Action props on 0.16.0 arrive as plain action objects: resolve them with `DataContext.resolveAction(action, { userActivation: true })` and send them with `surface.dispatchAction`. The 0.14.0 docs described ready-to-call closures; that was not re-checked. Tested example (`ActionCardComponent`): `canonical-catalog-angular.md` § A catalog component.

*Not recompiled on Angular 22.3 (pre-22 snippet).*

```typescript
export class MilesProgressComponent extends CatalogComponent<typeof MilesProgressApi> {
  protected readonly label = computed(() => this.props().label.value()); // DynamicString -> string
}
```

## Charts and Dashboards

### Chart options

| Option | Use when |
|--------|---------|
| Image-based (QuickChart URL) | Prototype only — no interactivity, no accessibility |
| Custom catalog component (Chart.js etc.) | Production — interactive, themed, accessible |
| Hybrid | Custom for known visualizations, image fallback for ad-hoc |

### Dashboard widget collection pattern

*Not recompiled on Angular 22.3 (pre-22 snippet).*

```typescript
function collectWidgets(messages: AgUiChatMessage[]): AgUiWidget[] {
  return messages.flatMap(m =>
    m.role === 'assistant' && m.widgets.length > 0 ? m.widgets : [],
  );
}
```

*Not recompiled on Angular 22.3 (pre-22 snippet).*

```html
@for (widget of widgets(); track widget.a2uiSurfaceId) {
  <app-widget-container [widget]="widget" />
}
```

Dashboards work in request/response mode (not just chat): user describes a dashboard, agent emits A2UI widgets, client collects them from assistant messages.

## Testing Patterns

### Schema validation as test oracle

*Not recompiled on Angular 22.3 (pre-22 snippet).*

```typescript
test('MilesProgress rejects unknown props', () => {
  expect(() =>
    milesProgressSchema.parse({ passenger: { path: '/p' }, foo: 'bar' })
  ).toThrow();
});
```

### Golden-file tests

*Not recompiled on Angular 22.3 (pre-22 snippet).*

```typescript
test('booking confirmation emits expected A2UI', async () => {
  const messages = await runAgent('confirm booking for 2 at 7pm');
  expect(messages).toMatchSnapshot();
});
```

### Replay captured streams

Capture real A2UI streams from staging and replay them against the renderer in unit tests. Catches breakage on `@a2ui/web_core` upgrades or catalog changes.

## Observability Metrics

Standard metrics (latency, error rate) plus these A2UI-specific ones:

| Metric | Why it matters |
|--------|---------------|
| Validation failure rate per component | Which catalog entries does the LLM trip on most? |
| Catalog usage frequency | Are you maintaining unused components? |
| Action-to-rerender latency | User-perceived loop time (click → new UI) |
| Most common invalid outputs | Feeds prompt improvements |
| Surface lifecycle errors | `updateComponents` before `createSurface`, etc. |

A spike in validation failure rate is usually the earliest signal of an LLM regression — before users notice.

## When NOT to Use A2UI

- Plain text is enough (don't reach for structured UI when a sentence works)
- The UI is fully static and deterministic — build ordinary application UI
- You can't host a server-side validator — A2UI without validation is dangerous
- Latency is critical and your transport doesn't stream — REST-only loses progressive rendering
- The MCP **host** (Claude Desktop, a custom MCP client) must render an interactive UI the **tool server** ships — that is MCP Apps, not A2UI (see below)
- Genuinely novel visualization (3D, custom gestures) **inside this product** is ordinary native UI or a custom catalog component — not a reason to switch frameworks

## Choosing UI architecture: ordinary UI, GenUI/A2UI, MCP Apps

These are not interchangeable. Pick from **requirements, who owns the chrome, security boundary, and host capabilities**. Do not install `ext-apps` in this toolkit; this kit's generative-UI path is GenUI/A2UI.

| | Ordinary deterministic UI | GenUI / A2UI | MCP Apps |
|--|--------------------------|--------------|----------|
| Who owns the surface | The application | The application (trusted catalog + renderer) | The **MCP host** (sandboxed iframe / host-rendered app) |
| When | Screens, forms, navigation you specify and ship | Agent-composed UI that must match the product catalog, tokens, a11y, and server-authorized actions | An MCP **server** needs to present interactive UX inside a host that already implements MCP Apps |
| Security | App authn/authz; no model-authored tree | Model output is untrusted: catalog allowlist, schema, server-side action auth ([genui-a2ui.md](../../../rules/genui-a2ui.md)) | Host sandbox + MCP Apps CSP; server still authorizes every tool/action. Host-rendered HTML/JS is a **different** trust boundary from A2UI catalogs |
| Brand / a11y | Full product design system | Same — catalog maps to native Angular/React/Flutter widgets | Host chrome + app UI; visual consistency with this product is **not** guaranteed |
| Do not use when | An agent must compose the layout | You need the MCP host to render a server-shipped UI, or you cannot run the contract validator | You need application-owned generative UI, Flutter/Angular/React catalog parity, or a second UI framework in this toolkit |

**Routing**

1. Fully specified, no agent composition → ordinary UI.
2. Agent-composed, application-owned, catalog-bounded → GenUI/A2UI (this toolkit).
3. Interactive UX inside an MCP host that the **host** renders from a tool server → MCP Apps (host capability). Do not treat MCP Apps as a drop-in A2UI replacement, and do not treat A2UI as universally better for host-rendered MCP UX.

They can coexist only with an explicit adapter: an A2UI catalog *may* embed an MCP App as one registered component (double isolation). That is an application decision, not a default. This toolkit does **not** vendor `@modelcontextprotocol/ext-apps`.

## Resources

- A2UI Composer (visual widget builder): https://a2ui.org/composer/
- v0.9 spec: https://a2ui.org/specification/v0.9-a2ui/
- v0.8 spec: https://a2ui.org/specification/v0.8-a2ui/
- v0.8 → v0.9 evolution guide: https://a2ui.org/specification/v0.9-evolution-guide/
- Message reference: https://a2ui.org/reference/messages/
