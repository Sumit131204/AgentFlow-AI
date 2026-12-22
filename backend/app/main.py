from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from uuid import UUID

from fastapi import FastAPI, HTTPException, Request

from app.contracts import Limits, RunRequest
from app.runtime import Settings, open_workflow
from app.store import RunBusy, RunNotFound
from app.workflow import Workflow


def create_app(workflow: Workflow | None = None, limits: Limits | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(api: FastAPI) -> AsyncIterator[None]:
        if workflow is not None:
            api.state.workflow = workflow
            api.state.limits = limits or Limits()
            yield
        else:
            settings = Settings()  # type: ignore[call-arg]
            with open_workflow(settings) as service:
                api.state.workflow = service
                api.state.limits = settings.limits
                yield

    api = FastAPI(title="AgentFlow AI mock development API", lifespan=lifespan)

    @api.post("/api/v1/runs", status_code=202)
    def create_run(body: RunRequest, request: Request) -> dict[str, Any]:
        service: Workflow = request.app.state.workflow
        run_id = service.create(body, request.app.state.limits)
        return {"id": run_id, "status": "queued"}

    @api.get("/api/v1/runs/{run_id}")
    def get_run(run_id: UUID, request: Request) -> dict[str, Any]:
        service: Workflow = request.app.state.workflow
        try:
            return service.store.details(str(run_id))
        except RunNotFound:
            raise HTTPException(status_code=404, detail="Run not found") from None

    @api.post("/api/v1/runs/{run_id}/execute")
    def execute_run(run_id: UUID, request: Request) -> dict[str, Any]:
        service: Workflow = request.app.state.workflow
        try:
            return service.execute(str(run_id))
        except RunNotFound:
            raise HTTPException(status_code=404, detail="Run not found") from None
        except RunBusy:
            raise HTTPException(status_code=409, detail="Run is executing") from None

    return api


app = create_app()
