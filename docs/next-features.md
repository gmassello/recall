# Next features

Features that could be added to Recall, ordered by impact. Each entry says what is
missing today, what to build, and how to prove it works. The short list of open
items from the original plan is still in §12 of
[`recall-DOCUMENTATION.md`](recall-DOCUMENTATION.md#12-roadmap--prioritized-tasks);
this file does not repeat it.

## 1. Transactional resolve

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

## 2. Vector index scoped by service

**Today.** `incidents_embedding_idx` indexes `embedding` alone. With a `service`
filter the planner picks `incidents_service_idx` and the recall stops being a
vector search.

**Build.** A vector index with `service` as a prefix column:
`CREATE VECTOR INDEX ... ON incidents (service, embedding vector_cosine_ops)`.
Only prefix columns may appear in the `WHERE` of the recall query; any other
predicate (validity, quality) keeps being applied as today or moves to Python,
otherwise the index is silently skipped.

**Proof.** See §3.

## 3. Integration tests against a real CockroachDB

**Today.** The suite is pure unit tests with `db` mocked. `test_recall_sql.py`
checks the SQL string, but the claim that the recall uses the vector index is only
backed by a manual `EXPLAIN`.

**Build.** Tests marked `@pytest.mark.integration`, skipped unless a real
`DATABASE_URL` is set, that:
- run `EXPLAIN` on the recall query (with and without `service`) and assert the
  vector index appears in the plan;
- seed a few thousand rows so the planner behaves as it would in production.

**Proof.** The tests themselves; CI can run them against a throwaway cluster.

## 4. Memory as of a point in time

**Today.** There is no way to ask what the agent knew when it diagnosed a ticket.
A later supersede or feedback changes the ranking, and the past recall cannot be
reproduced.

**Build.** An optional `as_of` timestamp on recall and on `GET /memory`, implemented
with CockroachDB `AS OF SYSTEM TIME` over MVCC. The incident view can offer
"replay recall as of diagnosis time" using the timestamp already stored with the
diagnosis. Bounded by the cluster's GC TTL.

**Proof.** Unit test on the rendered SQL; integration test that a row superseded
after `T` still comes back when querying `as_of = T`.

## 5. Row-level TTL for expired knowledge

**Today.** `valid_until` hides expired or superseded incidents from recall, but
they stay in the table forever.

**Build.** A separate `purge_after` column driven by CockroachDB row-level TTL
(`ttl_expiration_expression`), set some time after `valid_until`. Keep it separate
from `valid_until` so an incident stops being recalled long before it is deleted,
and never set it on an incident another row still points to via `superseded_by`.

## 6. Playbook consolidation

**Today.** Supersede is manual and one-to-one. Three incidents with the same root
cause stay three separate memories.

**Build.** A consolidation job that clusters current incidents by embedding
distance and, past a threshold (e.g. three), asks the LLM to write one playbook
from them. The playbook is stored as a new incident with `source = "playbook"` and
a `derived_from` array of the source ids, which get superseded, not deleted. The
agent can then cite the playbook instead of a single past incident.

**Proof.** Unit test for the grouping; the agent test that a playbook is preferred
over its sources.

## 7. Memory evaluation against a baseline

**Today.** Nothing measures whether memory makes the diagnosis better.

**Build.** An `evaluate` script over the seed tickets that runs the agent twice,
with and without `search_memory`, and reports:
- `recall@k`: whether the expected past incident is among the top `k` recalled;
- citation accuracy: whether the diagnosis cites it;
- turns and latency per ticket.

Output goes to a generated markdown file, so the numbers in the README are
measured, not written by hand.

## 8. Latency benchmark

**Build.** A script measuring p50 / p95 / p99 of the recall query and of a full
`handle`, locally and against CockroachDB Cloud, written to the same generated file
as §7.

## 9. Database credential in Secrets Manager

**Today.** `DATABASE_URL` is a `NoEcho` stack parameter that ends up as a plain
Lambda environment variable, readable through `get-function-configuration`.

**Build.** Store it in AWS Secrets Manager, grant the Lambda role
`secretsmanager:GetSecretValue` on that one ARN, and read it at startup in
`config.py`.

## 10. Structured logs

**Build.** JSON logs with request id, route, status, latency, agent turns and the
`via` of each read (`mcp` / `fallback`), never incident content. Makes the MCP
fallback rate visible in CloudWatch without reading responses.
