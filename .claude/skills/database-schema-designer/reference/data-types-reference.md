# Data Types Reference

Choose PostgreSQL data types that enforce correctness and communicate intent. The forbidden list in `../SKILL.md`
applies: no `timestamp` without time zone, `timetz`, `char(n)`, `varchar(n)`, `money`, `serial` or float money.

---

## String Types

Use `text` for every string. Express a real length or format rule as a named `CHECK` constraint, which can be changed
without rewriting the column.

```sql
email        text NOT NULL CONSTRAINT users_email_len CHECK (char_length(email) <= 254),
country_code text NOT NULL CONSTRAINT users_country_len CHECK (char_length(country_code) = 2),
bio          text
```

### Common Length Rules

| Field | CHECK on `char_length` |
|-------|------------------------|
| Email | <= 254 |
| Username | between 3 and 50 |
| First/Last name | <= 100 |
| URL | <= 2048 |
| Country code | = 2 |
| Currency code | = 3 |

---

## Numeric Types

| Type | Range | Use Case |
|------|-------|----------|
| smallint | -32K to 32K | Small counts, codes |
| integer | -2.1B to 2.1B | Counts, standard integers |
| bigint | Very large | Identity keys, big counters |
| numeric(p,s) | Exact precision | Money, financial calculations |
| real / double precision | Approximate | Scientific data |

```sql
-- ALWAYS use numeric for money
price numeric(10, 2)  -- Up to 99,999,999.99

-- NEVER use a float for money
price double precision  -- Rounding errors!
```

### Numeric Guidelines

| Data | Type | Example |
|------|------|---------|
| Money/currency | numeric(10,2) | `price numeric(10,2)` |
| Percentage | numeric(5,2) | `discount numeric(5,2)` |
| Latitude/Longitude | numeric(9,6) | `lat numeric(9,6)` |
| Generated ID | bigint identity | `id bigint GENERATED ALWAYS AS IDENTITY` |
| Boolean flag | boolean | `is_active boolean` |
| Quantity | integer | `quantity integer` |

---

## Date/Time Types

```sql
date          -- 2025-10-31 (calendar date)
timestamptz   -- an instant; stored as UTC, shown in the session time zone
interval      -- a duration
```

```sql
created_at timestamptz NOT NULL DEFAULT now(),
updated_at timestamptz NOT NULL DEFAULT now()  -- set by the application or a trigger
```

| Scenario | Type | Reason |
|----------|------|--------|
| Record creation time | timestamptz | Unambiguous instant |
| User's birthday | date | No time component |
| Scheduled event | timestamptz (+ zone name as text if the local time matters) | Survives DST |
| Duration | interval | Date arithmetic |

---

## Boolean Types

```sql
is_active boolean NOT NULL DEFAULT true
```

---

## JSON Types

```sql
metadata jsonb NOT NULL DEFAULT '{}'::jsonb
```

### When to Use JSON

| Use JSON | Avoid JSON |
|----------|------------|
| Flexible attributes | Core business data |
| User preferences | Frequently queried fields |
| API response caching | Fields needing constraints |
| Schema-less metadata | Relational data |

**Rule:** Use `jsonb` for truly flexible data. If you query a JSON field frequently, extract it to a proper column.

---

## Common Anti-Patterns

| Anti-Pattern | Problem | Fix |
|--------------|---------|-----|
| `varchar(255)` everywhere | Arbitrary limit, hides intent | `text` + `CHECK` where a rule exists |
| Float for money | Rounding errors | `numeric(10,2)` |
| Storing dates as strings | Cannot compare/sort properly | `date`, `timestamptz` |
| Integer for boolean | Unclear intent | `boolean` |
| Storing IP as text | No validation, slow comparison | `inet` |
