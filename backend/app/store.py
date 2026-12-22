import json
import logging
from contextlib import contextmanager
from contextvars import ContextVar
from decimal import Decimal
from typing import Any, Iterator
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    Boolean,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    String,
    Text,
    create_engine,
    func,
    select,
    text,
)
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from app.contracts import Agent, Limits, RunRequest
from app.providers import MOCK, ModelConfig, Rate


class WorkflowFailure(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class RunNotFound(Exception):
    pass


class RunBusy(Exception):
    pass


class RunConflict(Exception):
    pass


class RunSuspended(Exception):
    pass


TERMINAL = ("completed", "failed", "cancelled")
RUNNABLE = ("queued", "running")


class Base(DeclarativeBase):
    pass


class Run(Base):
    __tablename__ = "runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    sources: Mapped[list[str]] = mapped_column(JSON, default=list)
    workspace: Mapped[str] = mapped_column(String(64), default="local")
    tool_log: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    objective: Mapped[str] = mapped_column(Text)
    context: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(String(80))
    graph_version: Mapped[int] = mapped_column(Integer)
    limits: Mapped[dict[str, Any]] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(20))
    created_at: Mapped[float] = mapped_column(Float)
    started_at: Mapped[float | None] = mapped_column(Float)
    finished_at: Mapped[float | None] = mapped_column(Float)
    attempted_steps: Mapped[int] = mapped_column(Integer)
    model_calls: Mapped[int] = mapped_column(Integer)
    charged_tokens: Mapped[int] = mapped_column(Integer)
    failure_code: Mapped[str | None] = mapped_column(String(80))
    report: Mapped[str | None] = mapped_column(Text)
    background: Mapped[bool] = mapped_column(Boolean, default=False)
    control: Mapped[str | None] = mapped_column(String(12))
    active_started_at: Mapped[float | None] = mapped_column(Float)
    active_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    owner_version: Mapped[int] = mapped_column(Integer, default=0)
    event_sequence: Mapped[int] = mapped_column(Integer, default=0)


class Source(Base):
    __tablename__ = "research_sources"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id"), index=True)
    workspace: Mapped[str] = mapped_column(String(64))
    original_url: Mapped[str] = mapped_column(Text)
    final_url: Mapped[str] = mapped_column(Text)
    retrieved_at: Mapped[float] = mapped_column(Float)
    content_type: Mapped[str] = mapped_column(String(32))
    content: Mapped[str] = mapped_column(Text)
    digest: Mapped[str] = mapped_column(String(64))
    redirects: Mapped[int] = mapped_column(Integer)


class Chunk(Base):
    __tablename__ = "research_evidence"
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id"), primary_key=True)
    id: Mapped[str] = mapped_column(String(8), primary_key=True)
    source_id: Mapped[str] = mapped_column(ForeignKey("research_sources.id"))
    excerpt: Mapped[str] = mapped_column(Text)
    digest: Mapped[str] = mapped_column(String(64))


class Approval(Base):
    __tablename__ = "run_approvals"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id"), unique=True)
    plan_ordinal: Mapped[int] = mapped_column(Integer)
    requested_at: Mapped[float] = mapped_column(Float)
    decision: Mapped[str | None] = mapped_column(String(12))
    decided_at: Mapped[float | None] = mapped_column(Float)


class Dispatch(Base):
    __tablename__ = "run_dispatches"
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id"), primary_key=True)
    generation: Mapped[int] = mapped_column(Integer)
    due_at: Mapped[float] = mapped_column(Float)
    publish_after: Mapped[float] = mapped_column(Float, index=True)


class RunEvent(Base):
    __tablename__ = "run_events"
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id"), primary_key=True)
    sequence: Mapped[int] = mapped_column(Integer, primary_key=True)
    timestamp: Mapped[float] = mapped_column(Float)
    kind: Mapped[str] = mapped_column(String(40))
    data: Mapped[dict[str, Any]] = mapped_column(JSON)


class Step(Base):
    __tablename__ = "workflow_steps"

    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id"), primary_key=True)
    ordinal: Mapped[int] = mapped_column(Integer, primary_key=True)
    agent: Mapped[str] = mapped_column(String(20))
    output: Mapped[dict[str, Any] | None] = mapped_column(JSON)


class Attempt(Base):
    __tablename__ = "workflow_attempts"
    __table_args__ = (
        ForeignKeyConstraint(
            ["run_id", "ordinal"], ["workflow_steps.run_id", "workflow_steps.ordinal"]
        ),
    )

    run_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    ordinal: Mapped[int] = mapped_column(Integer, primary_key=True)
    number: Mapped[int] = mapped_column(Integer, primary_key=True)
    model: Mapped[str | None] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(20))
    error_code: Mapped[str | None] = mapped_column(String(80))
    rate: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    reserved_tokens: Mapped[int] = mapped_column(Integer)
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    started_at: Mapped[float] = mapped_column(Float)
    finished_at: Mapped[float | None] = mapped_column(Float)


def invocation_usage(attempt: Attempt) -> dict[str, Any]:
    inputs, outputs = attempt.input_tokens, attempt.output_tokens
    cost = None
    provenance = "unknown"
    if inputs is not None and outputs is not None:
        provenance = "estimated" if attempt.model == MOCK else "reported"
        if attempt.model == MOCK:
            cost = Decimal(0)
        elif attempt.rate:
            cost = Rate.model_validate(attempt.rate).estimate(inputs, outputs)
    return {"usage_source": provenance, "estimated_cost_usd": cost}


def aggregate(rows: list[dict[str, Any]]) -> dict[str, Any]:
    unknown = sum(row["usage_source"] == "unknown" for row in rows)
    missing = sum(row["estimated_cost_usd"] is None for row in rows)
    subtotal = sum((row["estimated_cost_usd"] or Decimal(0) for row in rows), Decimal(0))
    return {
        "calls": len(rows),
        "unknown_usage_calls": unknown,
        "unpriced_calls": missing,
        "missing_rate_calls": sum(row["model"] != MOCK and not row["rate"] for row in rows),
        "known_input_tokens": sum(row["input_tokens"] or 0 for row in rows),
        "known_output_tokens": sum(row["output_tokens"] or 0 for row in rows),
        "known_cost_usd": subtotal,
        "estimated_cost_usd": None if missing else subtotal,
    }


def postgres_engine(dsn: str) -> Engine:
    return create_engine(
        make_url(dsn).set(drivername="postgresql+psycopg"), pool_pre_ping=True, hide_parameters=True
    )


class Store:
    def __init__(self, engine: Engine, models: ModelConfig | None = None, workspace: str = "local"):
        self.workspace = workspace
        self.models = models or ModelConfig()
        self.engine = engine
        self.sessions = sessionmaker(engine, expire_on_commit=False)
        self.owner: ContextVar[tuple[str, int, int | None] | None] = ContextVar(
            "execution_owner", default=None
        )

    @contextmanager
    def execution_lock(self, run_id: str, checkpoint_connection: Any = None) -> Iterator[None]:
        if self.engine.dialect.name != "postgresql":
            yield  # In-memory/single-executor test stores only.
            return
        key = int.from_bytes(UUID(run_id).bytes[:8], "big", signed=True)
        if checkpoint_connection is not None:
            # The worker's checkpoint writes share the lock connection. Losing it also
            # disables checkpoint writes; it is never transparently reconnected.
            row = checkpoint_connection.execute(
                "SELECT pg_try_advisory_lock(%s) AS acquired, pg_backend_pid() AS pid", (key,)
            ).fetchone()
            if not row["acquired"]:
                raise RunBusy()
            try:
                with self.fence(run_id, row["pid"]):
                    yield
            finally:
                if not checkpoint_connection.closed:
                    checkpoint_connection.execute("SELECT pg_advisory_unlock(%s)", (key,))
            return
        with self.engine.connect() as connection:
            acquired = connection.execute(
                text("SELECT pg_try_advisory_lock(:key)"), {"key": key}
            ).scalar_one()
            connection.commit()
            if not acquired:
                raise RunBusy()
            try:
                pid = connection.execute(text("SELECT pg_backend_pid()")).scalar_one()
                connection.commit()
                with self.fence(run_id, pid):
                    yield
            finally:
                connection.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": key})
                connection.commit()

    @contextmanager
    def fence(self, run_id: str, pid: int) -> Iterator[None]:
        with self.sessions.begin() as session:
            run = self._get(session, run_id, True)
            if not self.lock_held(session, run_id, pid):
                raise RunBusy()
            run.owner_version += 1
            version = run.owner_version
        token = self.owner.set((run_id, version, pid))
        try:
            yield
        finally:
            self.owner.reset(token)

    def create(
        self,
        request: RunRequest,
        limits: Limits,
        now: float,
        background: bool = False,
        retry_of: str | None = None,
    ) -> Run:
        if request.model not in self.models.available():
            raise WorkflowFailure("model_unavailable")
        run = Run(
            id=str(uuid4()),
            objective=request.objective,
            sources=request.sources,
            workspace=self.workspace,
            context=request.context,
            model=request.model,
            graph_version=1,
            limits=limits.model_dump(),
            status="queued",
            created_at=now,
            attempted_steps=0,
            model_calls=0,
            charged_tokens=0,
            background=background,
        )
        with self.sessions.begin() as session:
            session.add(run)
            session.flush()
            if background:
                self.schedule(session, run, now)
                self.event(
                    session, run, now, "run_queued", **({"retry_of": retry_of} if retry_of else {})
                )
        return run

    def history(self, page: int, size: int) -> dict[str, Any]:
        latest = (
            select(func.max(RunEvent.timestamp)).where(RunEvent.run_id == Run.id).scalar_subquery()
        )
        query = (
            select(
                Run.id,
                Run.objective,
                Run.status,
                Run.model,
                Run.created_at,
                func.coalesce(latest, Run.finished_at, Run.started_at, Run.created_at).label(
                    "updated_at"
                ),
            )
            .where(Run.workspace == self.workspace)
            .order_by(Run.created_at.desc(), Run.id.desc())
            .offset((page - 1) * size)
            .limit(size + 1)
        )
        with self.sessions() as session:
            rows = session.execute(query).mappings().all()
            return {"items": [dict(row) for row in rows[:size]], "has_more": len(rows) > size}

    def _get(self, session: Session, run_id: str, lock: bool = False) -> Run:
        run = session.get(Run, run_id, with_for_update=lock)
        if run is None or run.workspace != self.workspace:
            raise RunNotFound()
        owner = self.owner.get()
        if lock and owner is not None:
            if owner[:2] != (run_id, run.owner_version) or not self.lock_held(
                session, run_id, owner[2]
            ):
                raise RunBusy()
        return run

    def lock_held(self, session: Session, run_id: str, pid: int | None) -> bool:
        key = UUID(run_id).int >> 64
        return bool(
            session.execute(
                text(
                    "SELECT EXISTS (SELECT 1 FROM pg_locks WHERE locktype = 'advisory' "
                    "AND pid = :pid AND classid = CAST(:hi AS oid) AND objid = CAST(:lo AS oid) "
                    "AND objsubid = 1 AND granted)"
                ),
                {"pid": pid, "hi": key >> 32, "lo": key & 0xFFFFFFFF},
            ).scalar_one()
        )

    def get(self, run_id: str) -> Run:
        with self.sessions() as session:
            return self._get(session, run_id)

    def start(self, run_id: str, now: float, generation: int | None = None) -> Run:
        with self.sessions.begin() as session:
            run = self._get(session, run_id, True)
            if run.background != (generation is not None):
                raise RunSuspended()
            if run.background:
                dispatch = session.get(Dispatch, run_id)
                if (
                    dispatch is None
                    or dispatch.generation != generation
                    or dispatch.due_at > now
                    or run.status not in RUNNABLE
                ):
                    raise RunSuspended()
            if run.status == "queued":
                run.status = "running"
                if run.started_at is None:
                    run.started_at = now
                if run.active_started_at is None:
                    run.active_started_at = now
                self.event(session, run, now, "run_running")
            return run

    def remaining(self, run: Run, now: float) -> float:
        if run.started_at is None:
            raise WorkflowFailure("run_not_started")
        active = run.active_seconds
        if run.active_started_at is not None:
            active += max(0.0, now - run.active_started_at)
        elif not run.background:
            active += max(0.0, now - run.started_at)
        remaining = Limits.model_validate(run.limits).max_active_seconds - active
        if remaining <= 0:
            raise WorkflowFailure("active_deadline_exceeded")
        return remaining

    def event(self, session: Session, run: Run, now: float, kind: str, **data: Any) -> None:
        if run.background:
            run.event_sequence += 1
            if kind in {"attempt_started", "attempt_finished"}:
                # Log only correlation fields. The committed ledger is authoritative.
                logging.getLogger(__name__).info(
                    json.dumps(
                        {
                            "run_id": run.id,
                            "event": kind,
                            "agent": data["agent"],
                            "step": data["ordinal"],
                            "attempt": data["attempt"],
                        }
                    )
                )
            session.add(
                RunEvent(
                    run_id=run.id, sequence=run.event_sequence, timestamp=now, kind=kind, data=data
                )
            )

    def schedule(self, session: Session, run: Run, now: float, delay: float = 0) -> None:
        dispatch = session.get(Dispatch, run.id)
        if dispatch is None:
            dispatch = Dispatch(run_id=run.id, generation=0)
            session.add(dispatch)
        dispatch.generation += 1
        dispatch.due_at = dispatch.publish_after = now + delay

    def claim_publications(self, now: float, run_id: str | None = None) -> list[tuple[str, int]]:
        # Redis delivery can be lost even after a successful send. Republish expired
        # leases unless a PostgreSQL execution owner currently holds the run lock.
        with self.sessions.begin() as session:
            query = (
                select(Dispatch)
                .join(Run)
                .where(
                    Run.workspace == self.workspace,
                    Run.status.in_(RUNNABLE),
                    Dispatch.publish_after <= now,
                )
                .order_by(Dispatch.publish_after)
                .limit(100)
                .with_for_update(skip_locked=True, of=Dispatch)
            )
            if self.engine.dialect.name == "postgresql":
                # Advisory lock keys are the first 64 bits of the run UUID. Match
                # their two unsigned 32-bit components in the current database.
                query = query.where(
                    text(
                        "NOT EXISTS (SELECT 1 FROM pg_locks "
                        "WHERE locktype = 'advisory' AND objsubid = 1 AND granted "
                        "AND mode = 'ExclusiveLock' "
                        "AND database = (SELECT oid FROM pg_database WHERE datname = current_database()) "
                        "AND lpad(to_hex(classid::bigint), 8, '0') || "
                        "lpad(to_hex(objid::bigint), 8, '0') = "
                        "left(replace(run_dispatches.run_id, '-', ''), 16))"
                    )
                )
            if run_id is not None:
                query = query.where(Dispatch.run_id == run_id)
            records = list(session.scalars(query))
            for record in records:
                record.publish_after = now + 15
            return [(record.run_id, record.generation) for record in records]

    def stop_clock(self, run: Run, now: float) -> None:
        if run.active_started_at is not None:
            run.active_seconds += max(0.0, now - run.active_started_at)
            run.active_started_at = None

    def transition(
        self, session: Session, run: Run, now: float, status: str, code: str | None = None
    ) -> None:
        run.status = status
        run.control = None
        if status not in RUNNABLE:
            self.stop_clock(run, now)
        if status in TERMINAL:
            run.tool_log = [
                {**item, "status": "interrupted", "finished_at": now}
                if item["status"] == "running"
                else item
                for item in run.tool_log
            ]
            run.finished_at = now
            run.failure_code = code
            pending = session.execute(
                select(Attempt, Step.agent)
                .join(Step, (Step.run_id == Attempt.run_id) & (Step.ordinal == Attempt.ordinal))
                .where(Attempt.run_id == run.id, Attempt.status == "running")
            )
            for attempt, agent in pending:
                attempt.status = "interrupted"
                attempt.error_code = "interrupted"
                attempt.finished_at = now
                self.event(
                    session,
                    run,
                    now,
                    "attempt_finished",
                    ordinal=attempt.ordinal,
                    agent=agent,
                    attempt=attempt.number,
                    outcome="interrupted",
                    code="interrupted",
                )
        self.event(session, run, now, f"run_{status}", **({"code": code} if code else {}))

    def apply_control(self, session: Session, run: Run, now: float) -> None:
        if run.control == "cancel":
            self.transition(session, run, now, "cancelled")
        elif run.control == "pause":
            self.transition(session, run, now, "paused")

    def boundary(self, run_id: str, now: float, plan_ordinal: int | None = None) -> None:
        with self.sessions.begin() as session:
            run = self._get(session, run_id, True)
            if not run.background:
                return
            if run.status == "running":
                self.apply_control(session, run, now)
            if run.status == "running" and plan_ordinal is not None:
                self.remaining(run, now)
                approval = session.scalar(select(Approval).where(Approval.run_id == run_id))
                if approval is None:
                    approval = Approval(
                        id=str(uuid4()), run_id=run_id, plan_ordinal=plan_ordinal, requested_at=now
                    )
                    session.add(approval)
                    self.transition(session, run, now, "awaiting_approval")
                    self.event(
                        session,
                        run,
                        now,
                        "approval_requested",
                        approval_id=approval.id,
                        plan_ordinal=plan_ordinal,
                    )
                elif approval.plan_ordinal != plan_ordinal or approval.decision != "approve":
                    raise WorkflowFailure("approval_mismatch")
            stopped = run.status != "running"
        if stopped:
            raise RunSuspended()

    def control_run(self, run_id: str, action: str, now: float) -> None:
        with self.sessions.begin() as session:
            run = self._get(session, run_id, True)
            if not run.background:
                raise RunConflict()
            if action == "cancel":
                if run.status == "cancelled" or run.control == "cancel":
                    return
                if run.status in TERMINAL:
                    raise RunConflict()
                if run.status != "running":
                    self.transition(session, run, now, "cancelled")
                    return
            elif action == "pause":
                if run.status == "paused" or run.control == "pause":
                    return
                if run.status not in RUNNABLE or run.control == "cancel":
                    raise RunConflict()
                if run.status == "queued":
                    self.transition(session, run, now, "paused")
                    return
            elif action == "resume":
                if run.status in RUNNABLE and run.control is None:
                    return
                if run.status != "paused":
                    raise RunConflict()
                self.transition(session, run, now, "queued")
                self.schedule(session, run, now)
                return
            else:
                raise RunConflict()
            run.control = action
            self.event(session, run, now, f"{action}_requested")

    def decide_approval(self, run_id: str, approval_id: str, decision: str, now: float) -> None:
        if decision not in ("approve", "reject"):
            raise RunConflict()
        with self.sessions.begin() as session:
            run = self._get(session, run_id, True)
            approval = session.get(Approval, approval_id)
            if approval is None or approval.run_id != run_id:
                raise RunConflict()
            if approval.decision == decision:
                return
            if approval.decision is not None or run.status != "awaiting_approval":
                raise RunConflict()
            approval.decision, approval.decided_at = decision, now
            self.event(
                session, run, now, "approval_decided", approval_id=approval.id, decision=decision
            )
            if decision == "approve":
                self.transition(session, run, now, "queued")
                self.schedule(session, run, now)
            else:
                self.transition(session, run, now, "failed", "approval_rejected")

    def events(self, run_id: str, after: int) -> list[dict[str, Any]]:
        with self.sessions() as session:
            self._get(session, run_id)
            return [
                {
                    "sequence": event.sequence,
                    "timestamp": event.timestamp,
                    "kind": event.kind,
                    **event.data,
                }
                for event in session.scalars(
                    select(RunEvent)
                    .where(RunEvent.run_id == run_id, RunEvent.sequence > after)
                    .order_by(RunEvent.sequence)
                    .limit(100)
                )
            ]

    def step_output(self, run_id: str, ordinal: int, agent: Agent) -> dict[str, Any] | None:
        with self.sessions() as session:
            step = session.get(Step, (run_id, ordinal))
            if step is None:
                return None
            if step.agent != agent:
                raise WorkflowFailure("checkpoint_mismatch")
            return step.output

    def verify_prefix(self, run_id: str, cursor: int) -> None:
        with self.sessions() as session:
            steps = list(
                session.scalars(select(Step).where(Step.run_id == run_id, Step.ordinal < cursor))
            )
        if len(steps) != cursor or any(step.output is None for step in steps):
            raise WorkflowFailure("checkpoint_mismatch")

    def begin_attempt(
        self,
        run_id: str,
        ordinal: int,
        agent: Agent,
        reserve: int,
        now: float,
    ) -> int:
        with self.sessions.begin() as session:
            run = self._get(session, run_id, True)
            limits = Limits.model_validate(run.limits)
            if run.background and (run.status != "running" or run.control is not None):
                raise RunSuspended()
            self.remaining(run, now)
            step = session.get(Step, (run_id, ordinal))
            if step is None:
                step = Step(run_id=run_id, ordinal=ordinal, agent=agent)
                session.add(step)
                session.flush()
            if step.agent != agent or step.output is not None:
                raise WorkflowFailure("checkpoint_mismatch")
            attempts = list(
                session.scalars(
                    select(Attempt)
                    .where(
                        Attempt.run_id == run_id,
                        Attempt.ordinal == ordinal,
                    )
                    .order_by(Attempt.number)
                )
            )
            # A process may have died after reservation and before recording its response.
            for attempt in attempts:
                if attempt.status == "running":
                    attempt.status = "interrupted"
                    attempt.error_code = "interrupted"
                    attempt.finished_at = now
                    self.event(
                        session,
                        run,
                        now,
                        "attempt_finished",
                        ordinal=ordinal,
                        agent=agent,
                        attempt=attempt.number,
                        outcome="interrupted",
                        code="interrupted",
                    )
            if attempts and attempts[-1].status == "failed":
                previous_error = attempts[-1].error_code
                if previous_error not in ("invalid_output", "transient_provider_error"):
                    raise WorkflowFailure(previous_error or "invalid_output")
            if len(attempts) >= limits.max_attempts:
                raise WorkflowFailure("attempt_limit_exceeded")
            if run.attempted_steps >= limits.max_steps:
                raise WorkflowFailure("step_limit_exceeded")
            if reserve and run.model_calls >= limits.max_calls:
                raise WorkflowFailure("call_limit_exceeded")
            if run.charged_tokens + reserve > limits.max_tokens:
                raise WorkflowFailure("token_budget_exceeded")
            rate = self.models.allowlist.get(run.model)
            number = len(attempts) + 1
            session.add(
                Attempt(
                    run_id=run_id,
                    ordinal=ordinal,
                    number=number,
                    model=run.model if reserve else None,
                    status="running",
                    rate=rate.model_dump(mode="json") if reserve and rate else None,
                    reserved_tokens=reserve,
                    started_at=now,
                )
            )
            run.attempted_steps += 1
            run.model_calls += int(bool(reserve))
            run.charged_tokens += reserve
            self.event(
                session, run, now, "attempt_started", ordinal=ordinal, agent=agent, attempt=number
            )
            return number

    def finish_attempt(
        self,
        run_id: str,
        ordinal: int,
        number: int,
        now: float,
        output: dict[str, Any] | None,
        error: str | None = None,
        usage: tuple[int | None, int | None] = (None, None),
        retry: bool = False,
    ) -> None:
        with self.sessions.begin() as session:
            run = self._get(session, run_id, True)
            attempt = session.get(Attempt, (run_id, ordinal, number))
            step = session.get(Step, (run_id, ordinal))
            if (
                attempt is None
                or attempt.status != "running"
                or step is None
                or step.output is not None
            ):
                raise WorkflowFailure("checkpoint_mismatch")
            attempt.finished_at = now
            attempt.status = "failed" if error else "completed"
            attempt.error_code = error
            attempt.input_tokens, attempt.output_tokens = usage
            if usage[0] is not None and usage[1] is not None:
                run.charged_tokens += usage[0] + usage[1] - attempt.reserved_tokens
            else:
                known_tokens = (usage[0] or 0) + (usage[1] or 0)
                run.charged_tokens += max(0, known_tokens - attempt.reserved_tokens)
            if run.background and run.control == "cancel":
                attempt.status = "interrupted"
                attempt.error_code = "cancelled"
                self.apply_control(session, run, now)
            elif output is not None and error is None:
                step.output = output
            self.event(
                session,
                run,
                now,
                "attempt_finished",
                ordinal=ordinal,
                agent=step.agent,
                attempt=number,
                outcome=attempt.status,
                code=attempt.error_code,
            )
            if (
                run.background
                and retry
                and run.status == "running"
                and run.control is None
                and number < Limits.model_validate(run.limits).max_attempts
            ):
                try:
                    self.remaining(run, now + 1)
                except WorkflowFailure as exc:
                    self.transition(session, run, now, "failed", exc.code)
                else:
                    self.transition(session, run, now, "queued")
                    self.schedule(session, run, now, delay=1)
                    self.event(
                        session,
                        run,
                        now,
                        "retry_scheduled",
                        ordinal=ordinal,
                        attempt=number,
                        code=error,
                    )

    def finish(self, run_id: str, now: float, report: str | None, code: str | None) -> None:
        with self.sessions.begin() as session:
            run = self._get(session, run_id, True)
            if run.status in TERMINAL:
                return
            if run.background and run.control == "cancel":
                self.apply_control(session, run, now)
                return
            if run.background and run.control == "pause" and report is not None:
                self.apply_control(session, run, now)
                return
            if report is not None:
                self.remaining(run, now)
            run.report = report
            self.transition(
                session, run, now, "completed" if report is not None else "failed", code
            )

    def details(self, run_id: str) -> dict[str, Any]:
        with self.sessions() as session:
            if self.engine.dialect.name == "postgresql":
                session.connection(execution_options={"isolation_level": "REPEATABLE READ"})
            run = self._get(session, run_id)
            steps = list(
                session.scalars(select(Step).where(Step.run_id == run_id).order_by(Step.ordinal))
            )
            attempts = list(
                session.scalars(
                    select(Attempt)
                    .where(
                        Attempt.run_id == run_id,
                    )
                    .order_by(Attempt.ordinal, Attempt.number)
                )
            )

            def fields(row: Base) -> dict[str, Any]:
                return {column.key: getattr(row, column.key) for column in row.__table__.columns}

            agents = {step.ordinal: step.agent for step in steps}
            rows = [fields(a) for a in attempts]
            calls = []
            grouped: dict[str, list[dict[str, Any]]] = {}
            for row, attempt in zip(rows, attempts, strict=True):
                if attempt.model:
                    agent = agents[attempt.ordinal]
                    row.update(
                        invocation_usage(attempt), agent=agent, provider=attempt.model.split("/")[0]
                    )
                    calls.append(row)
                    grouped.setdefault(agent, []).append(row)
            approval = session.scalar(select(Approval).where(Approval.run_id == run_id))
            return {
                "usage": {
                    **aggregate(calls),
                    "by_agent": {agent: aggregate(items) for agent, items in grouped.items()},
                },
                **{key: value for key, value in fields(run).items() if key != "owner_version"},
                "sources_metadata": [
                    {k: v for k, v in fields(src).items() if k != "content"}
                    for src in session.scalars(
                        select(Source).where(
                            Source.run_id == run.id, Source.workspace == run.workspace
                        )
                    )
                ]
                if run.sources
                else [],
                "evidence": [
                    fields(c) for c in session.scalars(select(Chunk).where(Chunk.run_id == run.id))
                ]
                if run.sources
                else [],
                "approval": fields(approval) if approval is not None else None,
                "steps": [fields(step) for step in steps],
                "attempts": rows,
            }
