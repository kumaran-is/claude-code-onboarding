# Event-Driven Agent Invocations (Cloud Run)

For event-driven workloads, add custom endpoints to `fast_api_app.py`. The ADK `get_fast_api_app()` returns a standard FastAPI app — add routes to it.

**General pattern:** decode the trigger payload → run agent with an ephemeral session → return the correct response format.

> Event-driven invocations are **Cloud Run only**. Agent Engine does not support batch or event-driven processing.

## Setup (shared across all endpoints)

```python
# fast_api_app.py
import asyncio, base64, json, os, uuid
import structlog
from fastapi import FastAPI, Request, HTTPException
from google.adk.agents import RunConfig
from google.adk.cli.fast_api import get_fast_api_app
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types
from my_agent.agent import root_agent  # ADK convention: agent.py defines root_agent
from my_agent.event_claims import event_claims  # durable claim store, see "Event idempotency" below
from my_agent.logging import log_exception  # python-observability.md §2

APP_NAME = "my_agent"

# Separate session service for triggers — ephemeral sessions per invocation.
_trigger_session_service = InMemorySessionService()
_trigger_runner = Runner(
    agent=root_agent, app_name=APP_NAME, session_service=_trigger_session_service,
)

app: FastAPI = get_fast_api_app(  # `web` has no default
    agents_dir=os.environ["AGENTS_DIR"], session_service_uri=os.environ["SESSION_SERVICE_URI"], web=False,
)

logger = structlog.get_logger(__name__)
TRIGGER_TIMEOUT_S = 60.0   # keep below ack_deadline_seconds (90) and the BQ timeout
TRIGGER_MAX_LLM_CALLS = 20


async def _run_agent(message_text: str, user_id: str = "trigger") -> list:
    """Run agent with an ephemeral session, bounded by a deadline and an LLM-call cap."""
    session = await _trigger_session_service.create_session(
        app_name=APP_NAME, user_id=user_id, session_id=str(uuid.uuid4())
    )
    events = []
    async with asyncio.timeout(TRIGGER_TIMEOUT_S):
        async for event in _trigger_runner.run_async(
            user_id=user_id, session_id=session.id,
            new_message=types.Content(role="user", parts=[types.Part(text=message_text)]),
            run_config=RunConfig(max_llm_calls=TRIGGER_MAX_LLM_CALLS),
        ):
            events.append(event)
    return events


async def _run_once(event_id: str, message_text: str, user_id: str) -> None:
    """A redelivered finished event is a no-op; a concurrent delivery gets 409 and is retried later."""
    if not event_id:
        raise HTTPException(status_code=400, detail={"error_code": "EVENT_ID_MISSING"})
    state = await event_claims.claim(event_id)  # "claimed" | "busy" | "done"
    if state == "done":
        return
    if state == "busy":
        raise HTTPException(status_code=409, detail={"error_code": "EVENT_IN_PROGRESS"})
    try:
        await _run_agent(message_text, user_id=user_id)
    except BaseException:
        await event_claims.release(event_id)  # let the redelivery run it
        raise
    await event_claims.complete(event_id)
```

### Event idempotency

`event_claims` must be shared by all instances (an in-process set does not dedupe across Cloud Run). On PostgreSQL, `claim` is one atomic statement; a row returned means `"claimed"`, otherwise read `done_at` to answer `"done"` or `"busy"`. `complete` sets `done_at`; `release` deletes the unfinished row.

```sql
INSERT INTO processed_events (event_id, claimed_at) VALUES ($1, now())
ON CONFLICT (event_id) DO UPDATE SET claimed_at = now()
  WHERE processed_events.done_at IS NULL AND processed_events.claimed_at < now() - interval '90 seconds'
RETURNING event_id;
```

A crash between a tool's effect and `complete` still redelivers, so every side-effecting tool also passes the event id downstream as its idempotency key.

> **Production hardening:** Add an `asyncio.Semaphore` to cap concurrent invocations. Model retries are configured once in the client (`HttpRetryOptions`, `gemini-api-dev` skill) — do not stack another retry loop on top of the broker's redelivery.
>
> **Event payloads are untrusted input** (anyone who can publish to the topic or write to the bucket controls them): the agent behind a trigger gets only the tools that event type needs, and side effects are keyed on the event id (`messageId` / `ce-id`) so a redelivery is a no-op. Errors are logged with `log_exception` (type + ids, never `str(e)` — `deployment-ci-cd/reference/python-observability.md` §2) and never returned in the response body.

---

## Pub/Sub Push

Pub/Sub push delivers `{"message": {"data": "<base64>", "attributes": {...}}, "subscription": "..."}`. Return 200 to ack, non-200 to nack and trigger retry.

```python
@app.post(f"/apps/{APP_NAME}/trigger/pubsub")
async def trigger_pubsub(request: Request):
    body = await request.json()
    msg = body.get("message", {})
    raw = msg.get("data", "")
    text = base64.b64decode(raw).decode("utf-8") if raw else json.dumps(msg.get("attributes", {}))

    message_id = msg.get("messageId", "")
    try:
        await _run_once(message_id, text, user_id=body.get("subscription", "pubsub"))
    except HTTPException:
        raise
    except Exception as exc:
        log_exception(logger, "pubsub_trigger_failed", exc, message_id=message_id)
        # non-2xx on purpose: Pub/Sub redelivers; configure a dead-letter topic for poison messages
        raise HTTPException(status_code=500, detail={"error_code": "AGENT_RUN_FAILED"}) from None
    return {"status": "ok"}
```

**Terraform — Pub/Sub push subscription:**

```hcl
resource "google_pubsub_subscription" "trigger" {
  topic = google_pubsub_topic.my_topic.id
  push_config {
    push_endpoint = "${google_cloud_run_v2_service.app.uri}/apps/my_agent/trigger/pubsub"
    oidc_token {
      service_account_email = google_service_account.app_sa.email
      audience              = google_cloud_run_v2_service.app.uri
    }
  }
  ack_deadline_seconds = 90   # above TRIGGER_TIMEOUT_S, or a slow run is redelivered while it still runs
  retry_policy {
    minimum_backoff = "10s"
    maximum_backoff = "60s"
  }
}

# Allow Pub/Sub service agent to generate OIDC tokens
resource "google_service_account_iam_member" "pubsub_token_creator" {
  service_account_id = google_service_account.app_sa.name
  role               = "roles/iam.serviceAccountTokenCreator"
  member             = "serviceAccount:service-${data.google_project.project.number}@gcp-sa-pubsub.iam.gserviceaccount.com"
}
```

---

## Eventarc

Binary mode (default): `ce-*` headers + Pub/Sub message body. Structured mode: full JSON with `data` key.

```python
@app.post(f"/apps/{APP_NAME}/trigger/eventarc")
async def trigger_eventarc(request: Request):
    body = await request.json()
    if "message" in body and body["message"].get("data"):
        text = base64.b64decode(body["message"]["data"]).decode("utf-8")
    elif "data" in body:
        text = json.dumps(body["data"])
    else:
        text = json.dumps(body)

    source = body.get("source") or request.headers.get("ce-source", "eventarc")
    event_id = request.headers.get("ce-id") or body.get("id") or body.get("message", {}).get("messageId", "")
    try:
        await _run_once(event_id, text, user_id=source)
    except HTTPException:
        raise
    except Exception as exc:
        log_exception(logger, "eventarc_trigger_failed", exc, event_id=event_id)
        raise HTTPException(status_code=500, detail={"error_code": "AGENT_RUN_FAILED"}) from None
    return {"status": "ok"}
```

**Terraform — Eventarc trigger (Cloud Storage):**

```hcl
resource "google_eventarc_trigger" "storage_trigger" {
  name     = "${var.project_name}-storage-trigger"
  location = var.region
  project  = var.dev_project_id

  matching_criteria {
    attribute = "type"
    value     = "google.cloud.storage.object.v1.finalized"
  }
  matching_criteria {
    attribute = "bucket"
    value     = google_storage_bucket.uploads.name
  }

  destination {
    cloud_run_service {
      service = google_cloud_run_v2_service.app.name
      region  = var.region
      path    = "/apps/my_agent/trigger/eventarc"
    }
  }

  service_account = google_service_account.app_sa.email
}
```

---

## BigQuery Remote Function

BQ sends `{"calls": [["row1"], ...], "caller": "..."}`, expects `{"replies": ["...", ...]}` in the same row order. BQ **cannot use URL paths** — register at `POST /`.

```python
@app.post("/")
async def trigger_bq(request: Request):
    body = await request.json()
    calls: list = body.get("calls", [])
    user_id = body.get("caller") or body.get("sessionUser") or "bq"

    async def _process_row(row_args: list) -> str:
        text = row_args[0] if (len(row_args) == 1 and isinstance(row_args[0], str)) \
               else json.dumps(row_args)
        try:
            events = await _run_agent(text, user_id=user_id)
            return json.dumps([e.model_dump(mode="json") for e in events])
        except Exception as exc:
            log_exception(logger, "bq_row_failed", exc)
            return json.dumps({"ok": False, "error_code": "AGENT_RUN_FAILED"})  # typed, row order kept

    replies = await asyncio.gather(*[_process_row(row) for row in calls])
    return {"replies": list(replies)}
```

**Terraform — BigQuery remote function:**

```hcl
resource "google_bigquery_routine" "my_fn" {
  routine_type    = "SCALAR_FUNCTION"
  language        = "SQL"
  definition_body = ""
  arguments {
    name          = "message"
    argument_kind = "FIXED_TYPE"
    data_type     = jsonencode({ typeKind = "STRING" })
  }
  return_type = jsonencode({ typeKind = "STRING" })
  remote_function_options {
    endpoint   = google_cloud_run_v2_service.app.uri  # root URL only — BQ cannot use paths
    connection = google_bigquery_connection.my_conn.name
  }
}
```
