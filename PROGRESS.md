# AgentFlow AI progress

## Current checkpoint

**Phase 7 — PASS, MVP complete, 2026-12-23.** Published application commit `bc26fc81df85d64e94580092220e43171ccb40fe` on `main` at [Sumit131204/AgentFlow-AI](https://github.com/Sumit131204/AgentFlow-AI), publicly without a project license. All mandatory local MVP acceptance criteria passed independent verification and the complete hosted workflow succeeded. No unresolved P0–P3 findings or mandatory MVP blockers remain. Phase 8 is deferred.

### Final hosted verification

- [MVP verification run 51246162357](https://github.com/Sumit131204/AgentFlow-AI/actions/runs/51246162357) completed successfully on 2026-12-23 for application commit `bc26fc81df85d64e94580092220e43171ccb40fe`, matching local and remote `main`. The `verify` job completed in 2 minutes 58 seconds. Backend Ruff, formatting and mypy, six readiness regressions, frontend formatting/lint, 19 frontend tests and production build all passed.
- ChromaDB readiness returned HTTP 200 on `/api/v2/heartbeat`. Fresh migrations, Redis and semantic-index integration passed all 167 backend tests with one existing deprecation warning. Compose startup, restart smoke, mock worker and index rebuild passed. Browser acceptance verified 30 contiguous events after API restart, matching Markdown and E1, history reopening with two completed badges, approval rejection, pause/resume, cancellation and linked retry. Docker cleanup passed. The previous two hosted failure records below are historical and both defects are resolved. Earlier release evidence marking hosted CI pending is superseded by this run.
- Verification limits remain in effect. Live provider availability, actual billing, tokenizer behavior, public web retrieval/TLS interoperability and optional Ollama embeddings remain unverified. Local fixture performance and memory measurements exclude sustained or concurrent load, peak usage and host overhead. Credential pattern scans cannot exclude every secret format. The MVP is intended for unauthenticated local use; authentication, tenant isolation and deployment hardening are deferred to Phase 8. Source publication is complete, without a project license. The CI runner also emitted a non-blocking Node.js 20 action-runtime deprecation warning.

### Hosted browser acceptance failure — status locator repair (P1)

- [Actions run 51101786051](https://github.com/Sumit131204/AgentFlow-AI/actions/runs/51101786051) passed backend checks (including six readiness regressions), frontend checks (18 tests), Chroma HTTP 200, all 167 backend integration tests, full-stack restart smoke and Docker cleanup. Chrome reconnected after the API restart, verified 30 contiguous events and matching Markdown with citation E1. It then failed at `frontend/acceptance.mjs:127` with exit 1 because `status("completed")` used a global `.badge.completed` locator and found two elements.
- The matched badges belonged to legitimate, separate history links for the solar research run and Foundation persistence smoke run. `History.tsx` renders a badge for each row. `App.tsx` processes hash navigation asynchronously; the history screen can still be rendered after the URL changes. Both rows are valid and the previous locator could race with navigation or falsely pass on a history badge. The UI does not duplicate a run. Reproduced the exact Playwright strict-mode violation in local Chrome with the real React history view, mocked API responses containing both completed rows, and deterministic deferred hashchange handling. An initial uncontrolled reproduction navigated too quickly and did not reproduce the ambiguity.
- `Details.tsx` adds a stable `run-details-status` test identifier to the existing selected-run status group. The acceptance helper scopes every state wait to that group. History reopening now verifies the exact saved row and its completed badge, checks that the details group is absent on the history screen, starts the scoped wait while history is still rendered, and confirms the intended URL, heading and available Markdown download after navigation. Existing acceptance assertions and timeouts are preserved.
- New component regression in `Details.test.tsx` exercises two completed history rows and verifies only the selected details view exposes the status scope. The test failed against the original markup (missing `run-details-status`) and passed after the fix. In a separate real Chrome fixture with the same controlled route delay, the scoped locator remained pending while both completed history rows were present and resolved only after the selected run details and download appeared.
- `npm test` passed 19/19 (six test files). `npm run lint`, `npm run format`, targeted ESLint and Prettier for `acceptance.mjs`, `tsc --noEmit`, and TypeScript `--allowJs --checkJs --skipLibCheck --module NodeNext --target ES2022` on `acceptance.mjs` exited 0. No backend logic or workflow configuration changes were made; the hosted backend suite and existing recovery evidence apply.
- Archived the published commit into an isolated checkout, overlaid the three scoped frontend changes, generated a disposable local password and installed frontend dependencies with `npm ci --offline --no-audit`. `docker compose config --quiet`, `docker compose up --build -d --wait --wait-timeout 120` and `node smoke.mjs` exited 0. Ran `node acceptance.mjs` three consecutive times against the same disposable stack, with 2, 3 and 4 completed history rows respectively. All three exited 0, verified 30 contiguous events per run, matching Markdown and E1 citation, history reopening, approval rejection, pause/resume, cancellation, linked retry and mobile overflow. Removed the isolated checkout, test containers, volumes, network and image; verified no test services remained.
- Independent `$phase-verifier` review passed on 2026-12-23. All 19 frontend tests, lint, formatting, TypeScript checks and production build exited 0 (two existing lucide-react build warnings). A separate Chrome fixture with three completed history rows and deferred hash navigation reproduced the original strict-mode violation and verified the scoped locator for both completed and failed selected-run details. The failed run could not satisfy the completed-status wait. The review confirmed the original assertion sequence and positional selectors were preserved, and found zero credential candidates in the scoped changes. A fresh disposable Compose stack passed `node smoke.mjs` and two consecutive `node acceptance.mjs` passes with two and three completed history rows respectively. Both verified 30 contiguous events, matching Markdown/E1, history and workflow controls. Docker Desktop was initially stopped; it was started for verification, the disposable resources were removed and its prior stopped state restored. No unresolved P0–P3 findings. The repair is ready for the authorized commit; hosted verification remains pending publication. Existing paid-provider, live HTTPS, optional embedding, performance fixture and unauthenticated local-use limitations remain applicable.

### Hosted integration failure — readiness repair (P1)

- [Actions run 51097739715](https://github.com/Sumit131204/AgentFlow-AI/actions/runs/51097739715) passed backend and frontend checks. The fresh integration step aborted at `curl: (56) Recv failure: Connection reset by peer` immediately after starting `chromadb/chroma:1.1.1`. The hosted suite and full-stack restart step did not run. The original curl flags retried refused connections but did not retry receive errors. The old cleanup auto-removed Chroma without capturing its state or logs, so the exact container-side reason for the hosted TCP reset is unavailable. The CI readiness defect was reproduced independently with a local TCP listener that reset the first connection: the original command exited 56 without retrying.
- Confirmed Chroma 1.1.1 from the local disposable container's configured image and an actual HTTP 200 heartbeat at `/api/v2/heartbeat`, with a `nanosecond heartbeat` JSON field. Compose already uses the same endpoint and a bounded in-container HTTP 200 health check (3-second timeout and interval, 20 retries). Application and Compose health logic require no change.
- `.github/scripts/wait_for_chroma.py` replaces the CI-only readiness command with a 60-second monotonic startup deadline, three-second maximum curl request, two-second retry delay and explicit retry handling for reset/refusal/timeout/empty reply and other transient response errors. It requires completed HTTP 200 from the loopback heartbeat, fails immediately on permanent HTTP errors or a terminated container, and reports the last failure plus Docker state and up to 80 log lines. Diagnostic calls have five-second timeouts. CI retains disposable containers until its EXIT cleanup can remove them and their anonymous volumes, and runs the new regression checks alongside the existing backend checks.
- Exact CI-style `python -m unittest discover -s ../.github/scripts -v` passed 6/6 (exit 0), including real TCP reset followed by HTTP 200, refusal/timeout retries, deadline exhaustion, HTTP 404/302 rejection and stopped-container state/log reporting. `ruff check`, `ruff format --check` (28 files), and `mypy app tests ../.github/scripts` (23 source files) passed. The workflow YAML parsed successfully.
- Local disposable PostgreSQL 17.9, Redis 7 and Chroma 1.1.1 started on independently assigned loopback ports. The new readiness script returned HTTP 200. `python -m pytest -q --tb=short` passed all 167 tests without skips (41.07 s, one existing Starlette/AnyIO deprecation warning). Stopping the real Chroma container and invoking the readiness script again returned exit 1 with its exited state and logs. Removed the disposable containers and their anonymous volumes.
- Archived the unchanged application from the published commit into an isolated checkout with fresh volumes, a generated local password and `npm ci --offline --no-audit` (exit 0). `docker compose config --quiet`, `docker compose up --build -d --wait --wait-timeout 120`, `node smoke.mjs` and `node acceptance.mjs` all exited 0. The smoke test rejected the wrong Chroma endpoint, recovered the pending approval after complete container recreation, completed the mock workflow and rebuilt its index. Chrome verified 30 contiguous events after API restart, matching Markdown and E1, reload/history, rejection, pause/resume, cancellation and linked retry. Removed isolated checkout, project containers, network, volumes and test image. No remaining test containers were running.
- Independent `$phase-verifier` review passed. Re-ran all six readiness regressions, Ruff lint/format and mypy, and four targeted integration tests (grounded API, scoped memory rebuild, PostgreSQL research restart and migration/checkpoint restart, four passed with one existing deprecation warning). Real persistent HTTP 500 and stalled heartbeat fixtures each failed as expected at a four-second test deadline. Verified the real Chroma 1.1.1 heartbeat, stopped-container diagnostics and removal of disposable services. No unresolved P0–P3 findings, unrelated application changes or credential matches in the targeted scan. Ready for the authorized commit. Hosted CI for the changed workflow is pending publication; the initial run remains failed. Existing limitations still apply: paid providers, live HTTPS interoperability and optional live embeddings remain unverified, performance measurements describe local fixtures, and scope is unauthenticated local use.

### Prior local checkpoint (before publication)

**Phase 7 — PASS, final independent re-verification, 2026-12-22.** P1-01 closed. All five roadmap criteria pass for the local MVP. Ready for a local checkpoint commit and local MVP release. No outstanding P0–P3 findings or mandatory blockers. No commit or publication performed.

### Maintainer publication decision

The maintainer explicitly withdrew approval of the Apache-2.0 project license and decided to publish AgentFlow AI without an open-source project license. The root license file and active project-level declarations were removed, and the Phase 7 release requirements were updated. Third-party licenses and attributions are preserved. Earlier verification entries describing the previous approval are historical and superseded by this decision. Existing Phase 7 functional evidence continues to apply.

### Final independent evidence

Reviewed the working changes against `745af9f`, including the untracked readiness helper and tests. Nothing staged. The repair affects only smoke startup. It retains the eight-second API and proxy deadlines, loopback binding and server cleanup in finally.

1. **PASS — fresh credential-free workflow.** Isolated copy, disposable volumes and new password. Compose up with build and wait, `npm ci --no-audit`, explicit empty Vite cache check, `node smoke.mjs` and `node acceptance.mjs` all exited 0. Smoke recreated containers, recovered approval, completed the workflow and rebuilt the index. Chrome verified 30 contiguous events across API restart, E1 citation, byte-identical Markdown, reload, history, rejection, pause, resume, cancellation and linked retry.
2. **PASS — tests and integration.** `npm test -- vite-readiness.test.mjs` passed 5/5. Targeted Prettier, ESLint and TypeScript checkJs exited 0. In a separate real Vite fixture with a nine-second transform, the original smoke script exited 1 with TimeoutError. The new helper succeeded in 9,159 ms. Actual smoke script probes correctly exited 1 on HTTP 500 and on a stalled module at the 45,000 ms deadline, identifying the resource. All four processes exited without intervention and allowed immediate port reuse. Removed disposable services, volumes, image and files. No listeners remained on the test ports. Reused the prior 167 backend and 13 frontend passes, migration and build evidence for unchanged code. Actions includes the checks but hosted execution remains unverified. No Git remote configured.
3. **PASS — recovery.** Reused independent Redis outage, worker SIGKILL, duplicate delivery, lost acknowledgment, fencing, cancellation, budget and denied-tool evidence below. The restart smoke passed again.
4. **PASS — performance.** Reused the unchanged Windows one-slot benchmark below. Creation and persisted detail p95 were 18.68 and 23.88 ms respectively against 500 ms. Six container-memory snapshots totaled 409–502 MiB across services per sample. These are fixture measurements, not peak or sustained-load guarantees.
5. **PASS — traceability and operations.** Rechecked the release mapping and the licensing decision that applied at the time of that review. Prior setup, security and recovery evidence applies. Paid providers, optional live embeddings and live HTTPS interoperability remain unverified. Scope remains unauthenticated local use.

### P1-01 resolution

- Reproduced the original `frontend/smoke.mjs:42` TimeoutError in an isolated copy with a controlled nine-second Vite transform. Listening establishes HTTP availability before the first module transformation completes. The smoke test imposed its eight-second request budget on this cold work. Existing component tests did not start a cold Vite server.
- `frontend/vite-readiness.mjs` now applies a single 45-second deadline to listening, HTML and the transformed JavaScript response. It reports the stalled stage, detects early closure and errors, cancels outstanding requests and removes timers and listeners. Vite runs in-process. The existing smoke script closes it in finally and retains eight-second API and proxy checks. No fixed startup delay or new dependency.
- `npm test -- vite-readiness.test.mjs` passed 5/5 covering delayed transformation, failed listen, early closure, timeout and HTTP failure. Targeted Prettier, ESLint and TypeScript checkJs on the smoke code exited 0. Reviewed the diff against the pre-repair working copy.
- Fresh `npm ci --no-audit` and cold `node smoke.mjs` passed on disposable Compose services. Repeating the original nine-second transform with the repaired script also passed through container recreation, approval recovery, completion and index rebuild. Injected HTTP 500 correctly exited 1 and the next run reused the port. `node acceptance.mjs` exited 0 in Chrome with 30 contiguous events across restart, citation E1, byte-identical downloaded Markdown, reload and history.
- Standalone diagnostic probes outside the smoke script showed an unsettled close when reusing a process and one lingering Node process after its listener closed. Terminated that diagnostic manually. The real timeout probe closed normally, and both full smoke passes, the intentional failure and Chrome exited unaided. No application or provider changes.

### Previous independent verdict

**Phase 7 independent verification — FAIL, 2026-12-22.** This review superseded the earlier local verdict in the [release checklist](docs/RELEASE.md). Baseline `745af9f` plus unstaged and untracked Phase 7 inputs, nothing staged. Review only.

### Independent verification

1. **PASS — fresh mock deployment.** Copied tracked and nonignored new files into an isolated directory with a new password and empty volumes. Compose config and build/up with wait exited 0. PostgreSQL 17.9 reached 0004_research with zero runs, Redis replied PONG and Chroma heartbeat returned 200. The negative probe exited 1 as expected. Only the API published a Docker port (127.0.0.1:8000), Vite used 127.0.0.1:5173. No model settings in the API container. `node acceptance.mjs` exited 0 in Chrome. Verified fixture plan and approval, E1 citation, 30 contiguous events across API restart, byte-identical Markdown, refresh/history, rejection, pause/resume, cancellation and linked retry.
2. **FAIL — required integration check. P1-01** at `frontend/smoke.mjs:40-42` and `.github/workflows/foundation.yml:53-54`. Two `node smoke.mjs` invocations exited 1 fetching src/main.tsx within the fixed 8 s limit, before the restart assertions. A separate Vite timing probe with a fresh dependency cache returned HTTP 200 in 7,167 ms, then 7 ms warm. This suggests little cold-start margin. Use a bounded startup readiness wait for the transformed entry, preserve HTTP assertions and short steady-state timeouts, then rerun from a fresh npm ci and cold Vite cache before Chrome acceptance. The Actions YAML parsed and includes both commands. No Git remote configured, hosted execution unverified.
   - All other suite commands exited 0. Python 3.12.4 fresh uv environment from cached packages, `uv pip check` (76 compatible), Ruff check and format --check on app/alembic/tests, mypy app tests (21 files), `python -m pytest -q --tb=short` (167 passed, no skips, one Starlette/AnyIO deprecation warning) with separate disposable PostgreSQL, Redis and Chroma. Node 22.19.0, npm 10.9.3, `npm ci --no-audit`, npm format and lint scripts, npm test (13 passed), npm run build (TypeScript and Vite, two ignored lucide-react module directives).
3. **PASS — recovery.** Direct API and Compose checks independently confirmed identical pending approval after down/up retaining volumes. Held a temporary SQL lock on fixture source writes, confirmed active tool execution, killed the worker with SIGKILL and restarted it. One interrupted and one completed tool attempt, one source, one evidence record, completed report and successful CLI rebuild. With Redis stopped the API persisted a queued run and logged interrupted publication. After broker restart it reached approval and completed with only the approved hostile fixture. Final SQL counts were 24 completed, one rejected (failed), two cancelled and zero running attempts. Tests in test_postgres.py, test_lifecycle.py, test_workflow.py, test_tools.py and test_research.py passed for duplicate delivery, fencing, uncertain publication, budget limits, denied tools and cancellation at finalization.
4. **PASS — target measurements.** Windows 16.54 GB physical RAM, Docker 7.46 GiB, Celery max-concurrency 1. `node benchmark.mjs` exited 0. One warm-up then 20 sequential fixture runs. Creation p95 18.68 ms (max 24.38), 335 detail reads p95 23.88 ms (max 38.98), both under 500 ms. Six docker stats samples across six services totaled about 409–502 MiB. Worker reached 240.4 MiB and 161.56% container CPU. One execution slot does not cap container CPU. Samples exclude VM and host apps and do not establish peak use.
5. **PASS — traceability and operations.** Reviewed the specification mapping in docs/RELEASE.md, architecture, setup, retention, troubleshooting and volume removal instructions. The project license in effect at the time was confirmed against the then-current maintainer approval. Provider redaction, origin, SSRF, redirect, hostile input, scoped memory and report-integrity tests passed. No credential matches in targeted history, bundle and runtime log checks. Live HTTPS interoperability, optional embeddings and paid providers remain unverified. No paid calls made.

Cleanup succeeded. Removed the disposable containers, volumes, network, project image and isolated copy.

### Earlier Phase 7 implementation evidence

- Resolved the deferred ChromaDB P3 with a bounded HTTP heartbeat and a negative test against a listening server. Added a worker ping and explicit single API process. A fresh disposable stack migrated to 0004_research and recovered a pending approval after full container recreation.
- Regression tests reproduced acceptance of foreign browser origins, validation input disclosure and the 20-second research default. Fixed all three, added attempt correlation logs and covered failed publication, lost acknowledgments and provider error redaction.
- Pytest 167 passed without skips, Vitest 13 passed. Ruff, mypy, Prettier, ESLint, TypeScript, Vite, Compose, smoke and Chrome acceptance exited 0. The Windows export required an LF rule for frontend files. Docker test services and volumes removed.
- Creation and progress p95 were 16.9 and 16.1 ms respectively. The previously approved project license was added at that checkpoint and has since been withdrawn. No unresolved local P0/P1 findings. Hosted CI and optional live integrations remain unverified. Phase 8 is deferred.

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
| 1 — Project foundation and persistence | Passed local verification on 2026-12-22 |
| 2 — Deterministic agent workflow and checkpoints | Complete |
| 3 — Background lifecycle and human control | Verified and approved at `5a0a62b`; targeted P2 fixes verified locally |
| 4 — Live model providers, usage and cost accounting | Passed independent re-verification and approved |
| 5 — Research tools, grounding and semantic memory | Passed independent re-verification and approved |
| 6 — Frontend and report export | PASS after independent re-verification, both P2 findings closed |
| 7 — MVP hardening and release checkpoint | PASS after independent re-verification, P1-01 closed |
| 8+ — Advanced features | Deferred |

## Phase 6 targeted independent re-verification, 2026-12-22

**PASS.** Reviewed the working tree, including the untracked hook and regression tests. No staged changes or new Phase 6 findings.

- **P2-01 closed.** The reconnect callback now schedules a debounced snapshot even without events. The regression keeps the error visible until the response succeeds. In Chrome, stopping and restarting the API with the worker stopped reproduced the failed snapshot. SSE resumed from cursor 1 after the original 0. A fresh HTTP 200 cleared the alert while the queued sequence remained unchanged. Starting the worker and approving the mock plan produced a completed run with 30 contiguous, unique events and an available download.
- **P2-02 closed.** At 390 px, Enter moved focus into the mobile drawer, Tab and Shift+Tab stayed inside and programmatic focus on the inert background failed. Escape, close button, scrim and navigation link restored opener focus. Resizing to 1200 px released the background and returning to mobile closed the drawer.
- Exit 0 for the Chrome/Playwright check on isolated ports 15166 and 18166, Compose cleanup, `npm test -- App.test useRun.test --reporter=dot` (6 passed), `npm test -- Details NewRun Report --reporter=dot` (7 passed), ESLint on the four repair files, `tsc` and `git diff --check`. No skipped tests. Both frontend groups ran because the shell and run hook are shared.
- All four roadmap criteria remain satisfied. Reused prior byte-for-byte export, negative controls, persistence and 160-test backend evidence, plus the successful post-repair production build. No backend or API changes since those checks. The Phase 7 deferrals below remain open.

## Phase 6 targeted P2 repairs, 2026-12-22

- **P2-01 resolved locally.** The SSE connection callback only set Live. After a failed disconnect snapshot, heartbeats alone never triggered another read. The earlier replay test always delivered events. `frontend/src/useRun.ts` now schedules a snapshot on automatic reconnection through the existing event debounce. Only a successful snapshot clears the error. Replay cursors, request cancellation and retry limits are unchanged.
- **P2-02 resolved locally.** The mobile scrim blocked pointer access but the opener retained focus and the page remained tabbable. The earlier layout check covered overflow only. `frontend/src/App.tsx` now focuses navigation on open, makes the background inert, wraps Tab in both directions, restores focus on dismissal and tracks the mobile breakpoint.
- Before fixes, the two new Vitest cases in `useRun.test.ts` and `App.test.tsx` failed as expected (exit 1, four unrelated tests filtered). The two affected files then passed all 6 tests. Full `npm test` passed 13 tests in 5 files. `npm run lint`, `npm run format`, `npm run build` and backend `python -m pytest -q tests/test_lifecycle.py` (9 passed) exited 0. Existing Lucide directive and Starlette/AnyIO warnings remain.
- Targeted Playwright with Chrome on isolated loopback ports 15166 and 18166 exited 0. At 390 px, Enter, forward/reverse Tab wrapping, Escape, close button, scrim, restored focus and resizing passed. Stopping the API while queued reproduced the failed snapshot. After restart a fresh HTTP 200 cleared the banner with no new events. Starting the worker and approving the plan completed the mock workflow with 30 unique contiguous events. Disposable services and volumes removed. No backend code, API contracts or Phase 7 deferrals changed.

## Phase 6 independent verification, 2026-12-22

**PASS for all four mandatory roadmap criteria.** Ready for a local commit subject to authorization. Reviewed the working tree against `ecbf532`, including new files. No staged changes, P0/P1 findings or exposed credentials identified in scope. Review only, no fixes made.

1. **PASS — browser workflow.** Playwright ran installed Chrome against an isolated PostgreSQL, Redis, ChromaDB, API and worker stack. The browser selected mock/fixture-v1, submitted fixture://solar, approved the plan, followed execution, opened citation E1 and downloaded Markdown matching the persisted report byte for byte. Separate checks observed HTTP 202 and rejected blank objectives, invalid models, unsafe sources, invalid IDs and pagination bounds with 422. The isolated model list contained only the mock and no credentials.
2. **PASS — controls and persistence.** Chrome verified rejection, queued pause/resume, cancellation, linked retry, history and detail reload. Independent terminal pause/resume requests returned 409 without changing status or sequence. Failed and cancelled exports returned 409. With worker and Beat stopped, a separate API-created workflow used Store.start and begin_attempt to hold a real planner attempt. Chrome showed unknown usage, running with a pending pause across reload, then pending cancellation until Store.boundary confirmed cancellation. The first harness exited 1 on the expected RunSuspended signal. The corrected harness caught that signal and exited 0. No horizontal overflow on the checked details page at 390, 768 or 1280 px.
3. **PASS — SSE recovery.** Actual API interruption and nonzero replay restored the completed snapshot with 30 unique contiguous events. A second interruption on a quiet queued run restored Live with the correct status but retained an error banner (P2 below).
4. **PASS — automated coverage.** Backend `python -m pytest -q --tb=short` passed 160 with no skips on separate disposable services, including API eligibility, invalid persisted reports and citation checks. One existing Starlette/AnyIO warning. Ruff check, Ruff format --check and mypy on app and tests passed (21 files). Frontend `npm test` passed 11 in 5 files including disclosure, pending controls, replay, stale snapshots, missing pricing, unsafe links and HTML. `npm run build` passed TypeScript and Vite with two ignored Lucide use-client directives. `npm run format`, `npm run lint` and `git diff --check` passed. All final checks exited 0.

Default Compose startup exited 1 because port 8000 was occupied. The existing stack was left alone. A disposable project with API port 18106 and a clean frontend copy with Vite port 15176 and matching proxy passed Compose startup, npm ci and `node acceptance.mjs` (exit 0 each). Review screenshots remain under `.cache/phase6-review-d23e/`. Test containers and volumes were removed. No paid calls.

### Original findings (repairs recorded above)

- **P2 — frontend/src/useRun.ts:89–117.** Stop the API on a queued run until the snapshot refresh fails, then restore it without new events. Chrome displayed Live and Queued alongside a stale request failure. Refresh on successful reconnect and clear the error only after a successful snapshot. Test idle recovery with no replay payload.
- **P2 — frontend/src/App.tsx:95–151 and frontend/src/style.css:364–378.** At 390 px open the navigation with Enter and press Tab. Focus lands on Check again beneath the scrim. Move focus into the drawer, keep the background inert while open on mobile and restore focus on close. Add keyboard coverage.

All existing Phase 7 deferrals below remain open.

## Phase 6 implementation evidence, 2026-12-22

Completed checkpoints A–F. The local React workspace now supports validated submission and provider disclosure, paginated history, run details, scope expansion, plan decisions, controls and linked retries, SSE timeline, per-attempt and aggregate accounting, review diagnostics, source evidence and Markdown download.

- Added workspace-scoped GET /api/v1/runs, GET /api/v1/runs/{id}/report and GET /api/v1/runs/{id}/report/export. POST /api/v1/runs/{id}/retry records the link on the new queued event. No migration. Reused the existing store, workflow, citation checks and approval contracts.
- Hash navigation and typed fetch clients use the Vite same-origin proxy. A separate SSE cursor and bounded reconnects preserve replay across snapshot refreshes. The viewer renders the writer's restricted Markdown as React text and validates citation targets. Lucide provides icons. React Testing Library and its DOM peer support component tests. Playwright drives installed Chrome.
- Browser criterion 1 passed locally. On an isolated Linux Compose stack, `node acceptance.mjs` submitted a mock workflow with fixture://solar, approved the plan, observed execution, resolved E1 and compared downloaded Markdown bytes with the persisted report. The run and history survived reload.
- Criterion 2 passed locally. Chrome verified rejection, queued pause, resume, confirmed cancellation and linked retry with a temporarily stopped worker. Vitest covered pending intents, conflicts and terminal restrictions.
- Criterion 3 passed locally. An actual API restart during approval forced replay from a nonzero cursor. Chrome found all 30 event sequences contiguous and unique. The initial test missed reconnect during a blocking restart. The test now observes replay before starting an asynchronous restart. A separate browser run exposed draft loss during navigation to the default hash. Normalizing the initial route fixed it and a regression test covers it.
- Criterion 4 passed locally. `python -m pytest -q --tb=short` passed 160 tests with real disposable PostgreSQL, Redis and ChromaDB, no skips and one existing Starlette/AnyIO deprecation warning. After adding further missing-report and approval assertions, `python -m pytest -q tests/test_lifecycle.py` passed all 9. Ruff lint, formatting and mypy passed on 21 files. Frontend `npm test` passed 11 tests across 5 files. Format, ESLint, TypeScript and Vite build passed. Vite ignored two Lucide use-client directives. Final checks exited 0.
- Browser screenshots are local under `.cache/phase6/` (submission, approval, report, history and mobile). The disposable stack and volumes were removed. See README for reproduction. No provider charges or external research requests.

Phase 7 retains the P3 ChromaDB HTTP readiness improvement, hosted CI, dependency warnings, live MiniLM and retrieval/TLS interoperability, optional live provider verification, target-machine resource, latency and recovery measurements, and release licensing checks.

## Phase 5 independent re-verification

**PASS.** All five mandatory roadmap criteria passed. The two P1 findings involving contradictory quotations and decimal truncation and the P2 sensitive HTTP logging finding are resolved. No open findings remain in the reviewed scope.

The independent run passed 11 targeted regressions and 30 additional persisted-evidence checks across 256, 500 and 1,000 character chunks. From backend, `python -m pytest -q --tb=short` passed 156 tests in 27.30 seconds with no skips and one existing Starlette/AnyIO deprecation warning. PostgreSQL 17.9, Redis 7 and ChromaDB 1.1.1 integration passed and all temporary containers stopped cleanly. Ruff lint, formatting (25 files), mypy (20 files) and `git diff --check` passed. All verification commands exited 0.

Live MiniLM, public HTTP/TLS and paid provider checks remain deferred alongside the foundation, Docker and target-machine checks below. Verification used deterministic embeddings and stubbed external requests.

## Phase 5 issue resolution

### P1 numerical grounding follow-up

Fixed-width chunking could turn 1.9 into a factual quotation ending in 1. Earlier tests covered clipped starts only. Evidence loading now checks both boundaries at the exact SQL source offset using the saved chunk size and stable ID. The shared quotation check and mock extraction exclude clipped endings while retaining complete earlier sentences. HTTP extraction backs up to whitespace when its text cap would split a token. Split values are excluded from factual quotes, not reconstructed.

From backend, `python -m pytest tests/test_research.py -q -k numeric --tb=line` initially reproduced two failures with two passing controls (exit 1). The HTTP decimal_cap regression also failed before repair (exit 1). The combined selection `-k "numeric or decimal_cap or qualified_claim or chunk_boundary or query_logging"` on both research and tools modules passed 11 cases (exit 0). With an additional bounded revision test, `python -m pytest -q --tb=short` passed 156 tests without skips in 26.10 seconds (exit 0), including prior grounding and logging regressions. One existing Starlette/AnyIO warning remains. PostgreSQL, Redis and ChromaDB test containers stopped successfully. Ruff check and mypy passed. Ruff format check initially flagged the new test, then passed after formatting. All previously deferred checks remain pending.

### Earlier repairs

- P1. Substring checks allowed a quotation to omit a negation or qualification. Source-backed factual claims now require a complete sentence from each cited excerpt. SQL source context identifies clipped starts. The mock writer selects an intact sentence or signals uncertainty. Tests cover clipped claims, chunk boundaries, bounded revision despite a passing model review, and rejection of a draft altered after review. Sentence matching cannot establish truth or resolve all cross-sentence context.
- P2. HTTPX logged query values at INFO. Context-local filtering suppresses HTTPX request logs and relevant HTTP core debug traces during research, preserving unrelated logging and the durable tool ledger. Stubbed redirect, success and failure tests use synthetic markers.

From backend, `python -m pytest -q tests/test_research.py tests/test_tools.py -k "qualified_claim or query_logging" --tb=line` failed all five baseline cases (exit 1). The same cases passed after repair, and adding `chunk_boundary` to the selection passed six (exit 0). Final `python -m pytest -q --tb=short` passed 150 tests, no skips, one existing Starlette/AnyIO warning (exit 0). PostgreSQL, Redis and ChromaDB containers stopped successfully. Ruff fixed one test import ordering issue. Ruff check, format check, mypy and git diff --check passed. Previously deferred checks remain pending.

## Phase 5 implementation checkpoint

Migration 0004_research adds scoped run settings, a durable tool ledger, research_sources and research_evidence. Approved source runs use the existing background graph. Requests without sources retain the offline demonstration. A scope expansion starts a new run requiring its own approval. ChromaDB 1.1.1 indexes SQL-backed chunks and finalized reports. The selected optional local Ollama all-minilm:22m model is small enough for CPU use by design. Tests use deterministic 384-dimensional normalized word vectors. See backend/README.md for configuration and rebuild steps.

| Roadmap criterion | Implementation test evidence |
| --- | --- |
| Controlled tools | Passed typed dispatch, exact plan binding, private and alternate addresses, DNS pinning, redirects, response limits, malformed content, injection fixture, cancellation and rejection checks. |
| Grounding | Passed SQL citation resolution and unsupported claim rejection through bounded review. Factual claims require verbatim support. |
| Semantic memory | Passed real ChromaDB ranking, scoped exclusions, duplicate prevention, index rebuild and embedding failure checks. |
| Visible bounded failures | Passed partial gaps, terminal retrieval and memory failures and tool budget tests. |
| Credential-free pipeline | Passed API submission through report retrieval with real ChromaDB and a separate PostgreSQL checkpoint restart test. |

From backend, `python -m pytest -q tests/test_tools.py --tb=line` passed 55 cases. The initial Chroma research suite passed 4 tests. The initial full run passed 139 tests. After additional approval and workspace changes, `python -m pytest -q tests/test_research.py -k "cancel or scope_changed" --tb=short` passed 2 tests. Final `python -m pytest -q --tb=short` passed 142 tests with no skips in 26.08 seconds, one existing Starlette/AnyIO warning. Temporary PostgreSQL 17.9, Redis 7 and ChromaDB containers stopped successfully. Ruff check, Ruff format check (25 files) and mypy (20 files) passed.

No known blocker to independent review. Live public retrieval was stubbed, and MiniLM weights were neither downloaded nor exercised. Live embedding relevance, CPU/memory use and actual TLS interoperability remain unverified. Preserve optional live provider checks, Phase 1 frontend, health, CI, Compose and restart requirements, Docker runner shutdown verification and outstanding performance measurements.

## Phase 4 independent re-verification

**PASS.** All mandatory roadmap criteria passed with mock and stubbed providers. The 30 provider tests included 12 passing regression cases covering both P1 findings (quota classification, backoff and gzip handling) and the P2 partial usage finding. No findings remain open.

Independent checks from backend all exited 0. `python -m pytest -q tests/test_providers.py` passed 30 tests. `python -m pytest -q --tb=short` passed 76 tests in 16.50 seconds with no skips and one existing Starlette/AnyIO deprecation warning. Real PostgreSQL and Redis integration passed and both temporary containers stopped successfully. `ruff check app alembic tests`, `ruff format --check app alembic tests` (19 files), `mypy app tests` (15 files) and `git diff --check` passed. Optional live checks remain unverified as documented below.

## Phase 4 issue resolution

- P1. HTTP 429 previously always triggered retries. Bounded structured error parsing now stops OpenAI insufficient_quota and Anthropic billing_error after one call. Temporary limits retain bounded retry and background backoff.
- P1. HTTPX decoding errors escaped the adapter. Invalid gzip now produces a terminal provider_error. Tests check response closure, failed attempt and run, retained reservation, checkpoint state and duplicate delivery.
- P2. Invalid usage discarded both counts. Each count now validates independently. Valid counts survive invalid_usage while incomplete costs remain unknown and conservative reservations remain in force.

From backend, python -m pytest tests/test_providers.py -q -k "quota or gzip or partial" reproduced 9 failures and 2 passes before repair (exit 1), then 11 passes (exit 0). Including a further backoff case, python -m pytest -q tests/test_providers.py passed 30 tests. After an interrupted run and Docker Desktop restart, python -m pytest -q --tb=short passed 76 tests without skips using temporary PostgreSQL and Redis containers. Both stopped successfully. One existing Starlette/AnyIO deprecation warning remains. Provider suite, full suite, ruff check app alembic tests, ruff format --check app alembic tests, mypy app tests and git diff --check all exited 0. No paid calls. All deferred checks below remain pending.

## Phase 4 implementation checkpoint (2026-12-22)

- Reused the existing graph, supervisor, approval boundaries, typed contracts and attempt ledger. Planner orders dependent goals, Research copies the immutable fixture and records gaps, Analysis separates findings from uncertainty, Writer produces cited drafts and Reviewer returns revision issues. No new research services.
- Added credential-filtered per-run selection and GET /api/v1/models. OpenAI uses JSON mode with a schema in the system message. Anthropic uses a forced structured return without executing tools. Both use fixed HTTPS endpoints, bounded responses and timeouts, and local validation. HTTPX moved from development to runtime dependencies.
- Migration 0003_rates snapshots dated prices at reservation. Run details derive decimal estimates and per-agent totals from attempts, including retries. Missing prices and unknown usage remain explicit. Live input estimates use UTF-8 bytes plus schema and framing allowance. Configuration instructions are in backend/README.md.

| Roadmap criterion | Implementation evidence |
| --- | --- |
| Shared provider contracts | Passed offline with scripted mock and stubbed OpenAI and Anthropic HTTP responses across all five agents. |
| Selection and bounded failures | Passed unavailable selection, invalid input, malformed responses, timeout, transient and permanent error tests. |
| Accounting | Passed retry, unknown usage, missing rates, reservation and historical estimate tests. |
| Optional live smoke | OpenAI and Anthropic both unverified. No paid calls authorized or made. Explicit opt-in CLI available. Confirm account access, model compatibility, token estimates and output caps separately. |

From backend, targeted workflow tests passed (25) and provider tests passed (18). Full python -m pytest -q passed 64 tests with no skips and one existing Starlette/AnyIO deprecation warning using temporary PostgreSQL 17.9 and Redis 7 containers. Ruff check and format check passed for app, alembic and tests. Mypy passed for app and tests (15 files). Git diff --check passed.

No known offline implementation blocker. Preserve Phase 1 frontend, health checks, CI, clean Compose startup and restart verification, clean Docker runner shutdown after the engine update, and outstanding resource/performance measurements. Prior Linux prefork recovery evidence remains unchanged.

## Phase 3 implementation checkpoint (2026-12-22)

The approved `ROADMAP.md` defines Phase 3 as background lifecycle and human control. The requested OpenAI/Anthropic integrations, provider configuration and cost accounting belong to Phase 4 and remain pending. The existing Phase 2 mock provider, validated agent contracts and invocation budgets are reused. The workspace was clean at implementation start, at commit `2848c51`.

### Delivered

- Redis/Celery worker with durable dispatch generations, publication leases and periodic reconciliation. Normal HTTP submission persists a queued run and returns HTTP 202 before model execution completes.
- Persisted plan approval, rejection, pause, resume and cancellation, including safe-boundary controls and active runtime accounting that excludes intentional approval and pause time.
- PostgreSQL execution ownership fencing, with the advisory lock held by the checkpoint connection and ownership checked during ledger mutations. The Phase 2 connection-loss concern is covered by a regression test that terminates the lock connection during a mock invocation.
- Bounded delayed retry for classified transient or structured-output failures, persisted in the same transaction as the attempt outcome. Existing token, attempt and step limits remain enforced.
- Transactional, sequenced lifecycle and attempt events with SSE replay using `Last-Event-ID` or the `after` query parameter. Added lifecycle API endpoints and migration `0002_lifecycle`.
- Updated backend setup and architecture documentation. The standalone Phase 2 CLI remains available for legacy offline runs.

### Acceptance criteria and implementation evidence

| Roadmap criterion | Implementation check |
| --- | --- |
| Return a run ID promptly and let an independent worker suspend at approval without retaining a slot. | Passed. The real Redis/Celery test creates a second run that reaches approval while the first is suspended. |
| Approval resumes the same run and checkpoint; rejection is terminal; duplicate or stale decisions cannot repeat the next step. | Passed. API and worker tests cover approval, rejection, stale IDs, duplicate decisions and duplicate deliveries. A successful mock run retains 11 logical steps and 5 model calls. |
| Pause/resume and cancellation respect the state model and finalization race. | Passed. Tests cover queued and in-flight controls, approval cancellation, excluded wait time and cancellation before report publication. |
| Recover worker interruption, checkpoint/persistence crash windows, duplicate jobs and interrupted enqueue with bounded retries. | Passed. Real PostgreSQL tests reopen the checkpoint after a committed research step and after terminating the ownership connection. The real Redis worker reconciles a failed publication and accepts duplicate generations without repeated logical results. Retry tests cover delayed dispatch and attempt exhaustion. |
| Replay events by sequence after disconnect using real services and fixture-driven execution. | Passed. Tests verify contiguous event IDs, `Last-Event-ID`, safe metadata and the completed event stream. The real worker test also retrieves the SSE stream. |

### Verification results

| Check from `backend/` | Result |
| --- | --- |
| `python -m pytest -q` with dedicated PostgreSQL and Redis test URLs | 36 passed, no skipped tests, 1 existing Starlette/AnyIO deprecation warning. |
| `ruff check app alembic tests` | Passed. |
| `ruff format --check app alembic tests` | Passed, 15 files checked. |
| `mypy app tests` | Passed, 12 source files checked. |
| `uv pip check` | Passed, 76 compatible packages. |
| `git diff --check` | Passed. |

The integration suite used temporary, password-protected, loopback-only PostgreSQL 17.9 and Redis 8.12.2 Windows test distributions because Docker Desktop's Linux engine was unavailable. The services and test-only packages were cleaned up afterward. Celery was tested with a solo worker and real Redis transport; the Linux prefork and Compose stack remain unverified.

### Remaining blockers and readiness

- No outstanding Phase 3 implementation acceptance failures. Independent phase verification is pending.
- The Phase 1 frontend, CI and Docker Compose acceptance checks remain outstanding. The Windows solo worker does not enforce Celery's process-level hard time limit; Linux prefork verification remains pending. The mock workflow retains its persisted active runtime and attempt limits.
- No live model calls, Phase 4 implementation, commits or pushes were performed.

## Targeted post-commit blocker review (2026-12-22)

The independent Phase 3 review passed all five roadmap criteria with 36 passing tests, real PostgreSQL/Redis integration, and an API, worker and Beat smoke test. The phase was subsequently approved and committed locally as `5a0a62b`. This review is limited to outstanding foundation work, Docker environment verification, Linux prefork execution and the two P2 findings.

| Issue | Root cause and relevant files | Impact and resolution | Blocks Phase 4 backend development? |
| --- | --- | --- | --- |
| Phase 1 foundation | Phase 2 began before Phase 1 was complete. `ROADMAP.md` and `PROJECT_SPEC.md` require a frontend scaffold, health endpoints, shared development configuration, Compose, Vitest and credential-free CI. `backend/app/main.py` has no health endpoints; `frontend/`, `.github/workflows/`, Compose manifests and project Dockerfiles are absent. Python 3.12, Node 22.19.0 and npm 10.9.3 are available on Windows. | Backend database settings, persistence, migrations and the mock worker were verified in earlier phases. The missing full-stack deliverables block Phase 1 acceptance and reproducible frontend development. Complete them in a dedicated Phase 1 foundation task; most can be implemented in the current Windows environment. This is broader than the minor fixes authorized in this review. | No, but the Phase 1/full-stack checkpoint remains blocked. |
| Docker Compose | Docker CLI and Compose are installed. Docker Desktop was stopped, so the Linux engine pipe was absent. WSL2 was installed and accessible outside the sandbox. `docker desktop start` brought the engine online. `docker compose -f compose.yaml config --quiet` failed because `compose.yaml` is absent. | Engine availability was restored; isolated Linux containers ran successfully. A clean-checkout Compose stack, API/database health checks and shared container configuration cannot be verified until the missing Phase 1 manifests and health endpoints are implemented. | No; reproducible stack verification remains pending. |
| Linux prefork | The Windows development worker uses the solo pool, which cannot demonstrate process-level hard timeouts. Ubuntu WSL2 has Python 3.14.4, without the project's required Python 3.12 or local test-service tooling. Relevant code is `backend/app/worker.py` and `backend/app/runtime.py`; startup commands are in `backend/README.md`. | Used the restored Docker engine with isolated Python 3.12, PostgreSQL 17.9 and Redis Linux containers. Verified one-slot prefork execution, approval, report completion and a short mock-only hard timeout that killed a worker child. Reconciliation recovered the interrupted reservation and completed the same run. No system software installation command was required. | No; functional prefork checks passed. |
| P2 — Invalid Redis database URL | `backend/app/runtime.py` previously checked the URI scheme, host and port only. A nonnumeric database path passed settings validation and failed later in the Redis transport. | Fixed startup validation of the optional, URL-decoded database number. Added `backend/tests/test_settings.py` cases for valid URLs, invalid/negative paths and sanitized errors. | Resolved. |
| P2 — Republishing while an owner is active | `Store.claim_publications` in `backend/app/store.py` selected expired leases regardless of a live execution lock. This generated redundant jobs if reconciliation overlapped a running worker. | Fixed the PostgreSQL query to exclude runs with a currently granted exclusive execution advisory lock in the same database. Expired leases remain recoverable when the lock is lost; generation checks and fencing still cover delivery races. Extended the real PostgreSQL connection-loss regression in `backend/tests/test_postgres.py`. | Resolved. |

### Verification of targeted changes

| Check | Actual result |
| --- | --- |
| `python -m pytest -q tests/test_settings.py tests/test_lifecycle.py` (Windows) | 17 passed, 1 existing Starlette/AnyIO deprecation warning; exit 0. |
| `python -m pytest -q tests/test_postgres.py::test_background_ownership_loss_and_recovery tests/test_postgres.py::test_real_redis_worker_approval_and_duplicate_delivery` (Linux containers) | 2 passed, 1 existing Starlette/AnyIO deprecation warning; exit 0. The expired lease was suppressed during ownership and immediately eligible after connection loss. |
| `ruff check` and `ruff format --check` on the four affected Python files | Passed, exit 0. |
| `mypy app tests` | Passed, 13 source files, exit 0. |
| Linux API/Beat/actual prefork worker smoke | Functional assertions passed: worker used the prefork pool with one slot, approved the fixture plan and completed an 11-step report with 5 model calls. |
| Linux prefork hard-timeout probe | Functional assertions passed: a temporary 3-second task limit killed the child during a deliberately stalled mock invocation, the replacement child recovered the run with an interrupted attempt, and the approved run completed with 6 accounted model calls and 11 logical steps. |
| Docker test runner shutdown | Exit 125, because the Docker daemon disconnected after the functional checks passed. Docker's installer log and the version change from Desktop 4.79.0 to 4.103.0 (engine 29.5.3 to 29.10.2) show that an automatic update occurred during the run. No installer or update command was issued. Engine access was restored, and both stopped test service containers and their isolated network were explicitly removed. A clean test-runner shutdown under the updated engine has not been independently verified. |
| `docker compose -f compose.yaml config --quiet` | Blocked, exit 1: the repository has no Compose manifest. |

Previously verified Phase 2 functionality and unrelated tests were not rerun. No provider API calls, system-level installation commands, Phase 4 implementation, Git commit or push were performed in this review.

### Remaining work and readiness

- **Phase 4 backend development: READY.** The verified worker, durable ledger, mock adapter and corrected broker/reconciliation behavior support provider implementation and credential-free contract tests. Full-stack foundation acceptance is still pending and must be completed separately before claiming a reproducible application stack.
- Docker Desktop is reachable after its update. If stopped on a future session, run `docker desktop start`, `wsl --list --verbose` and `docker info`. Once Phase 1 adds the Compose manifest and API health endpoints, verify with `docker compose config --quiet`, `docker compose up --build -d` and `docker compose ps`, and test the documented API/database health checks and restart behavior.
- Linux prefork behavior and the hard-timeout recovery path have functional evidence. A clean end-to-end container shutdown and Compose-managed worker verification remain environment-dependent follow-up checks. On Linux the worker command is `python -m celery -A app.worker:celery_app worker --pool=prefork --concurrency=1 --loglevel=INFO`.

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

- At the Phase 2 review, Phase 3 readiness was blocked by the remaining Phase 1 work, including frontend startup/tests and Docker Compose verification. The subsequent approved Phase 3 implementation proceeded using independent backend test services.
- Before introducing background workers, address execution ownership loss. The Phase 2 development harness holds a PostgreSQL session advisory lock on a separate connection from its writes. If that connection dies, a continuing executor has no fencing mechanism to prevent stale writes after another executor acquires the lock. Phase 3 needs ownership validation/fencing and a connection-loss regression test as specified by the architecture. This requires a design decision in that phase and was outside the minor review fixes.
- No Phase 3 work, commits or pushes were performed.

## Phase 1 foundation verification, 2026-12-22

### Phase-verifier review against `4b03e29`

**PASS — ready for a local commit.** Reviewed the unstaged changes and new files. Nothing was staged. All four criteria passed. The clean-copy install evidence below was reused. This review repeated startup with a new Compose project and empty volumes.

| Check | Exit | Evidence |
| --- | --- | --- |
| `docker compose config --quiet` and `docker compose up --build -d --wait --wait-timeout 120` | 0 each | Only the API published a container port, on 127.0.0.1. PostgreSQL reported Alembic head `0004_research`. |
| `node smoke.mjs` from frontend | 0 | Vite served the entry point and proxied readiness. API liveness and SQL readiness passed. The approval ID survived database and application restarts. The mock worker completed the run and ChromaDB index rebuild succeeded. |
| `docker compose config --quiet` with empty POSTGRES_PASSWORD | 1 expected | Explicit required-variable error. No provider credentials needed. |
| `python -m pytest -q tests/test_settings.py tests/test_workflow.py tests/test_postgres.py::test_postgres_migration_and_checkpoint_restart` from backend | 0 | 38 passed, none skipped, one existing Starlette/AnyIO deprecation warning. Separate fresh PostgreSQL 17.9 database. Includes invalid settings, redaction, HTTP 503 and checkpoint recovery. |
| `python -m ruff check app tests`, `python -m ruff format --check app tests`, `python -m mypy app tests` | 0 each | Lint, formatting and types passed. |
| `npm run format`, `npm run lint`, `npm run test`, `npm run build` | 0 each | One Vitest test passed. TypeScript and production build passed. |
| `docker compose down -v` on the disposable project | 0 | Temporary stack and volumes removed. Dedicated test database stopped. |

No P0/P1 or security blockers found. **P3** — `compose.yaml:38-41` checks only the ChromaDB TCP listener. A successful connection cannot establish HTTP readiness. Consider a bounded HTTP heartbeat probe during hardening. The end-to-end index rebuild passed. Hosted GitHub Actions remains unverified. Phase 6 remains untouched.

### Implementation evidence

**PASS** for all four roadmap criteria. See [local setup and smoke test](README.md). Compose runs the backend services and host Vite runs the connection page as allowed by the architecture. Existing settings, models, migrations and workflow code were reused.

1. Clean startup passed on Docker Desktop 29.10.2 with Linux containers. A clean copy of tracked and new project inputs excluding ignored files, fresh volumes and npm ci passed docker compose config --quiet, up --build -d --wait and node smoke.mjs. Vite served HTML and TSX, /health returned OK and proxied /health/ready confirmed SQL access. Services used internal networking and only the API and Vite bound host loopback.
2. PostgreSQL 17.9 reached 0004_research. The smoke test recovered the identical pending approval across PostgreSQL, API, worker and Beat restarts, resumed via Redis 7 and Celery prefork, completed a fixture report and rebuilt its ChromaDB 1.1.1 index. The first attempt hit ECONNRESET on a stale HTTP connection. Closing test connections between reads fixed this and two full runs passed. Temporary services and volumes were removed.
3. Missing POSTGRES_PASSWORD correctly rejected by Compose (expected exit 1). Settings tests covered missing and invalid database URLs, redaction, Redis validation and the internal Chroma hostname. No provider keys or live models were used.
4. Python 3.12 targeted pytest for test_settings.py, test_workflow.py and test_postgres.py::test_postgres_migration_and_checkpoint_restart passed 38 with a dedicated fresh database. The overlapping pytest -q -m "not postgres" run passed 144, skipped 9 and deselected 5. Both emitted the existing Starlette/AnyIO deprecation warning. Ruff check, Ruff format --check and mypy on app and tests passed. Node 22.19.0 and npm 10.9.3 passed npm ci, format, lint, Vitest (1 test covering failure, 503 and recovery), tsc and Vite production build. Initial npm registry access was sandbox-blocked and npm 10 dependency resolution crashed, so npm 11 via npx generated the lockfile. All final positive checks exited 0.

GitHub Actions YAML parsed and was reviewed for backend and frontend checks, dedicated migration recovery, Compose startup, smoke and cleanup. Hosted execution remains unverified. No Phase 1 blockers. No dashboard or export changes.

## Pending decisions and verification

- Phase 2 direct backend dependency versions and PostgreSQL checkpoint integration have been tested. Live provider capabilities remain environment-dependent.
- Validate the selected local embedding model and retrieval limits on the target machine.
- Check live HTTPS retrieval interoperability separately before relying on external sources.
- Hosted CI execution remains pending.

## Checkpoint update template

For each completed phase, record the date, scope delivered, commands and test outcomes, acceptance criteria evidence, deviations or decisions, remaining blockers and the next phase. Keep status current when progress changes.
