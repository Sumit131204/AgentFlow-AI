# Backend — Background workflow

## Model selection and usage

Apply migrations through 0004 with `python -m app.cli init-db` before starting the API and worker. Both processes must use the same server settings. Default runs use `mock/fixture-v1` offline. Live models receive the objective, context, approved URLs, selected evidence and relevant agent outputs. Never submit secrets or signed URLs.

Set `AGENTFLOW_MODELS` to a JSON object with an `allowlist` mapping. Replace the illustrative IDs and sample USD prices below with compatible models and your dated rates. Use null for unknown pricing. Supply `AGENTFLOW_MODELS__OPENAI_KEY` and/or `AGENTFLOW_MODELS__ANTHROPIC_KEY` separately through server secrets. Only enable OpenAI Chat Completions models supporting JSON mode and max_completion_tokens, or Anthropic Messages models supporting forced tool choice.

```json
{"allowlist":{"openai/your-model":{"effective_date":"2026-12-22","input_usd_per_million":"1","output_usd_per_million":"2"},"anthropic/your-model":null}}
```

`GET /api/v1/models` lists locally configured selections with credentials. It does not probe remote access. Pass the exact `model` string to `POST /api/v1/runs`. After explicit paid-call approval only, use `python -m app.cli smoke PROVIDER/MODEL --allow-paid` separately for each configured selection. This makes one synthetic review request with at most 10 seconds and 128 output tokens.

`GET /api/v1/runs/{run_id}` includes attempt pricing and usage grouped by agent and run. Estimates use flat input/output prices, excluding special billing adjustments. Null totals indicate incomplete pricing or usage. Known subtotals omit unknown amounts. Charged tokens include conservative reservations for unknown usage. Mock byte estimates cost zero.

## Source-backed research

Start a local ChromaDB service alongside the API, worker, PostgreSQL and Redis.

```powershell
docker run -d --name agentflow-memory -p 127.0.0.1:8001:8000 -v agentflow-memory:/data -e ANONYMIZED_TELEMETRY=False chromadb/chroma:1.1.1
```

Submit the following JSON to `POST /api/v1/runs` and approve the displayed requests through the ordinary plan decision endpoint.

```json
{"objective":"How do solar panels generate electricity?","sources":["fixture://solar","fixture://wind"]}
```

Omitting sources retains the legacy offline workflow. For source-backed runs inspect `tool_log`, `sources_metadata`, `evidence` and `report` in run details. A citation such as E1 belongs to that run only. To add URLs, post a JSON object containing a `sources` array to `/api/v1/runs/{run_id}/expand`. Approve the new run separately. Review all URLs before approval, including redirect targets. Only canonical ASCII public HTTP(S) URLs on standard ports and bundled fixtures are supported. Retrieval accepts identity-encoded UTF-8 plain text and HTML, up to 256 KiB and 16,000 extracted characters, with three redirects maximum.

Set `AGENTFLOW_MEMORY__PORT` (default 8001) and `AGENTFLOW_MEMORY__WORKSPACE` (default local) consistently. The default fixture encoder hashes words into 384 dimensions for deterministic tests. To enable CPU-capable live embeddings, provision [all-minilm:22m](https://ollama.com/library/all-minilm:22m) separately in local Ollama on port 11434 and set `AGENTFLOW_MEMORY__MODEL=all-minilm:22m`. AgentFlow never pulls weights. Both encoders use L2 normalization. For another local model set `AGENTFLOW_MEMORY__DIMENSIONS` to its output width. Changing model or width selects a separate collection. After changing weights or losing the index, run `python -m app.cli rebuild-memory RUN_ID` for each affected run.

The `AGENTFLOW_LIMITS__` overrides include `CHUNK_SIZE` (500 characters), `TOP_K` (3), `MAX_TOOLS` (12) and `TOOL_TIMEOUT` (30 seconds). For integration tests use a dedicated Chroma instance and set `AGENTFLOW_TEST_CHROMA_PORT` alongside the test database and Redis URLs.

## Local verification (PowerShell)

Prerequisites are Python 3.12, `uv`, PostgreSQL and Redis with dedicated development databases and credentials. The mock workflow requires no model API keys or external research access. Use loopback connections for local development.

From the repository root:

```powershell
uv venv --python 3.12 .venv
uv pip install --python .venv\Scripts\python.exe -r backend\pyproject.toml --extra dev
Set-Location backend
..\.venv\Scripts\Activate.ps1
```

Provide `AGENTFLOW_DATABASE_URL` as a `postgresql://` connection URI for the development database and `AGENTFLOW_REDIS_URL` as a `redis://` or `rediss://` connection URI for the broker. Redis defaults to `redis://127.0.0.1:6379/0`. When supplied, the database number in the Redis URL must be a nonnegative integer. Use locally configured credentials and URL-encode any reserved characters in passwords. Optional settings such as `AGENTFLOW_LIMITS__MAX_STEPS` can lower the server-side limits.

```powershell
python -m app.cli init-db
python -m app.cli run "Inspect the synthetic research workflow sample"
```

The first command applies application migrations and initializes the separate LangGraph checkpoint tables. The second uses the standalone Phase 2 CLI harness to execute a fixture run synchronously, returning its steps, attempts, usage counters and cited Markdown report. Copy the returned run ID to retrieve or resume that CLI run:

```powershell
$runId = 'your-run-id'
python -m app.cli show $runId
python -m app.cli execute $runId
```

### Background API and worker

With the same environment and database initialized, start these commands in three separate terminals from `backend/`. On Windows use the solo pool for local development. Linux/Docker worker execution can use the default prefork pool with one slot.

```powershell
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
python -m celery -A app.worker:celery_app worker --pool=solo --concurrency=1 --loglevel=INFO
python -m celery -A app.worker:celery_app beat --loglevel=INFO --schedule ../.cache/celerybeat-schedule
```

Create the repository's ignored `.cache` directory before launching Beat if it does not exist. Beat enqueues a reconciliation task every five seconds. PostgreSQL retains a dispatch record for runnable runs, with a 15-second publication lease covering failed, interrupted or ambiguous Redis delivery. Reconciliation skips expired leases while the same database has a granted execution advisory lock for the run. An expired lease is eligible again when execution ownership is released or lost.

Use the interactive documentation at `http://127.0.0.1:8000/docs` or another PowerShell session to submit a run:

```powershell
$run = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/v1/runs `
    -ContentType 'application/json' -Body '{"objective":"Inspect the synthetic research workflow sample"}'
$url = "http://127.0.0.1:8000/api/v1/runs/$($run.id)"
Invoke-RestMethod -Uri $url
```

The worker persists the plan and suspends the run in `awaiting_approval`. Fetch the run again when that status is reached, then approve the exact request ID:

```powershell
$details = Invoke-RestMethod -Uri $url
Invoke-RestMethod -Method Post -Uri "$url/approvals/$($details.approval.id)/decision" `
    -ContentType 'application/json' -Body '{"decision":"approve"}'
Invoke-RestMethod -Uri $url
curl.exe -N "$url/events" -H "Last-Event-ID: 0"
```

Use `reject` to terminate an awaiting run. The `pause`, `resume` and `cancel` POST endpoints live beneath the same run URL. Running pause/cancel requests are persisted as control intents and take effect at a safe boundary. Approval and paused time are excluded from the active execution limit. The normal API returns HTTP 409 for requests to the old synchronous `execute` endpoint. Use the CLI to execute legacy offline runs.

The SSE stream uses per-run sequence IDs and contains operational metadata. Reconnect using `Last-Event-ID` or `?after=<sequence>` to replay missed events. The stream closes when the run is terminal and all events have been sent. Keep the API on loopback.

## Tests and checks

From `backend` with the project environment active:

```powershell
python -m pytest -q
ruff check app alembic tests
ruff format --check app alembic tests
mypy app tests
```

The default tests use an in-memory checkpoint saver and SQLite application ledger. Set `AGENTFLOW_TEST_DATABASE_URL` and `AGENTFLOW_TEST_REDIS_URL` to separate, disposable test services and rerun `python -m pytest -q` to include the PostgreSQL/Redis integrations. They exercise migration, checkpoint recovery, connection-loss fencing, reconciliation of interrupted publication, duplicate delivery and approval through a real Celery worker. The tests leave records in the dedicated database.
