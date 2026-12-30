---
title: Use Connection Pooling for All Applications
impact: CRITICAL
impactDescription: Bound database connections and keep latency predictable
tags: connection-pooling, pgbouncer, performance, scalability
---

## Use Connection Pooling for All Applications

### Why a connection is expensive

PostgreSQL starts one server process per connection. A connected client is not an active query: idle
sessions still hold memory and a slot, while throughput is set by the queries active at once, which compete
for CPU, memory (`work_mem` per sort or hash), disk I/O and locks. Raising `max_connections` adds more
contenders, not capacity. Bound concurrency and let requests wait briefly instead.

### Choose one pooling layer

| Option | Use when | Notes |
|--------|----------|-------|
| Application pool (SQLAlchemy `QueuePool`, `pg.Pool`, HikariCP, `r2dbc-pool`) | Default: the connection budget below fits | Nothing extra to run |
| Managed pooler (e.g. Cloud SQL Managed Connection Pooling) | The budget does not fit and the service offers it | Check which edition or tier includes it |
| Self-managed PgBouncer | The budget does not fit and an approved design adds it | A new service to run, secure, patch and monitor |

Do not stack two server-side poolers. Behind an external transaction pooler, keep the application pool
small. A pooler is an architecture decision, not a default.

PgBouncer serves many client connections from few server connections, with one pool per (database, user).
Session mode returns the server connection when the client disconnects, transaction mode after each
transaction, statement mode after each statement (no multi-statement transactions). When the pool is full,
clients queue (`query_wait_timeout`). Settings that matter: `max_client_conn`, `default_pool_size`,
`reserve_pool_size`, `max_db_connections`, `max_user_connections`, `query_wait_timeout`, `server_lifetime`,
`server_idle_timeout`.

### Connection budget

```text
demand  = sum over services: max instances x workers per instance x engines x (pool_size + max_overflow)
          + jobs, sweeps and scripts that connect at the same time
overlap = the old revision's demand while a deploy runs old and new together
reserve = migrations + administration + monitoring + recovery
demand + overlap + reserve <= max_connections - reserved superuser slots
```

- Read the real limits (`SHOW max_connections`, `SHOW superuser_reserved_connections`).
- Size from measurement (acquisition wait, database CPU). `(CPU cores * 2) + spindles` is a starting point
  for concurrently active backends, not an application pool size.
- A pooler multiplies too: one pool per (database, user), times the number of pooler instances.

### Application pool bounds

```python
# SQLAlchemy async: pool_timeout exhaustion raises sqlalchemy.exc.TimeoutError, map it to 503
engine = create_async_engine(url, pool_size=5, max_overflow=5, pool_timeout=10, pool_pre_ping=True,
                             pool_recycle=1800, hide_parameters=True)
```

```yaml
# Spring: HikariCP (JDBC) and r2dbc-pool; set a size, an acquire timeout and a lifetime
spring:
  datasource:
    hikari:
      maximum-pool-size: 10
      connection-timeout: 5000     # ms
      max-lifetime: 1800000        # ms; below any proxy or server idle limit
  r2dbc:
    pool:
      max-size: 10
      initial-size: 2
      max-acquire-time: 5s
      max-life-time: 30m
```

NestJS with Prisma 7 sizes the `pg` pool on the adapter (see the skill's Node.js section). Python details:
`python-dev/reference/sqlalchemy-async-sessions-and-transactions.md` section 8.

### Transaction pooling compatibility

| Feature under transaction pooling | Works |
|-----------------------------------|-------|
| `SET` / `RESET`, `LISTEN`, `WITH HOLD` cursors, `PREPARE` / `DEALLOCATE`, `LOAD` | No |
| Session advisory locks, `PRESERVE` / `DELETE ROWS` temp tables | No |
| `NOTIFY`, `SET LOCAL`, `set_config(..., true)`, `pg_advisory_xact_lock`, `ON COMMIT DROP` temp tables | Yes |
| Protocol-level prepared statements | Only with `max_prepared_statements` > 0 (`conn-prepared-statements.md`) |

Tenant context must be transaction-local, or one request can read under another's context. Migrations,
`CREATE INDEX CONCURRENTLY` and anything session-scoped use a direct or session-mode connection.

### Backpressure and recovery

- Bound every wait: pool acquisition, `lock_timeout`, `statement_timeout`, idle-in-transaction
  (`conn-limits.md`). No unbounded queue in front of the pool.
- Retry only idempotent or keyed work on transient errors (serialization failure, deadlock, dropped
  connection), with a small cap, exponential backoff and jitter. Never retry a pool timeout in a tight
  loop. See `python-dev/reference/reliability-idempotency-retries-outbox.md` section 3.
- On shutdown, drain requests, then close the pool.

References: [PgBouncer features](https://www.pgbouncer.org/features.html),
[PgBouncer config](https://www.pgbouncer.org/config.html),
[SQLAlchemy pooling](https://docs.sqlalchemy.org/en/21/core/pooling.html)
