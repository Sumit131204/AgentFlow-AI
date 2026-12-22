# AgentFlow AI project specification

## 1. Product objective

AgentFlow AI accepts a research or analysis request and coordinates specialized AI agents to produce a structured, citation-backed report. Users can inspect progress, control the execution and retrieve completed reports. The platform is intended to demonstrate practical agent orchestration, durable workflows, provider abstraction and full-stack engineering.

The first release targets a single operator running the system locally. Public deployment, account management and multi-tenant isolation are later capabilities.

## 2. User workflow

1. Enter a research objective, optional supporting context, permitted source URLs and an available model configuration.
2. Submit the request and receive a run identifier immediately while a worker plans the work in the background.
3. Inspect the proposed tasks and research tool scope, then approve or reject the plan. Additional approval is required if the workflow proposes a consequential action or expands the permitted research scope.
4. Observe agent progress, execution events, usage and estimated costs. Pause, resume or cancel the run as appropriate.
5. Review the resulting report, citation list and quality review. Export successful reports as Markdown and revisit previous runs.

## 3. MVP functional requirements

| Area | Required behavior |
| --- | --- |
| Task submission and history | Validate inputs, create persistent runs, list previous runs with status and timestamps, and retrieve run details. |
| Orchestration | Run a bounded LangGraph workflow with Supervisor, Planner, Research, Analysis, Writer and Reviewer agents. Support conditional routing, delegated tasks, review-driven revision and explicit terminal outcomes. |
| Structured outputs | Validate versioned Pydantic contracts for plans, evidence, analysis, report drafts and review decisions. Reject incompatible or malformed output, with bounded recovery. |
| Tool calling | Research agents request registered read-only tools through a typed dispatcher. Provide a deterministic fixture tool and controlled HTTP retrieval of approved public source URLs. |
| Source tracking | Store retrieved source metadata, stable evidence identifiers and relevant excerpts. Reports cite evidence or source identifiers that resolve to recorded sources. |
| Memory | Index selected research evidence and finalized report content in ChromaDB. Retrieve relevant evidence using metadata filters for the appropriate run or local workspace. PostgreSQL stores authoritative records and permits re-indexing. |
| Human approval | Persist plan approvals, rejections and any additional scope approvals. Suspend execution while awaiting the operator's decision, then resume from the appropriate saved boundary. |
| Workflow controls | Support asynchronous pause, resume and cancel. Preserve completed work and expose pending control requests while an in-flight call reaches a safe boundary. A cancelled run cannot publish a completed result. |
| Background execution | Use Celery with Redis as broker, durable PostgreSQL records and LangGraph checkpoints to continue work across supported worker restarts. |
| Progress and execution history | Display workflow state, current agent, step outcomes and timestamps through a persisted event stream with reconnect and history support. |
| Usage and cost | Record model/provider, input and output tokens, usage provenance, attempt outcome and estimated cost per invocation. Aggregate by agent and run. Mark unknown usage or rates explicitly. |
| Error recovery | Apply bounded retries to transient failures, handle invalid structured responses within the same budget, and expose sanitized errors. Preserve recoverable state while avoiding duplicate logical results. |
| Model configuration | Support allowlisted provider/model combinations for OpenAI, Anthropic and a deterministic mock implementation, selected per run. Keep keys server-side and validate availability before dispatch. |
| Report and export | Display a structured Markdown report with citations and a quality review. Download the approved final report as `.md`. Preserve failed review reasons in history. |

### Agent responsibilities

| Agent | Input and required output | Authority |
| --- | --- | --- |
| Supervisor | Run state, task statuses and review results → validated next action or terminal decision | Requests delegation and revision. Application routing rules enforce all budgets and permissions. |
| Planner | User objective and constraints → ordered tasks, acceptance goals and proposed research scope | Proposes work for approval. |
| Research | Approved task and source scope → source records, evidence references and retrieval gaps | May invoke only registered and permitted read-only tools. |
| Analysis | Research evidence and task goals → synthesized findings, limitations and evidence links | Associates claims with available evidence and identifies uncertainty. |
| Writer | Plan and analysis → structured draft, conclusions and citation references | Produces report drafts and requested revisions. |
| Reviewer | Draft, plan and evidence → pass/fail decision, issues and revision instructions | Checks coverage, consistency and grounding. Application also validates citation references deterministically. |

### Report structure and completion

Reports include a title, executive summary, research objective and scope, key findings, analysis, limitations, conclusion and references. The writer adapts section detail to the request. A successful run requires a passing reviewer decision and a deterministic citation integrity check. Unsupported factual claims must be identified as uncertain or removed. When evidence is insufficient or review fails after the allowed revisions, the run records a failed outcome with review diagnostics. Automated quality review reduces errors but cannot guarantee factual accuracy.

## 4. Workflow state model

| State | Meaning |
| --- | --- |
| `queued` | Accepted for execution or resumed and awaiting a worker. |
| `running` | Executing an agent, tool or deterministic transition. |
| `awaiting_approval` | Suspended at a persisted human decision checkpoint. |
| `paused` | Suspended at a safe execution boundary at the operator's request. |
| `completed` | Validated final report is available for export. |
| `failed` | A limit, unrecoverable error, rejected approval or exhausted quality revision prevented completion. |
| `cancelled` | Operator cancellation became effective and execution is terminal. |

Pause and cancellation intent are stored separately from the current state while a running step finishes. Terminal states are immutable. A new attempt after failure or cancellation creates a linked new run. Resuming an awaiting-approval run requires the pending approval decision. Pause requests during approval can be rejected with a clear conflict response. Cancel is permitted from any nonterminal state, subject to serialization with finalization.

## 5. Non-functional requirements

| Concern | Requirement |
| --- | --- |
| Architecture | Modular backend with typed interfaces, dependency injection at boundaries, versioned API contracts and centralized validated configuration. |
| Durability | Application state, approvals, audit events, results and graph checkpoints survive API and worker restarts. Redis is the delivery mechanism, with recovery for missing or duplicate tasks. |
| Security | Credentials in environment/secret configuration, restricted tool execution, application-level authorization of controls and approvals, safe HTTP retrieval and sanitized operational logs. Bind the local MVP to loopback and restrict service network access. |
| Untrusted content | Treat retrieved content and model output as data. Never grant tool access or approval based on source text or model output. Prevent arbitrary command execution, SSRF, unsafe redirects, oversized downloads and report-rendering script injection. |
| Observability | Correlate run, agent, step and attempt IDs in structured logs and events. Expose useful status and sanitized failure codes without logging task text, model prompts or raw document contents. |
| Responsiveness | Submit work without waiting for model calls. Target run creation and persisted progress retrieval within 500 ms at p95 on a warm local stack under one active run. Measure during integration testing. |
| Resource use | Target a Windows laptop with 16 GB RAM, using Linux containers through Docker Desktop/WSL2, one worker execution slot by default and a lightweight CPU-compatible embedding model. Mock workflows run offline after dependencies and required images are available. |
| Developer experience | Reproducible Docker Compose startup, Alembic migrations, documented setup/configuration, automated Pytest and Vitest checks, and GitHub Actions CI without provider keys. |

### Runtime limits

Initial development defaults are configurable server-side. Validate the limits at startup and snapshot relevant values per run for reproducibility.

| Limit | Proposed default |
| --- | --- |
| Workflow execution steps | 24 attempted steps, including retries and revisions |
| LLM calls | 16 attempts per run |
| Run token budget | 40,000 combined estimated/actual input and output tokens |
| Quality revision | 1 revision cycle after the initial draft |
| Attempts | Maximum 2 attempts per logical transient operation, subject to remaining run budgets |
| Network timeout | 60 seconds per LLM call and 30 seconds per research request |
| Active execution deadline | 10 minutes per run, including retries/backoff and recovery of interrupted steps. Intentional approval and pause time is excluded. |
| Research tools | Maximum 12 tool attempts per run, 5 approved URLs per plan, capped response size and extracted text length |

Reserve estimated input and maximum output tokens before each LLM attempt, then reconcile with actual usage when available. Count failed and interrupted attempts against limits and retain conservative reservations when actual usage is unavailable. Refuse further execution when a new operation would exceed a limit. Validate provider-specific token estimates and output caps during implementation. Record costs using configurable, dated model rates without presenting estimates as billing totals. Unknown usage and missing rates stay distinguishable from zero.

### Data handling

- Keep tasks, source excerpts and reports in local persistent volumes. Live model use transfers the necessary request and evidence content to the selected provider, as disclosed during configuration and submission.
- Limit semantic retrieval to permitted data scopes. Retrieved memory is untrusted and must re-enter the evidence validation process before use in reports.
- Avoid storing secrets in application records and reduce logging to safe metadata. Provider errors must be sanitized before exposing them to users.
- Provide documented local data removal procedures covering PostgreSQL and ChromaDB. Automated retention and deletion workflows are deferred.

## 6. Advanced features after MVP

- Authentication, multiple users, tenant-scoped authorization, quotas and public deployment hardening.
- Parallel agent fan-out, task dependencies beyond the initial ordered plan, reusable workflow templates and visual workflow editing.
- Additional research connectors (search APIs, PDF ingestion and private knowledge sources), richer provenance controls and citation linking to precise document locations.
- External action tools with action-specific human approval, least-privilege credentials and auditability.
- Automated retention and deletion, richer evaluation datasets, trace visualization, usage analytics, provider fallback policies and configurable approval policies.
- Scaling and distributed worker execution with workload isolation, deployment automation and operational monitoring.

## 7. Implementation assumptions and dependencies

- A compatible Python and Node.js toolchain, Docker Desktop with Linux containers, and sufficient disk space and memory are available. Pin compatible versions during setup after checking current dependency documentation.
- LangGraph graph checkpointing with PostgreSQL must be tested against SQLAlchemy/Alembic ownership and Celery interruption behavior before the workflow is expanded. Graph API choices are subject to that compatibility spike.
- Live research and model calls require network access. The default mock path requires no model keys, with deterministic evidence and embedding fixtures.
- OpenAI and Anthropic need separate provider credentials when enabled. Embeddings are accessed through an independent interface so model provider and memory implementation can vary independently. Select and pin a small CPU-capable embedding model during the memory phase.
- The initial model list and rates are configurable and depend on provider availability. Provider-specific structured output capabilities and token counting need compatibility tests.
- MVP public source retrieval requires approved URLs and bounded retrieval of supported text/HTML content. Search APIs, JavaScript-rendered sites and binary document parsing can be added later.
- CI uses mocks and local dependency services. GitHub Actions can be configured in a later implementation phase once the repository is ready.

## 8. Technical risks

| Risk | Planned mitigation |
| --- | --- |
| Agent loops and unpredictable cost | Enforce execution, attempt, time and token limits outside prompts. Use deterministic route guards and explicit terminal conditions. |
| Hallucinated citations and weak evidence | Preserve source/evidence IDs, validate every citation reference and use a bounded reviewer feedback loop. Include uncertainty and retrieval limitations. |
| Duplicate jobs or state/checkpoint divergence | Use a durable dispatch record, single-run execution lock, stable logical step IDs, idempotent writes and an explicit restart reconciliation strategy. |
| Prompt injection and SSRF | Separate tool permissions from model output, enforce approvals and source scope, validate network destinations and redirects, cap payloads and sanitize rendered reports. |
| Model API differences or outages | Normalize provider contracts and errors, validate outputs, apply bounded retries and maintain fixture-based contract tests. |
| Memory isolation or stale index | Store authoritative records in PostgreSQL, include scope and source version in index metadata, use deterministic vector IDs and support rebuilding. |
| Windows/container resource pressure | Keep worker concurrency at one by default, cap content and embedding workload, defer parallel agents and measure actual local resource use. |
| Changing prices and incomplete usage | Version configured pricing and usage provenance, preserve missing data and clearly label estimates. |
