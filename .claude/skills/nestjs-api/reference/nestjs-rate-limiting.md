# Inbound Rate Limiting — NestJS

`@nestjs/throttler` 6.8.0 (peers on Nest 7–12) on NestJS 12.6.0 + Fastify 5.12.8. The IP + verified-principal split
below was checked against the 6.8.0 guard source (`handleRequest`, per-throttler `skipIf`/`getTracker`); its e2e run is
**NOT RE-RUN** (the 2026-11-24 run proved the earlier token-hash tracker, now withdrawn: a random bearer token got a
fresh bucket). Full wiring: `nestjs-production-baseline.md`.

## Layer 1: edge (load balancer / WAF)

Volumetric and IP-reputation limits belong at the edge (cloud WAF / load-balancer policy) so floods never reach Node.
See `java-spring-api/reference/spring-boot-rate-limiting.md` for a Terraform example. Typical baseline: per-IP limit,
OWASP CRS rules, geo restrictions where the product allows them.

## Layer 2: `@nestjs/throttler` (application)

Two throttlers, two guards:

- **`ip`, before authentication.** `ThrottlerGuard` is the **first** `APP_GUARD`, so floods are rejected before token
  verification. It keys on the client IP (the default tracker; IPv6 grouped by /64). Never key a pre-auth bucket on
  the bearer token or its hash: the token is unverified there, so every random token gets a fresh bucket (bypass).
- **`principal`, after authentication.** `PrincipalThrottlerGuard` runs after `JwtAuthGuard` and keys on the
  verified `sub` (`request.principal.subject`). A forged token never reaches it (401 first).

```typescript
// src/common/principal-throttler.guard.ts
import { type ExecutionContext, Injectable } from '@nestjs/common';
import { ThrottlerGuard, type ThrottlerOptions, type ThrottlerRequest } from '@nestjs/throttler';
import type { AuthenticatedRequest } from '../auth/principal.js';

export const PRINCIPAL_THROTTLER = 'principal';

/** The verified subject; undefined before JwtAuthGuard ran, on @Public() routes and outside HTTP. */
function verifiedSubject(context: ExecutionContext): string | undefined {
  if (context.getType() !== 'http') return undefined;
  return context.switchToHttp().getRequest<AuthenticatedRequest>().principal?.subject;
}

/** Per-principal throttler. The pre-auth ThrottlerGuard skips it (no principal yet). */
export function principalThrottler(ttl: number, limit: number): ThrottlerOptions {
  return {
    name: PRINCIPAL_THROTTLER,
    ttl,
    limit,
    skipIf: (context) => verifiedSubject(context) === undefined,
    getTracker: (_req, context) => {
      const subject = verifiedSubject(context);
      if (subject === undefined) throw new Error('principal throttler ran without a verified principal');
      return `sub:${subject}`;
    },
  };
}

/** Registered AFTER JwtAuthGuard: applies only the principal throttler (the IP one already ran). */
@Injectable()
export class PrincipalThrottlerGuard extends ThrottlerGuard {
  protected override handleRequest(requestProps: ThrottlerRequest): Promise<boolean> {
    if (requestProps.throttler.name !== PRINCIPAL_THROTTLER) return Promise.resolve(true);
    return super.handleRequest(requestProps);
  }
}
```

```typescript
// src/app.module.ts (excerpt)
ThrottlerModule.forRootAsync({
  inject: [ConfigService],
  useFactory: (config: ConfigService<Env, true>) => {
    const ttl = config.get('THROTTLE_TTL_MS', { infer: true });
    return {
      throttlers: [
        { name: 'ip', ttl, limit: config.get('THROTTLE_IP_LIMIT', { infer: true }) },
        principalThrottler(ttl, config.get('THROTTLE_LIMIT', { infer: true })),
      ],
      skipIf: (context) => context.getType() !== 'http', // WebSocket and BullMQ contexts are not throttled here
    };
  },
}),
// providers — order matters: throttle by IP, authenticate, then throttle by principal
{ provide: APP_GUARD, useClass: ThrottlerGuard },
{ provide: APP_GUARD, useClass: JwtAuthGuard },
{ provide: APP_GUARD, useClass: PrincipalThrottlerGuard },
```

A named throttler's own `skipIf` replaces the module-level one (6.8.0: `namedThrottler.skipIf || commonOptions.skipIf`),
which is why `verifiedSubject` also returns `undefined` outside HTTP. Set `THROTTLE_IP_LIMIT` well above
`THROTTLE_LIMIT`: many users can share one NAT address.

`ttl` is in **milliseconds** (v5+). `req.ip` is the socket address unless the Fastify adapter is created with
`trustProxy` set to the proxy hop count/addresses you actually run behind; never `true` on a directly exposed service
(clients could spoof `X-Forwarded-For`).

## Shared storage for multiple instances

In-memory counters are per process: N replicas allow N× the limit. Use Redis storage. The maintained package is
`@nest-lab/throttler-storage-redis` — `@nestjs/throttler-storage-redis` does **not exist** on npm (404).

> **NestJS 12: BLOCKED as of 2026-11-24.** `@nest-lab/throttler-storage-redis` 1.2.0 (latest) peers on
> `@nestjs/common`/`@nestjs/core` `^7 … ^11` only; `npm install -E @nest-lab/throttler-storage-redis@1.2.0` in a
> NestJS 12.6.0 app fails with `ERESOLVE` (exit 1). Do not force it with `--legacy-peer-deps` or `--force`. Until a
> release declares Nest 12: rely on the edge limit (layer 1) for multi-replica totals and per-instance throttling,
> or implement `ThrottlerStorage` from `@nestjs/throttler` 6.8.0 on `ioredis`
> (`increment(key, ttl, limit, blockDuration, throttlerName): Promise<{ totalHits, timeToExpire, isBlocked,
> timeToBlockExpire }>`, using an atomic Lua script) and pass the instance as `storage`. The example below is the
> NestJS 11 configuration, kept for when the package supports Nest 12.

```typescript
// src/common/throttler-redis.options.ts (type-checked; runtime against Redis NOT RUN)
import { ThrottlerStorageRedisService } from '@nest-lab/throttler-storage-redis';
import type { ThrottlerModuleOptions } from '@nestjs/throttler';
import { Redis } from 'ioredis';
import { principalThrottler } from './principal-throttler.guard.js';

/** Shared counters for multi-instance deployments. In-memory storage is per process. */
export function redisThrottlerOptions(redisUrl: string): ThrottlerModuleOptions {
  if (redisUrl.trim() === '') throw new Error('REDIS_URL is required for shared rate limiting');
  return {
    throttlers: [
      { name: 'ip', ttl: 60_000, limit: 1_000 },
      principalThrottler(60_000, 300),
    ],
    errorMessage: 'Too many requests',
    storage: new ThrottlerStorageRedisService(new Redis(redisUrl, { maxRetriesPerRequest: 1, lazyConnect: true })),
  };
}
```

## Stricter limits on credential endpoints

```typescript
@Throttle({ ip: { limit: 5, ttl: 60_000 } }) // 5/min per IP for this route (login is @Public: no principal yet)
@Post('login')
login(@Body({ schema: LoginSchema }) dto: Login): Promise<TokenPair> {
  return this.auth.login(dto);
}
```

Also rate-limit password reset and login **per account** (a second throttler keyed on the normalised username), not
only per IP.

## Key Rules

- IP throttler first, then authentication, then the principal throttler, then authorization.
- Pre-auth buckets key on the IP only; per-caller buckets key on the verified `sub`, never on a bearer token or
  its hash (unverified tokens mint fresh buckets; refreshing a valid token would too).
- Shared Redis storage whenever more than one instance serves traffic.
- Use `errorMessage` to customise the 429 body; do not override `throwThrottlingException` with a `void` signature (fails to compile on v6).
- Add `@SkipThrottle({ ip: true, principal: true })` only to health/readiness probes (the bare form skips only a
  throttler named `default`).
