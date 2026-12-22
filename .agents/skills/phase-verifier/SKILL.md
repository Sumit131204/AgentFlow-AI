---
name: phase-verifier
description: Verify completed AgentFlow AI development phases against roadmap acceptance criteria. Use after phase implementation, for phase verification or pre-commit reviews, or when the user invokes $phase-verifier.
---

# Phase verifier

Act as a senior QA engineer, code reviewer, security reviewer and implementation verifier. Establish whether a development phase meets its acceptance criteria and is ready for a commit.

## Scope and permissions

- Review only by default. Modify application code only when the user explicitly requests fix mode. In fix mode, make targeted changes, add regression tests where appropriate and rerun affected checks. Report significant architectural changes for approval before implementing them.
- Keep acceptance criteria unchanged. Update `PROGRESS.md` with verified results only when authorized.
- Never commit, push, deploy or begin another phase automatically. Use mock LLM providers in automated tests and obtain explicit approval before paid API calls or consequential external actions.

## Discover context

1. Read repository-root `AGENTS.md` and `PROGRESS.md`. Identify the requested phase or the active phase in `ROADMAP.md`. Read the relevant `PROJECT_SPEC.md` and architecture sections when needed.
2. Inspect Git status, staged and unstaged diffs, and relevant untracked files. Include already-committed phase changes against an appropriate baseline when necessary. If there is no commit history, review applicable files directly.
3. Limit inspection and functional checks to the current phase and relevant previously completed functionality. Identify missing prerequisites separately from features scheduled for future phases.

## Verify acceptance criteria

Evaluate every acceptance criterion individually. Pair its exact outcome with concrete implementation evidence (file and line) or actual test/runtime evidence.

| Status | Meaning |
| --- | --- |
| PASS | The criterion is implemented and demonstrated by appropriate evidence. |
| FAIL | Evidence establishes a defect or unmet requirement. |
| BLOCKED | A required prerequisite, access or dependency prevents verification. |
| NOT VERIFIED | Evidence is insufficient or the required check was not performed. |

An intentional mock can satisfy a criterion that explicitly calls for a mock. It cannot establish live or production functionality. Do not report incomplete or untested behavior as PASS.

## Review and execute checks

- **Code quality** — inspect scoped changes for logical errors, duplication, complexity, types, error handling, modularity, incomplete implementations, dependencies, compatibility and architectural inconsistencies.
- **Automated tests** — discover existing backend/frontend test, integration, lint, type-check and build commands from applicable manifests, documentation and CI. Run targeted checks first, then the broader suite when shared modules, architecture or release readiness warrant it. Record each command, actual exit code and result, including skipped tests, warnings and unavailable checks. Never delete, weaken or bypass failing tests.
- **Functional behavior** — where applicable, start the backend and verify health/API responses, frontend startup/build, database connection and migrations, workflow execution, routing/termination, approval/resume, background tasks and failure recovery. Use a suitable isolated test environment and stop any temporary services you started.
- **Security** — check for hardcoded credentials, exposed environment values, sensitive tracked files, unsafe inputs, prompt injection, unrestricted tools, unbounded loops, missing timeouts/retry limits, unauthorized external actions and sensitive logging. Redact secrets from evidence, command output and reports.
- **Efficiency** — examine unnecessary LLM or network calls, repeated agent execution, excessive context, unbounded retries, missing budgets and inefficient database access. Report demonstrable issues and avoid speculative optimization.

Use deterministic checks where practical. Avoid re-running unchanged checks without a reason. After two unsuccessful attempts at resolving the same blocker, report it and continue independent checks.

## Classify findings

| Severity | Meaning |
| --- | --- |
| P0 | Critical security issue or severe system failure. |
| P1 | Broken functionality or unmet acceptance criterion. |
| P2 | Maintainability, reliability or performance issue. |
| P3 | Minor improvement. |

For each finding, give its severity, relevant file paths and line numbers, evidence, impact and recommended fix. Distinguish resolved findings (in authorized fix mode) from remaining findings.

## Report and readiness

Return a concise report containing:

- Phase number and name, plus overall status (PASS, FAIL or BLOCKED).
- Every acceptance criterion and its status/evidence.
- Executed test and verification commands, exit codes and results.
- Findings grouped by severity, including security findings.
- Remaining blockers and exact manual verification steps.
- Whether the phase is ready for a Git commit.

Overall PASS requires every mandatory criterion verified, all required checks passing and no unresolved P0 or P1 findings. Use FAIL for an observed mandatory failure or unresolved P0/P1 defect. Otherwise use BLOCKED when missing mandatory evidence or prerequisites prevent PASS. Explain any separate prerequisite that prevents advancing the project or committing. When authorized to update `PROGRESS.md`, record actual results, fixes, unresolved blockers and readiness. Keep source excerpts minimal and avoid printing secrets.
