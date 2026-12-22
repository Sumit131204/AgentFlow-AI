# AgentFlow AI local research workspace

Use Docker with Linux containers and modern Compose v2 supporting `--wait`, Node 22.19.0 and npm 10.9.3. Allow loopback ports 8000 and 5173 and network access for initial package and image downloads. Python 3.12 runs inside Compose. For host backend checks follow [backend setup](backend/README.md).

Run in PowerShell from the repository root. On first use generate a private, URL-safe database password. Keep the same ignored root .env for the lifetime of the PostgreSQL volume. If the file exists, ensure it contains POSTGRES_PASSWORD with a random hex value. Shell variables override the file.

```powershell
if (!(Test-Path .env)) {
    "POSTGRES_PASSWORD=$([guid]::NewGuid().ToString('N'))" | Set-Content -Encoding ascii .env
}
docker compose config --quiet
docker compose up --build -d --wait --wait-timeout 120
docker compose ps
Invoke-RestMethod http://127.0.0.1:8000/health
Invoke-RestMethod http://127.0.0.1:8000/health/ready
Set-Location frontend
npm ci
npm run dev
```

Open http://127.0.0.1:5173. Enter an objective, choose `mock/fixture-v1` and optionally add `fixture://solar` as an allowed source. Review the proposed tasks and scope, approve the plan and follow the event timeline. Use **Download Markdown** after successful review. Revisit saved runs from **Run history**. Rejection and cancellation end a run. Retry creates a linked new run.

Vite proxies `/health/ready` and `/api/v1` to FastAPI. A separately served build needs a same-origin reverse proxy for both paths with event-stream buffering disabled. Keep the app on loopback. External models need the [backend configuration](backend/README.md) and receive the submitted context and evidence. Never put provider credentials in frontend settings.

Compose applies Alembic and checkpoint initialization before starting the API, one prefork worker and Beat. PostgreSQL, Redis and ChromaDB use internal service names and named volumes. Compose supplies AGENTFLOW_DATABASE_URL, AGENTFLOW_REDIS_URL and AGENTFLOW_MEMORY__HOST/PORT. Models and embeddings use local fixtures. No provider keys are needed. Only use this unauthenticated setup for trusted local development.

## Verification and shutdown

Stop Vite with Ctrl+C first. From frontend run the following on a disposable local stack. The smoke test starts Vite, creates and approves a synthetic mock run, restarts the database and application services, checks persistence and rebuilds the run index. It leaves the test record in the stack.

```powershell
npm run format
npm run lint
npm test
npm run build
node smoke.mjs
Set-Location ..
docker compose down
```

Normal shutdown keeps the data. Use `docker compose down -v` only to permanently discard this project's PostgreSQL, broker and ChromaDB volumes.

### Browser acceptance

With the development stack stopped, use a fresh disposable project from the repository root after `npm ci` in frontend. Requires locally installed Chrome. This starts its own Vite server, interrupts the test API and worker and writes screenshots under `.cache/phase6`. Run in a separate PowerShell session to isolate the Compose project name.

```powershell
$env:COMPOSE_PROJECT_NAME = "af6$([guid]::NewGuid().ToString('N'))test"
docker compose up --build -d --wait --wait-timeout 120
Set-Location frontend
node acceptance.mjs
Set-Location ..
docker compose down -v
```

## Local operations and release verification

Use a current Docker Desktop with Compose 2.20.2 or newer for health check start intervals. The verified environment used Compose 5.8.1. The [release checklist](docs/RELEASE.md) maps MVP requirements to tests and measurements. AgentFlow AI is published without an open-source project license. Third-party dependencies retain their own licenses.

- **Trust boundary** — Anyone with local access can read and control all runs. Keep both listeners on 127.0.0.1, avoid tunnels or shared machines, and use the exact browser address above. Vite proxies requests on the same origin. The API permits browser writes from http://127.0.0.1 on ports 5173 and 8000. It grants no cross-origin read access. CLI calls without Origin remain possible. This provides no user authentication.
- **Secrets** — Compose defaults to mock models and fixture embeddings. Root .env supplies Compose interpolation only. For optional live use, pass the model allowlist and required key variables from the [backend guide](backend/README.md) into both api and worker through a private local Compose override outside the repository. Preserve the existing database, Redis and memory settings. Never use VITE_ variables for secrets. Docker administrators can inspect container environments. Avoid sharing rendered Compose configuration, logs or reports.
- **Restart** — From the same project directory with the same password, run `docker compose up --build -d --wait --wait-timeout 120` and restart Vite. Check history before resubmitting. Approval and paused states require operator input. For queued or interrupted work allow the 15-second publication lease and five-second Beat cycle after service recovery. In-flight provider calls can incur charges even if their results were lost.
- **Diagnosis** — Check `docker compose ps -a` and `docker compose logs --tail 50 migrate worker beat api` locally. A successful migrate exits with code 0. A 503 indicates SQL readiness failure. Check the original volume password and migration logs. For missing progress check Redis, worker ping and Beat, then reload to replay persisted events. Check Chroma health and use `docker compose exec worker python -m app.cli rebuild-memory RUN_ID` for a degraded index. Do not manually edit checkpoints or dispatch rows.
- **Retention** — Runs, approvals, excerpts, reports, usage, events and checkpoints remain until manual cleanup. Before using the destructive volume command above, verify the project name and volumes with `docker compose ps -a` and `docker volume ls`. Remove downloaded reports, screenshots and backups separately if required. Keep credentials out of objectives, source URLs and context.

For a release rehearsal use the disposable browser project above. From frontend, run `node smoke.mjs`, `node acceptance.mjs` and `node benchmark.mjs` in that order before teardown. The smoke test recreates the disposable containers with existing volumes. The benchmark automatically approves 21 local fixture plans. Monitor with `docker stats` in another console. Never point these checks at an existing data stack.
