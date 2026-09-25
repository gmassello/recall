# Next features

Features that could be added to Recall. Sections 1–11 are ordered by impact; later
additions are appended rather than renumbering the rest. Each entry says what is
missing today, what to build, and how to prove it works. The short list of open
items from the original plan is still in §12 of
[`recall-DOCUMENTATION.md`](recall-DOCUMENTATION.md#12-roadmap--prioritized-tasks);
this file does not repeat it.

## 1. Retroactive repair of diagnoses

**Today.** Memory only flows forward. When `supersede(old, new)` replaces an
incident, every diagnosis that already relied on `old` stays as it was: the
`diagnoses` row is opaque JSONB, and there is no queryable link from a diagnosis to
the incidents it leaned on. An open ticket diagnosed from a root cause that later
turned out wrong is never revisited.

**Build.**
- `submit_diagnosis` gains a `cited_incident_ids` field: the incidents the model
  says the diagnosis rests on. Ids the agent never recalled are dropped, so an
  invented citation cannot become provenance.
- A `diagnosis_citation (ticket_id, incident_id, load_bearing)` table, written in
  the same transaction as `diagnoses.save()`. Incidents recalled but not cited are
  stored with `load_bearing = false`, so a change to background context does not
  invalidate a diagnosis that never depended on it. Superseding creates a new row,
  so an incident id already identifies one version of the knowledge.
- Inside the `supersede()` transaction, find the unresolved tickets whose diagnosis
  cited `old` as load-bearing:

  ```sql
  SELECT c.ticket_id
    FROM diagnosis_citation c
    JOIN tickets t ON t.id = c.ticket_id
   WHERE c.incident_id = %s AND c.load_bearing AND t.status <> 'resolved'
  ```

  and mark them `stale` in the same transaction.
- The queue and the incident view show a "the memory this diagnosis relied on was
  superseded" badge with a one-click re-diagnosis. Re-running the agent automatically
  is an option, but it spends model calls on every supersede.

**Proof.** A unit test where superseding an incident marks exactly the tickets that
cited it as load-bearing, and leaves alone the ones that only recalled it.

This closes the loop in the direction that is missing today: resolved tickets
already feed memory, and with this, memory corrects diagnoses already given.

## 2. Transactional resolve

**Today.** `postmortem.write_postmortem()` runs three independent writes, each on its
own pooled connection: `memory.store_incident()`, `memory.supersede()` and
`tickets.source.set_status(..., "resolved")`. If the second or third fails, memory
holds an incident whose ticket is still open, or a half-applied supersede. The
`409` guard in `api/incidents.py` is check-then-act, so two concurrent `resolve`
calls both pass it and write two incidents.

**Build.**
- A `db.transaction()` context manager that yields one connection.
- `write_postmortem()` runs the three writes inside it.
- The guard becomes the first statement of the transaction:
  `UPDATE tickets SET status = 'resolved' WHERE id = %s AND status <> 'resolved' RETURNING id`;
  zero rows means `409`.
- Retry the whole transaction on SQLSTATE `40001` (serialization failure), which
  CockroachDB has already rolled back. Never retry on `40003` or class `08`: the
  commit may have landed.

**Proof.** A unit test asserting the three writes share one connection and that a
failure in the last one leaves nothing committed.

## 3. Vector index scoped by service

**Today.** `incidents_embedding_idx` indexes `embedding` alone. With a `service`
filter the planner picks `incidents_service_idx` and the recall stops being a
vector search.

**Build.** A vector index with `service` as a prefix column:
`CREATE VECTOR INDEX ... ON incidents (service, embedding vector_cosine_ops)`.
Only prefix columns may appear in the `WHERE` of the recall query; any other
predicate (validity, quality) keeps being applied as today or moves to Python,
otherwise the index is silently skipped.

**Proof.** See §4.

## 4. Integration tests against a real CockroachDB

**Today.** The suite is pure unit tests with `db` mocked. `test_recall_sql.py`
checks the SQL string, but the claim that the recall uses the vector index is only
backed by a manual `EXPLAIN`.

**Build.** Tests marked `@pytest.mark.integration`, skipped unless a real
`DATABASE_URL` is set, that:
- run `EXPLAIN` on the recall query (with and without `service`) and assert the
  vector index appears in the plan;
- seed a few thousand rows so the planner behaves as it would in production.

**Proof.** The tests themselves; CI can run them against a throwaway cluster.

## 5. Bitemporal memory

**Today.** `valid_until` and `superseded_by` only say whether an incident is current.
`supersede()` sets `valid_until = now()`, which conflates two different facts: when
the knowledge stopped being true in the world, and when this system stopped
believing it. There is no way to ask what the system believed about a service on a
given date, or what the agent could have recalled when it diagnosed a ticket.

**Why not just `AS OF SYSTEM TIME`.** It needs no schema change, but it only reaches
back as far as the garbage-collection window (`gc.ttlseconds`, 4 hours by default).
CockroachDB's own docs say it is not meant for long-term history and that
versioning belongs in the schema.

**Build.**
- Two independent time axes on `incidents`:
  - `valid_from` / `valid_until`: when the knowledge is true in the world;
  - `asserted_at` / `retracted_at`: when this system believed it.
- `supersede()` sets `retracted_at` on the old row and leaves its `valid_until`
  alone unless the human says the old root cause was wrong from a given date.
- A computed `believed BOOL AS (retracted_at IS NULL) STORED` column, used as a
  prefix column of the vector index, so the top-K neighbours only come from
  knowledge currently believed (see §3).
- An optional `as_of` on recall and on `GET /memory` that reconstructs belief from
  those columns. `AS OF SYSTEM TIME` stays as a fast path inside the GC window.
- The incident view offers "replay the recall as of diagnosis time", using the
  timestamp already stored with the diagnosis.

**Proof.** An integration test asking the same question both ways: inside the GC
window, the bitemporal reconstruction and `AS OF SYSTEM TIME` return the same rows;
past it, `AS OF SYSTEM TIME` fails and the bitemporal query still answers.

## 6. Row-level TTL for expired knowledge

**Today.** `valid_until` hides expired or superseded incidents from recall, but
they stay in the table forever.

**Build.** A separate `purge_after` column driven by CockroachDB row-level TTL
(`ttl_expiration_expression`), set some time after `valid_until`. Keep it separate
from `valid_until` so an incident stops being recalled long before it is deleted,
and never set it on an incident another row still points to via `superseded_by`.

## 7. Playbook consolidation

**Today.** Supersede is manual and one-to-one. Three incidents with the same root
cause stay three separate memories.

**Build.** A consolidation job that clusters current incidents by embedding
distance and, past a threshold (e.g. three), asks the LLM to write one playbook
from them. The playbook is stored as a new incident with `source = "playbook"` and
a `derived_from` array of the source ids, which get superseded, not deleted. The
agent can then cite the playbook instead of a single past incident.

**Proof.** Unit test for the grouping; the agent test that a playbook is preferred
over its sources.

## 8. Memory evaluation against a baseline

**Today.** Nothing measures whether memory makes the diagnosis better.

**Build.** An `evaluate` script over the seed tickets that runs the agent twice,
with and without `search_memory`, and reports:
- `recall@k`: whether the expected past incident is among the top `k` recalled;
- citation accuracy: whether the diagnosis cites it;
- turns, latency, tokens and cost per ticket (see §12).

Report where memory does not help as plainly as where it does: tickets with no
precedent, new services, and the cost of recall on tickets the model would have
diagnosed just as well without it.

Output goes to a generated markdown file, so the numbers in the README are
measured, not written by hand.

## 9. Latency benchmark

**Build.** A script measuring p50 / p95 / p99 of the recall query and of a full
`handle`, locally and against CockroachDB Cloud, written to the same generated file
as §8.

## 10. Database credential in Secrets Manager

**Today.** `DATABASE_URL` is a `NoEcho` stack parameter that ends up as a plain
Lambda environment variable, readable through `get-function-configuration`.

**Build.** Store it in AWS Secrets Manager, grant the Lambda role
`secretsmanager:GetSecretValue` on that one ARN, and read it at startup in
`config.py`.

## 11. Structured logs

**Build.** JSON logs with request id, route, status, latency, agent turns and the
`via` of each read (`mcp` / `fallback`), never incident content. Makes the MCP
fallback rate visible in CloudWatch without reading responses.

## 12. Memory-first shortcut and cost per diagnosis

**Today.** Every `handle` runs the full agent loop, even when memory already holds
a current incident that is almost identical to the ticket. Nothing records how many
tokens or how much money a diagnosis cost.

**Build.**
- Before the loop, run the same recall `search_memory` would. If the best hit is
  current and its `distance` is below a calibrated threshold, answer from it: its
  `root_cause` and `resolution` become the `Diagnosis`, with one `EvidenceStep`
  whose `via` is the read path it came from and a `source: "memory-match"` marker
  on the response. No model call.
- Optionally, a middle band above the threshold where a single cheap call confirms
  or rejects the match instead of the full loop.
- The threshold lives in `config.py` next to the ranking weights, and is calibrated
  with a script over the seed tickets (distance of the right incident vs the best
  wrong one), not guessed.
- `Turn` in `providers/base.py` gains `tokens_in` / `tokens_out`, filled by each
  provider from what its SDK already returns (`usage` on Anthropic and Bedrock,
  `usage_metadata` on Gemini). `handle_events()` sums them and the response carries `tokens_in`, `tokens_out` and an estimated cost. It is stored
  with the diagnosis and shown in the incident view.

**Proof.** Unit tests for both branches: below the threshold no provider is called;
above it the loop runs as today. The evaluation in §8 reports how many seed tickets
take the shortcut and whether they were right.

**Risk.** A near-identical symptom with a different root cause gets a confident
wrong answer. The shortcut must only apply to current incidents, and the incident
view has to say plainly that the answer came from memory, not from the agent.

## 13. Asynchronous diagnosis driven by a changefeed

**Today.** The diagnosis runs inside the request of whoever opens the ticket. A new
ticket has no diagnosis until someone looks at it, and that person waits for the
whole loop.

**Build.**
- A CockroachDB changefeed on `tickets`, filtered to inserts, delivered to a queue
  (a webhook sink into EventBridge, or directly into SQS).
- A worker Lambda with capped reserved concurrency, so diagnoses cannot starve the
  API, and a dead-letter queue for tickets whose diagnosis keeps failing.
- The worker runs `handle_events()`, moves the ticket through `handling` and back
  to `open` on failure exactly as the routers do today, and saves the result with
  `diagnoses.save()`. The status transition is a conditional
  `UPDATE ... WHERE status = 'open'`, so a redelivered message or a human opening
  the ticket at the same time cannot run the agent twice.
- The frontend already shows a stored diagnosis without rerunning the agent; the
  queue can mark tickets that arrive already diagnosed.

**Proof.** A unit test that the worker skips a ticket whose status is no longer
`open`, and one that a failure rolls the status back. Measured end to end: time
from ticket insert to stored diagnosis.
