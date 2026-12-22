import os
import time
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg import OperationalError
from pydantic import SecretStr
from sqlalchemy import text

from app.contracts import Agent, Limits, RunRequest
from app.main import create_app
from app.providers import MockProvider, ProviderRequest, ProviderResult
from app.runtime import Settings, initialize_database, open_workflow
from app.store import Dispatch, RunBusy, Store, postgres_engine
from app.worker import celery_app, publish_pending, send_run
from app.workflow import Workflow


@pytest.mark.postgres
def test_postgres_migration_and_checkpoint_restart() -> None:
    dsn = os.environ.get("AGENTFLOW_TEST_DATABASE_URL")
    if not dsn:
        pytest.skip(
            "AGENTFLOW_TEST_DATABASE_URL must point to a dedicated PostgreSQL test database"
        )
    initialize_database(Settings(database_url=SecretStr(dsn)))
    calls: list[Agent] = []

    class RecordingMock(MockProvider):
        def fixture(self, agent: Agent):
            calls.append(agent)
            return super().fixture(agent)

    def crash(agent: Agent, _: int) -> None:
        if agent == "research":
            raise RuntimeError("simulated interruption")

    engine = postgres_engine(dsn)
    try:
        with PostgresSaver.from_conn_string(dsn) as saver:
            workflow = Workflow(Store(engine), saver, RecordingMock(), after_step=crash)
            run_id = workflow.create(RunRequest(objective="PostgreSQL checkpoint test"), Limits())
            with pytest.raises(RuntimeError, match="simulated interruption"):
                workflow.execute(run_id)
            assert workflow.store.details(run_id)["status"] == "running"
    finally:
        engine.dispose()
    engine = postgres_engine(dsn)
    try:
        with PostgresSaver.from_conn_string(dsn) as saver:
            restarted = Workflow(Store(engine), saver, RecordingMock())
            result = restarted.execute(run_id)
            assert result["status"] == "completed"
            assert result["attempted_steps"] == 11
            assert calls.count("planner") == calls.count("research") == 1
            assert restarted.execute(run_id) == result
    finally:
        engine.dispose()


@pytest.mark.postgres
def test_background_ownership_loss_and_recovery() -> None:
    dsn = os.environ.get("AGENTFLOW_TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("AGENTFLOW_TEST_DATABASE_URL is required")
    settings = Settings(database_url=SecretStr(dsn))
    initialize_database(settings)
    engine = postgres_engine(dsn)
    store = Store(engine)
    created_at = time.time()
    run_id = store.create(RunRequest(objective="Fence test"), Limits(), created_at, True).id
    assert store.claim_publications(created_at, run_id) == [(run_id, 1)]
    expired_lease = created_at + 16
    try:
        with open_workflow(settings) as workflow:
            pid = workflow.checkpoint_connection.info.backend_pid

            class LostOwner(MockProvider):
                def invoke(self, request: ProviderRequest) -> ProviderResult:
                    # Reconciliation must leave an expired publication lease alone
                    # while an execution owner still holds the checkpoint lock.
                    assert store.claim_publications(expired_lease, run_id) == []
                    with pytest.raises(RunBusy), open_workflow(settings) as duplicate:
                        duplicate.execute(run_id, 1)
                    with engine.begin() as connection:
                        assert connection.execute(
                            text("SELECT pg_terminate_backend(:pid, 5000)"), {"pid": pid}
                        ).scalar_one()
                    return super().invoke(request)

            workflow.provider = LostOwner()
            with pytest.raises((RunBusy, OperationalError)):
                workflow.execute(run_id, 1)
        before = store.details(run_id)
        planner = next(step for step in before["steps"] if step["agent"] == "planner")
        assert planner["output"] is None
        assert before["model_calls"] == 1
        assert store.claim_publications(expired_lease, run_id) == [(run_id, 1)]
        with open_workflow(settings) as workflow:
            first = workflow.execute(run_id, 1)
        assert first["status"] == "awaiting_approval"
        assert first["model_calls"] == 2
        assert any(attempt["status"] == "interrupted" for attempt in first["attempts"])
        store.decide_approval(run_id, first["approval"]["id"], "approve", time.time())
        with open_workflow(settings) as workflow:
            result = workflow.execute(run_id, 2)
        assert result["status"] == "completed"
        assert result["model_calls"] == 6
        assert len(result["steps"]) == 11
    finally:
        engine.dispose()


@pytest.mark.postgres
def test_background_checkpoint_restart() -> None:
    dsn = os.environ.get("AGENTFLOW_TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("AGENTFLOW_TEST_DATABASE_URL is required")
    settings = Settings(database_url=SecretStr(dsn))
    initialize_database(settings)
    calls: list[Agent] = []

    class Recording(MockProvider):
        def invoke(self, request: ProviderRequest) -> ProviderResult:
            calls.append(request.agent)
            return super().invoke(request)

    def crash(agent: Agent, _: int) -> None:
        if agent == "research":
            raise RuntimeError("worker stopped after commit")

    with open_workflow(settings) as workflow:
        workflow.provider = Recording()
        run_id = workflow.create(RunRequest(objective="Restart test"), Limits(), background=True)
        first = workflow.execute(run_id, 1)
        workflow.store.decide_approval(run_id, first["approval"]["id"], "approve", time.time())
    with open_workflow(settings) as interrupted:
        interrupted.provider = Recording()
        interrupted.after_step = crash
        with pytest.raises(RuntimeError, match="worker stopped after commit"):
            interrupted.execute(run_id, 2)
        before = interrupted.store.details(run_id)
        assert before["status"] == "running"
        assert any(step["agent"] == "research" and step["output"] for step in before["steps"])
    with open_workflow(settings) as restarted:
        restarted.provider = Recording()
        result = restarted.execute(run_id, 2)
        assert result["status"] == "completed"
        assert calls.count("planner") == calls.count("research") == 1
        assert len(calls) == 5 and result["attempted_steps"] == 11
        assert restarted.execute(run_id, 2) == result


@pytest.mark.postgres
def test_real_redis_worker_approval_and_duplicate_delivery(monkeypatch: pytest.MonkeyPatch) -> None:
    dsn = os.environ.get("AGENTFLOW_TEST_DATABASE_URL")
    broker = os.environ.get("AGENTFLOW_TEST_REDIS_URL")
    if not dsn or not broker:
        pytest.skip("Dedicated PostgreSQL and Redis test URLs are required")
    from celery.contrib.testing.worker import start_worker

    monkeypatch.setenv("AGENTFLOW_DATABASE_URL", dsn)
    monkeypatch.setenv("AGENTFLOW_REDIS_URL", broker)
    queue = f"agentflow-test-{uuid4()}"
    monkeypatch.setitem(celery_app.conf, "broker_url", broker)
    monkeypatch.setitem(celery_app.conf, "task_default_queue", queue)
    settings = Settings(database_url=SecretStr(dsn))
    initialize_database(settings)

    def await_status(client: TestClient, path: str, expected: str):
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            result = client.get(path).json()
            if result["status"] == expected:
                return result
            assert result["status"] not in ("failed", "cancelled")
            time.sleep(0.05)
        pytest.fail(f"Worker did not reach {expected}")

    def interrupted_send(_run_id: str, _generation: int) -> None:
        raise ConnectionError("simulated unavailable broker during first publication")

    def publish(store: Store, run_id: str) -> None:
        if (
            not store.get(run_id).model_calls
            and store.get(run_id).objective == "Broker integration"
        ):
            publish_pending(store, run_id, send=interrupted_send)
        else:
            publish_pending(store, run_id)

    with start_worker(celery_app, pool="solo", perform_ping_check=False, queues=[queue]):
        with TestClient(create_app(publisher=publish)) as client:
            created = client.post("/api/v1/runs", json={"objective": "Broker integration"})
            assert created.status_code == 202
            run_id = created.json()["id"]
            path = f"/api/v1/runs/{run_id}"
            assert client.get(path).json()["status"] == "queued"
            # Expire the publication lease without waiting 15 seconds in the test.
            engine = postgres_engine(dsn)
            try:
                with Store(engine).sessions.begin() as session:
                    dispatch = session.get(Dispatch, run_id)
                    assert dispatch is not None
                    dispatch.publish_after = time.time() - 1
            finally:
                engine.dispose()
            celery_app.send_task("agentflow.reconcile")
            first = await_status(client, path, "awaiting_approval")
            assert first["model_calls"] == 1
            # The worker has released its slot, so another run can also reach approval.
            second_id = client.post("/api/v1/runs", json={"objective": "Second"}).json()["id"]
            await_status(client, f"/api/v1/runs/{second_id}", "awaiting_approval")
            send_run(run_id, 1)
            approval = path + f"/approvals/{first['approval']['id']}/decision"
            assert client.post(approval, json={"decision": "approve"}).status_code == 200
            send_run(run_id, 2)
            result = await_status(client, path, "completed")
            assert result["model_calls"] == 5
            assert result["attempted_steps"] == 11
            assert client.post(approval, json={"decision": "approve"}).status_code == 200
            assert client.get(path + "/events", headers={"Last-Event-ID": "1"}).status_code == 200
