# NestJS Security — Authentication & Authorization

Enterprise authentication patterns for NestJS 12.x with JWT, bcrypt, and rate limiting.

## Redirect URL Validation

### Allowlist-Based Redirect Guard

Open redirects allow attackers to craft URLs like `yourapp.com/login?redirect=evil.com` that look legitimate but send users to phishing sites. Always validate redirect targets against an allowlist.

```typescript
// src/common/guards/safe-redirect.guard.ts
import { Injectable, BadRequestException } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';

@Injectable()
export class SafeRedirectService {
  private readonly allowedHosts: Set<string>;

  constructor(private readonly config: ConfigService) {
    // Allowed redirect hosts: ALLOWED_REDIRECT_HOSTS: z.string().default('') in src/config/env.ts (empty = none allowed)
    this.allowedHosts = new Set(
      this.config.getOrThrow<string>('ALLOWED_REDIRECT_HOSTS')
        .split(',')
        .filter(Boolean)
        .map((h) => h.trim().toLowerCase()),
    );
  }

  /**
   * Validate a redirect URL against the allowlist.
   * Returns the URL if safe, throws if not.
   */
  validateRedirectUrl(redirectUrl: string): string {
    // Relative paths: resolve as a browser would, then require the same origin. A prefix check is not enough:
    // `/\evil.com` and `/<tab>/evil.com` both resolve to another host.
    if (redirectUrl.startsWith('/')) {
      const base = 'https://base.invalid';
      const resolved = new URL(redirectUrl, base);
      // `/.//evil.com` keeps the origin but normalizes to a protocol-relative path.
      if (resolved.origin !== base || resolved.pathname.startsWith('//')) {
        throw new BadRequestException('Invalid redirect URL');
      }
      return `${resolved.pathname}${resolved.search}${resolved.hash}`;
    }

    try {
      const parsed = new URL(redirectUrl);
      if (!this.allowedHosts.has(parsed.hostname.toLowerCase())) {
        throw new BadRequestException(
          `Redirect to '${parsed.hostname}' is not allowed`,
        );
      }
      // Block non-HTTPS redirects in production
      if (parsed.protocol !== 'https:') {
        throw new BadRequestException('Only HTTPS redirects are allowed');
      }
      return redirectUrl;
    } catch (e) {
      if (e instanceof BadRequestException) throw e;
      throw new BadRequestException('Invalid redirect URL');
    }
  }
}
```

### Usage in Auth Controller

```typescript
// LoginSchema = z.strictObject({ email: z.email(), password: z.string().min(1).max(256) })
// LoginQuerySchema = z.strictObject({ redirect: z.string().max(2048).optional() })
@Post('login')
async login(
  @Body({ schema: LoginSchema }) dto: Login,
  @Query({ schema: LoginQuerySchema }) query: LoginQuery,
) {
  const tokens = await this.authService.login(dto);

  // Validate redirect URL if provided
  const safeRedirect = query.redirect
    ? this.safeRedirectService.validateRedirectUrl(query.redirect)
    : '/dashboard';

  return { ...tokens, redirectTo: safeRedirect };
}
```

### Key Rules
- **NEVER** redirect to a user-provided URL without validation
- Allow relative paths (`/dashboard`) — they stay on the same origin
- Block `//evil.com` (protocol-relative URLs that look like relative paths)
- Require HTTPS for absolute redirects
- Load allowed hosts from environment config, not hardcoded

---

## JWT Security Best Practices

**Verifying tokens from an identity provider (OIDC/JWKS)** — the default for APIs — is covered by the runtime-verified
`TokenVerifier` + global `JwtAuthGuard` in `nestjs-production-baseline.md` (`jose` 6, pinned algorithms, issuer,
audience, required `tenant_id`; negative tests for wrong key, audience, issuer, expiry and HS256). Use the
passport strategy below only when this service issues its own RS256 tokens.

**Fail closed on configuration.** `passport-jwt` passes `audience`/`issuer` to `jsonwebtoken`, which checks them only when
the option is truthy (`jsonwebtoken` 9 `verify.js`: `if (options.audience)`). `configService.get('JWT_AUDIENCE')` returning
`undefined` therefore disables the audience check silently. Read every verification input with `getOrThrow`.

### Installation

```bash
npm install @nestjs/jwt @nestjs/passport passport-jwt bcrypt
npm install --save-dev @types/passport-jwt @types/bcrypt
```

### JWT Strategy with RS256

```typescript
// src/features/auth/strategies/jwt.strategy.ts
import { Injectable, UnauthorizedException } from '@nestjs/common';
import { PassportStrategy } from '@nestjs/passport';
import { ExtractJwt, Strategy } from 'passport-jwt';
import { ConfigService } from '@nestjs/config';
import { readFileSync } from 'node:fs';
import { RedisService } from '@/common/redis/redis.service.js';

interface JwtPayload {
  sub: string;
  email: string;
  iat: number;
  exp: number;
  aud: string;
  iss: string;
}

@Injectable()
export class JwtStrategy extends PassportStrategy(Strategy) {
  constructor(
    private configService: ConfigService,
    private redisService: RedisService,
  ) {
    super({
      jwtFromRequest: ExtractJwt.fromAuthHeaderAsBearerToken(),
      ignoreExpiration: false,
      secretOrKey: readFileSync(configService.getOrThrow<string>('JWT_PUBLIC_KEY_PATH'), 'utf8'),
      algorithms: ['RS256'], // pinned: never accept HS* with an asymmetric public key
      // getOrThrow: an undefined audience/issuer would silently skip the check
      audience: configService.getOrThrow<string>('JWT_AUDIENCE'),
      issuer: configService.getOrThrow<string>('JWT_ISSUER'),
    });
  }

  async validate(payload: JwtPayload) {
    // Check token revocation via Redis blacklist
    const isBlacklisted = await this.redisService.get(
      `blacklist:${payload.sub}:${payload.iat}`,
    );

    if (isBlacklisted) {
      throw new UnauthorizedException('Token has been revoked');
    }

    return {
      userId: payload.sub,
      email: payload.email,
    };
  }
}
```

### Token Service

```typescript
// src/features/auth/services/token.service.ts
import { Injectable } from '@nestjs/common';
import { JwtService } from '@nestjs/jwt';
import { ConfigService } from '@nestjs/config';
import { readFileSync } from 'node:fs';
import { RedisService } from '@/common/redis/redis.service.js';

@Injectable()
export class TokenService {
  constructor(
    private jwtService: JwtService,
    private configService: ConfigService,
    private redisService: RedisService,
  ) {}

  async generateAccessToken(userId: string, email: string): Promise<string> {
    const payload = {
      sub: userId,
      email,
      aud: this.configService.getOrThrow<string>('JWT_AUDIENCE'),
      iss: this.configService.getOrThrow<string>('JWT_ISSUER'),
    };

    return this.jwtService.sign(payload, {
      privateKey: readFileSync(
        this.configService.getOrThrow<string>('JWT_PRIVATE_KEY_PATH'),
        'utf8',
      ),
      algorithm: 'RS256',
      expiresIn: '15m', // Short-lived access token
    });
  }

  async generateRefreshToken(userId: string): Promise<string> {
    return this.jwtService.sign(
      { sub: userId },
      {
        privateKey: readFileSync(
          this.configService.getOrThrow<string>('JWT_PRIVATE_KEY_PATH'),
          'utf8',
        ),
        algorithm: 'RS256',
        expiresIn: '7d', // Long-lived refresh token
      },
    );
  }

  async revokeToken(userId: string, iat: number): Promise<void> {
    // Add to Redis blacklist with TTL matching token expiry
    await this.redisService.set(
      `blacklist:${userId}:${iat}`,
      'revoked',
      15 * 60, // 15 minutes
    );
  }
}
```

### Password Hashing

```typescript
// src/features/auth/services/password.service.ts
import { Injectable } from '@nestjs/common';
import * as bcrypt from 'bcrypt';

@Injectable()
export class PasswordService {
  private readonly SALT_ROUNDS = 12; // Cost factor for bcrypt

  async hash(password: string): Promise<string> {
    return bcrypt.hash(password, this.SALT_ROUNDS);
  }

  async compare(password: string, hash: string): Promise<boolean> {
    return bcrypt.compare(password, hash);
  }
}
```

### Rate Limiting on Auth Endpoints

```typescript
// src/features/auth/controllers/auth.controller.ts
import { Controller, Post, Body, UseGuards } from '@nestjs/common';
import { Throttle } from '@nestjs/throttler';

@Controller('auth')
export class AuthController {
  // Stricter rate limiting: 5 requests per 15 minutes. The key is the configured throttler name (`ip`,
  // nestjs-rate-limiting.md): an unknown name such as `default` is silently ignored. Test that attempt 6 gets 429.
  @Throttle({ ip: { limit: 5, ttl: 900000 } })
  @Post('login')
  async login(@Body({ schema: LoginSchema }) loginDto: Login) {
    // Login logic
  }

  @Throttle({ ip: { limit: 3, ttl: 3600000 } }) // 3 per hour
  @Post('forgot-password')
  async forgotPassword(@Body({ schema: ForgotPasswordSchema }) forgotPasswordDto: ForgotPassword) {
    // Forgot password logic
  }
}
```

## Rate Limiting Deep Dive

### Installation

```bash
npm install @nestjs/throttler
```

### Multi-Tier Rate Limiting and Custom Tracking

Verified configuration (NestJS 12.6.0 + Fastify, `@nestjs/throttler` 6.8.0, 2026-11-24): see `nestjs-production-baseline.md`
and `nestjs-rate-limiting.md`. Corrections to older guidance:

- The Redis storage package is `@nest-lab/throttler-storage-redis` (1.2.0). `@nestjs/throttler-storage-redis` does
  **not exist** on npm (404) — installing an unregistered scoped name invites typosquatting. Pass an **instance**
  (`new ThrottlerStorageRedisService(new Redis(url))`), not the class. On NestJS 12 its 1.2.0 release fails to install
  (`ERESOLVE`: peers on Nest ≤ 11); see `nestjs-rate-limiting.md` for the interim options.
- Customise the tracker with the `getTracker` option and the 429 text with `errorMessage`. Overriding
  `throwThrottlingException(context): void` no longer compiles on v6 (`TS2416`; the base signature is
  `(context, throttlerLimitDetail) => Promise<void>`).
- A tracker that reads the principal only works if the auth guard ran first. Register the IP-keyed `ThrottlerGuard`
  before authentication (rejects floods before signature verification) and a per-principal guard keyed on the
  verified `sub` after it (`PrincipalThrottlerGuard` in `nestjs-rate-limiting.md`). Never key a pre-auth bucket on
  the bearer token or its hash: the token is unverified there, so random tokens get fresh buckets.

### Per-Endpoint Configuration

```typescript
// Throttler names come from ThrottlerModule options ('ip', 'principal'); @Throttle / @SkipThrottle apply by name.
@Controller('auth')
export class AuthController {
  @Throttle({ ip: { limit: 5, ttl: 900_000 } }) // 5 attempts / 15 min
  @Post('login')
  login(@Body({ schema: LoginSchema }) dto: Login): Promise<TokenPair> {
    return this.auth.login(dto);
  }

  @SkipThrottle({ ip: true, principal: true }) // bare @SkipThrottle() skips only a throttler named `default`
  @Get('health')
  health(): { status: 'ok' } {
    return { status: 'ok' };
  }
}
```

Throttle credential endpoints per account as well as per IP (key a second throttler on the normalised username) so a
botnet cannot spread guesses across addresses.

---

## Webhook Signature Verification

**NEVER** process webhook payloads without verifying the signature. Attackers can forge webhook calls to trigger payments, refunds, or state changes.

### Stripe Example

```typescript
// webhook.controller.ts
import Stripe from 'stripe';

@Controller('webhooks')
export class WebhookController {
  private readonly logger = new Logger(WebhookController.name);
  private readonly stripe: Stripe;

  constructor(private readonly config: ConfigService) {
    this.stripe = new Stripe(this.config.getOrThrow('STRIPE_SECRET_KEY'));
  }

  @Post('stripe')
  async handleStripeWebhook(
    @Headers('stripe-signature') signature: string,
    @Req() req: RawBodyRequest<FastifyRequest>,
  ) {
    const webhookSecret = this.config.getOrThrow('STRIPE_WEBHOOK_SECRET');

    let event: Stripe.Event;
    try {
      event = this.stripe.webhooks.constructEvent(
        req.rawBody,        // Raw body buffer — NOT parsed JSON
        signature,
        webhookSecret,
      );
    } catch (err) {
      this.logger.error('Webhook signature verification failed', err);
      throw new BadRequestException('Invalid webhook signature');
    }

    this.logger.log(`Webhook received: ${event.type} (${event.id})`);

    switch (event.type) {
      case 'checkout.session.completed':
      case 'checkout.session.async_payment_succeeded': {
        // Delayed methods (bank debits) complete as 'unpaid' and succeed later.
        // handleCheckoutComplete must be idempotent: Stripe redelivers events.
        const session = event.data.object;
        if (session.payment_status !== 'unpaid') await this.handleCheckoutComplete(session);
        break;
      }
      case 'checkout.session.async_payment_failed':
        await this.handleCheckoutPaymentFailed(event.data.object); // do not fulfil; notify the customer
        break;
      case 'invoice.payment_failed':
        await this.handlePaymentFailed(event.data.object);
        break;
      default:
        this.logger.log(`Unhandled event type: ${event.type}`);
    }

    return { received: true };
  }
}
```

### Fastify Raw Body Setup

```typescript
// main.ts — required for Stripe signature verification
const app = await NestFactory.create<NestFastifyApplication>(
  AppModule,
  new FastifyAdapter(),
  { rawBody: true },  // Enable raw body access
);
```

### Generic HMAC Verification (Non-Stripe Providers)

```typescript
import { createHmac, timingSafeEqual } from 'node:crypto';

/** HMAC-SHA256 over the RAW body. Verified with unit tests (valid, short, non-hex, tampered, empty secret). */
export function verifyWebhookSignature(rawBody: Buffer, signatureHex: string, secret: string): boolean {
  if (secret === '') throw new Error('webhook secret must be configured');
  const expected = createHmac('sha256', secret).update(rawBody).digest();
  const received = /^[0-9a-f]+$/i.test(signatureHex) ? Buffer.from(signatureHex, 'hex') : Buffer.alloc(0);
  // timingSafeEqual throws RangeError on unequal lengths: check first, or a malformed header becomes a 500
  return received.length === expected.length && timingSafeEqual(received, expected);
}
```

### Key Rules

- ALWAYS use `rawBody` (Buffer), never parsed JSON, for signature verification
- Use `timingSafeEqual` to prevent timing attacks on signature comparison
- Store webhook secrets in environment variables, never hardcoded
- Log webhook events for audit trail
- Return 200 quickly — do heavy processing async (queue)
- **NEVER point dev/test webhook URLs to production endpoints.** Use provider sandbox/test modes (Stripe test mode, PayPal sandbox). Each environment (dev, staging, prod) must have its own webhook URL and its own webhook secret. Shared secrets across environments = one compromised env compromises all.
