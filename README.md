# AgentFlow AI local foundation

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

Open http://127.0.0.1:5173. Vite proxies the readiness request to FastAPI. The page checks the API and migrated runs table on load and on retry. The production build requires a same-origin reverse proxy for /health/ready when served separately.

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
