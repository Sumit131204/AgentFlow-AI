<h1 align="center">AgentFlow AI</h1>

<p align="center"><strong>Plan research, approve the sources and trace each published finding back to its evidence.</strong></p>

<p align="center">
  <a href="https://github.com/Sumit131204/AgentFlow-AI/actions/workflows/foundation.yml"><img alt="MVP verification on main" src="https://github.com/Sumit131204/AgentFlow-AI/actions/workflows/foundation.yml/badge.svg?branch=main"></a>
  <img alt="Python 3.12" src="https://img.shields.io/badge/Python-3.12-3776AB?logo=python&amp;logoColor=white">
  <img alt="LangGraph orchestration" src="https://img.shields.io/badge/LangGraph-orchestration-1C3C3C">
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-API-009688?logo=fastapi&amp;logoColor=white">
  <img alt="React and TypeScript" src="https://img.shields.io/badge/React-TypeScript-3178C6?logo=react&amp;logoColor=white">
</p>

A research brief needs more than an answer in a chat window. A reader needs to see which sources were consulted, which sentence supports a claim and what scope was approved.

AgentFlow AI turns an objective into a **reviewable, resumable workflow**. You approve the plan before retrieval. Separating analysis, writing and review lets the reviewer flag problems for a rewrite, while application code checks the citations independently. Close the browser and you can still return to the saved plan, evidence, costs and Markdown report.

**Phase 7 MVP** · Trusted local use · The [guided demo](#quick-demo) needs no model credentials.

![AgentFlow AI workspace with the solar research objective, a permitted source and the six workflow roles](docs/assets/screenshots/new-workflow.png)

## Contents

[Features](#features) · [Getting started](#getting-started) · [Quick demo](#quick-demo) · [Screenshots](#screenshots) · [Architecture](#architecture) · [Workflow](#workflow) · [Technology stack](#technology-stack) · [Model providers](#model-providers) · [API](#api) · [Repository layout](#repository-layout) · [Verification](#verification) · [Performance and limits](#performance-and-limits) · [Security and recovery](#security-and-recovery) · [Roadmap](#roadmap) · [Author and license](#author-and-license)

## Features

| Capability | What you can inspect or control |
| --- | --- |
| Human supervision | Review tasks and requested URLs, approve or reject a plan, pause, resume or cancel a run. Expanding scope creates a new run requiring approval. |
| Evidence retrieval | Restrict research to permitted sources. Search a run-scoped ChromaDB index and follow citation IDs to stored excerpts. |
| Quality review | Inspect reviewer feedback, a bounded rewrite and independent checks for missing or unsupported citations. |
| Durable execution | Follow live Server-Sent Events (SSE), reopen saved runs and recover from worker interruptions using PostgreSQL checkpoints. |
| Usage and export | Inspect model attempts, token counts and estimated costs by agent. Download a validated report as Markdown. |

**Potential uses** include comparing technical documentation, preparing a literature review from accessible articles, or assembling a competitor or market brief from approved public pages. These uses require suitable sources and a compatible live model. The bundled example exercises the software with fixed data.

## Getting started

Use PowerShell on Windows, Git, Docker Desktop running Linux containers with WSL 2, and Node.js **22.19.0** with npm **10.9.3**. Use Docker Compose **2.20.2 or later**. Keep ports 8000 and 5173 free. Docker supplies Python and the data services. The initial setup needs network access for dependencies and images.

### 1. Start the backend

```powershell
git clone https://github.com/Sumit131204/AgentFlow-AI.git
Set-Location AgentFlow-AI

if (!(Test-Path .env)) {
    "POSTGRES_PASSWORD=$([guid]::NewGuid().ToString('N'))" | Set-Content -Encoding ascii .env
}

docker compose config --quiet
docker compose up --build -d --wait --wait-timeout 120
docker compose ps
Invoke-RestMethod http://127.0.0.1:8000/health
Invoke-RestMethod http://127.0.0.1:8000/health/ready
```

Keep the ignored `.env` and the same database password for the lifetime of the PostgreSQL volume. Shell variables override the file. Compose runs Alembic migrations and initializes LangGraph checkpoints before starting the API and workers. Readiness should return `status` and `database` both set to `ok`.

### 2. Start the frontend

```powershell
Set-Location frontend
npm ci --no-audit --no-fund
npm run dev
```

Open the [workspace](http://127.0.0.1:5173) or the [interactive API docs](http://127.0.0.1:8000/docs). Use the exact loopback addresses shown here.

### 3. Stop or restart

Stop Vite with **Ctrl+C**. From the repository root, `docker compose down` stops the services and **keeps named volumes**. To restart from the root, run the following commands.

```powershell
docker compose up --build -d --wait --wait-timeout 120
Set-Location frontend
npm run dev
```

> [!WARNING]
> Adding `-v` to `docker compose down` permanently deletes the project's database, broker and vector-store volumes, including saved research history.

## Quick demo

1. Choose **New workflow** and enter **How do solar panels convert sunlight into electricity?**
2. Click **Add source**, enter `fixture://solar` and select `mock/fixture-v1`. Click **Create workflow**.
3. Review the proposed tasks and confirm the only request is for the solar fixture. Click **Approve plan**.
4. Follow the **Event timeline** and **Agent execution**. Inspect **Usage & cost** for the run and individual calls.
5. When the quality review passes, click **[E1]** in the report. Compare the claim with the recorded sentence, “Solar panels convert sunlight into electricity.”
6. Choose **Download Markdown**. Open **Run history** and select the same objective to revisit the report.

The mock provider uses deterministic responses. This demonstrates approval, retrieval, orchestration and publication without genuine LLM reasoning or live internet research.

## Screenshots

These views come from the running Windows fixture demo. Click an image to inspect it at full size.

| Plan approval | Live event timeline |
| :--- | :--- |
| [![Plan awaiting a decision with the solar request and four proposed tasks](docs/assets/screenshots/plan-approval.png)](docs/assets/screenshots/plan-approval.png) | [![Live stream of supervisor and planner attempts up to the approval request](docs/assets/screenshots/live-timeline.png)](docs/assets/screenshots/live-timeline.png) |
| Check the scope before any retrieval. | Follow numbered events while the workflow waits for a decision. |

| Usage and cost | Published report |
| :--- | :--- |
| [![Mock token estimates by agent and per invocation with zero API charges](docs/assets/screenshots/usage-and-cost.png)](docs/assets/screenshots/usage-and-cost.png) | [![Reviewed solar report with E1 citations and the supporting source excerpt](docs/assets/screenshots/cited-report.png)](docs/assets/screenshots/cited-report.png) |
| Inspect the four mock model calls in this source-backed run. | Follow a citation to evidence or download Markdown. |

<details>
<summary>Run history · completed reports and a plan awaiting approval</summary>

![Saved solar and wind fixture runs with status, model and timestamps](docs/assets/screenshots/run-history.png)

</details>

## Architecture

FastAPI records the run and its pending dispatch in PostgreSQL. Redis carries work to Celery. The worker runs the LangGraph supervisor and agents, while the API streams persisted events back to the browser. The database remains the source of truth across restarts.

```mermaid
flowchart TB
    UI["React + TypeScript"] -->|Objective and human decision| API["FastAPI"]
    API -->|SSE| UI
    API <-->|Runs, approvals and events| DB[("PostgreSQL")]
    API -->|Dispatch| Redis[("Redis broker")]
    Beat["Celery Beat"] -->|Reconciliation tasks| Redis
    Redis --> Worker["Celery worker"]
    Worker <-->|Checkpoints and attempts| DB
    Worker --> Graph["LangGraph supervisor"]
    Graph --> Planner["Planner"]
    Graph -->|After human approval| Research["Researcher"]
    Research --> Tools["Controlled fixture and HTTP tools"]
    Research <-->|Index and retrieve| Vector[("ChromaDB")]
    Graph --> Authors["Analyst, Writer and Reviewer"]
    Planner --> Adapter["Model provider interface"]
    Authors --> Adapter
    Adapter --> Models["Mock / OpenAI / Anthropic"]
```

For a source-backed run, the worker reads the saved approval before calling a research tool. That step needs no model invocation.

**Semantic memory.** ChromaDB ranks chunks within the current workspace and run. The worker resolves matching IDs against the evidence in PostgreSQL. The demo uses deterministic word hashing. The [optional local embedding setup](backend/README.md#source-backed-research) supports learned embeddings and requires separate provisioning. See the [architecture notes](docs/ARCHITECTURE.md) for service boundaries.

## Workflow

```mermaid
flowchart TD
    A["Research objective"] --> B["Plan tasks and sources"]
    B --> C{"Approve?"}
    C -->|Reject| X["No publication"]
    C -->|Approve| D["Retrieve approved sources"]
    D --> E["Select relevant evidence"]
    E -->|No usable evidence| X
    E -->|Evidence found| F["Analyze and check citations"]
    F -->|Invalid citations| X
    F -->|Valid| G["Write report"]
    G --> H["Quality review"]
    H --> V["Validate citations"]
    V --> I{"Pass?"}
    I -->|Yes| J["Publish validated Markdown"]
    I -->|No| K{"Rewrite left?"}
    K -->|One rewrite| G
    K -->|Exhausted| X
```

Cancellation, an unrecoverable error or an exhausted execution budget stops the run without publication.

| Role | Responsibility |
| --- | --- |
| Supervisor | Routes the graph using recorded outputs, review decisions and remaining limits. |
| Planner | Proposes the ordered tasks and reproduces the requested research scope for approval. |
| Researcher | Retrieves permitted sources, records gaps and selects evidence for the run. |
| Analyst | Produces findings with evidence IDs, limitations and uncertainty markers. |
| Writer | Builds the report from the plan, analysis and evidence, incorporating review feedback on revision. |
| Reviewer | Checks the draft and returns a decision with issues. Application code independently validates the citations. |

## Technology stack

| Area | Tools and purpose |
| --- | --- |
| AI and orchestration | LangGraph controls transitions and checkpoints. Pydantic validates typed agent outputs. |
| Backend | Python 3.12, FastAPI and HTTPX handle the API, event streams and outbound requests. |
| Frontend | React, TypeScript, Vite and Tailwind CSS provide the workspace, timeline and report viewer. |
| Persistence and retrieval | PostgreSQL stores runs and evidence. SQLAlchemy and Alembic manage application data and migrations. ChromaDB ranks evidence chunks. |
| Background processing | Redis transports Celery tasks. Beat schedules reconciliation for work that needs redispatch. |
| Development and testing | Docker Compose runs local services. GitHub Actions runs Pytest, Vitest, static checks and Playwright browser acceptance. |

## Model providers

Choose a single model per run. The default Compose setup works without provider credentials.

| Provider | Selection | Requirements |
| --- | --- | --- |
| Mock | `mock/fixture-v1` | Local deterministic fixtures, no key or API charges. |
| OpenAI | `openai/your-model` | Chat Completions with JSON mode and `max_completion_tokens`. |
| Anthropic | `anthropic/your-model` | Messages API with forced tool choice for structured output. |

For optional live use, replace the model IDs and supply only the needed keys to **both `api` and `worker`** through a private Compose override outside the repository. Preserve each service's existing environment. The root `.env` alone does not forward these settings. Never expose keys through `VITE_` variables.

```dotenv
AGENTFLOW_MODELS='{"allowlist":{"openai/your-model":null,"anthropic/your-model":null}}'
AGENTFLOW_MODELS__OPENAI_KEY=<private-openai-key>
AGENTFLOW_MODELS__ANTHROPIC_KEY=<private-anthropic-key>
```

The model list checks local configuration. **Live compatibility and billing remain unverified.** Providers receive the objective, context, source URLs and relevant evidence. Calls can incur charges. A `null` rate means pricing is unknown. See the [backend guide](backend/README.md#model-selection-and-usage) for dated rates and explicitly authorized smoke checks.

## API

The [FastAPI explorer](http://127.0.0.1:8000/docs) shows request and response schemas. Prefix the paths below with `/api/v1`. The liveness and SQL readiness checks use `/health` and `/health/ready` directly.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/models` | List configured model IDs, output modes and rates. |
| POST | `/runs` | Submit an objective, model, optional context and sources. Returns HTTP 202 and a run ID. |
| GET | `/runs` | Page through run history using `page` and `size`. |
| GET | `/runs/{run_id}` | Inspect state, plan, attempts, usage and evidence. |
| GET | `/runs/{run_id}/events` | Stream SSE events. Resume with `after` or `Last-Event-ID`. |
| POST | `/runs/{run_id}/approvals/{approval_id}/decision` | Send `{"decision":"approve"}` or `{"decision":"reject"}`. |
| POST | `/runs/{run_id}/pause`, `/runs/{run_id}/resume`, `/runs/{run_id}/cancel` | Control execution at safe boundaries. |
| POST | `/runs/{run_id}/retry`, `/runs/{run_id}/expand` | Create a linked retry or a new run with additional sources. |
| GET | `/runs/{run_id}/report` | Read a validated report with review and citation metadata. |
| GET | `/runs/{run_id}/report/export` | Download the report as Markdown. |

## Repository layout

```text
AgentFlow-AI/
├── .agents/skills/            # phase-verifier and issue-resolver
├── .github/
│   ├── scripts/               # CI readiness checks and tests
│   └── workflows/foundation.yml
├── backend/
│   ├── app/
│   │   ├── main.py            # FastAPI routes and SSE
│   │   ├── workflow.py        # LangGraph supervisor and agents
│   │   ├── contracts.py       # Typed outputs, limits and citation checks
│   │   ├── providers.py       # Provider contract, configuration and mock
│   │   ├── live.py            # OpenAI and Anthropic HTTP adapters
│   │   ├── research.py        # Source collection
│   │   ├── tools.py           # URL policy and bounded retrieval
│   │   ├── memory.py          # Embeddings and ChromaDB retrieval
│   │   ├── store.py           # Durable run state and accounting
│   │   └── worker.py          # Celery execution and reconciliation
│   ├── alembic/versions/
│   └── tests/
├── frontend/
│   ├── src/                   # React workspace and component tests
│   ├── acceptance.mjs         # Chrome workflow checks
│   ├── benchmark.mjs          # Sequential fixture measurements
│   └── smoke.mjs              # Restart and persistence checks
├── docs/                      # Architecture, release evidence and screenshots
└── compose.yaml
```

See the [project specification](PROJECT_SPEC.md), [roadmap](ROADMAP.md) and [verification history](PROGRESS.md) for requirements and delivery milestones.

## Verification

The [MVP verification workflow](.github/workflows/foundation.yml) passed on [application commit `bc26fc8`](https://github.com/Sumit131204/AgentFlow-AI/actions/runs/51246162357) on **December 23, 2026**. The subsequent [Phase 7 checkpoint `54e6bc0`](https://github.com/Sumit131204/AgentFlow-AI/actions/runs/51247376299) also passed. These are historical results. The badge at the top tracks `main`.

| Check | Recorded result |
| --- | --- |
| Backend | 167 Pytest tests passed with PostgreSQL, Redis, ChromaDB and fresh migrations. Six additional CI readiness tests passed. |
| Frontend | 19 Vitest tests passed. TypeScript and the Vite production build succeeded. |
| Static checks | Ruff lint and formatting, mypy, ESLint and Prettier passed. |
| Recovery | The restart smoke test preserved approval state, completed the mock run and rebuilt its index. |
| Browser | Chrome reconnected after an API restart with 30 contiguous events. Acceptance covered report bytes, citation E1, history, rejection, pause, resume, cancellation and retry. |

[Backend test setup](backend/README.md#tests-and-checks) · [Browser and restart checks](docs/RELEASE.md#local-operations) · [Hosted results](PROGRESS.md#final-hosted-verification)

## Performance and limits

**Measured on Windows, December 22, 2026.** After one warm-up, 20 sequential approved fixture workflows ran on a machine with 16.54 GB of RAM and a 7.46 GiB Docker limit. The target is a 16 GB Windows laptop with one Celery execution slot.

| Loopback HTTP request | Samples | p95 | Maximum |
| --- | ---: | ---: | ---: |
| Create a run | 20 | 16.9 ms | 26.7 ms |
| Read run details during execution | 321 | 16.1 ms | 33.4 ms |

Five snapshots showed **387–453 MiB** combined across six containers. The worker reached 205 MiB and about one CPU core. These [measurements](docs/RELEASE.md#measurements-and-limits) exclude host and Docker VM overhead. They measure API responsiveness and sampled memory only. They do not establish peak usage, concurrent throughput, SSE latency or live model speed.

| Configured default | Limit |
| --- | --- |
| Run | 600 active seconds, 24 step attempts, 16 model calls and 40,000 tokens |
| Generation | 60 seconds per call, up to 2,048 output tokens, two attempts per step and one report revision |
| Retrieval | Five permitted sources, 12 tool calls, 30 seconds per request, 500-character chunks and up to three retrieved chunks |

The workflow reserves estimated input and maximum output before a call, then reconciles reported usage. Unknown usage retains a conservative reservation. Dated model rates produce cost estimates. Check the provider invoice for actual charges. Mock counts are byte-based estimates with zero API cost.

## Security and recovery

- **Local access.** This MVP has no user authentication or tenant isolation. Anyone with local access can read and control runs. Keep the UI and API on loopback. Browser origin checks do not authenticate users.
- **Network access.** Each HTTP request and redirect must remain in the approved scope. The fetcher checks resolved IPs and connects to a vetted address to reduce SSRF risk. It accepts bounded UTF-8 HTML and plain text. PDF ingestion and unrestricted browsing are unsupported.
- **Untrusted content.** Agent instructions separate source data from commands. Typed contracts, tool restrictions and application checks limit the impact of prompt injection. For source-backed factual claims, the validator requires complete matching sentences from cited excerpts. Inferences must be marked uncertain. Readers still need to assess source reliability.
- **Publication.** The viewer renders a limited Markdown format as React text and citation controls. The API checks the stored review, evidence and report again before export.
- **Recovery.** Run locks and checkpoints protect persisted progress. Interrupted calls may still incur charges. Check history before retrying. See [local operations](docs/RELEASE.md#local-operations) for troubleshooting, retention and restart guidance.

## Roadmap

Phase 7 completes the trusted-local MVP. [Later phases](ROADMAP.md#post-mvp-phases) cover authentication, tenant isolation and deployment hardening, followed by additional tools and knowledge sources, parallel workflows and evaluation frameworks. Advanced model routing remains a possible extension. The current workflow uses one model selection per run.

## Author and license

**Sumit Kumar** · [GitHub](https://github.com/Sumit131204) · [Repository](https://github.com/Sumit131204/AgentFlow-AI)

This repository intentionally has no project-level open-source license. Third-party dependencies retain their respective licenses and notices.
