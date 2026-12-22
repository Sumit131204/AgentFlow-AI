# Phase 7 local release evidence

Baseline `745af9f` plus the Phase 7 working changes, Windows, 2026-12-22. See [setup and recovery](../README.md), [configuration](../backend/README.md) and [service boundaries](ARCHITECTURE.md).

## Roadmap verification

| Criterion | Result and evidence |
| --- | --- |
| Fresh deployment and mock workflow | PASS. Exported tracked files into an isolated directory, applied the scoped changes, generated a separate password and used fresh Compose volumes. Node 22.19, npm ci, Docker Desktop Linux containers, PostgreSQL 17.9 at 0004_research, Redis 7 and Chroma 1.1.1. Chrome exercised the solar fixture, persisted approval, report, E1 citation, exact Markdown bytes, reload and history. |
| Automated checks and CI configuration | PASS locally. Commands below exited 0. The Actions YAML parsed and now runs the full suite with three disposable services, Compose smoke and Chrome acceptance. Hosted execution is unverified until a push or PR. |
| Failure recovery | PASS. Tests below include both failed delivery and lost acknowledgment, interruption before checkpoint, stale-owner fencing and cancellation during finalization. Real restart preserved approval and allowed completion and re-indexing. |
| Latency and resources | PASS for local fixtures. Both p95 measurements were below 500 ms. See measurement limits below. |
| Requirements and operations | PASS for the local MVP. See coverage below and README for clean setup, troubleshooting, retention and deletion. The maintainer has withdrawn the previous project license approval and authorized publication without an open-source project license. |

## Publication licensing verification

Before publication, confirm that the project has no root license file or active project-level licensing declarations in documentation, badges, package metadata or source headers. Preserve third-party licensing metadata, copyright notices and applicable attributions. The maintainer has explicitly approved publication without an open-source project license.

## Verification commands

- Fresh Python 3.12.4 environment with `uv pip install --offline -r backend/pyproject.toml --extra dev` using cached packages and an explicit target interpreter. `uv pip check` verified 76 packages using the repository cache. Docker reused its Python dependency layer. Python direct dependencies are pinned. Transitive Python dependencies and base image tags can change. The frontend uses package-lock.json.
- From backend with dedicated test URLs and Chroma port as in CI, `python -m pytest -q` passed 167 with no skips and one Starlette/AnyIO deprecation warning. `ruff check app alembic tests`, `ruff format --check app alembic tests` and `mypy app tests` passed.
- From frontend, `npm ci --no-audit`, `npm run format`, `npm run lint`, `npm test` (13 passed), `npm run build` (TypeScript and Vite, ignored lucide-react use-client directives). Offline npm cache initially lacked a package. A normal install succeeded. Windows automatic CRLF conversion failed the initial format check. Re-export with the LF rule passed.
- `docker compose config --quiet`, `docker compose up --build -d --wait --wait-timeout 120`, `node smoke.mjs`, `node acceptance.mjs`, `node benchmark.mjs`. Chroma's installed probe rejected a missing endpoint on the same listening socket. Recreating containers retained the same approval ID. Chrome reconnected across API restart with 30 contiguous unique events. Only 127.0.0.1:8000 was published by Docker. Vite served 127.0.0.1:5173.

## Specification coverage

Paths below refer to backend/tests unless marked frontend.

| Requirement | Verification |
| --- | --- |
| Submission, history, states, linked retry, export eligibility | test_lifecycle.py, test_workflow.py and frontend/acceptance.mjs cover validation, history, all seven states, terminal conflicts, report tampering and linked retry. |
| Six agents, structured contracts, routing, revision, report sections and review | test_workflow.py covers all agents, bounded invalid output, failed reviews, missing evidence and revision. test_research.py covers unsupported claims and citation checks. Review cannot guarantee factual accuracy. |
| Typed tools, approval scope, evidence ownership and hostile data | test_tools.py covers IPv4/IPv6, mixed DNS, literal connection pinning with TLS hostname, redirects, cookies, payload bounds, encodings and media types. Compressed research responses are refused. test_research.py covers changed scope, hostile fixtures, gaps and wrong workspace. Scope expansion needs a new approved run. |
| Semantic memory | test_research.py exercises scoped rebuild, embedding failure and PostgreSQL recovery. app/memory.py resolves returned IDs only against authorized records. The browser workflow used the real Chroma API with deterministic fixture vectors. |
| Approvals, controls, durability and errors | test_lifecycle.py covers rejection, pause, resume, active cancellation, finalization race, publication lease and replay. test_postgres.py terminates the lock connection, rejects stale writes, restarts from checkpoint and exercises duplicate Redis delivery. Recovery requires PostgreSQL, Redis, Beat and worker availability. |
| Models, usage and limits | test_providers.py covers both HTTP provider contracts with mock transports, timeouts, rate limits, permanent failures, malformed responses, partial usage, missing prices and historical snapshots. test_workflow.py checks reservations, unknown usage, interruption, retries and deadlines. Defaults are 24 steps, 16 calls, 40,000 tokens, one revision, two attempts, 60 s LLM, 30 s research, 600 s active, 12 tool attempts and five URLs. |
| Progress, logs, report safety and frontend | test_lifecycle.py checks run, agent, step and attempt correlation without task text. Persisted events are authoritative even if a transaction rolls back after logging. Frontend useRun and Report tests plus Chrome cover reconnect, deduplication, inert markup and export. |
| Configuration, security and local persistence | test_settings.py, test_workflow.py and test_providers.py cover invalid configuration, origin rejection and sanitized API, event and log output. Reviewed Docker copy rules, ignored env files, active bundle and reachable Git history for common provider/token, password and private key patterns. No exposed credentials identified. Pattern scans cannot exclude every secret format. |
| Architecture and developer experience | Versioned FastAPI routes, validated settings and injected providers, stores and checkpoint savers are exercised by the suites above. Compose uses a single Uvicorn worker and one Celery prefork slot. See README for operations. |

## Measurements and limits

One warm-up followed by 20 sequential approved fixture workflows. Node measured loopback HTTP through JSON parsing with the nearest-rank percentile. Progress samples are run detail reads during planning and execution, including boundary reads. These are independent of SSE delivery latency.

| Request | Samples | p95 | Maximum |
| --- | ---: | ---: | ---: |
| POST /api/v1/runs | 20 | 16.9 ms | 26.7 ms |
| GET /api/v1/runs/{id} | 321 | 16.1 ms | 33.4 ms |

Windows reported 16.54 GB physical memory and Docker reported a 7.46 GiB limit. Five docker stats snapshots around restart and execution showed roughly 387–453 MiB combined across the six services. Worker samples reached 205 MiB and approximately one CPU core. This excludes Chrome, Vite, Docker VM overhead and other host processes. Samples do not establish peak memory, long-term growth or concurrent throughput.

Live provider availability, actual billing, tokenizer behavior, public web retrieval and optional Ollama embeddings were not tested against external services. No paid calls were authorized. Use the backend guide for separately approved provider checks. Hosted CI remains pending. The local MVP is unauthenticated and unsuitable for public or shared deployment.
