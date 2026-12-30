---
title: Configure Idle Connection Timeouts
impact: HIGH
impactDescription: Release locks and slots held by abandoned transactions
tags: connections, timeout, idle, resource-management
---

## Configure Idle Connection Timeouts

A session idle inside a transaction holds locks and stops vacuum from cleaning up. Time it out.

**Incorrect (connections held indefinitely):**

```sql
-- No timeout configured
show idle_in_transaction_session_timeout;  -- 0 (disabled)

-- Shows transactions idle for hours, holding locks
select pid, state, state_change, query
from pg_stat_activity
where state = 'idle in transaction';
```

**Correct (bounded, on the application role):**

```sql
ALTER ROLE app_user SET idle_in_transaction_session_timeout = '60s';
```

Set it on the application role, never server-wide, where it would also hit migrations and maintenance.
This protects migrations only if they use another role; with a shared role, the migration engine must
override `statement_timeout` and this timeout itself (a cancelled `CREATE INDEX CONCURRENTLY` leaves an
invalid index).
Leave `idle_session_timeout` off for pooled applications: an idle pooled connection is expected, and a
server-side kill only forces reconnects. Behind PgBouncer the pooler's own settings are
`idle_transaction_timeout`, `server_idle_timeout` and `server_lifetime`.

Reference: [Connection Timeouts](https://www.postgresql.org/docs/current/runtime-config-client.html#GUC-IDLE-IN-TRANSACTION-SESSION-TIMEOUT)
