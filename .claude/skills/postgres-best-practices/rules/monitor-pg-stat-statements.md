---
title: Enable pg_stat_statements for Query Analysis
impact: LOW-MEDIUM
impactDescription: Identify top resource-consuming queries
tags: pg-stat-statements, monitoring, statistics, performance
---

## Enable pg_stat_statements for Query Analysis

pg_stat_statements tracks execution statistics for all queries, helping identify slow and frequent queries.

**Incorrect (no visibility into query patterns):**

```sql
-- Database is slow, but which queries are the problem?
-- No way to know without pg_stat_statements
```

**Correct (enable and query pg_stat_statements):**

```sql
-- Enable the extension
create extension if not exists pg_stat_statements;

-- Find slowest queries by total time
select
  calls,
  round(total_exec_time::numeric, 2) as total_time_ms,
  round(mean_exec_time::numeric, 2) as mean_time_ms,
  query
from pg_stat_statements
order by total_exec_time desc
limit 10;

-- Find most frequent queries
select calls, query
from pg_stat_statements
order by calls desc
limit 10;

-- Reset statistics after optimization
select pg_stat_statements_reset();
```

Key metrics to monitor:

```sql
-- Queries with high mean time (candidates for optimization)
select query, mean_exec_time, calls
from pg_stat_statements
where mean_exec_time > 100  -- > 100ms average
order by mean_exec_time desc;
```

A self-managed or local server must also preload the library (`shared_preload_libraries`).

### Connections, waits, locks and pool signals

```sql
select usename, state, wait_event_type, count(*) from pg_stat_activity group by 1, 2, 3 order by 4 desc;

select pid, pg_blocking_pids(pid) as blocked_by, wait_event_type, state
from pg_stat_activity where cardinality(pg_blocking_pids(pid)) > 0;
```

`query` text can hold values: do not copy it into logs or reports. Track connections in use, idle and
waiting, acquisition latency, pool timeouts and statement and lock timeout counts through the project's
existing telemetry. With PgBouncer, read `SHOW POOLS` (`cl_waiting`, `sv_active`, `sv_idle`, `maxwait`),
`SHOW CLIENTS`, `SHOW SERVERS` and `SHOW STATS`.

Reference: [pg_stat_statements](https://www.postgresql.org/docs/current/pgstatstatements.html),
[PgBouncer usage](https://www.pgbouncer.org/usage.html)
