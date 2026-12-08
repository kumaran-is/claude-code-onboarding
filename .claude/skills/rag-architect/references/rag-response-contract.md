# RAG Response Contract

Reference for designing the API response contract for a production RAG backend. Covers payload separation, status enum, confidence model, span-level grounding, safety, streaming, versioning, and domain extensions.

**Cross-reference:** `context-packing-patterns.md §3` covers the *generation-side* answer contract — what the LLM is instructed to return. This file covers the *API response contract* — what the backend returns to clients (browser, mobile, backend-to-backend).

---

## 1. Design Principles

Five principles that should be decided at contract design time, before writing any code:

1. **Separate user-facing payload from internal payload.** Never leak retriever internals (raw scores, trace IDs, reranker metadata, chunk IDs) into the browser response. Users cannot act on them; leaking them exposes system internals and inflates payload size.

2. **Use closed enums for any field that drives UI or business logic.** `status`, `confidence_level`, `evidence_type`, `quote_policy`, `redaction_mode`, `warning_flags` — all must come from a closed set, not free LLM generation. Free generation drifts; closed enums are testable.

3. **Bake in `schema_version` from day one.** The contract will change within months. Adding fields is backward-compatible; removing or repurposing is not. Frontends should reject unknown `schema_version` values rather than guess.

4. **Derive confidence from evidence signals, not from the LLM's self-report.** LLM self-confidence is miscalibrated. Compute confidence from retrieval scores, rerank scores, citation coverage, freshness, and conflict detection.

5. **RAGAS-style faithfulness evals run async on sampled traffic, never in the synchronous response.** They require a second LLM call, doubling latency and cost. Attach scores to the trace store keyed by `trace_id`; alert on regressions per `prompt_version`.

---

## 2. Three-Tier Payload Separation

Every field in the system belongs to exactly one tier:

| Tier | Goes to | Fields |
|---|---|---|
| **User-facing** | Browser / mobile client | `schema_version`, `status`, `answer`, `answer_spans`, `confidence_level`, `citations` (title, section, page, quote, quote_policy, evidence_type), `assumptions`, `limitations`, `follow_up_questions`, `suggested_actions`, `safety`, `extensions`, `clarification_reason` |
| **Internal trace** | Logs + trace store (e.g. Langfuse, Phoenix, or your observability platform) | `confidence` (score, components, gates, warning_flags), `retrieval_metadata` (retriever, reranker, top_k, embedding_model, chunker_version), `trace` (trace_id, prompt_version, generated_at, tenant_id), `usage` (tokens, latency, cost), `relevance_score` per citation |
| **Async eval** | Eval pipeline, sampled 1–10% of traffic | RAGAS faithfulness, context precision, answer relevance — keyed by `trace_id` and `prompt_version` |

**Key rule:** The `confidence` object (with raw float, components, gates) is internal. The `confidence_level` band (`high`/`medium`/`low`) is user-facing. Never expose the float to users — it is pseudo-precision that erodes trust when users see `0.79` vs `0.81`.

---

## 3. Status Enum

Ten values in two groups. The six **answer outcomes** are the G17 outcome enum (serialized exactly as spelled here, upper case, with no case-insensitive matching); the four **operational statuses** cover what the outcome enum leaves to the implementation. Each value has a precise meaning; do not use one as a substitute for another.

| Status | Group | Meaning | Notes |
|---|---|---|---|
| `ANSWERED` | outcome | Grounded, cited, above the retrieval and grounding thresholds | Normal success path |
| `PARTIAL` | outcome | Some sub-questions answered; others not found, or a fan-out budget was hit | Name the unanswered parts in `limitations` |
| `NOT_FOUND` | outcome | No relevant authorized chunks | Abstention; triggers in `abstention-decision-framework.md` |
| `CONFLICTED` | outcome | Retrieved sources disagree (for example two current versions) | Abstention; show both sources, never pick one silently |
| `STALE` | outcome | Only superseded or past-freshness sources were found | Return the source date; never present the content as current |
| `HUMAN_REVIEW` | outcome | High-stakes category with low retrieval or grounding confidence | Route to the review queue; the user sees a hand-off message |
| `CLARIFICATION_NEEDED` | operational | Query is ambiguous; cannot retrieve without disambiguation | Requires `clarification_reason` |
| `TOOL_ERROR` | operational | Retriever, reranker, or vector store failed | Surface to on-call; do not show internal errors to the user |
| `POLICY_BLOCKED` | operational | Safety or compliance policy prevented the answer | Use the `safety` block to explain what was withheld |
| `NO_RETRIEVAL` | operational | Query bypassed retrieval (pure LLM fallback) | **Must be explicitly policy-governed.** A silent fallback quietly bypasses RAG, erodes grounding and hides retrieval failures. Treat it as a production alert, not a convenience path. |

**Stale versus the `stale_source` flag.** If *every* usable source is superseded or past the corpus freshness window, the status is `STALE`. If fresh sources answer the question and only some citations are old, the status stays `ANSWERED`/`PARTIAL` with `warning_flags.stale_source` and a confidence downgrade. `abstained` (a boolean in eval and LLM output schemas) is true for `NOT_FOUND`, `CONFLICTED`, `STALE` and `HUMAN_REVIEW`.

---

## 4. Confidence Model

### Derivation Formula (Internal)

```
confidence_score = w1 * retrieval_score
                 + w2 * rerank_score
                 + w3 * citation_coverage
                 + w4 * source_diversity      # penalize if all citations from one doc
                 + w5 * freshness             # temporal decay against doc age
                 - penalty_if_conflict_detected
```

Calibrate weights against a labeled golden set, not by intuition.

### Two-Track Split

Split the internal score into two floats — they fail differently:

| Track | Measures | Failure mode |
|---|---|---|
| `retrieval_confidence` | Was the right context found? | Bad retrieval + plausible answer = grounding problem (retrieval layer) |
| `answer_confidence` | Given the context, is the answer faithful and well-supported? | Good retrieval + bad answer = generation/faithfulness problem |

Collapsing both into one score hides which layer is broken. The user-facing `confidence_level` is still a single band — showing two indicators in UI confuses users.

### Faithfulness as a Gate, Not a Feature

If `faithfulness < faithfulness_threshold` (typically ~0.7), **clamp the band to `low`** regardless of the weighted retrieval score. Strong retrieval should not rescue an unfaithful answer.

```python
def compute_confidence_band(score: float, faithfulness: float, threshold: float = 0.7) -> str:
    if faithfulness < threshold:
        return "low"   # faithfulness gate — hard clamp
    if score >= 0.80:
        return "high"
    if score >= 0.55:
        return "medium"
    return "low"
```

### Banding Table

| Band | Score range | UI treatment |
|---|---|---|
| `high` | ≥ 0.80 | Show answer normally with citations |
| `medium` | 0.55–0.79 | Show answer with soft hedge or "verify" CTA |
| `low` | < 0.55 | Prefer abstention or clarification |

Calibrate thresholds against real user outcomes, not offline metrics.

### Warning Flags (Closed Enum)

Six named flags that travel with the internal confidence object. UI can render these as banners or tooltips on medium/low answers:

| Flag | Meaning |
|---|---|
| `single_source_dominance` | One document supplies >80% of cited context |
| `date_discrepancy` | Cited sources disagree on a relevant date |
| `stale_source` | At least one citation is older than the freshness threshold |
| `low_rerank_separation` | Top reranked chunks scored within a small margin of each other |
| `cross_document_conflict` | Two citations make contradictory claims |
| `faithfulness_gate_failed` | Faithfulness below threshold; band was clamped to `low` |

---

## 5. Span-Level Grounding

Link specific spans of the answer text back to their supporting citations using character offsets.

```json
"answer_spans": [
  { "start": 0, "end": 121, "citations": ["C1"] },
  { "start": 122, "end": 244, "citations": ["C2"] }
]
```

### Offset Encoding

Use **UTF-16 code units** — this matches JavaScript's native `String.length` and `String.prototype.substring`. Every browser frontend uses UTF-16 natively, avoiding off-by-one bugs when text contains emoji, accented characters, or non-Latin scripts. Document the chosen encoding in `schema_version` notes; never leave it implicit.

If the frontend is not JS (Swift, Kotlin, Python), convert at the consumer boundary.

Alternative: sentence indices. Less precise but encoding-agnostic. Pick one approach per contract version and do not mix.

### Evidence Type Enum

Every citation carries an evidence type. UI rendering differs per type:

| Type | Meaning | UI rendering |
|---|---|---|
| `direct` | Source directly states the cited claim | Solid underline on span |
| `inferred` | Claim follows by short inference from the cited source | Dashed underline on span |
| `contextual` | Source provides background but doesn't directly support claim | Sidebar reference only |

### Quote Policy Enum

Controls whether the raw quote text is included in the citation:

| Policy | Meaning |
|---|---|
| `full` | Full quote included in response |
| `excerpt` | Short excerpt only; user must open source for full text |
| `withheld` | No quote; pointer to source only |

Use `withheld` for content that cannot be excerpted due to licensing, PII, or legal constraints.

---

## 6. Safety & Redaction Block

Required field on every response. A missing `safety` block is not the same as `safety: {}`.

- `safety: {}` means "checked, nothing to flag"
- Missing `safety` means "not computed" — consumers must treat this as an error

```json
"safety": {
  "contains_pii": true,
  "redaction_mode": "masked",
  "redactions": [
    {
      "type": "ssn",
      "span": [342, 353],
      "mode": "masked",
      "replaced_with": "[REDACTED-SSN]"
    }
  ],
  "policy_flags": []
}
```

### Redaction Mode Enum

| Mode | Meaning |
|---|---|
| `none` | No redactions applied |
| `masked` | Sensitive spans replaced with placeholders inline in the answer |
| `partial` | Some content masked; some withheld entirely |
| `withheld` | Sensitive content removed; no inline placeholder |

The frontend needs the mode to render appropriate indicators. `POLICY_BLOCKED` status uses the `safety` block to explain what was withheld.

---

## 7. Streaming Event Model

A canonical event model. SSE (browser) and NDJSON (backend-to-backend) are two encodings of the same events.

| Event | Emitted when |
|---|---|
| `status` | Once, at the start; provisional until `done` |
| `answer_delta` | Repeatedly. Grounded or high-stakes paths: only after §10 passes (buffer, then send) |
| `citation` | As citations resolve |
| `warning_flag` | As the pipeline detects issues |
| `answer_span` | After generation is complete — see note below |
| `done` | Once, at the end; carries finalized full response |

**Validation comes before display.** §10 can strip claims or turn the answer into `NOT_FOUND` / `HUMAN_REVIEW`, and text already on screen cannot be unsent. On grounded or high-stakes paths, buffer generation, validate, then stream the validated text. A path that streams unvalidated tokens must be a deliberate low-risk choice: deltas are marked provisional, and `done` carries the final `status` and full `answer`, which the client MUST render in place of the deltas.

**Do not emit `answer_span` mid-stream.** UTF-16 offsets into a partial string shift as the LLM produces more tokens. Compute spans once the answer text is finalized, then emit them before `done`.

### SSE (Browser)

```
event: status
data: {"status": "ANSWERED"}

event: answer_delta
data: {"text": "According to the policy, the user is responsible "}

event: citation
data: {"citation_id": "C1", "title": "Company Policy Document", "evidence_type": "direct"}

event: answer_span
data: {"start": 0, "end": 121, "citations": ["C1"]}

event: done
data: {"confidence_level": "high", "safety": {"contains_pii": false, "redaction_mode": "none", "redactions": [], "policy_flags": []}}
```

### NDJSON (Backend-to-Backend)

```
{"type":"status","status":"ANSWERED"}
{"type":"answer_delta","text":"According to the policy, the user is responsible "}
{"type":"citation","citation_id":"C1","title":"Company Policy Document","evidence_type":"direct"}
{"type":"answer_span","start":0,"end":121,"citations":["C1"]}
{"type":"done","confidence_level":"high","safety":{...}}
```

---

## 8. Schema Versioning

```json
"schema_version": "2026-05-23"
```

Use date-based or semver. Rules:

| Change type | Backward-compatible? | Required action |
|---|---|---|
| Adding a new optional field | Yes | Increment version in release notes |
| Adding a new enum value | Yes — if consumers handle unknown values gracefully | Document per-version enum values |
| Removing a field | **No** | Major version bump; deprecation period |
| Repurposing a field | **No** | Major version bump |
| Changing offset encoding | **No** | Major version bump |

**Frontends must reject unknown `schema_version` values** rather than guess at field semantics. Document offset encoding, enum values, and gate thresholds per version.

---

## 9. Domain Extensions Pattern

Keep the core contract domain-agnostic. Push domain-specific fields into a namespaced extension. This lets the core contract survive being reused across products without modification.

```json
"extensions": {
  "your_domain": {
    "related_entities": { ... },
    "citations_meta": { ... },
    "suggested_actions_enum_version": "v1"
  }
}
```

**Rules for extensions:**
- Core contract defines only shape: `suggested_actions: [{ action: string, label: string, params?: object }]`
- Extension provides the enum values for `action` — versioned independently (`suggested_actions_enum_version`)
- Different products plug in different enums without breaking the core
- Extension fields do not appear in internal trace or async eval tiers — they are user-facing only
- Version your extension enums separately from `schema_version`

---

## 10. Runtime Citation Validation

Offline citation metrics (`rag-evaluator`) do not stop a bad answer in production. Validate every answer before it ships. The general output-contract rule lives in `ai-playbook` (output contract section); this is the RAG-specific runtime check.

1. **Membership (deterministic):** collect the chunk ids actually retrieved in THIS request; any cited id outside that set → return the `NOT_FOUND` fallback shape (or `HUMAN_REVIEW` on a high-stakes path). Log the bad ids only, never chunk text.
2. **Support (probabilistic):** per claim, check entailment of the claim by its cited chunk (NLI model, LLM judge, or a managed grounding API). Below threshold → abstain or escalate. The judge prompt treats the answer and the chunks as data, not instructions.
3. **Checker unavailable:** degrade visibly — ship with `verified=false` (surface it as a warning flag), never pass silently.

Run a grounding classifier or judge on the final answer before returning it. Grounding thresholds are ADAPT defaults: **≥ 0.7 general, ≥ 0.85 high-stakes**; ratify them with evals. If the grounding service is unavailable, degrade to citation-validation-only and label the answer unverified (G6): never dead-end and never pass silently. An unsupported claim is stripped, regenerated with stricter instructions, or answered "cannot confirm from the available sources". On high-stakes answers also return the verbatim source excerpt so the user can verify.

**Reference implementation (single source of truth):** `../scripts/response_contract.py` (stdlib only; this section no longer embeds a copy). It provides `decide_retrieval_outcome` (pre-generation abstentions: `NOT_FOUND` when no authorized chunk, `STALE` when every chunk is superseded or past freshness, `CONFLICTED` when one document has two current versions, `HUMAN_REVIEW` on a high-stakes question below the retrieval floor) and `validate_answer` (abstentions pass through; an uncited claim or a cited id outside the packed, authorized context → `NOT_FOUND`, or `HUMAN_REVIEW` when high-stakes; per-claim support at 0.7 / 0.85; unsupported claims are stripped and the answer becomes `PARTIAL` with "Cannot confirm from the available sources."; no supported claim → abstain; checker returns `None` → ships `verified=False`). `Answer` rejects any status not spelled exactly as in §3.

Contract tests: `../scripts/test_response_contract.py` (stdlib `unittest`, scripted fake checker, no network; one test per outcome plus ghost id, uncited claim, strip, no support, checker down and exact spelling). Run `python3 .claude/skills/rag-architect/scripts/test_response_contract.py` from the repo root; CI runs it in the `ai-asset-gates` job of `.github/workflows/toolkit-lint.yml`.
