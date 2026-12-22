# AgentFlow AI progress

## Current checkpoint

Phase 2 — Deterministic agent workflow and checkpoints is complete and its acceptance criteria passed the 2026-12-22 review. Phase 1 was still pending when Phase 2 was requested. The minimal backend prerequisites for Phase 2 were added, and the remaining Phase 1 foundation is outstanding. Phase 3 has not started and its readiness is blocked by the incomplete Phase 1 foundation.

## Workspace inspection

- Repository path is `E:\projects\AgentFlow-AI`.
- Before planning, the workspace contained only the `.git` directory. Git reported `No commits yet on master`.
- No existing application source, dependency manifests, tests, Docker configuration or project documentation were present.

## Completed planning deliverables (Phase 0)

- [x] `AGENTS.md` — persistent development instructions.
- [x] `PROJECT_SPEC.md` — requirements, MVP boundaries, limits, assumptions and risks.
- [x] `ROADMAP.md` — ordered phases, acceptance criteria, tests and runnable checkpoints.
- [x] `PROGRESS.md` — current checkpoint and pending work.
- [x] `docs/ARCHITECTURE.md` — architecture, contracts, data flows, service boundaries and recovery design.

## Phase status

| Phase | Status |
| --- | --- |
| 0 — Planning | Complete |
| 1 — Project foundation and persistence | Pending (partial backend prerequisites added in Phase 2) |
| 2 — Deterministic agent workflow and checkpoints | Complete |
| 3 — Background lifecycle and human control | Pending |
| 4 — Live model providers, usage and cost accounting | Pending |
| 5 — Research tools, grounding and semantic memory | Pending |
| 6 — Frontend and report export | Pending |
| 7 — MVP hardening and release checkpoint | Pending |
| 8+ — Advanced features | Deferred |

## Phase 2 checkpoint (2026-12-22)

### Completed work

- Versioned Pydantic contracts and typed LangGraph state with all six nodes, deterministic Supervisor routing, a fixture-driven mock model adapter, citation verification and a bounded quality-review revision loop.
- SQLAlchemy run, step and invocation attempt ledger, Alembic migration, PostgreSQL-backed LangGraph checkpoint setup and durable attempt/token reservations. Stable step ordinals allow completed outputs to be reused on checkpoint replay.
- Per-run execution limits for steps, model calls, tokens, attempts, revision and active runtime. Interrupted attempts retain their budget reservations. Structured-output and provider failures use bounded recovery and safe error codes.
- Local FastAPI create/retrieve/execute endpoints and the CLI `init-db`, `run`, `show` and `execute` commands. `backend/README.md` documents setup and verification.

### Acceptance evidence and checks

| Acceptance criterion | Verification |
| --- | --- |
| All six agents produce validated output and a citation-bearing report offline. | Passed. Fixture run persists 11 attempted steps, 5 model calls and a report referencing recorded evidence. |
| Passing review, one revision, exhausted revision, malformed responses, missing evidence, invalid citations and max-step termination. | Passed. Automated tests cover each case, including invented fixture evidence and a valid citation attached to an unsupported claim. |
| Reload saved checkpoint and reuse completed logical step output. | Passed against PostgreSQL using new application engine, checkpointer connection and graph instance after interruption. In-memory tests additionally cover the in-flight attempt recovery window. |
| Token, attempt and active execution limits survive model errors and interruptions. | Passed. Tests verify reservation exhaustion, transient and permanent errors, invalid output retries and persisted restart deadlines. |
| Development harness is runnable and durable. | Passed. HTTP tests and CLI smoke against PostgreSQL verify creation, execution, retrieval and idempotent re-execution. |

| Check from `backend/` | Result |
| --- | --- |
| `python -m pytest -q` with a dedicated temporary PostgreSQL database | 22 passed, 1 dependency deprecation warning (Starlette/AnyIO). |
| `ruff check app alembic tests` | Passed. |
| `ruff format --check app alembic tests` | Passed, 12 files checked. |
| `mypy app tests` | Passed, 10 source files checked. |
| CLI smoke (`init-db`, `run`, `show`, `execute`) | Passed on a fresh temporary PostgreSQL database. The retrieved result and repeated execution matched. |
| `uv pip check` (project virtual environment) | Passed, 64 compatible packages. |

### Blockers and limitations

- Docker Desktop's Linux engine was unavailable. Used a temporary password-protected, loopback-only PostgreSQL server from a test-only embedded binary distribution to run the real integration and CLI smoke tests. It was stopped and the test-only package was removed afterward. Docker Compose startup remains unverified and is part of Phase 1.
- The API execute endpoint is a synchronous local mock harness. The published report describes a synthetic sample and its limitations. Background execution, approvals, lifecycle controls, live providers and external research tools remain in their planned later phases.
- No active Phase 2 acceptance blockers remain. No commits or pushes were performed.

## Phase 2 review (2026-12-22)

**Phase 2 acceptance status — PASS.** Reviewed `AGENTS.md`, the roadmap, the backend implementation, migrations, tests and configuration. The repository still has no commits, so there was no tracked Git diff. Reviewed the untracked implementation files directly. All required AGENTS.md instruction sections are present and concise. A credential-pattern scan of project files found no matches, and Git ignore checks confirmed that `.env`, `.env.local`, `.venv` and `.uv-cache` are excluded. Missing `AGENTFLOW_DATABASE_URL` was rejected by configuration validation.

### Issues fixed during review

- Enforced call timeout after provider failures as well as successful responses, preventing an expired transient call from being retried. Rechecked the active deadline when publishing a final report.
- Converted invalid persisted agent output on checkpoint replay into a sanitized `checkpoint_mismatch` terminal failure instead of an uncaught validation exception or a repeat invocation.
- Enabled SQLAlchemy parameter hiding on the PostgreSQL engine so database error logs omit bound values. Added four regression tests covering these fixes.

### Fresh verification results

| Check from `backend/` | Result |
| --- | --- |
| `python -m pytest -q` with a dedicated temporary PostgreSQL database | 26 passed, 1 Starlette/AnyIO deprecation warning, no skipped tests. |
| `ruff check app alembic tests` | Passed. |
| `ruff format --check app alembic tests` | Passed, 12 files checked. |
| `mypy app tests` | Passed, 10 source files checked. |
| `uv pip check` | Passed, 64 compatible packages. |
| Backend startup (`python -m uvicorn app.main:app --host 127.0.0.1 --port <available-port>`) | Passed. Real PostgreSQL-backed HTTP create, execute and retrieve requests returned 202/200/200, a completed cited report and identical persisted result. |
| Frontend tests and startup | Blocked. There is no `frontend/` directory, package manifest or frontend test suite. |

The PostgreSQL checkpoint integration test passed again using a temporary password-protected loopback PostgreSQL server because Docker Desktop was unavailable. Uvicorn and the database were stopped, and the test-only package was removed. All Phase 2 roadmap criteria remain verified. No application credentials were required for the mock workflow.

### Readiness and unresolved design concern

- Phase 3 readiness is blocked by the remaining Phase 1 work, including frontend startup/tests and Docker Compose verification.
- Before introducing background workers, address execution ownership loss. The Phase 2 development harness holds a PostgreSQL session advisory lock on a separate connection from its writes. If that connection dies, a continuing executor has no fencing mechanism to prevent stale writes after another executor acquires the lock. Phase 3 needs ownership validation/fencing and a connection-loss regression test as specified by the architecture. This requires a design decision in that phase and was outside the minor review fixes.
- No Phase 3 work, commits or pushes were performed.

## Remaining Phase 1 foundation

1. Verify Docker Desktop/Compose and WSL2 availability and complete the full local stack configuration.
2. Create the frontend foundation, health endpoints and shared development startup configuration.
3. Complete Vitest and credential-free CI configuration, then run all Phase 1 acceptance checks.
4. Revisit the Phase 1 checkpoint before advancing background lifecycle work. Keep the existing Phase 2 test suite passing.

## Pending decisions and verification

- Phase 2 direct backend dependency versions and PostgreSQL checkpoint integration have been tested. Full-stack dependency versions and provider-specific capabilities remain pending.
- Select the initial live embedding model, model allowlist, pricing table and HTTP retrieval limits in their respective phases.
- Validate recovery behavior, runtime memory and performance targets on the actual local stack. These have not been measured yet.
- Confirm an open-source license before release.
- The repository now contains the Phase 2 backend, migration and tests. Frontend and CI implementation remain pending.

## Checkpoint update template

For each completed phase, record the date, scope delivered, commands and test outcomes, acceptance criteria evidence, deviations or decisions, remaining blockers and the next phase. Keep status current when progress changes.
