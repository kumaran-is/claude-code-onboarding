---
title: Use Prepared Statements Correctly with Pooling
impact: HIGH
impactDescription: Avoid prepared statement conflicts in pooled environments
tags: prepared-statements, connection-pooling, transaction-mode
---

## Use Prepared Statements Correctly with Pooling

A prepared statement belongs to one server connection, which a transaction-mode pooler changes between
transactions.

- **SQL `PREPARE` / `EXECUTE` / `DEALLOCATE`** do not work in transaction mode.
- **Protocol-level statements** (what drivers send) work on PgBouncer 1.21+ when
  `max_prepared_statements` is above 0 (default 200 since 1.24). Cloud SQL Managed Connection Pooling
  defaults it to 0, and asyncpg needs it above 0 there.
- Otherwise disable the driver's statement caches, or use session mode (JDBC: `prepareThreshold=0`).

1.21 is where the feature appeared, not a safe version to run: deploy the current patched release and read
the changelog for security fixes. Check the setting, and test the driver against that pooler.

SQLAlchemy + asyncpg behind a transaction-mode pooler (options accepted by the dialect on SQLAlchemy 2.1; not tested against a live pooler):

```python
# disable the statement caches
create_async_engine("postgresql+asyncpg://.../db?prepared_statement_cache_size=0",
                    connect_args={"statement_cache_size": 0})
# or: unique statement names + NullPool, and have the pooler run DISCARD on return (SQLAlchemy dialect docs)
create_async_engine(url, poolclass=NullPool,
                    connect_args={"prepared_statement_name_func": lambda: f"__asyncpg_{uuid4()}__"})
```

`pool_pre_ping=True` is safe with such a pooler on current SQLAlchemy 2.x (the ping runs inside an explicit transaction).

Reference: [PgBouncer config](https://www.pgbouncer.org/config.html),
[SQLAlchemy asyncpg dialect](https://docs.sqlalchemy.org/en/21/dialects/postgresql.html)
