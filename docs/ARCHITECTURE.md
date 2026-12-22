# AgentFlow AI architecture

## 1. Architectural approach

Use a modular Python backend with HTTP API and background worker entry points built from the same codebase. LangGraph coordinates agent execution. PostgreSQL persists application records and graph checkpoints. Redis transports Celery jobs, and ChromaDB provides a rebuildable semantic retrieval index. The React frontend consumes the API.

The MVP assumes one local operator and one active worker execution slot by default. The architecture keeps state and execution boundaries explicit so later phases can add tenant isolation and controlled concurrency.

## 2. System context

```mermaid
flowchart LR
    U[Local operator] --> UI[React web UI]
    UI <-->|HTTP and SSE| API[FastAPI]
    API --> PG[(PostgreSQL)]
    API --> R[(Redis broker)]
    B[Celery scheduler] --> R
    R --> W[Celery worker]
    W --> G[LangGraph orchestrator]
    G --> A[Six agent nodes]
    A --> P[LLM provider adapter]
    A --> T[Research tool dispatcher]
    A --> M[Memory service]
    P --> L[OpenAI / Anthropic / mock]
    T --> S[Approved public sources / fixtures]
    G --> PG
    W --> PG
    M --> C[(ChromaDB)]
    M --> PG
```

| Component | Responsibilities and boundaries |
| --- | --- |
| React/TypeScript/Tailwind | Input forms, task history, timeline, approvals, controls, usage and report display. Uses the API for all persistent data and model selection. |
| FastAPI | Validate requests, enforce local access policy, create runs and control intents transactionally, publish/recover dispatch requests, serve history, events and Markdown exports. |
| Celery worker | Acquire execution ownership, run resumable graph slices, persist outcomes and reconcile dispatch/checkpoint state. |
| Celery scheduler | Trigger periodic lightweight reconciliation and redispatch of runnable work. Uses the same backend image and configuration. |
| LangGraph | Manage typed graph state, agent delegation, guarded conditional transitions and persistent interrupt/resume boundaries. |
| PostgreSQL | Durable application and workflow records, usage reservations, audit events, dispatch records and graph checkpoints. |
| Redis | Broker for Celery tasks. Loss of broker messages is recoverable from persisted runnable work. |
| ChromaDB | Semantic index for scoped evidence and report content. Rebuild from PostgreSQL records when needed. |
| Provider adapters | OpenAI, Anthropic and mock implementations with normalized structured responses, usage, timeout and error semantics. |
| Research tools | Registered read-only operations. Validate arguments, approval, permitted scope, network destination and execution budgets independently of LLM instructions. |

## 3. Proposed repository structure

```text
AgentFlow-AI/
  AGENTS.md
  PROJECT_SPEC.md
  ROADMAP.md
  PROGRESS.md
  docs/
    ARCHITECTURE.md
  backend/
    app/
      api/            HTTP contracts, routes, dependency wiring
      core/           Configuration, limits, errors, structured logging
      domain/         Run states, agent contracts, ports, policies
      services/       Lifecycle, approvals, reporting and usage coordination
      orchestration/  Graph, routing guards, checkpoints and execution
      agents/         Supervisor, Planner, Research, Analysis, Writer, Reviewer
      providers/      Model adapters and mock
      tools/          Research registry, dispatcher and retrieval
      memory/         Embedding and scoped retrieval/index adapters
      db/             SQLAlchemy models, repositories and session handling
      workers/        Celery configuration, dispatch and recovery tasks
    alembic/          Application schema migrations
    tests/
  frontend/
    src/
      api/            Typed API client and event stream
      features/       Submission, runs, controls, reports
      components/     Shared UI elements
    tests/
  .github/workflows/  CI configuration
  compose.yaml
  .env.example
  README.md
```

This is the planned layout. Introduce packages as their functionality is implemented. Domain contracts and policies depend only on typed interfaces, while API routes, graph nodes and workers use application services. Infrastructure adapters implement ports and are assembled at the entry points through dependency injection. Keep transaction ownership explicit in application services and pass sessions through repositories when appropriate.

## 4. API and task lifecycle

Proposed API surface uses `/api/v1` for application contracts. Confirm detailed request and response schemas during implementation.

| Method and path | Purpose |
| --- | --- |
| `POST /runs` | Validate objective, source scope and provider/model selection. Persist a run and dispatch record, returning HTTP 202 and a run ID. |
| `GET /runs` | Workspace history ordered by descending creation time and ID. One-based page and size 1–50, returning items and has_more. |
| `GET /runs/{run_id}` | Run status, plan, pending approval/control, usage summary and report metadata. |
| `GET /runs/{run_id}/events` | SSE stream with sequence-based replay from the last observed event ID. |
| `POST /runs/{run_id}/approvals/{approval_id}/decision` | Approve or reject a specific persisted request. |
| `POST /runs/{run_id}/pause` | Request a pause at a safe boundary. |
| `POST /runs/{run_id}/resume` | Schedule continuation from a paused checkpoint. |
| `POST /runs/{run_id}/cancel` | Request terminal cancellation of any nonterminal run. |
| `POST /runs/{run_id}/retry` | Create a new run from failed or cancelled inputs. Its first queued event carries retry_of. |
| `POST /runs/{run_id}/expand` | Create a separate run for a larger set of permitted URLs with fresh plan approval. |
| `GET /runs/{run_id}/report` | Retrieve a completed Markdown report with review and citation metadata. |
| `GET /runs/{run_id}/report/export` | Download the validated Markdown report for a completed run. |
| `GET /models` | List configured provider/model combinations and capabilities with no secrets. |

State transitions follow the specification. Validate every control against the current persisted state and approval/request version. Return explicit conflict errors for invalid or stale transitions. Repeated identical decisions and already-applied control requests should be idempotent. The event stream exposes only safe operational metadata, with report and task content retrieved through their intended API resources.

### Local browser client

Hash routes select submission, history or one persisted run. The React client fetches the authoritative snapshot and reads numbered SSE events with a separate replay cursor. It rejects gaps, ignores duplicate sequences and refetches state after interruptions and control requests. Five bounded reconnect attempts precede manual reconnection. A terminal snapshot alone does not end replay until all its events are displayed.

Report retrieval and export share a read-only eligibility check over the persisted approval, review, draft, evidence and exact Markdown lines. The response body for export comes from the stored report. The viewer interprets only the writer's headings, lists, escaped text and verified citation IDs. Explicit HTTP(S) source links are separate from the report body.

### Task submission and progress flow

1. The API validates inputs/configuration and writes a `queued` run, its settings snapshot, initial event and dispatch record in one database transaction.
2. After commit, a dispatcher enqueues a Celery job carrying the run ID. Periodic reconciliation repairs interrupted delivery or abandoned work from durable records.
3. A worker acquires exclusive execution ownership and loads the graph checkpoint and application run state. It handles pending controls and checks budgets before executing each step.
4. The worker validates and persists step output, invocation accounting and events. The graph continues through checkpointable boundaries, returning control to the worker when suspended or terminal.
5. The API reads persisted events and streams them to connected browsers. A reconnect resumes from the last event sequence, while `GET /runs/{run_id}` returns the authoritative current state. A polling fallback can read run status when streaming is unavailable.
6. Finalization atomically publishes a validated report and terminal status, or records a failure/cancellation. The user can inspect the stored run and export completed reports.

## 5. LangGraph orchestration

```mermaid
flowchart TD
    START([Start or resume]) --> S[Supervisor]
    S -->|Plan needed| P[Planner]
    P --> H{Human approval}
    H -->|Approved| S
    H -->|Rejected| F([Failed])
    S -->|Research task| R[Research]
    R --> S
    S -->|Synthesize evidence| A[Analysis]
    A --> S
    S -->|Draft or revise| W[Writer]
    W --> S
    S -->|Validate draft| V[Reviewer]
    V --> S
    S -->|Pass and citation checks| C([Completed])
    S -->|Revise within budget| W
    S -->|Additional source scope needed| H
    S -->|Unrecoverable or limit reached| F
    S -->|Cancel intent| X([Cancelled])
    S -->|Pause intent| Z([Paused])
    Z -->|Resume| START
```

The Supervisor requests the next action from a fixed set of legal routes. The orchestrator applies deterministic prerequisites, tool permissions, cancellation and budget checks, rejecting invalid routes. It delegates one task at a time for the MVP. The Planner produces an ordered typed plan that is approved before research begins. The Reviewer returns a structured decision and concrete issues, and the Supervisor can request a bounded revision. If a revision requires additional research, it must still meet approval and tool-scope rules.

Approval, pause and cancellation are application-controlled boundaries. Checks occur before and after external operations, including during agent execution between tool calls. No graph node may bypass them. An operation already in flight may take until its configured timeout or earlier safe boundary to stop. Its result cannot advance the workflow after cancellation becomes authoritative. The graph diagram omits such cross-cutting control edges for readability.

### Graph state and agent contracts

Define typed graph state for the run ID, contract/graph version, objective and constraints, plan and task statuses, approved scope reference, evidence IDs, analysis and draft references, review decision, current routing position, step identity and remaining budgets or their authoritative record references.

Keep large documents and detailed records in PostgreSQL and pass references or bounded excerpts in graph state. Rehydrate from repositories when needed. Never serialize credentials into graph state. Validate inputs and outputs for every agent and apply explicit schema/version compatibility rules before resuming a run created under an older graph version.

The provider interface accepts a model selection, role-separated messages, structured output contract, permitted tool definitions, timeout and output limit. It returns validated response data or a normalized error, plus usage metadata and identifiers when available. Provider-specific structured-output differences stay within adapters. Use deterministic fixtures for the mock adapter, including testable error scenarios.

## 6. Persistence and ownership

The application schema is managed using SQLAlchemy and Alembic. Database-backed LangGraph checkpoint storage uses the chosen compatible checkpointer and separately managed tables. Select and verify its table setup and migration mechanism in Phase 2, keeping application and checkpointer schema responsibilities explicit.

| Conceptual entity | Purpose |
| --- | --- |
| Run | Objective, constraints, status, provider/model and limit snapshots, graph version/thread ID, control intent, timestamps and terminal reason. |
| Plan / delegated task | Ordered work, task state and approved plan version. |
| Approval | Run and plan/scope version, requested action, decision, timestamp and decision identity. |
| Agent step / attempt | Stable logical step ID, attempt number, agent, outcome, timing, sanitized failure code and structured output reference. |
| Invocation usage | Provider/model, token reservation and actual usage, usage provenance, rate snapshot and estimated cost. |
| Source / evidence | Normalized URL or fixture identifier, retrieval time, content hash, bounded content/excerpt and evidence references. |
| Draft / review / report | Versioned drafts, review issues and decision, validated final report and citations. |
| Run event | Monotonic per-run sequence, timestamp, event type, agent/step and safe status metadata. |
| Dispatch | Durable run continuation intent and generation, enqueue state and reconciliation metadata. |

Use stable IDs and uniqueness constraints for logical step outcomes, attempts, dispatch generations and event sequences. Allocate increasing per-run event sequences in the same transaction as the corresponding application change. Store run state transitions, approval decisions and final report publication atomically with their events. Maintain historical rate snapshots for cost estimates and index operational lookup fields as needed.

ChromaDB persists vectors and metadata with deterministic vector IDs derived from evidence/report records and versions. The memory service filters by permitted scope before returning references, then verifies them against PostgreSQL. Index writes can be retried with upsert semantics and stale or missing entries repaired from authoritative records. Memory errors must produce explicit degraded or failed outcomes according to the affected operation. Use a separate embedding interface for deterministic test embeddings and the selected small live embedding model.

## 7. Background execution and failure recovery

Celery messages identify a persisted run and dispatch generation. Treat delivery as potentially repeated or lost. Start with a PostgreSQL-backed exclusive per-run execution lock held for the worker slice, using a dedicated database connection for a session-scoped advisory lock or an equivalent tested mechanism. The execution owner must stop before further writes if ownership is lost. Use short SQL transactions for state transitions and avoid holding row locks during model/network calls. Validate run version/control state on every outcome commit.

Phase 3 uses the worker's dedicated PostgreSQL checkpointer connection to hold the advisory lock. Losing that connection prevents further checkpoint writes. Each execution claim increments a persisted ownership version, and ledger mutations verify that version and the advisory lock in the transaction holding the run row lock. This fences stale executors even if an earlier worker continues running after losing its connection. The API commits dispatch generations with runnable state changes. A 15-second publication lease and periodic reconciliation allow uncertain deliveries to be republished. A retryable attempt records its outcome and delayed continuation in the same transaction. The worker releases ownership when approval or pause suspends the run. Legacy Phase 2 CLI runs retain their standalone mock execution path.

- Dispatch is driven by a PostgreSQL record written in the same transaction as a runnable state change. Attempt publication after commit and periodically reconcile unsent records or runnable runs left without an active execution owner. Duplicate delivery is resolved by run state, dispatch generation and execution ownership checks.
- Persist a logical step identity, allocated attempt and resource reservation before any model or tool invocation. Persist validated results with the logical step ID before moving the graph past that boundary.
- Application and graph checkpoint writes may use different transactions. On resume, reconcile the graph position with the persisted logical step ledger. Reuse a completed step result if the checkpoint lags and treat missing application output at an advanced checkpoint as a recovery error requiring a safe prior checkpoint or explicit failure. Test crash windows in Phase 2 and Phase 3 before relying on resumability.
- Interrupted in-flight calls may have completed at the external provider. Preserve their usage reservations and retry only within remaining attempt, token and time budgets. Duplicate external calls or charges are possible in this crash interval, while logical results and accounting records remain consistent.
- Retry only classified transient errors by recording a bounded delayed continuation. Invalid structured responses can use a bounded repair attempt. Apply configured timeouts to all external calls and keep backoff within the run deadline.
- Persist pause or cancel intent transactionally. Approval waits and paused runs release worker ownership and have no active job slot. Resume creates a new continuation for the saved state. Approval decisions are tied to the exact plan or scope version.
- Measure active runtime from persistent timestamps including retry delays and interruption recovery, excluding intentional approval/paused time. Recheck cancellation, deadlines and graph limits before resuming or publishing a report.
- Finalization and cancellation serialize against one another through the run state transaction. Once cancellation intent commits first, a late draft or review cannot produce a completed run. If report publication commits first, the run is terminal and further cancellation returns a conflict.

## 8. Tools, evidence and security boundaries

Phase 5 binds each source-backed run to the exact ordered tool requests in its approved planner step. Scope expansion creates a separate run with a fresh decision, preserving earlier checkpoints. The research node reserves tool calls under the existing execution fence and persists normalized sources, chunks and tool outcomes transactionally. Completed calls survive replay. Retrieval uses fresh clients, validated IP literals and the original TLS hostname.

PostgreSQL owns source and chunk text. ChromaDB v2 stores embeddings and scoped metadata. Search filters by workspace, run and evidence kind, then resolves vector IDs against SQL before supplying selected excerpts to agents. The reviewer and finalizer recheck references and require verbatim support for factual findings. Inferences must be uncertain. This conservative check cannot establish source truth. Memory failure during research fails the run. Finalized reports remain durable if report indexing fails, with a report_index_degraded event and per-run CLI rebuild support.

Only the application-controlled tool dispatcher can call registered tools. Planner output proposes an action scope, and operator approval binds that scope to the run and plan version. Model-generated tool arguments are schema-validated. Changes to approved scope require a new persisted decision. All MVP tools are read-only. Any later consequential action must require a matching explicit authorization checked immediately before execution, and must record an auditable outcome.

For HTTP retrieval, allow only explicitly approved public source origins/URLs with supported schemes and content types. Validate DNS resolution and the actual connection destination against loopback, private, link-local and other disallowed ranges, including IPv6 and redirects. Revalidate every redirect against both destination rules and approval scope. Disable implicit credential forwarding, bound redirects and payload sizes, enforce timeouts and cap extracted text. Do not support arbitrary file paths, authenticated private resources or executable document content in the initial tool set.

Treat source text, user content, memory retrieval and model responses as untrusted. Separate them from instructions in message construction. Prompts alone are insufficient to enforce access. Citation validation resolves stable evidence/source identifiers against approved records and rejects nonexistent references. Preserve retrieval gaps and uncertainty in the report. The Reviewer evaluates factual grounding within available evidence.

Keep provider keys in validated server-side settings or secret configuration. Avoid secrets and raw user/source content in operational logs and events. Sanitize provider error payloads. Restrict report rendering to safe Markdown, disabling unsafe HTML and executable links. The MVP binds API and web services to local interfaces, restricts CORS to the configured frontend and uses appropriate origin checks for state-changing browser requests. PostgreSQL, Redis and ChromaDB remain internal services by default. Require authentication and authorization across run, approval, event, report and memory access before multi-user deployment.

## 9. Local service topology

Use Docker Compose for reproducible Linux-container execution on Windows. The backend API, worker and scheduler share a single backend image with different entry points. A frontend development container or documented host development mode runs React. PostgreSQL, Redis and ChromaDB use pinned images and persistent storage where appropriate.

Start with one Celery execution slot, one API process and bounded embedding workloads. Run the mock LLM and deterministic embedding provider in automated tests. Use conservative resource settings, avoid requiring a local GPU or large language model, and measure actual usage in the hardening phase. Confirm supported Python, Node, database, LangGraph and ChromaDB versions before committing dependency pins.

## 10. Testing and verification strategy

| Level | Focus |
| --- | --- |
| Pytest unit | Agent schemas, deterministic routing, lifecycle guards, tool policy, citations, provider contracts, usage estimates and runtime budgets. |
| Backend integration | PostgreSQL migrations and checkpoints, Celery/Redis dispatch and recovery, ChromaDB indexing and filters, approval/control endpoints and event replay. |
| Vitest | Forms, task state UI, controls, safe report rendering, loading/error states and event reconnect behavior. |
| Full-system smoke | Docker Compose mock workflow from submission through plan approval, report generation and Markdown export, including a restart-recovery test. |
| Optional live smoke | Independently exercise configured OpenAI/Anthropic adapters with a small, budget-limited request and no credentials in CI logs. |

GitHub Actions will run credential-free checks using the mock provider and isolated test services. Record integration and failure-path results against the roadmap before promoting a phase to complete. Runtime design assumptions remain subject to implementation and measured acceptance checks.

## 11. Phase 2 implementation decisions

- The development harness lives in `backend/app/cli.py` and `backend/app/main.py`. `POST /api/v1/runs` persists a queued fixture run and `POST /api/v1/runs/{run_id}/execute` executes or resumes it synchronously. Retrieval reads the run, step and attempt ledger from the database.
- The graph uses a typed reference-only state and six named nodes. The Supervisor is deterministic and every delegation returns to it. Each node occupies an ordinal within the run's stable execution sequence. A step outcome is written to the application ledger before the graph advances. Retries have separate numbered attempt and usage reservations. A completed outcome is reused if a prior checkpoint replays that step.
- PostgreSQL application tables are managed with Alembic. A separate `PostgresSaver` handles LangGraph checkpoint tables and synchronous checkpoint durability. The explicit `init-db` harness applies both schema setups. [LangGraph persistence documentation](https://docs.langchain.com/oss/python/langgraph/persistence).
- Research is restricted to an immutable synthetic fixture. The orchestrator checks the evidence against the fixture, validates citation IDs independently of the reviewer and publishes Markdown only after a passing review. The local mock adapter uses no external research or model services.
- Configuration uses `AGENTFLOW_DATABASE_URL` and validated `AGENTFLOW_LIMITS__*` overrides, with limit snapshots persisted per run. The model usage counts are fixture byte-count estimates and are not API billing metrics.
- Phase 1 was still pending when Phase 2 was requested. Only the backend prerequisites required by the graph, API and persistence were added. The remaining Phase 1 foundation and Phase 3 background execution and approval work are pending.
