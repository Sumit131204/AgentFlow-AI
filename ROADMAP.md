# AgentFlow AI implementation roadmap

## Delivery approach

Implement one phase at a time, starting from the current planning checkpoint. Each phase ends with a working increment, automated tests appropriate to its scope and recorded acceptance evidence in `PROGRESS.md`. Use the mock provider for repeatable integration tests throughout development. The MVP is complete after Phase 7.

## Phase 0 — Planning (current checkpoint)

**Scope**

- Inspect the repository and establish persistent development instructions, requirements, architecture, implementation order and progress tracking.
- Define the MVP, deferred features, technical risks and implementation assumptions.

**Acceptance criteria**

- All five planning documents exist and agree on the initial use case and scope.
- The architecture identifies component responsibilities, state ownership and key recovery/security boundaries.
- Every implementation phase has measurable checks and a working checkpoint.
- The repository contains planning documents only, with no dependency installation or application implementation.

## Phase 1 — Project foundation and persistence

**Scope**

- Select compatible Python/Node and package versions. Scaffold the backend, frontend and shared development configuration.
- Introduce validated settings, FastAPI health endpoints, SQLAlchemy models/session management and initial Alembic migrations.
- Establish Docker Compose development services, mock-compatible configuration, formatting, linting and type checking.
- Establish Pytest, Vitest and baseline GitHub Actions CI configuration.

**Acceptance criteria and tests**

- A clean checkout with documented prerequisites can start the initial Compose stack, and API/database health checks pass.
- Alembic can migrate a fresh PostgreSQL database to the latest revision, and application records can be written and retrieved across process restarts.
- Missing or invalid mandatory configuration fails clearly. No real API keys are needed for local startup or CI.
- Backend configuration/database tests, migration smoke test, frontend smoke test and lint/type checks pass.

**Working checkpoint** — Runnable foundational stack with a basic frontend connected to a healthy API and persistent database.

## Phase 2 — Deterministic agent workflow and checkpoints

**Scope**

- Define typed agent contracts, graph state, provider interface and fixture-driven mock LLM.
- Implement the six agent nodes, deterministic supervisor routing guards, report draft/citation verification and bounded review revisions.
- Configure and test PostgreSQL-backed LangGraph checkpointing. Establish step identifiers, invocation records, budget counters and idempotent output persistence.
- Expose task creation and run retrieval with a development execution harness for the mock graph.

**Acceptance criteria and tests**

- A fixture-based research objective produces all six validated agent outputs and a citation-bearing report without network model calls.
- Tests cover the passing review path, one revision, exhausted revision budget, invalid structured output, missing evidence, invalid citations and maximum-step termination.
- An interrupted mock execution reloads the saved checkpoint and reuses completed logical step output.
- Token, attempt and active execution limits are enforced even when the mock provider fails or produces malformed results.

**Working checkpoint** — A complete mock research graph executable through the development harness, with durable step and graph state.

## Phase 3 — Background lifecycle and human control

**Scope**

- Integrate Redis/Celery execution and durable dispatch/reconciliation, replacing the development harness as the normal run execution entry point.
- Implement persisted lifecycle controls, approvals, per-run execution serialization, retry classification and structured execution events.
- Add lifecycle API endpoints and a replayable server-sent event stream.

**Acceptance criteria and tests**

- Task submission returns a run identifier before agent execution completes. A worker independently moves a mock run to `awaiting_approval` and stops consuming an execution slot.
- Approval resumes the same run and checkpoint. Rejection records a terminal failure. Duplicate or stale approval submissions cannot execute the next step twice.
- Pause/resume and cancellation work for queued, running and approval scenarios as allowed by the state model. Cancellation prevents successful finalization after cancellation intent wins the state transition race.
- Restarting a worker after committed steps, interruption between persistence/checkpoint updates, duplicate job delivery and interrupted enqueue recover without duplicated logical results or unlimited retries.
- Progress events can be replayed by sequence after disconnect. Integration tests use real PostgreSQL and Redis and fixture-driven mock execution.

**Working checkpoint** — End-to-end background mock workflow controllable through the API, including human approval and restart recovery.

## Phase 4 — Live model providers, usage and cost accounting

**Scope**

- Implement OpenAI and Anthropic provider adapters, capability-aware structured output handling and a configuration/model allowlist.
- Normalize usage, timeout and error categories. Reserve/reconcile token budgets and calculate versioned estimated costs.
- Expose supported model configurations and per-run usage aggregates without exposing secrets.

**Acceptance criteria and tests**

- Contract tests run the same structured-output, usage and failure cases against mock and stubbed provider adapters.
- Invalid model/provider combinations, malformed output, timeouts and transient failures produce bounded behavior and sanitized errors. Non-retryable failures terminate without repeated charges.
- Usage aggregation matches seeded invocation records, including retries and unknown usage. Changing model rates does not alter historical estimates.
- Optional credential-gated smoke checks verify each live provider independently with a small request and strict limits. Record availability and any unverified live provider in `PROGRESS.md`.

**Working checkpoint** — The background graph can select mock, OpenAI or Anthropic via configuration with budget enforcement and usage visibility.

## Phase 5 — Research tools, grounding and semantic memory

**Scope**

- Implement an approved tool registry, deterministic fixture retrieval and bounded HTTP retrieval of approved public text/HTML sources.
- Persist normalized sources and evidence with stable IDs, retrieval metadata and content hashes.
- Integrate ChromaDB through the embedding/retrieval interface. Implement deterministic test embeddings, a selected small live embedding model and a rebuild path.
- Connect research, analysis, writing and review to persisted evidence. Enforce scope changes through approvals.

**Acceptance criteria and tests**

- A model-requested tool outside the approved registry or URL scope is rejected. Tests exercise private/loopback destinations, redirects, oversize responses, unsupported content and malicious instructions embedded in fixtures.
- A run using approved source fixtures produces citations that resolve to actual persisted records, and the reviewer rejects a deliberately unsupported or invalid reference.
- Semantic search returns relevant fixture evidence within the allowed scope. Cross-run/workspace exclusions, upserts and index rebuilding are covered by integration tests using ChromaDB.
- Retrieval failures are bounded and visible as evidence gaps or terminal failures as appropriate.
- A credential-free end-to-end research run exercises approval, retrieval, memory, drafting, review and report persistence.

**Working checkpoint** — The API-driven research pipeline generates a validated, source-backed report with semantic memory and controlled tools.

## Phase 6 — Frontend and report export

**Scope**

- Build task submission, model selection, history/detail pages, agent execution timeline, usage summary and approval/control views in React, TypeScript and Tailwind CSS.
- Consume persisted events through SSE, reconnect and refetch authoritative run state when needed.
- Implement a safe Markdown report viewer, source list and Markdown download endpoint. Handle loading, error, empty and terminal states.

**Acceptance criteria and tests**

- From the browser, a user submits a fixture research task, approves the plan, observes the workflow, views the completed report and downloads a Markdown file with matching citations.
- UI controls reflect allowed state transitions, including pending pause/cancel requests, approval rejection and terminal states. A refresh retains history and current status.
- Reconnecting the event stream after a disconnect displays the correct durable state without duplicating timeline events.
- Vitest covers submission, approval, controls, status transitions, reconnection and safe report presentation. API tests verify export content and terminal-state eligibility.

**Working checkpoint** — Usable local web application with the full research workflow, controls, history and export.

## Phase 7 — MVP hardening and release checkpoint

**Scope**

- Complete end-to-end integration and failure-path verification, document local setup, provider configuration, architecture, operational limits and recovery procedures.
- Confirm Compose service health, resource use, loopback exposure and persistent volumes. Finish reproducible migrations and CI checks.
- Review security boundaries, dependency pins, error sanitization and run/event retention guidance. Record the maintainer's decision to publish without an open-source project license, verify that no active project-level license declarations remain and preserve applicable third-party notices before release.

**Acceptance criteria and tests**

- A fresh local deployment runs the complete mock workflow without provider credentials. Record live-provider smoke test results or remaining availability constraints explicitly.
- The backend Pytest suite, frontend Vitest suite, lint/type checks, migration and Compose integration checks pass locally. GitHub Actions configuration runs the same credential-free checks when CI is enabled.
- The recovery suite covers duplicate delivery, worker interruption, enqueue failure, budget exhaustion, denied tools and finalization/cancellation races.
- Measure API responsiveness and record memory/resource behavior on the target 16 GB Windows/Docker environment using one worker slot. Investigate deviations from the spec and document the measured limits.
- Every MVP requirement in `PROJECT_SPEC.md` is mapped to verification evidence or a documented release blocker. Setup, restart, troubleshooting and data removal instructions are usable from a clean checkout.

**Working checkpoint** — Documented, tested MVP ready for local portfolio demonstration and source publication preparation.

## Post-MVP phases

| Phase | Focus | Acceptance checkpoint |
| --- | --- | --- |
| 8 | Authentication, tenant isolation and deployment hardening | Cross-user access tests demonstrate isolation for tasks, approvals, reports, events and semantic memory. |
| 9 | More tools, knowledge sources and approved external actions | New tools have typed permissions, bounded execution, audit records and adversarial input/approval tests. |
| 10 | Parallel workflows, templates, evaluations and operational scaling | Concurrency and load tests prove consistent state, budget accounting and cancellation across delegated tasks. |

Revisit post-MVP ordering based on actual use, risks and the maintainer's priorities.
