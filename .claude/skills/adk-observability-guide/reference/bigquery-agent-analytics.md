# BigQuery Agent Analytics Plugin

> **Opt-in (Tier 3).** Enable with `--bq-analytics` at scaffold time, or add manually to `app/agent.py`.

An optional plugin that logs structured agent events directly to BigQuery via the Storage Write API.

## Enabling

| Method | How |
|--------|-----|
| **At scaffold time** | `uvx agent-starter-pack==0.41.3 create . --bq-analytics` |
| **Post-scaffold** | Add the plugin manually to `app/agent.py` (see ADK docs link below) |

Infrastructure (BigQuery dataset, GCS offloading) is provisioned automatically by Terraform when enabled at scaffold time.

## Content is logged by default

Rows include LLM prompts and responses unless you change it. The OTel/ADK capture variables do not apply to this plugin.

```python
from google.adk.plugins.bigquery_agent_analytics_plugin import BigQueryLoggerConfig

config = BigQueryLoggerConfig(
    content_formatter=lambda content, event_type: "[REDACTED]",  # or a real redactor
    log_multi_modal_content=False,
)
# pass config=config to BigQueryAgentAnalyticsPlugin; also set event_denylist for events you never need
```

Set a table retention period and decide who can read the dataset before the first deploy.

## Key Features

- **Auto-schema upgrade** — new fields added without migration
- **GCS offloading** — multimodal content (images, audio) stored in GCS, not in BigQuery rows
- **OpenTelemetry span context** — distributed tracing linked to structured events
- **SQL-queryable event log** — every agent interaction queryable via standard SQL

## Tool Provenance Tracking

Every tool call is tagged with its origin:

| Provenance | Meaning |
|------------|---------|
| `LOCAL` | Tool defined in the agent's own codebase |
| `MCP` | Tool sourced from an MCP server |
| `SUB_AGENT` | Tool call delegated to a sub-agent |
| `A2A` | Tool call via Agent-to-Agent protocol |
| `TRANSFER_AGENT` | Control transferred to another agent |

## Use Cases

- Conversational analytics — session flows, user interaction patterns
- LLM-as-judge evals — structured data for evaluation pipelines
- Custom dashboards — Looker Studio integration over BigQuery
- Tool usage analysis — which tools are called, how often, from what provenance

For full schema, SQL query examples, and Looker Studio setup, fetch:
`https://google.github.io/adk-docs/integrations/bigquery-agent-analytics/index.md`
