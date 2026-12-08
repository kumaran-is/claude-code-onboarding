# NestJS Resilience — Circuit Breaker & Database Fallback

Circuit breaker and database fallback patterns for NestJS 12.x. For request context and correlation IDs, see `nestjs-resilience-context.md`.

## 1. Circuit Breaker Pattern

The circuit breaker prevents cascading failures by failing fast when a service is down. It implements a state machine with three states: CLOSED (normal operation), OPEN (failing fast), and HALF_OPEN (testing recovery).

### Implementation

```typescript
/**
 * Circuit Breaker Pattern Implementation
 *
 * Prevents cascading failures by failing fast when a service is down.
 * States: CLOSED → OPEN → HALF_OPEN → CLOSED
 */

import { Injectable, Logger } from '@nestjs/common';

import type {
  ICircuitBreakerState,
  IResilienceContext,
  IPatternExecutor
} from '../interfaces/resilience.interface.js';

interface CircuitBreakerConfig {
  enabled: boolean;
  failureThreshold: number;
  resetTimeout: number;
  halfOpenMaxCalls: number;
  monitoringPeriod: number;
}

interface CircuitState {
  state: 'open' | 'closed' | 'half-open';
  failures: number;
  successes: number;
  totalCalls: number;
  lastFailureTime?: Date;
  nextRetryTime?: Date;
  consecutiveSuccesses: number;
  windowStart: number;
}

@Injectable()
export class CircuitBreakerPattern implements IPatternExecutor {
  private readonly logger = new Logger(CircuitBreakerPattern.name);
  private readonly circuits = new Map<string, CircuitState>();

  async execute<T>(
    operation: () => Promise<T>,
    config: CircuitBreakerConfig,
    context: IResilienceContext
  ): Promise<T> {
    if (!config.enabled) {
      return operation();
    }

    const circuitKey = `${context.policyName}:${context.endpoint ?? 'default'}`;
    const state = this.getOrCreateState(circuitKey);

    // Check if circuit is open
    if (state.state === 'open') {
      if (Date.now() < state.nextRetryTime!.getTime()) {
        throw new Error(`Circuit breaker is open for ${circuitKey}`);
      }
      state.state = 'half-open';
      state.consecutiveSuccesses = 0;
      this.logger.log(`Circuit breaker moved to half-open for ${circuitKey}`);
    }

    // Check if half-open and max calls reached
    if (state.state === 'half-open' && state.consecutiveSuccesses >= config.halfOpenMaxCalls) {
      state.state = 'closed';
      state.failures = 0;
      state.successes = 0;
      state.totalCalls = 0;
      state.windowStart = Date.now();
      this.logger.log(`Circuit breaker closed for ${circuitKey}`);
    }

    try {
      const result = await operation();
      this.recordSuccess(state, config);
      return result;
    } catch (error) {
      this.recordFailure(state, config, circuitKey);
      throw error;
    }
  }

  getAllStates(): Record<string, ICircuitBreakerState> {
    const states: Record<string, ICircuitBreakerState> = {};

    for (const [key, state] of this.circuits) {
      states[key] = {
        state: state.state,
        failures: state.failures,
        successes: state.successes,
        lastFailureTime: state.lastFailureTime,
        nextRetryTime: state.nextRetryTime,
        consecutiveSuccesses: state.consecutiveSuccesses,
      };
    }

    return states;
  }

  getMetrics(): Record<string, unknown> {
    const metrics: Record<string, unknown> = {
      totalCircuits: this.circuits.size,
      openCircuits: 0,
      halfOpenCircuits: 0,
      closedCircuits: 0,
      circuits: {},
    };

    for (const [key, state] of this.circuits) {
      if (state.state === 'open') (metrics.openCircuits as number)++;
      else if (state.state === 'half-open') (metrics.halfOpenCircuits as number)++;
      else (metrics.closedCircuits as number)++;

      const failureRate = state.totalCalls > 0
        ? (state.failures / state.totalCalls) * 100
        : 0;

      (metrics.circuits as Record<string, unknown>)[key] = {
        state: state.state,
        failureRate: `${failureRate.toFixed(2)}%`,
        totalCalls: state.totalCalls,
        failures: state.failures,
        successes: state.successes,
      };
    }

    return metrics;
  }

  reset(policyName: string): void {
    const keysToReset: string[] = [];

    for (const key of this.circuits.keys()) {
      if (key.startsWith(policyName)) {
        keysToReset.push(key);
      }
    }

    keysToReset.forEach(key => {
      this.circuits.delete(key);
      this.logger.log(`Circuit breaker reset for ${key}`);
    });
  }

  private getOrCreateState(circuitKey: string): CircuitState {
    if (!this.circuits.has(circuitKey)) {
      this.circuits.set(circuitKey, {
        state: 'closed',
        failures: 0,
        successes: 0,
        totalCalls: 0,
        consecutiveSuccesses: 0,
        windowStart: Date.now(),
      });
    }

    return this.circuits.get(circuitKey)!;
  }

  private recordSuccess(state: CircuitState, config: CircuitBreakerConfig): void {
    state.successes++;
    state.totalCalls++;

    if (state.state === 'half-open') {
      state.consecutiveSuccesses++;
    }

    this.checkWindowReset(state, config);
  }

  private recordFailure(
    state: CircuitState,
    config: CircuitBreakerConfig,
    circuitKey: string
  ): void {
    state.failures++;
    state.totalCalls++;
    state.lastFailureTime = new Date();
    state.consecutiveSuccesses = 0;

    this.checkWindowReset(state, config);

    const failureRate = (state.failures / state.totalCalls) * 100;

    if (state.state !== 'open' && failureRate >= config.failureThreshold) {
      state.state = 'open';
      state.nextRetryTime = new Date(Date.now() + config.resetTimeout);

      this.logger.warn(
        `Circuit breaker opened for ${circuitKey}. ` +
        `Failure rate: ${failureRate.toFixed(2)}% (threshold: ${config.failureThreshold}%)`
      );
    }

    if (state.state === 'half-open') {
      state.state = 'open';
      state.nextRetryTime = new Date(Date.now() + config.resetTimeout);
      this.logger.warn(`Circuit breaker reopened for ${circuitKey}`);
    }
  }

  private checkWindowReset(state: CircuitState, config: CircuitBreakerConfig): void {
    const now = Date.now();

    if (now - state.windowStart > config.monitoringPeriod) {
      state.failures = 0;
      state.successes = 0;
      state.totalCalls = 0;
      state.windowStart = now;
    }
  }
}
```

### Usage

```typescript
// In a service
constructor(
  private readonly circuitBreaker: CircuitBreakerPattern
) {}

async fetchData(): Promise<Data> {
  return this.circuitBreaker.execute(
    () => this.externalService.getData(),
    {
      enabled: true,
      failureThreshold: 50, // Open circuit at 50% failure rate
      resetTimeout: 30000, // 30 seconds
      halfOpenMaxCalls: 3, // Test with 3 calls before closing
      monitoringPeriod: 60000 // 1 minute sliding window
    },
    {
      policyName: 'external-api',
      endpoint: '/api/data'
    }
  );
}
```

## 2. Database Fallback Service

Graceful degradation for reads that tolerate bounded staleness. The caller is told the data is degraded; anything
older than the bound, or never cached, surfaces as 503. No default or `null` ever stands in for a failed read.
Never use it for authorization, balances or inventory decisions.

### Implementation

```typescript
import { Injectable, Logger, ServiceUnavailableException } from '@nestjs/common';

interface CachedData<T> {
  data: T;
  storedAt: number;
}

export interface ReadResult<T> {
  data: T;
  degraded: boolean; // true = served from cache because the database call failed
  ageMs: number;
}

@Injectable()
export class DatabaseFallbackService {
  private readonly logger = new Logger(DatabaseFallbackService.name);
  private readonly cache = new Map<string, CachedData<unknown>>(); // bound its size in real code

  async executeWithFallback<T>(
    operation: () => Promise<T>,
    cacheKey: string, // include the tenant id
    options: { maxStaleMs: number },
  ): Promise<ReadResult<T>> {
    try {
      const data = await operation();
      this.cache.set(cacheKey, { data, storedAt: Date.now() });
      return { data, degraded: false, ageMs: 0 };
    } catch (error: unknown) {
      const cached = this.cache.get(cacheKey) as CachedData<T> | undefined;
      const ageMs = cached ? Date.now() - cached.storedAt : Number.POSITIVE_INFINITY;
      this.logger.error(
        `Database read failed (cached age ${ageMs}ms): ${cacheKey}`,
        error instanceof Error ? error.stack : undefined,
      );
      if (cached && ageMs <= options.maxStaleMs) return { data: cached.data, degraded: true, ageMs };
      throw new ServiceUnavailableException('Data is temporarily unavailable', { cause: error });
    }
  }

  /**
   * Invalidate cached data
   */
  invalidate(cacheKey: string): void {
    this.cache.delete(cacheKey);
  }

  /**
   * Invalidate all cached data matching a pattern
   */
  invalidatePattern(pattern: string): void {
    const regex = new RegExp(pattern);
    for (const key of this.cache.keys()) {
      if (regex.test(key)) {
        this.cache.delete(key);
      }
    }
  }

  /**
   * Get cache statistics
   */
  getStats(): { size: number } {
    return { size: this.cache.size };
  }
}
```

### Usage

```typescript
// In a repository
constructor(
  private readonly dbFallback: DatabaseFallbackService
) {}

async findProfile(tenantId: string, id: string): Promise<ReadResult<User | null>> {
  return this.dbFallback.executeWithFallback(
    () => this.userRepository.findOne({ where: { id, tenantId } }), // null = really not found
    `user:${tenantId}:${id}`,
    { maxStaleMs: 600_000 }, // 10 minutes
  );
}

// Invalidate on update
async updateUser(tenantId: string, id: string, data: UpdateUserDto): Promise<User> {
  const user = await this.userRepository.update(tenantId, id, data);
  this.dbFallback.invalidate(`user:${tenantId}:${id}`);
  return user;
}
```

## 3. Best Practices

### Circuit Breaker
- Set `failureThreshold` based on acceptable error rate (typically 50-80%)
- Configure `resetTimeout` to allow downstream services time to recover (30-60 seconds)
- Use `halfOpenMaxCalls` to test recovery with limited traffic (3-5 calls)
- Monitor circuit state via `getMetrics()` and expose via health endpoints

### Database Fallback
- Set `maxStaleMs` from the data's freshness requirement; there is no unbounded mode
- Show `degraded` to the client (response field or header)
- Invalidate cache on writes to maintain consistency
- Alert on degraded responses
