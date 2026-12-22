import json
import time
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import asynccontextmanager
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, ConfigDict
from sqlalchemy.exc import SQLAlchemyError

from app.contracts import Limits, RunRequest, Scope
from app.reports import validated_report
from app.runtime import Settings
from app.store import TERMINAL, RunBusy, RunConflict, RunNotFound, Store, postgres_engine
from app.worker import publish_pending
from app.workflow import Workflow


async def check_origin(request: Request) -> None:
    if request.method in {"GET", "HEAD", "OPTIONS"}:
        return
    origins = request.headers.getlist("origin")
    if origins and origins not in (["http://127.0.0.1:5173"], ["http://127.0.0.1:8000"]):
        raise HTTPException(403, "Untrusted browser origin")


class ApprovalDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["approve", "reject"]


def create_app(
    workflow: Workflow | None = None,
    limits: Limits | None = None,
    publisher: Callable[[Store, str], None] | None = None,
) -> FastAPI:
    background = workflow is None or publisher is not None
    dispatch = publisher or publish_pending

    @asynccontextmanager
    async def lifespan(api: FastAPI) -> AsyncIterator[None]:
        if workflow is not None:
            api.state.store = workflow.store
            api.state.limits = limits or Limits()
            yield
        else:
            settings = Settings()  # type: ignore[call-arg]
            engine = postgres_engine(settings.database_url.get_secret_value())
            try:
                api.state.store = Store(engine, settings.models, settings.memory.workspace)
                api.state.limits = settings.limits
                yield
            finally:
                engine.dispose()

    api = FastAPI(title="AgentFlow AI", lifespan=lifespan, dependencies=[Depends(check_origin)])

    @api.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse({"detail": "Invalid request"}, status_code=422)

    @api.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @api.get("/health/ready")
    def ready(request: Request) -> dict[str, str]:
        store: Store = request.app.state.store
        try:
            with store.engine.connect() as connection:
                connection.exec_driver_sql("SELECT id FROM runs LIMIT 0")
        except SQLAlchemyError:
            raise HTTPException(503, "Database unavailable") from None
        return {"status": "ok", "database": "ok"}

    @api.get("/api/v1/models")
    def models(request: Request) -> list[dict[str, Any]]:
        store: Store = request.app.state.store
        return [
            {
                "model": name,
                "provider": name.split("/")[0],
                "external": not name.startswith("mock/"),
                "structured_output": {
                    "mock": "fixture",
                    "openai": "json_object",
                    "anthropic": "tool_schema",
                }[name.split("/")[0]],
                "rate": store.models.allowlist.get(name),
            }
            for name in store.models.available()
        ]

    @api.get("/api/v1/runs")
    def history(
        request: Request,
        page: Annotated[int, Query(ge=1, le=10000000)] = 1,
        size: Annotated[int, Query(ge=1, le=50)] = 10,
    ) -> dict[str, Any]:
        store: Store = request.app.state.store
        return store.history(page, size)

    @api.get("/api/v1/runs/{run_id}/report")
    def report(run_id: UUID, request: Request) -> dict[str, Any]:
        try:
            return validated_report(request.app.state.store, str(run_id))
        except RunNotFound:
            raise HTTPException(404, "Run not found") from None
        except RunConflict:
            raise HTTPException(409, "No validated final report available") from None

    @api.get("/api/v1/runs/{run_id}/report/export")
    def export(run_id: UUID, request: Request) -> Response:
        return Response(
            report(run_id, request)["report"],
            media_type="text/markdown",
            headers={
                "Content-Disposition": f'attachment; filename="agentflow-{run_id}.md"',
                "X-Content-Type-Options": "nosniff",
                "Cache-Control": "no-store",
            },
        )

    @api.post("/api/v1/runs", status_code=202)
    def create_run(body: RunRequest, request: Request, tasks: BackgroundTasks) -> dict[str, Any]:
        return enqueue(body, request, tasks)

    @api.post("/api/v1/runs/{run_id}/retry", status_code=202)
    def retry(run_id: UUID, request: Request, tasks: BackgroundTasks) -> dict[str, Any]:
        try:
            previous = request.app.state.store.get(str(run_id))
        except RunNotFound:
            raise HTTPException(404, "Run not found") from None
        if not background or previous.status not in ("failed", "cancelled"):
            raise HTTPException(409, "Only failed or cancelled runs can be retried")
        return enqueue(
            RunRequest(
                objective=previous.objective,
                context=previous.context,
                sources=previous.sources,
                model=previous.model,
            ),
            request,
            tasks,
            previous.id,
        )

    def enqueue(
        body: RunRequest, request: Request, tasks: BackgroundTasks, retry_of: str | None = None
    ) -> dict[str, Any]:
        store: Store = request.app.state.store
        if body.sources and not background:
            raise HTTPException(409, "Research requires background approval")
        if body.model not in store.models.available():
            raise HTTPException(422, "Model unavailable")
        clock = workflow.clock if workflow is not None else time.time
        run_id = store.create(body, request.app.state.limits, clock(), background, retry_of).id
        if background:
            tasks.add_task(dispatch, store, run_id)
        return {"id": run_id, "status": "queued"}

    @api.post("/api/v1/runs/{run_id}/expand", status_code=202)
    def expand(
        run_id: UUID, body: Scope, request: Request, tasks: BackgroundTasks
    ) -> dict[str, Any]:
        # Keep prior approvals and checkpoint references immutable.
        try:
            previous = request.app.state.store.get(str(run_id))
        except RunNotFound:
            raise HTTPException(404, "Run not found") from None
        urls = list(dict.fromkeys(previous.sources + body.sources))
        if not background or len(urls) > 5 or len(urls) == len(previous.sources):
            raise HTTPException(409, "Invalid expansion")
        return create_run(
            RunRequest(
                objective=previous.objective,
                context=previous.context,
                model=previous.model,
                sources=urls,
            ),
            request,
            tasks,
        )

    @api.get("/api/v1/runs/{run_id}")
    def get_run(run_id: UUID, request: Request) -> dict[str, Any]:
        store: Store = request.app.state.store
        try:
            return store.details(str(run_id))
        except RunNotFound:
            raise HTTPException(status_code=404, detail="Run not found") from None

    @api.post("/api/v1/runs/{run_id}/execute")
    def execute_run(run_id: UUID, request: Request) -> dict[str, Any]:
        if background or workflow is None:
            raise HTTPException(status_code=409, detail="Run execution is managed by the worker")
        try:
            return workflow.execute(str(run_id))
        except RunNotFound:
            raise HTTPException(status_code=404, detail="Run not found") from None
        except RunBusy:
            raise HTTPException(status_code=409, detail="Run is executing") from None

    def resource_action(
        run_id: UUID,
        request: Request,
        tasks: BackgroundTasks,
        action: str,
        approval_id: UUID | None = None,
        decision: str | None = None,
    ) -> dict[str, Any]:
        store: Store = request.app.state.store
        now = workflow.clock() if workflow is not None else time.time()
        try:
            if approval_id is not None and decision is not None:
                store.decide_approval(str(run_id), str(approval_id), decision, now)
            else:
                store.control_run(str(run_id), action, now)
            if action == "resume" or decision == "approve":
                tasks.add_task(dispatch, store, str(run_id))
            return store.details(str(run_id))
        except RunNotFound:
            raise HTTPException(status_code=404, detail="Run not found") from None
        except RunConflict:
            raise HTTPException(
                status_code=409, detail="Invalid or stale lifecycle transition"
            ) from None

    @api.post("/api/v1/runs/{run_id}/approvals/{approval_id}/decision")
    def approval(
        run_id: UUID,
        approval_id: UUID,
        body: ApprovalDecision,
        request: Request,
        tasks: BackgroundTasks,
    ) -> dict[str, Any]:
        return resource_action(run_id, request, tasks, "approval", approval_id, body.decision)

    @api.post("/api/v1/runs/{run_id}/pause")
    def pause(run_id: UUID, request: Request, tasks: BackgroundTasks) -> dict[str, Any]:
        return resource_action(run_id, request, tasks, "pause")

    @api.post("/api/v1/runs/{run_id}/resume")
    def resume(run_id: UUID, request: Request, tasks: BackgroundTasks) -> dict[str, Any]:
        return resource_action(run_id, request, tasks, "resume")

    @api.post("/api/v1/runs/{run_id}/cancel")
    def cancel(run_id: UUID, request: Request, tasks: BackgroundTasks) -> dict[str, Any]:
        return resource_action(run_id, request, tasks, "cancel")

    @api.get("/api/v1/runs/{run_id}/events")
    def events(
        run_id: UUID,
        request: Request,
        after: Annotated[int, Query(ge=0)] = 0,
        last_event_id: Annotated[int | None, Header(ge=0)] = None,
    ) -> StreamingResponse:
        store: Store = request.app.state.store
        try:
            store.get(str(run_id))
        except RunNotFound:
            raise HTTPException(status_code=404, detail="Run not found") from None

        def stream() -> Iterator[str]:
            cursor = max(after, last_event_id or 0)
            while True:
                for event in store.events(str(run_id), cursor):
                    cursor = event["sequence"]
                    yield f"id: {cursor}\nevent: {event['kind']}\ndata: {json.dumps(event)}\n\n"
                run = store.get(str(run_id))
                if run.status in TERMINAL and cursor >= run.event_sequence:
                    return
                if cursor >= run.event_sequence:
                    yield ": keep-alive\n\n"
                    time.sleep(1)

        return StreamingResponse(
            stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    return api


app = create_app()
