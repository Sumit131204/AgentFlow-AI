from collections import Counter
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from app.contracts import Agent, Draft, Limits, Research, RunRequest, render_report
from app.main import create_app
from app.providers import MockProvider, ProviderError, ProviderRequest, ProviderResult
from app.store import Base, Step, Store, postgres_engine
from app.workflow import Workflow


class ScriptedProvider(MockProvider):
    def __init__(self, overrides: dict[Agent, list[Any]] | None = None):
        self.overrides = overrides or {}
        self.calls: Counter[Agent] = Counter()

    def invoke(self, request: ProviderRequest) -> ProviderResult:
        self.calls[request.agent] += 1
        responses = self.overrides.get(request.agent, [])
        if responses:
            response = responses.pop(0)
            if isinstance(response, Exception):
                raise response
            return ProviderResult(response, 12, 20)
        return super().invoke(request)


@pytest.fixture
def store() -> Store:
    engine = create_engine(
        "sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(engine)
    return Store(engine)


def test_health_requires_migrated_database(store: Store) -> None:
    with TestClient(create_app(Workflow(store, InMemorySaver(), MockProvider()))) as client:
        assert client.get("/health/ready").json() == {"status": "ok", "database": "ok"}
        Base.metadata.drop_all(store.engine)
        assert client.get("/health").json() == {"status": "ok"}
        response = client.get("/health/ready")
        assert response.status_code == 503
        assert response.json() == {"detail": "Database unavailable"}


def run(store: Store, provider: MockProvider, limits: Limits | None = None) -> dict[str, Any]:
    workflow = Workflow(store, InMemorySaver(), provider)
    return workflow.execute(
        workflow.create(RunRequest(objective="Inspect the synthetic sample"), limits or Limits())
    )


def test_all_agents_complete_with_citations_and_durable_ledger(store: Store) -> None:
    provider = ScriptedProvider()
    result = run(store, provider)
    assert result["status"] == "completed"
    assert {step["agent"] for step in result["steps"]} == {
        "supervisor",
        "planner",
        "research",
        "analysis",
        "writer",
        "reviewer",
    }
    assert all(step["output"]["schema_version"] == 1 for step in result["steps"])
    assert result["attempted_steps"] == len(result["attempts"]) == 11
    assert result["model_calls"] == sum(provider.calls.values()) == 5
    assert result["charged_tokens"] == sum(
        (item["input_tokens"] or 0) + (item["output_tokens"] or 0) for item in result["attempts"]
    )
    assert "[E1]" in result["report"] and "fixture://workflow-sample" in result["report"]
    assert "synthetic" in result["report"].lower()
    assert store.details(result["id"]) == result


def test_one_revision_repairs_invalid_citation_even_if_model_passes(store: Store) -> None:
    draft = MockProvider().fixture("writer")
    draft["findings"] = [{"text": "Bad citation", "citations": ["E99"]}]
    provider = ScriptedProvider({"writer": [draft], "reviewer": [{"passed": True, "issues": []}]})
    result = run(store, provider)
    assert result["status"] == "completed"
    assert provider.calls["writer"] == provider.calls["reviewer"] == 2
    reviews = [step["output"] for step in result["steps"] if step["agent"] == "reviewer"]
    assert reviews[0]["passed"] is False
    assert "does not resolve" in reviews[0]["issues"][0]
    assert reviews[1]["passed"] is True
    assert "E99" not in result["report"]


def test_mock_reviewer_rejects_unsupported_claim_with_existing_citation(store: Store) -> None:
    draft = MockProvider().fixture("writer")
    draft["findings"] = [{"text": "All tasks passed review.", "citations": ["E1"]}]
    result = run(store, ScriptedProvider({"writer": [draft]}))
    assert result["status"] == "completed"
    reviews = [step["output"] for step in result["steps"] if step["agent"] == "reviewer"]
    assert reviews[0]["passed"] is False
    assert "does not match" in reviews[0]["issues"][0]
    assert reviews[1]["passed"] is True


def test_exhausted_revision_budget(store: Store) -> None:
    failure = {"passed": False, "issues": ["Insufficient grounding"]}
    provider = ScriptedProvider({"reviewer": [failure, failure]})
    result = run(store, provider)
    assert result["status"] == "failed"
    assert result["failure_code"] == "review_revision_exhausted"
    assert result["report"] is None
    assert provider.calls["writer"] == 2


@pytest.mark.parametrize(
    "payload", [{}, {"schema_version": 2}, {"tasks": [], "research_scope": "local-fixtures"}]
)
def test_invalid_output_attempt_limit(store: Store, payload: dict[str, Any]) -> None:
    provider = ScriptedProvider({"planner": [payload, payload]})
    result = run(store, provider)
    assert result["failure_code"] == "attempt_limit_exceeded"
    attempts = [attempt for attempt in result["attempts"] if attempt["model"] is not None]
    assert len(attempts) == 2
    assert all(attempt["error_code"] == "invalid_output" for attempt in attempts)
    assert result["charged_tokens"] == 64


def test_invalid_output_retries_then_succeeds(store: Store) -> None:
    provider = ScriptedProvider({"planner": [{}]})
    assert run(store, provider)["status"] == "completed"
    assert provider.calls["planner"] == 2


def test_missing_evidence_fails_without_writing(store: Store) -> None:
    provider = ScriptedProvider({"research": [{"evidence": [], "gaps": ["No evidence"]}]})
    result = run(store, provider)
    assert result["failure_code"] == "missing_evidence"
    assert result["report"] is None and provider.calls["writer"] == 0


def test_invented_fixture_evidence_is_rejected(store: Store) -> None:
    research = MockProvider().fixture("research")
    research["evidence"] = [{**research["evidence"][0], "excerpt": "Invented evidence"}]
    result = run(store, ScriptedProvider({"research": [research]}))
    assert result["failure_code"] == "invalid_fixture_evidence"
    assert result["report"] is None


@pytest.mark.parametrize(
    ("limits", "expected"),
    [
        (Limits(max_steps=2), "step_limit_exceeded"),
        (Limits(max_calls=1), "call_limit_exceeded"),
        (Limits(max_tokens=1), "token_budget_exceeded"),
    ],
)
def test_runtime_budgets(store: Store, limits: Limits, expected: str) -> None:
    result = run(store, MockProvider(), limits)
    assert result["failure_code"] == expected
    assert result["report"] is None
    assert result["attempted_steps"] <= limits.max_steps
    assert result["model_calls"] <= limits.max_calls
    assert result["charged_tokens"] <= limits.max_tokens


def test_transient_errors_reserve_unknown_tokens_and_stop_at_limit(store: Store) -> None:
    provider = ScriptedProvider({"planner": [ProviderError(True), ProviderError(True)]})
    result = run(store, provider)
    assert result["failure_code"] == "attempt_limit_exceeded"
    assert result["charged_tokens"] == sum(item["reserved_tokens"] for item in result["attempts"])
    assert all(item["input_tokens"] is None for item in result["attempts"])


def test_failed_reservation_can_exhaust_token_budget_before_retry(store: Store) -> None:
    provider = ScriptedProvider({"planner": [ProviderError(True)]})
    result = run(store, provider, Limits(max_tokens=3500))
    assert result["failure_code"] == "token_budget_exceeded"
    assert provider.calls["planner"] == 1
    assert 0 < result["charged_tokens"] <= 3500


def test_nonretryable_error_stops_after_one_attempt(store: Store) -> None:
    provider = ScriptedProvider({"planner": [ProviderError(False)]})
    result = run(store, provider)
    assert result["failure_code"] == "provider_error"
    assert provider.calls["planner"] == 1


def test_active_deadline_applies_during_invocation(store: Store) -> None:
    now = [100.0]

    class SlowProvider(MockProvider):
        def invoke(self, request: ProviderRequest) -> ProviderResult:
            now[0] += 2
            return super().invoke(request)

    workflow = Workflow(store, InMemorySaver(), SlowProvider(), clock=lambda: now[0])
    run_id = workflow.create(RunRequest(objective="Sample"), Limits(max_active_seconds=1))
    result = workflow.execute(run_id)
    assert result["failure_code"] == "active_deadline_exceeded"
    assert result["report"] is None
    assert result["model_calls"] == 1


def test_call_timeout_overrides_transient_provider_failure(store: Store) -> None:
    now = [100.0]

    class SlowFailingProvider(MockProvider):
        def invoke(self, request: ProviderRequest) -> ProviderResult:
            now[0] += 2
            raise ProviderError(retryable=True)

    workflow = Workflow(store, InMemorySaver(), SlowFailingProvider(), clock=lambda: now[0])
    run_id = workflow.create(RunRequest(objective="Sample"), Limits(call_timeout=1))
    result = workflow.execute(run_id)
    assert result["failure_code"] == "call_timeout_exceeded"
    assert result["model_calls"] == 1
    assert result["attempts"][-1]["error_code"] == "call_timeout_exceeded"
    assert result["report"] is None


def test_active_deadline_applies_before_report_publication(
    store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = [100.0]

    def delayed_render(draft: Draft, research: Research, objective: str) -> str:
        now[0] += 2
        return render_report(draft, research, objective)

    monkeypatch.setattr("app.workflow.render_report", delayed_render)
    workflow = Workflow(store, InMemorySaver(), MockProvider(), clock=lambda: now[0])
    run_id = workflow.create(RunRequest(objective="Sample"), Limits(max_active_seconds=1))
    result = workflow.execute(run_id)
    assert result["failure_code"] == "active_deadline_exceeded"
    assert result["report"] is None


def test_active_deadline_applies_when_interrupted_run_restarts(store: Store) -> None:
    now = [100.0]
    saver = InMemorySaver()

    def crash(agent: Agent, _: int) -> None:
        if agent == "planner":
            raise RuntimeError("simulated interruption")

    workflow = Workflow(store, saver, MockProvider(), clock=lambda: now[0], after_step=crash)
    run_id = workflow.create(RunRequest(objective="Sample"), Limits(max_active_seconds=3))
    with pytest.raises(RuntimeError):
        workflow.execute(run_id)
    now[0] += 4
    resumed = Workflow(store, saver, MockProvider(), clock=lambda: now[0]).execute(run_id)
    assert resumed["failure_code"] == "active_deadline_exceeded"
    assert resumed["model_calls"] == 1


def test_inflight_interruption_preserves_budget_reservation(store: Store) -> None:
    saver = InMemorySaver()
    provider = ScriptedProvider({"planner": [RuntimeError("interrupted")]})
    workflow = Workflow(store, saver, provider)
    run_id = workflow.create(RunRequest(objective="Sample"), Limits())
    with pytest.raises(RuntimeError, match="interrupted"):
        workflow.execute(run_id)
    result = Workflow(store, saver, provider).execute(run_id)
    assert result["status"] == "completed"
    assert provider.calls["planner"] == 2
    interrupted = [item for item in result["attempts"] if item["status"] == "interrupted"]
    assert len(interrupted) == 1 and interrupted[0]["reserved_tokens"] > 0
    assert result["charged_tokens"] == sum(
        item["reserved_tokens"]
        if item["status"] == "interrupted"
        else ((item["input_tokens"] or 0) + (item["output_tokens"] or 0))
        for item in result["attempts"]
    )


def test_restart_reuses_step_committed_before_checkpoint(store: Store) -> None:
    saver = InMemorySaver()
    provider = ScriptedProvider()

    def crash(agent: Agent, _: int) -> None:
        if agent == "research":
            raise RuntimeError("simulated interruption")

    workflow = Workflow(store, saver, provider, after_step=crash)
    run_id = workflow.create(RunRequest(objective="Sample"), Limits())
    with pytest.raises(RuntimeError, match="simulated interruption"):
        workflow.execute(run_id)
    before = store.details(run_id)
    assert before["status"] == "running"
    assert provider.calls["research"] == 1
    restarted = Workflow(store, saver, provider)
    result = restarted.execute(run_id)
    assert result["status"] == "completed"
    assert provider.calls["research"] == 1
    assert provider.calls["planner"] == 1
    assert result["attempted_steps"] == 11
    assert restarted.execute(run_id) == result


def test_invalid_saved_output_fails_safely_on_checkpoint_replay(store: Store) -> None:
    saver = InMemorySaver()
    provider = ScriptedProvider()

    def crash(agent: Agent, _: int) -> None:
        if agent == "research":
            raise RuntimeError("simulated interruption")

    workflow = Workflow(store, saver, provider, after_step=crash)
    run_id = workflow.create(RunRequest(objective="Sample"), Limits())
    with pytest.raises(RuntimeError, match="simulated interruption"):
        workflow.execute(run_id)
    research_step = next(
        item for item in store.details(run_id)["steps"] if item["agent"] == "research"
    )
    with store.sessions.begin() as session:
        step = session.get(Step, (run_id, research_step["ordinal"]))
        assert step is not None
        step.output = {"schema_version": 2}

    result = Workflow(store, saver, provider).execute(run_id)
    assert result["failure_code"] == "checkpoint_mismatch"
    assert result["report"] is None
    assert provider.calls["research"] == 1


def test_postgres_engine_hides_sql_parameters() -> None:
    engine = postgres_engine("postgresql://localhost/agentflow_test")
    try:
        assert engine.hide_parameters is True
    finally:
        engine.dispose()


def test_api_create_fetch_execute_and_validate(store: Store) -> None:
    workflow = Workflow(store, InMemorySaver(), MockProvider())
    with TestClient(create_app(workflow)) as client:
        assert client.post("/api/v1/runs", json={"objective": " "}).status_code == 422
        assert (
            client.post("/api/v1/runs", json={"objective": "x", "model": "external"}).status_code
            == 422
        )
        created = client.post("/api/v1/runs", json={"objective": "Sample"})
        assert created.status_code == 202
        run_id = created.json()["id"]
        assert client.get(f"/api/v1/runs/{run_id}").json()["status"] == "queued"
        executed = client.post(f"/api/v1/runs/{run_id}/execute")
        assert executed.status_code == 200
        assert executed.json()["status"] == "completed"
        assert client.get(f"/api/v1/runs/{run_id}").json() == executed.json()
        assert client.get(f"/api/v1/runs/{uuid4()}").status_code == 404


def test_release_limits() -> None:
    limits = Limits()
    assert (limits.max_steps, limits.max_calls, limits.max_tokens) == (24, 16, 40000)
    assert (limits.max_revisions, limits.max_attempts, limits.max_tools) == (1, 2, 12)
    assert (limits.call_timeout, limits.tool_timeout, limits.max_active_seconds) == (60, 30, 600)
    with pytest.raises(ValueError):
        RunRequest(objective="test", sources=["fixture://solar"] * 6)


def test_browser_boundary(store: Store) -> None:
    api = create_app(Workflow(store, InMemorySaver(), MockProvider()), publisher=lambda *_: None)
    with TestClient(api) as client:
        path = "/api/v1/runs"
        for origin in ("null", "https://example.org", "http://127.0.0.1:51730"):
            denied = client.post(path, headers={"Origin": origin}, json={"objective": "test"})
            assert denied.status_code == 403
            assert "access-control-allow-origin" not in denied.headers
        assert not client.get(path).json()["items"]
        allowed = client.post(
            path, headers={"Origin": "http://127.0.0.1:5173"}, json={"objective": "test"}
        )
        assert allowed.status_code == 202


def test_invalid_input_is_private(store: Store) -> None:
    with TestClient(create_app(Workflow(store, InMemorySaver(), MockProvider()))) as client:
        bad = client.post("/api/v1/runs", json={"objective": "test", "key": "private-marker"})
        assert bad.status_code == 422
        assert "private-marker" not in bad.text
