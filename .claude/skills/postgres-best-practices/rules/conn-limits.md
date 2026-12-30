---
title: Set Appropriate Connection Limits
impact: CRITICAL
impactDescription: Prevent database crashes and memory exhaustion
tags: connections, max-connections, limits, stability
---

## Set Appropriate Connection Limits

Too many connections exhaust memory and degrade performance. Set limits based on available resources.

**Incorrect:** raising `max_connections` to absorb load. Each connection is a server process, and each sort
or hash in each query may use `work_mem`, so a high limit under load ends in memory pressure and
contention, not more throughput.

**Correct:** keep the server limit that fits the instance (managed defaults depend on its size), bound
demand with the connection budget in `conn-pooling.md`, and change the limit only on measurement. On
managed services these are database flags or parameter groups, not `ALTER SYSTEM`.

```sql
show max_connections;
select count(*), state from pg_stat_activity group by state;
```

### Full Configuration Template

```sql
-- PostgreSQL connection and timeout configuration (ALTER SYSTEM = persistent, server-wide)
-- ALTER SYSTEM needs superuser and changes every database on the server: on a shared or production server
-- get approval first (managed services use their flags / parameter groups instead).

-- Connection limits (these two take effect only after a restart)
ALTER SYSTEM SET max_connections = '100';  -- self-managed example only; the budget decides
ALTER SYSTEM SET superuser_reserved_connections = '3';  -- reserve for emergency admin access

-- Memory per connection (set low — total = max_connections × work_mem for sort operations)
ALTER SYSTEM SET work_mem = '4MB';  -- default 4MB; tune per query, not globally
ALTER SYSTEM SET maintenance_work_mem = '64MB';  -- for VACUUM, CREATE INDEX

-- Timeouts: set them on the APPLICATION role, never server-wide, where they would also kill
-- migrations, index builds, backups and maintenance. Apply through a migration.
-- If migrations use the same role, the migration engine must override these (conn-idle-timeout.md).
ALTER ROLE app_user SET statement_timeout = '30s';  -- kill queries running longer than 30s
ALTER ROLE app_user SET lock_timeout = '10s';  -- fail fast if waiting for lock > 10s
ALTER ROLE app_user SET idle_in_transaction_session_timeout = '60s';  -- kill idle transactions

-- Reload (applies work_mem and maintenance_work_mem; role settings apply to new sessions):
SELECT pg_reload_conf();

-- Verify, connected as app_user:
SHOW statement_timeout;
SHOW lock_timeout;
```

Reference: [Connection settings](https://www.postgresql.org/docs/current/runtime-config-connection.html)
