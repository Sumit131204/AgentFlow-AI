import os

import pytest
from langgraph.checkpoint.postgres import PostgresSaver
from pydantic import SecretStr

from app.contracts import Agent, Limits, RunRequest
from app.providers import MockProvider
from app.runtime import Settings, initialize_database
from app.store import Store, postgres_engine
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
