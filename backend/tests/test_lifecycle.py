from collections.abc import Iterator
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from app.contracts import Agent, Limits, RunRequest
from app.main import create_app
from app.providers import MockProvider, ProviderError, ProviderRequest, ProviderResult
from app.store import Base, RunConflict, Store
from app.workflow import Workflow


@pytest.fixture
def lifecycle() -> Iterator[tuple[Store, list[float], InMemorySaver]]:
    engine = create_engine(
        "sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(engine)
    yield Store(engine), [1000.0], InMemorySaver()
    engine.dispose()


def test_approval_api_and_event_replay(lifecycle: tuple[Store, list[float], InMemorySaver]) -> None:
    store, now, saver = lifecycle
    jobs: list[tuple[str, int]] = []
    workflow = Workflow(store, saver, MockProvider(), clock=lambda: now[0])

    def publish(store: Store, run_id: str) -> None:
        jobs.extend(store.claim_publications(now[0], run_id))

    with TestClient(create_app(workflow, publisher=publish)) as client:
        created = client.post("/api/v1/runs", json={"objective": "Sample"})
        assert created.status_code == 202
        run_id = created.json()["id"]
        base = f"/api/v1/runs/{run_id}"
        assert jobs == [(run_id, 1)]
        assert client.get(base).json()["model_calls"] == 0
        assert client.post(base + "/execute").status_code == 409
        first = workflow.execute(*jobs[0])
        assert first["status"] == "awaiting_approval"
        assert first["model_calls"] == 1
        assert first["active_started_at"] is None
        assert workflow.execute(*jobs[0]) == first
        assert client.post(base + "/pause").status_code == 409
        assert client.post(base + "/resume").status_code == 409
        stale = base + f"/approvals/{uuid4()}/decision"
        assert client.post(stale, json={"decision": "approve"}).status_code == 409
        approval = base + f"/approvals/{first['approval']['id']}/decision"
        now[0] += 10000  # Intentional approval wait cannot consume the active deadline.
        assert client.post(approval, json={"decision": "approve"}).status_code == 200
        assert client.post(approval, json={"decision": "approve"}).status_code == 200
        assert client.post(approval, json={"decision": "reject"}).status_code == 409
        assert jobs == [(run_id, 1), (run_id, 2)]
        assert workflow.execute(*jobs[0])["status"] == "queued"
        completed = Workflow(store, saver, MockProvider(), clock=lambda: now[0]).execute(*jobs[1])
        assert completed["status"] == "completed"
        assert completed["model_calls"] == 5
        assert completed["attempted_steps"] == 11
        assert client.post(base + "/cancel").status_code == 409
        events = store.events(run_id, 0)
        assert [event["sequence"] for event in events] == list(range(1, len(events) + 1))
        stream = client.get(base + "/events", headers={"Last-Event-ID": "2"})
        assert stream.status_code == 200
        assert stream.headers["content-type"].startswith("text/event-stream")
        assert [int(line[4:]) for line in stream.text.splitlines() if line.startswith("id: ")] == [
            event["sequence"] for event in events[2:]
        ]
        assert "Sample" not in stream.text


def test_queued_controls_and_approval_rejection(
    lifecycle: tuple[Store, list[float], InMemorySaver],
) -> None:
    store, now, saver = lifecycle
    workflow = Workflow(store, saver, MockProvider(), clock=lambda: now[0])
    run_id = workflow.create(RunRequest(objective="Sample"), Limits(), background=True)
    store.control_run(run_id, "pause", now[0])
    store.control_run(run_id, "pause", now[0])
    assert workflow.execute(run_id, 1)["status"] == "paused"
    assert not store.claim_publications(now[0])
    store.control_run(run_id, "resume", now[0])
    assert store.claim_publications(now[0]) == [(run_id, 2)]
    result = workflow.execute(run_id, 2)
    approval_id = result["approval"]["id"]
    store.decide_approval(run_id, approval_id, "reject", now[0])
    store.decide_approval(run_id, approval_id, "reject", now[0])
    assert store.details(run_id)["failure_code"] == "approval_rejected"
    assert workflow.execute(run_id, 2)["model_calls"] == 1
    with pytest.raises(RunConflict):
        store.control_run(run_id, "resume", now[0])
    queued = workflow.create(RunRequest(objective="Sample"), Limits(), background=True)
    store.control_run(queued, "cancel", now[0])
    assert workflow.execute(queued, 1)["status"] == "cancelled"


@pytest.mark.parametrize("action", ["pause", "cancel"])
def test_running_control_during_call(
    lifecycle: tuple[Store, list[float], InMemorySaver], action: str
) -> None:
    store, now, saver = lifecycle

    class Controlled(MockProvider):
        def invoke(self, request: ProviderRequest) -> ProviderResult:
            if request.agent == "planner":
                store.control_run(run_id, action, now[0])
            return super().invoke(request)

    workflow = Workflow(store, saver, Controlled(), clock=lambda: now[0])
    run_id = workflow.create(RunRequest(objective="Sample"), Limits(), background=True)
    result = workflow.execute(run_id, 1)
    assert result["model_calls"] == 1
    planner = next(step for step in result["steps"] if step["agent"] == "planner")
    if action == "cancel":
        assert result["status"] == "cancelled" and planner["output"] is None
        assert result["report"] is None
    else:
        assert result["status"] == "paused" and planner["output"] is not None
        now[0] += 10000
        store.control_run(run_id, "resume", now[0])
        result = Workflow(store, saver, MockProvider(), clock=lambda: now[0]).execute(run_id, 2)
        assert result["status"] == "awaiting_approval" and result["model_calls"] == 1
        store.control_run(run_id, "cancel", now[0])
        assert store.details(run_id)["status"] == "cancelled"
        with pytest.raises(RunConflict):
            store.decide_approval(run_id, result["approval"]["id"], "approve", now[0])


def test_cancel_wins_finalization(lifecycle: tuple[Store, list[float], InMemorySaver]) -> None:
    store, now, saver = lifecycle

    def cancel(agent: Agent, ordinal: int) -> None:
        if agent == "supervisor" and ordinal == 10:
            store.control_run(run_id, "cancel", now[0])

    workflow = Workflow(store, saver, MockProvider(), clock=lambda: now[0], after_step=cancel)
    run_id = workflow.create(RunRequest(objective="Sample"), Limits(), background=True)
    first = workflow.execute(run_id, 1)
    store.decide_approval(run_id, first["approval"]["id"], "approve", now[0])
    result = workflow.execute(run_id, 2)
    assert result["status"] == "cancelled" and result["report"] is None


def test_retry_dispatch_and_interrupted_publication(
    lifecycle: tuple[Store, list[float], InMemorySaver],
) -> None:
    store, now, saver = lifecycle

    class Transient(MockProvider):
        def invoke(self, request: ProviderRequest) -> ProviderResult:
            raise ProviderError(retryable=True)

    workflow = Workflow(store, saver, Transient(), clock=lambda: now[0])
    run_id = workflow.create(RunRequest(objective="Sample"), Limits(), background=True)
    assert store.claim_publications(now[0]) == [(run_id, 1)]
    assert not store.claim_publications(now[0])
    now[0] += 15  # Simulate process exit before broker publication.
    assert store.claim_publications(now[0]) == [(run_id, 1)]
    result = workflow.execute(run_id, 1)
    assert result["status"] == "queued" and result["model_calls"] == 1
    assert not store.claim_publications(now[0])
    assert workflow.execute(run_id, 2)["model_calls"] == 1
    now[0] += 1
    assert store.claim_publications(now[0]) == [(run_id, 2)]
    assert workflow.execute(run_id, 1)["model_calls"] == 1
    result = workflow.execute(run_id, 2)
    assert result["status"] == "failed" and result["failure_code"] == "attempt_limit_exceeded"
    assert result["model_calls"] == 2
    assert not store.claim_publications(now[0] + 20)


def test_recovery_before_checkpoint(lifecycle: tuple[Store, list[float], InMemorySaver]) -> None:
    store, now, saver = lifecycle
    calls: list[Agent] = []

    class Recording(MockProvider):
        def invoke(self, request: ProviderRequest) -> ProviderResult:
            calls.append(request.agent)
            return super().invoke(request)

    def crash(agent: Agent, _: int) -> None:
        if agent == "planner":
            raise RuntimeError("worker stopped")

    workflow = Workflow(store, saver, Recording(), clock=lambda: now[0], after_step=crash)
    run_id = workflow.create(RunRequest(objective="Sample"), Limits(), background=True)
    with pytest.raises(RuntimeError, match="worker stopped"):
        workflow.execute(run_id, 1)
    resumed = Workflow(store, saver, Recording(), clock=lambda: now[0])
    approval = resumed.execute(run_id, 1)["approval"]
    assert calls == ["planner"]
    store.decide_approval(run_id, approval["id"], "approve", now[0])
    result: dict[str, Any] = resumed.execute(run_id, 2)
    assert result["status"] == "completed" and len(calls) == 5
