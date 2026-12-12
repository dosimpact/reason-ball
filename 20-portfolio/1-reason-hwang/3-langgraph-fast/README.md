# LangGraph Standard API on FastAPI

Custom FastAPI server using LangGraph OSS. It provides the graph execution APIs
used by `/fastapi-chat` and retains compatibility scaffolding for additional
endpoints; it does not claim complete Agent Server API equivalence. A separate
`langgraph dev` runtime remains available for local testing and Studio.
PostgreSQL multi-worker execution is opt-in and requires a deployment migration;
adding workers to memory mode is unsupported.

## Setup

```sh
uv sync
pnpm install
```

### Personal Research Canvas runtime

To run the canvas with the signed-in Codex CLI or Antigravity ACP, set
`RESEARCH_CANVAS_AGENT_RUNTIME=codex-cli` or `RESEARCH_CANVAS_AGENT_RUNTIME=agy-acp`
in this package's `.env`, then restart the graph server. Leaving it unset preserves
the existing LangGraph model and tool loop. Both CLI modes call the same turn-local
research tools over MCP. See [runtime configuration](../docs/stock/INDEX.md#canvas).

### Check Antigravity sign-in

Run `pnpm auth:agy:status` as the graph server user to check without signing in.
Run `pnpm auth:agy` to start `agy login` only when signed out and verify afterwards.
Both commands use the same CLI account as ACP. Each ACP turn runs
`agy login --status` before starting the agent, within the turn deadline and
a 10-second check timeout. On failure, fix the reported issue and retry the turn.
The graph never starts an interactive login. Model access and quota can still
fail after a successful check.

### Debug the canvas MCP server

From this package, run `pnpm dev:mcp` or pass a question to select tools,
for example `pnpm dev:mcp --question "AAPL 10-K SEC 공시를 조사해 줘."`.
This starts one independent research turn without FastAPI, a model, or a CLI agent.

1. Copy the full printed loopback URL into an MCP client using Streamable HTTP.
   Keep the random path private. It changes on every start.
2. List tools and call `canvas_prompt_catalog` with `{"action":"list"}` for a local check.
3. Stop with Ctrl+C. Restart to reset observations and tool limits shared by all
   clients of this process.

The debug turn has no draft editing, template staging or missing filing collection.
Data tools can contact real providers. Export any required settings before launch.
Running canvas agents continue to use their own per-turn servers.

## Focused checks

Run these from this package. Pass paths or expressions directly to pytest.

```sh
pnpm test tests/test_sec_intelligent_ui.py
pnpm test -k sec_light
pnpm test tests/domains/talib_agent tests/test_talib_agent_graph.py
```

The SEC modeling regression group from the system runbook uses these files.

```sh
pnpm test \
  tests/test_sec_modeling.py \
  tests/test_sec_model1_scanned_filing.py \
  tests/test_sec_evidence_chain.py \
  tests/test_sec_edgar_transforms.py \
  tests/test_document_structure.py \
  tests/test_sec_structural_chunking.py \
  tests/test_sec_modeling_tools.py \
  tests/test_sec_retrieval_validation.py \
  tests/test_sec_fact_unit_filter.py
```

For HTTP checks, choose a [Bruno folder and environment](bruno-api-tests/README.md).
Run individual Python tools with `uv run --env-file .env python scripts/<file>.py`.
Examples include `tenk_model1_sample.py`, `model3_three_samples.py`, `sec_light_pilot.py`
and the `validate_*.py` tools. Run `validate_sec_starters.py` without the env file.
Check the target database and external services first. The separate
`reset_sec_model3.py` tool can delete data. Use `pnpm modeling:light:resume`
for the read-only status check before resuming a batch.

## Installed wheel

Build with `pnpm build`, then install the wheel in a separate environment. From
any working directory, start it with `python -m uvicorn server.server:app --port 2981`.
Supply database and external service settings through the environment or an
explicit `--env-file`. The graph registry, standard OpenAPI schema, and OpenUI
catalog are bundled. `LANGGRAPH_STANDARD_OPENAPI` is an optional override.

Run `pnpm test:wheel` to install the wheel with locked dependencies in a
temporary environment, start Uvicorn outside the checkout in memory mode, and
verify health, OpenAPI, OpenUI catalog loading, and the execution version hash.

## PostgreSQL

The database is provided by the shared infrastructure project. PostgreSQL must already contain the
configured database. The local role needs `CREATE TABLE`, `CREATE INDEX`, and `ALTER TABLE` because
`ENV_PROFILE=local` runs idempotent checkpointer and application migrations at startup. Other
profiles only verify the schema and never execute DDL.

LangGraph application metadata and checkpointer tables live in the schema configured by
`POSTGRES_SCHEMA` (default: `langgraph`). The SEC collector continues to own tables in `public`.
On the first local startup after this separation, existing LangGraph-owned tables are moved from
`public` to `langgraph` under an advisory lock without copying or dropping their data. Non-local
profiles require the dedicated schema to be prepared out of band.

```sh
cd ../infra/1-infra-graph-rag
docker compose --env-file .env up -d postgres
docker compose --env-file .env exec -T postgres \
  sh -c 'pg_isready -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
```

Copy `.env.example` to `.env`, set the PostgreSQL values, and keep
`MAX_CONCURRENT_RUNS=10`.

## Run (one worker)

```sh
uv run uvicorn server.server:app --env-file .env \
  --host 127.0.0.1 --port 2981 --workers 1
```

`ENV_PROFILE=dev`, `staging`, and `production` require a schema prepared out of band. Startup fails
when the schema version is missing or outdated.

## Neo4j

Neo4j schema preparation follows the same environment-profile policy as PostgreSQL. With
`ENV_PROFILE=local`, FastAPI startup idempotently prepares ten SEC domain `id` constraints, five modeling
manifest constraints, the embedding cache index and a native 1536-dimensional cosine vector index. With `ENV_PROFILE=dev`, `staging`, or `production`, startup verifies the constraints and vector index settings without executing DDL.
Missing, incompatible or offline required indexes fail validation. Existing legacy graph data is retained.

The explicit initializer remains available for preparing a database out of band:

```sh
uv run python scripts/tenk_init_neo4j.py --database neo4j --pretty
```

## LangGraph development runtime

Run the official lightweight Agent Server separately when testing the compiled graph or using
LangSmith Studio:

```sh
pnpm dev:langgraph
```

The runtime reads `langgraph.json`, loads `main_graph` from
`src/graph/agents/main_graph/workflow.py`, and uses port 2982 by default
when launched with `pnpm dev:langgraph`. It runs independently of FastAPI.

## API and validation

```sh
curl 'http://127.0.0.1:2981/ok?check_db=1'
curl http://127.0.0.1:2981/openapi.json
pnpm test
pnpm test:api:smoke
```

The standard surface includes Assistants, Threads, Thread Runs, Stateless Runs, Streaming, Crons,
Store, A2A, MCP, and System endpoints. Existing `/health` and `/graph/run` routes are
kept as project extensions.

## Runtime policy

- At most 10 graph runs execute concurrently and 10 more wait in FIFO order.
- Overflow receives `429` with `Retry-After`; concurrent runs for the same thread receive `409`.
- `delete_threads=true` removes Assistant/thread/run application metadata but preserves LangGraph
  checkpointer checkpoint, write, and blob rows.
- Run exactly one Uvicorn worker; distributed coordination is outside this service's scope.

## Legacy graph extension

```sh
curl -X POST http://127.0.0.1:2981/graph/run \
  -H 'content-type: application/json' \
  -d '{"message":"Say hello in one sentence","provider":"openai"}'
```

Use `provider: "chatgpt-oauth-proxy"` with `OPENAI_BASE_URL` pointing to the
running OAuth proxy (for example, `http://127.0.0.1:2890/v1`).

## SEC modeling and evidence retrieval

The mock parser and `/api/tenk/*` endpoints have been removed. BFF durable runs invoke
`/internal/sec-modeling/*`; analysis uses `/api/sec-analysis/search`,
`/api/sec-analysis/facts/query`, and `/api/sec-analysis/evidence/{id}`.
All requests use the server-side modeling key; never expose it in browser code.
The original SEC HTML remains in BFF PostgreSQL. Neo4j contains processed Item HTML/text,
lexical evidence and XBRL facts. Existing PoC data remains intact.

The accepted contract and validation status are in
[SEC modeling](../docs/stock/INDEX.md#sec).
Implementation is complete. Further validation is deferred at the user’s request; NVDA model 2 and the full 30-question retrieval evaluation remain incomplete.


## PostgreSQL multi-worker graph runtime

`LANGGRAPH_RUNTIME_MODE=memory` remains single-worker-only. To run multiple FastAPI workers, explicitly deploy the PostgreSQL runtime migration before enabling `LANGGRAPH_RUNTIME_MODE=postgres` in deployment configuration. Workers verify schema/limits and never silently fall back to memory or migrate development history. Drain old memory workers first.

```sh
# From this package, against the explicitly approved deployment database:
uv run --env-file .env python -m infrastructure.postgres.runtime_migration
# New baseline database only (explicit schema preparation):
uv run --env-file .env python -m infrastructure.postgres.runtime_migration --bootstrap-base
# After configuring LANGGRAPH_RUNTIME_MODE=postgres:
LANGGRAPH_RUNTIME_MODE=postgres pnpm run start --workers 2
```

The shared defaults are10 active reservations/executions and10 queued across all workers, with local Task limits independent. Same-thread execution is serialized. Request idempotency, leases, fenced checkpoint writes, cross-worker cancel and durable SSE use PostgreSQL. Running work is not automatically retried after a crash; never-started compatible queued work survives. Ambiguous external effects require explicit thread review.

See [runtime stock](../docs/stock/INDEX.md#lg-oss-multi-001) for immutable execution versions, deployment order, environment settings, connection budgets, retention/gaps and supported API boundaries. The guarantee covers graph assistants/threads/runs, not all process-local session APIs mounted in the same app. `GET /health/runtime` exposes operational counts and blocked deployment versions. No production `.env` is changed by this implementation.
