# Phase 2 — Offline research workflow

## Local verification (PowerShell)

Prerequisites are Python 3.12, `uv` and a running PostgreSQL instance with a dedicated development database and credentials. The mock workflow requires no model API keys or external research access.

From the repository root:

```powershell
uv venv --python 3.12 .venv
uv pip install --python .venv\Scripts\python.exe -r backend\pyproject.toml --extra dev
Set-Location backend
..\.venv\Scripts\Activate.ps1
```

Provide `AGENTFLOW_DATABASE_URL` in the current shell as a `postgresql://` connection URI for the development database. Use a locally configured database user and URL-encode any reserved characters in the password. Optional settings such as `AGENTFLOW_LIMITS__MAX_STEPS` can lower the server-side limits.

```powershell
python -m app.cli init-db
python -m app.cli run "Inspect the synthetic research workflow sample"
```

The first command applies application migrations and initializes the separate LangGraph checkpoint tables. The second creates and executes a fixture run, returning the persisted steps, attempts, usage counters and Markdown report with the `fixture://workflow-sample` citation. Copy the returned run ID to retrieve or resume that same run after a restart:

```powershell
$runId = 'your-run-id'
python -m app.cli show $runId
python -m app.cli execute $runId
```

The API development harness can also be used locally:

```powershell
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Use the interactive documentation at `http://127.0.0.1:8000/docs` or open a second PowerShell session:

```powershell
$run = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/v1/runs `
    -ContentType 'application/json' -Body '{"objective":"Inspect the synthetic research workflow sample"}'
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/v1/runs/$($run.id)/execute"
Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/runs/$($run.id)"
```

The execute endpoint runs the local graph synchronously. The fixture is explicitly synthetic and the report identifies its scope and limitations. Human approval, asynchronous dispatch and workflow lifecycle controls are scheduled for Phase 3. Keep this development API on loopback.

## Tests and checks

From `backend` with the project environment active:

```powershell
python -m pytest -q
ruff check app alembic tests
ruff format --check app alembic tests
mypy app tests
```

The default tests use an in-memory checkpoint saver and SQLite application ledger. Set `AGENTFLOW_TEST_DATABASE_URL` to a separate, disposable PostgreSQL database and rerun `python -m pytest -q` to include the integration test. It applies migrations, creates a fixture run, interrupts it after a committed step and confirms restart recovery using new application and checkpoint database connections. The test leaves its run records in the dedicated test database.
