# Framework adaptation

Retrieved Modern Web Guidance is **browser capability** material. It is not Angular 22 or React 19 implementation code. Adapt it; do not paste it.

Official Angular (`angular.dev`, `angular-cli` MCP when available) and React (`react.dev`) docs win for framework APIs. Context7 is optional; if quota is exhausted, say so and use those official docs. Do not rely only on possibly stale toolkit snippets for newly introduced APIs.

## Shared rejects

- `as any`, weakened `tsconfig`, unsupported TypeScript APIs
- Unnecessary `build.target: esnext` or top-level `await` as a polyfill dodge
- Arbitrary imperative DOM mutation (`document.querySelector` writes, `innerHTML`)
- Automatic replacement of approved overlays (daisyUI/Spartan/CDK/shadcn/Base UI)
- Unnecessary new dependencies
- Raw design-token bypasses (hex, arbitrary spacing)
- Native `<dialog>` / Popover API without keeping focus trap, Escape, focus return, labelled dialog, and the project's overlay owner

SPA vs SSR: do not call `window` / `document` / `localStorage` during SSR render. Angular: `isPlatformBrowser` / `afterNextRender`. React SPA (this kit's default): no `hydrateRoot` / `use(browser())`. React SSR (Next / framework mode) is a different architecture — verify with a real SSR fixture, never a SPA build.

## Angular 22

Preserve: signals, zoneless change detection, component ownership, template and host bindings, SSR/hydration lifecycle, workspace UI mode (daisyUI / Spartan / hybrid), CDK/Material where the mode already uses them.

| Guide idea | House form |
|---|---|
| Click handler / DOM read | Template event + `viewChild` / signal, not `document.getElementById` |
| Dialog / popover | Mode overlay (daisyUI `<dialog class="modal">`, Spartan dialog, CDK Dialog) unless a recorded exception uses native `showModal()` **and** keeps focus/Escape/return |
| Resize / container | CSS container queries in component styles; no `Renderer2` layout loops |
| Browser API in a service | Guard with platform checks; never in a constructor that runs on the server |
| Styles | Semantic UI-mode tokens + Tailwind scale |

CLI-first scaffolding stays (`ng generate`). Do not hand-write `angular.json` / `main.ts`.

## React 19

Preserve: hooks rules, refs as props, React-managed DOM, stable ids (`useId`), SPA data-mode routing, shadcn/Base UI ownership.

| Guide idea | House form |
|---|---|
| DOM node | `ref` / `useRef`; no `document.querySelector` for React-owned trees |
| Dialog | shadcn `Dialog` (Base UI: focus trap, Escape, `DialogTitle`) unless a recorded exception uses native `<dialog>` with the same a11y |
| Effects | Only to sync with a browser API; cleanup on unmount |
| View Transitions | React 19.3 `<ViewTransition>` + `prefers-reduced-motion`; not raw `document.startViewTransition` that bypasses React |
| IDs | `useId()`, never copied literals that collide across instances |

## Accessibility and design system

Canonical WCAG: `accessibility-audit`. Tokens and overlays: `design-system` + the workspace UI skill. Native control adoption must not regress name, role, state, keyboard, or focus order.
