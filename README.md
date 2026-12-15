<h1 align="center">Recall</h1>

<p align="center">
  <b>An on-call copilot that remembers.</b><br>
  Every incident it resolves makes the next diagnosis better.
</p>

<p align="center">
  <a href="https://d2n13wfb8jv9v.cloudfront.net"><b>Live demo</b></a> ·
  <a href="https://youtu.be/L3CkZax88dU"><b>Video (2:57)</b></a> ·
  <a href="SUBMISSION.md"><b>Submission</b></a> ·
  <a href="https://dev.to/gmassello/my-ai-agent-kept-searching-and-never-answered-sentry-showed-me-why-53hp"><b>Sentry post</b></a> ·
  <a href="docs/recall-DOCUMENTATION.md"><b>Full docs</b></a>
</p>

<p align="center">
  <img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-black">
  <img alt="Python 3.13" src="https://img.shields.io/badge/python-3.13-3776AB?logo=python&logoColor=white">
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white">
  <img alt="React + Vite" src="https://img.shields.io/badge/React%20%2B%20Vite-646CFF?logo=vite&logoColor=white">
  <img alt="CockroachDB" src="https://img.shields.io/badge/CockroachDB-VECTOR(1024)-6933FF">
  <img alt="AWS Lambda" src="https://img.shields.io/badge/AWS-Lambda%20%2B%20S3%20%2B%20CloudFront-FF9900?logo=amazonaws&logoColor=white">
  <a href="../../actions/workflows/deploy.yml"><img alt="Deploy" src="../../actions/workflows/deploy.yml/badge.svg"></a>
</p>

<p align="center">
  <a href="https://youtu.be/L3CkZax88dU"><img src="https://img.youtube.com/vi/L3CkZax88dU/maxresdefault.jpg" alt="Watch the demo (2:57)" width="560"></a><br>
  <a href="https://youtu.be/L3CkZax88dU"><b>▶ Watch the demo</b></a> · 2:57
</p>

---

## What it does

An incident ticket comes in. An LLM agent diagnoses it by searching a **vector
memory of past incidents** (CockroachDB `VECTOR(1024)` + vector index), and shows
you live which tools it used and what it recalled. When a human resolves the
ticket, the postmortem is embedded back into that same memory — so the loop
closes and the next similar incident is diagnosed against real precedent.

If memory holds no precedent, the agent says so with low confidence instead of
inventing a root cause. That rule is the point of the product.

<p align="center">
  <img src="docs/img/demo.gif" alt="Ticket → live diagnosis → resolve → memory grows" width="880">
  <br><sub>Generate a ticket → the agent diagnoses it live → resolve → memory grows</sub>
</p>

> Built for the **CockroachDB × AWS — Build with Agentic Memory** hackathon.
> [`SUBMISSION.md`](SUBMISSION.md) lists which CockroachDB tools and AWS services
> this uses, and how.

## Sentry Agent Tracing Challenge

recall was also entered in the [Sentry Agent Tracing Challenge](https://dev.to/challenges/sentry-2026-12-02) on DEV (published 2026-12-15).

- **Post:** [My AI agent kept searching and never answered. Sentry showed me why](https://dev.to/gmassello/my-ai-agent-kept-searching-and-never-answered-sentry-showed-me-why-53hp)
- **Video (1:35):** https://youtu.be/EqbpnNzfjaY
- **New for that challenge:**
  - Sentry Agent Tracing in `backend/app/agent/loop.py`;
  - the forced last turn and the early close;
  - the 72-run before/after eval ([`docs/sentry-eval.md`](docs/sentry-eval.md)).
- **Post source and screenshots:** [`docs/devto-post.md`](docs/devto-post.md), `video-sentry/img/post/`. The video is built from `video-sentry/` ([`docs/video-script-sentry.md`](docs/video-script-sentry.md)).

## Contents

[Sentry challenge](#sentry-agent-tracing-challenge) · [Screens](#screens) · [How it works](#how-it-works) · [Quickstart](#quickstart) ·
[Providers](#providers) · [Demo flow](#demo-flow) · [API](#api) ·
[Deploy on AWS](#deploy-on-aws) · [Tests](#tests) · [Roadmap](#roadmap)

## Screens

| Ticket queue | Incident view | Memory explorer |
|---|---|---|
| <img src="docs/img/queue.png" alt="Ticket queue" width="280"> | <img src="docs/img/incident.png" alt="Incident view with live evidence timeline" width="280"> | <img src="docs/img/memory.png" alt="Memory explorer" width="280"> |
| Manual creation or random generation, with editing and deletion. Filters by service, severity, status and title. | Diagnosis with a **live SSE** evidence timeline: every tool call as it happens, then root cause + mitigation + confidence. | Inspect, edit, delete and supersede stored incidents. |

## How it works

```mermaid
flowchart TD
    UI["Frontend — React + Vite<br/>queue · incident · memory"] -->|"/api → :8000"| API["FastAPI backend"]
    API --> LOOP["Agent loop<br/>provider agnostic"]
    LOOP -->|"search_memory · query_incidents"| MEM["memory.py<br/>vector recall + ranking"]
    LOOP -->|"submit_diagnosis"| API
    MEM -->|"MCP first"| MCP["Cockroach Managed MCP Server"]
    MEM -.->|"fallback"| PG["psycopg"]
    MCP --> CRDB[("CockroachDB<br/>incidents · VECTOR(1024) + vector index")]
    PG --> CRDB
    API -->|"resolve → write_postmortem"| CRDB
    API -.->|"SSE evidence events"| UI
```

- **Reads take a dual path.** Every read goes to the Cockroach Managed MCP Server
  first and falls back to psycopg; the response carries `via: "mcp" | "fallback"`
  all the way to the evidence timeline. Writes always go through psycopg.
- **Ranking is not just distance.**
  `rank_score = distance − w_quality·quality_score + w_age·age_penalty` (lower is
  better), re-ranked in Python over the vector candidates and cut at
  `recall_top_k`. Incidents can expire (`valid_until`) or be superseded
  (`superseded_by`) and drop out of recall.
- **The agent is provider agnostic.** The loop speaks the dataclasses in
  `providers/base.py`, so Gemini, Bedrock and Anthropic are a config switch.

Layers: `backend/app/` — `memory.py` is the only code that touches the
`incidents` table, `diagnoses.py` the only one touching `diagnoses`,
`postmortem.py` the only writer that closes the loop. The frontend is React +
Vite + TypeScript with **no extra dependencies**: no router, no state manager.
Long-form reference (data model, API, design decisions):
[`docs/recall-DOCUMENTATION.md`](docs/recall-DOCUMENTATION.md).

## Quickstart

**Requirements:** Python 3.13 (CI and Lambda pin it; 3.11+ works locally), Node 18+,
a CockroachDB cluster with `VECTOR` support (Cloud serverless is enough), and one
model provider key — a free-tier `GEMINI_API_KEY` covers both the LLM and the
embedder on its own.

```bash
# backend
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env                    # DATABASE_URL, Cockroach MCP, provider key

.venv/bin/python -m app.db              # create/update the schema
.venv/bin/python -m seed.seed_memory    # example incidents + tickets (idempotent)
.venv/bin/uvicorn app.main:app --reload # http://localhost:8000/docs
```

```bash
# frontend, in another shell
cd frontend
npm install
npm run dev                             # http://localhost:5173 (proxies /api → :8000)
```

Open http://localhost:5173 and press **Load examples** — or skip the seed script
and let the button do it.

## Providers

Two independent switches, both in `backend/.env`:

| Variable | Accepts | Default in `config.py` | What the stack deploys |
|---|---|---|---|
| `LLM_PROVIDER` | `gemini`, `bedrock`, `anthropic` | `bedrock` | `gemini` |
| `EMBEDDING_PROVIDER` | `gemini`, `bedrock` | `bedrock` | `gemini` |

- **Gemini** (`GEMINI_API_KEY`) covers both roles with a single free-tier key.
  Cheapest way to run the project end to end.
- **Bedrock** covers both roles too (Claude + Titan), via AWS credentials (SigV4)
  or an API key in `BEDROCK_API_KEY`.
- **Anthropic** (`ANTHROPIC_API_KEY`) only replaces the LLM — there is no
  Anthropic embedder, so `EMBEDDING_PROVIDER` stays on `gemini` or `bedrock`.

Both embedders produce 1024 dimensions — Titan natively, Gemini through
`output_dimensionality` plus a re-normalisation — so switching between them does
not migrate the `VECTOR(1024)` column. It *does* mean the stored vectors came
from another model: re-embed the memory (wipe it and press **Load examples**, or
edit each incident) or recall compares apples to oranges.

## Demo flow

The example dataset is a computer and phone repair shop — areas `hardware-pc`,
`software-pc`, `hardware-phone`, `software-phone` (§9 of the docs). The domain
lives in `TEMPLATES`, the seeds and the agent prompt (`agent/loop.py`,
`agent/tools.py`); the rest of the system is agnostic.

1. **Memory** starts with the seeded incidents.
2. **Generate random** (or **New ticket**) — it lands in the queue.
3. **Diagnose** — the timeline shows live which tools the agent uses and what it
   recalls; it ends with root cause + mitigation + confidence.
4. **Resolve** — the postmortem is embedded into memory.
5. **Feedback 👍** — raises the `quality_score` of the cited incident.
6. A second similar ticket now ranks better. **That delta is the demo.**

`software-phone` deliberately has no seeded incidents, so its two tickets are the
ones to open when you want to see the agent admit it has no precedent.

<details>
<summary><b>What “Load examples” puts in</b> — 25 incidents and 12 tickets, built to break naive recall</summary>

- **Competing precedents** — 3–4 incidents per symptom family, so the top 5 has
  to actually discriminate.
- **Quality beats distance** — TKT-001 (“will not boot”) has three candidates:
  `INC-007` carries `quality_score 0.8` and wins over the more recent `INC-008`,
  which sits at `-0.6`.
- **Superseded chain** — TKT-006 (“reboot loop”) should surface `INC-015`, not
  `INC-004`, the obsolete procedure it replaced.
- **Expired knowledge** — TKT-007 only matches `INC-003`, which is past its
  `valid_until`: recall comes back empty and the agent has to say so.
- **No precedent** — the two `software-phone` tickets, plus TKT-009, whose symptom
  family has no seeded incident even though its area does.
- **Queue variety** — the four severities, one ticket with no service assigned
  (TKT-008, an ambiguous symptom) and one already in `handling` (TKT-011).

Seeding is idempotent: a second click changes nothing. The first embeds 25
incidents sequentially, so it takes a few seconds. A database left over from an
older schema needs both tables cleared before it takes.

</details>

## API

| Method | Path | Description |
|--------|------|-------------|
| GET  | `/health` | Health check; `?probe=true` adds the MCP status |
| GET  | `/tickets` | Queue. Filters: `?service=`, `?severity=`, `?status=`, `?search=` (title substring), `?order=asc\|desc`. Without `status` it hides resolved tickets |
| POST | `/tickets` | Manual ticket ingestion |
| POST | `/tickets/generate?n=1` | Generates `n` synthetic tickets |
| POST | `/tickets/seed` | Loads the example incidents and tickets (idempotent) |
| DELETE | `/tickets` | Empties the queue (only `status != 'resolved'`) |
| GET  | `/tickets/{id}` | Ticket detail |
| PATCH | `/tickets/{id}` | Edits title, symptom, area or severity |
| DELETE | `/tickets/{id}` | Deletes a ticket |
| POST | `/tickets/{id}/handle` | Runs the agent loop → diagnosis + evidence |
| GET  | `/tickets/{id}/handle/stream` | Same as `handle`, over SSE: `evidence`, `result`, `agent_error` events |
| GET  | `/tickets/{id}/diagnosis` | Last saved diagnosis, evidence included (404 if never diagnosed) |
| POST | `/incidents/{ticket_id}/resolve` | Writes the postmortem (memory grows) |
| POST | `/incidents/{ticket_id}/feedback` | 👍/👎 adjusts the quality of the cited incident |
| GET  | `/memory?service=...` | Memory inspection |
| PATCH | `/memory/{id}` | Edits an incident (re-embeds if title or symptom changes) |
| DELETE | `/memory/{id}` | Deletes an incident |
| DELETE | `/memory` | Wipes the whole memory |
| POST | `/memory/{id}/supersede` | Marks an incident as superseded by another |

Interactive docs at `/docs` once the backend is running.

## Deploy on AWS

Four AWS services, all inside the always-free tier — the only thing you pay for
is model tokens, and on Gemini's free tier that is nothing either.

```mermaid
flowchart LR
    B["Browser"] -->|"GET /"| CF["CloudFront"]
    CF -->|"OAC"| S3["S3 — private bucket<br/>Vite bundle"]
    B -->|"fetch + EventSource"| FU["Lambda Function URL<br/>InvokeMode: RESPONSE_STREAM"]
    FU --> LAM["Lambda<br/>Web Adapter → uvicorn → FastAPI"]
    LAM --> LLM["LLM provider<br/>Gemini by default · Bedrock via execution role"]
    LAM --> DB[("CockroachDB<br/>MCP + psycopg")]
```

- **Lambda** runs the agent loop. The [AWS Lambda Web
  Adapter](https://github.com/awslabs/aws-lambda-web-adapter) is attached as a
  public layer, so the same FastAPI app runs unchanged;
  `AWS_LWA_INVOKE_MODE=response_stream` plus a Function URL in `RESPONSE_STREAM`
  keep the SSE evidence timeline incremental instead of buffering to the end.
- **S3 + CloudFront** serve the frontend; the bucket stays private behind an
  Origin Access Control.
- On Bedrock, the model is reached through the function's execution role — no
  keys deployed, `BEDROCK_API_KEY` stays empty. Gemini and Anthropic do need
  their key as a stack parameter.

The stack is `backend/template.yaml` (SAM), applied by `deploy.sh`: builds the
Lambda package, deploys, uploads the Vite bundle to S3, invalidates CloudFront.

> [!WARNING]
> The Function URL is `AuthType: NONE`, so anyone with the link reaches it. Set
> `DEMO_API_KEY` and everything that writes, costs tokens or destroys data starts
> demanding the key: `handle` and its SSE stream, `generate`, `seed`, `resolve`,
> `feedback`, `supersede`, the `PATCH`es and the `DELETE`s. Reads and manual
> ticket creation stay open. Leave the variable empty and nothing is guarded —
> only fine locally. The key travels in an `X-API-Key` header **or** in a `?key=`
> query param, because `EventSource` cannot send headers; the frontend picks it
> up from `VITE_DEMO_API_KEY`, injected by `deploy.sh` at build time.

<details>
<summary><b>From CI</b> — the usual path: OIDC, one-time bootstrap, repo config</summary>

The `Deploy` workflow (`.github/workflows/deploy.yml`) is a `workflow_dispatch`:
it runs `ruff` and `pytest`, assumes an AWS role over OIDC — no long-lived keys
in GitHub — and then runs the same `deploy.sh`. If the stack fails it prints the
failing CloudFormation events.

One-time bootstrap: deploy `infra/github-oidc.yaml`, which creates the OIDC
provider and the `recall-github-deploy` role, and take its `RoleArn` output.
Then configure the repo:

| Secrets | Variables |
|---|---|
| `AWS_ROLE_ARN` | `AWS_REGION` |
| `DATABASE_URL` | `COCKROACH_MCP_URL`, `COCKROACH_MCP_CLUSTER_ID` |
| `COCKROACH_MCP_API_KEY` | `LLM_PROVIDER`, `EMBEDDING_PROVIDER` |
| `GEMINI_API_KEY` | `GEMINI_MODEL`, `GEMINI_EMBEDDING_MODEL` |
| `DEMO_API_KEY` | `BEDROCK_MODEL_ID`, `BEDROCK_EMBEDDING_MODEL_ID` |
| `SENTRY_DSN` | |

The trust policy is matched against the `sub` claim GitHub emits, which carries
the immutable numeric IDs of the owner and the repo, not their names — copying a
`repo:owner/name:ref:...` subject by hand does not work.

</details>

<details>
<summary><b>From your machine</b> — <code>./deploy.sh</code>, and checking the stream is really incremental</summary>

`deploy.sh` reads both the stack parameters and the AWS credentials from
`backend/.env`, so nothing has to be exported by hand:

```bash
# backend/.env
AWS_ACCESS_KEY_ID=...
AWS_SECRET_ACCESS_KEY=...
AWS_SESSION_TOKEN=...      # only for temporary credentials

./deploy.sh                # builds, deploys, uploads the frontend, invalidates the cache
```

> [!NOTE]
> If you already have `AWS_ACCESS_KEY_ID` and friends exported in your shell,
> unset them: the backend gives precedence to the real environment variable over
> the `.env` file, so a stale export silently wins.

If `ccloud` is on the `PATH` and logged in, `deploy.sh` checks the cluster is up
before building anything — a paused cluster would otherwise produce a green
deploy and a Lambda that fails at runtime. Without `ccloud` the check is skipped.
`CREATE_CLUSTER=1 ./deploy.sh` creates the free-tier Basic cluster and stops.
Workstation only: `ccloud` has no non-interactive login, so CI skips it.

The script prints the app URL and the API URL when it finishes. To confirm the
stream is incremental, the events must arrive with separate timestamps instead of
all at once at the end:

```bash
FN=$(aws cloudformation describe-stacks --stack-name recall \
     --query "Stacks[0].Outputs[?OutputKey=='FunctionUrl'].OutputValue" --output text)
TID=$(curl -s "$FN/tickets" | jq -r '.[0].id')
curl -N --no-buffer "$FN/tickets/$TID/handle/stream" \
  | while IFS= read -r line; do echo "$(date +%s.%N) $line"; done
```

With `DEMO_API_KEY` set, append `?key=$DEMO_API_KEY` to the stream URL.

</details>

<details>
<summary><b>Deploy gotchas</b> — the six things that actually break</summary>

- The Lambda package is built from `backend/requirements-lambda.txt`, not
  `requirements.txt`: same list minus `pytest` and minus the SDKs the deployed
  provider does not need. Switching `LLM_PROVIDER` to a provider whose SDK is not
  in that file produces a function that dies on import — `deploy.sh` refuses to
  build in that case instead of shipping it.
- The package targets `arm64` / Python 3.13, so `pip install` needs `--platform`
  (see `deploy.sh`); installing macOS wheels produces a function that dies
  importing `psycopg`.
- `backend/certs/cockroach-root.crt` travels inside the package and
  `PGSSLROOTCERT` points at it. `sslmode=verify-full` needs a CA, and
  `sslrootcert=system` does not provide one here: the OpenSSL bundled in the
  `psycopg[binary]` wheel looks in the `OPENSSLDIR` of its own build, which does
  not exist on Lambda. Point at the CA with the environment variable, not with a
  parameter in `DATABASE_URL` — the URL parameter wins over the variable.
- The Web Adapter layer is pinned to a specific version in `template.yaml`. AWS
  retires old ones: if the deploy fails resolving the layer ARN, bump it.
- `AWS_REGION` is a reserved Lambda variable and cannot be set in the template;
  the function inherits the region it is deployed to. On Bedrock, the
  `BEDROCK_MODEL_ID` inference profile prefix has to match that region (`us.` for
  `us-*`, and so on).
- Schema creation and seeding are not part of the deploy. Run `python -m app.db`
  and `python -m seed.seed_memory` locally against the same `DATABASE_URL`, or
  press **Load examples** once the app is up.

</details>

Runbooks live in `.claude/skills/`: `recall-deploy`, `recall-bootstrap-aws`,
`recall-switch-llm-provider` and `recall-record-video`.

## Tests

Pure unit tests — no DB, no AWS, no model calls.

```bash
cd backend
.venv/bin/pip install ruff==0.15.22    # not in requirements.txt; same pin as CI
.venv/bin/pytest
.venv/bin/ruff check .

cd ../frontend
npm run build                          # tsc --noEmit + build — this is the type-check gate
```

## Roadmap

[`docs/next-features.md`](docs/next-features.md) lists the features that could be
added next — retroactive repair of diagnoses, transactional resolve, a
service-scoped vector index, integration tests against a real CockroachDB,
bitemporal memory, playbook consolidation, a memory-first shortcut that skips the
model on near-identical incidents, asynchronous diagnosis driven by a changefeed and
a measured evaluation, among others.

## License

MIT — see [`LICENSE`](LICENSE).
