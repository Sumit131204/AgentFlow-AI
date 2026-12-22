from contextlib import contextmanager
from typing import Any, Iterator
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    String,
    Text,
    create_engine,
    select,
    text,
)
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from app.contracts import Agent, Limits, RunRequest


class WorkflowFailure(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class RunNotFound(Exception):
    pass


class RunBusy(Exception):
    pass


class Base(DeclarativeBase):
    pass


class Run(Base):
    __tablename__ = "runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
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
    reserved_tokens: Mapped[int] = mapped_column(Integer)
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    started_at: Mapped[float] = mapped_column(Float)
    finished_at: Mapped[float | None] = mapped_column(Float)


def postgres_engine(dsn: str) -> Engine:
    return create_engine(
        make_url(dsn).set(drivername="postgresql+psycopg"), pool_pre_ping=True, hide_parameters=True
    )


class Store:
    def __init__(self, engine: Engine):
        self.engine = engine
        self.sessions = sessionmaker(engine, expire_on_commit=False)

    @contextmanager
    def execution_lock(self, run_id: str) -> Iterator[None]:
        # The development harness has one executor per run, including across processes.
        if self.engine.dialect.name != "postgresql":
            yield  # In-memory/single-executor test stores only.
            return
        key = int.from_bytes(UUID(run_id).bytes[:8], "big", signed=True)
        with self.engine.connect() as connection:
            acquired = connection.execute(
                text("SELECT pg_try_advisory_lock(:key)"), {"key": key}
            ).scalar_one()
            connection.commit()
            if not acquired:
                raise RunBusy()
            try:
                yield
            finally:
                connection.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": key})
                connection.commit()

    def create(self, request: RunRequest, limits: Limits, now: float) -> Run:
        run = Run(
            id=str(uuid4()),
            objective=request.objective,
            context=request.context,
            model=request.model,
            graph_version=1,
            limits=limits.model_dump(),
            status="queued",
            created_at=now,
            attempted_steps=0,
            model_calls=0,
            charged_tokens=0,
        )
        with self.sessions.begin() as session:
            session.add(run)
        return run

    def _get(self, session: Session, run_id: str, lock: bool = False) -> Run:
        run = session.get(Run, run_id, with_for_update=lock)
        if run is None:
            raise RunNotFound()
        return run

    def get(self, run_id: str) -> Run:
        with self.sessions() as session:
            return self._get(session, run_id)

    def start(self, run_id: str, now: float) -> Run:
        with self.sessions.begin() as session:
            run = self._get(session, run_id, True)
            if run.status == "queued":
                run.status = "running"
                run.started_at = now
            return run

    def remaining(self, run: Run, now: float) -> float:
        if run.started_at is None:
            raise WorkflowFailure("run_not_started")
        remaining = Limits.model_validate(run.limits).max_active_seconds - (now - run.started_at)
        if remaining <= 0:
            raise WorkflowFailure("active_deadline_exceeded")
        return remaining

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
            number = len(attempts) + 1
            session.add(
                Attempt(
                    run_id=run_id,
                    ordinal=ordinal,
                    number=number,
                    model=run.model if reserve else None,
                    status="running",
                    reserved_tokens=reserve,
                    started_at=now,
                )
            )
            run.attempted_steps += 1
            run.model_calls += int(bool(reserve))
            run.charged_tokens += reserve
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
            if output is not None and error is None:
                step.output = output

    def finish(self, run_id: str, now: float, report: str | None, code: str | None) -> None:
        with self.sessions.begin() as session:
            run = self._get(session, run_id, True)
            if run.status in ("completed", "failed"):
                return
            if report is not None:
                self.remaining(run, now)
            for attempt in session.scalars(
                select(Attempt).where(
                    Attempt.run_id == run_id,
                    Attempt.status == "running",
                )
            ):
                attempt.status = "interrupted"
                attempt.error_code = "interrupted"
                attempt.finished_at = now
            run.status = "completed" if report is not None else "failed"
            run.report = report
            run.failure_code = code
            run.finished_at = now

    def details(self, run_id: str) -> dict[str, Any]:
        with self.sessions() as session:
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

            return {
                **fields(run),
                "steps": [fields(step) for step in steps],
                "attempts": [fields(attempt) for attempt in attempts],
            }
