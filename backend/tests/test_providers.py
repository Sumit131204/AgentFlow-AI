import json
from decimal import Decimal
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from app.contracts import Limits, RunRequest
from app.live import ConfiguredProvider
from app.main import create_app
from app.providers import (
    MOCK,
    MockProvider,
    ModelConfig,
    ProviderError,
    ProviderRequest,
    ProviderResult,
)
from app.store import Base, Store
from app.workflow import Workflow

OPEN = "openai/test"
CLAUDE = "anthropic/test"
PRICE = {"effective_date": "2026-12-22", "input_usd_per_million": 1, "output_usd_per_million": 2}


def setup_flow(model: str, outcomes: list[Any]) -> Workflow:
    config = ModelConfig.model_validate(
        {
            "allowlist": {OPEN: PRICE, CLAUDE: PRICE},
            "openai_key": "private",
            "anthropic_key": "private",
        }
    )
    engine = create_engine(
        "sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(engine)
    store = Store(engine, config)

    class Script(MockProvider):
        def invoke(self, request: ProviderRequest) -> ProviderResult:
            item = outcomes.pop(0)
            if item == "timeout":
                raise ProviderError(False, timeout=True)
            if isinstance(item, int):
                raise ProviderError(item == 503)
            return ProviderResult(item, 10, 5)

    def respond(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert body["model"] == "test"
        if model == OPEN:
            assert (
                body["max_completion_tokens"] == 2048
                and body["response_format"]["type"] == "json_object"
            )
            assert request.headers["authorization"] == "Bearer private"
            assert body["messages"][0]["role"] == "system"
        else:
            assert body["max_tokens"] == 2048 and body["tools"][0]["input_schema"]
            assert request.headers["x-api-key"] == "private"
            assert body["messages"][0]["role"] == "user"
        item = outcomes.pop(0)
        if isinstance(item, httpx.Response):
            return item
        if item == "timeout":
            raise httpx.ReadTimeout("private")
        if isinstance(item, int):
            return httpx.Response(item, text="private")
        if item == "broken":
            return httpx.Response(200, content=b"{")
        if model == OPEN:
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {"finish_reason": "stop", "message": {"content": json.dumps(item)}}
                    ],
                    "usage": {"prompt_tokens": 10, "completion_tokens": 5},
                },
            )
        return httpx.Response(
            200,
            json={
                "stop_reason": "tool_use",
                "content": [{"type": "tool_use", "name": "submit_result", "input": item}],
                "usage": {"input_tokens": 10, "output_tokens": 5},
            },
        )

    provider = ConfiguredProvider(config, httpx.MockTransport(respond))
    provider.mock = Script()
    return Workflow(store, InMemorySaver(), provider)


def outputs() -> list[Any]:
    mock = MockProvider()
    return [
        mock.fixture("planner"),
        mock.fixture("research"),
        mock.fixture("analysis"),
        mock.fixture("writer"),
        {"passed": True, "issues": []},
    ]


@pytest.mark.parametrize("model", [MOCK, OPEN, CLAUDE])
def test_contract(model: str) -> None:
    flow = setup_flow(model, [{}, *outputs()])
    run_id = flow.create(RunRequest(objective="Review sample", model=model), Limits())
    result = flow.execute(run_id)
    assert result["status"] == "completed"
    usage = result["usage"]
    assert (
        usage["calls"] == 6
        and usage["known_input_tokens"] == 60
        and usage["known_output_tokens"] == 30
    )
    assert usage["by_agent"]["planner"]["calls"] == 2
    assert result["charged_tokens"] == 90
    assert usage["estimated_cost_usd"] == (0 if model == MOCK else Decimal("0.00012"))
    flow.store.models.allowlist.clear()
    assert flow.store.details(run_id)["usage"] == usage


@pytest.mark.parametrize("model", [MOCK, OPEN, CLAUDE])
@pytest.mark.parametrize(
    ("failure", "code", "calls"),
    [
        (401, "provider_error", 1),
        ("timeout", "call_timeout_exceeded", 1),
        (503, "attempt_limit_exceeded", 2),
        ({}, "attempt_limit_exceeded", 2),
    ],
)
def test_bounded_errors(model: str, failure: Any, code: str, calls: int) -> None:
    flow = setup_flow(model, [failure, failure])
    result = flow.execute(flow.create(RunRequest(objective="test", model=model), Limits()))
    assert result["failure_code"] == code and "private" not in str(result)
    assert result["model_calls"] == calls
    if failure != {}:
        assert result["usage"]["unknown_usage_calls"] == calls
        assert result["usage"]["estimated_cost_usd"] is None
        assert result["charged_tokens"] == sum(row["reserved_tokens"] for row in result["attempts"])


@pytest.mark.parametrize("model", [OPEN, CLAUDE])
def test_unknown_usage_and_missing_price(model: str) -> None:
    flow = setup_flow(model, ["broken", *outputs()])
    flow.store.models.allowlist[model] = None
    result = flow.execute(flow.create(RunRequest(objective="test", model=model), Limits()))
    assert result["status"] == "completed"
    assert result["usage"]["unknown_usage_calls"] == 1
    assert result["usage"]["missing_rate_calls"] == 6
    assert result["usage"]["estimated_cost_usd"] is None
    assert result["charged_tokens"] == result["attempts"][1]["reserved_tokens"] + 75


def test_api_selection() -> None:
    flow = setup_flow(OPEN, [])
    flow.store.models.anthropic_key = None
    with TestClient(create_app(flow)) as client:
        models = client.get("/api/v1/models")
        assert "private" not in models.text
        assert [m["model"] for m in models.json()] == [MOCK, OPEN]
        for body in [
            {"objective": " "},
            {"objective": "test", "model": CLAUDE},
            {"objective": "test", "model": "openai/other"},
            {},
        ]:
            assert client.post("/api/v1/runs", json=body).status_code == 422
        assert (
            client.post("/api/v1/runs", json={"objective": "test", "model": OPEN}).status_code
            == 202
        )
    with pytest.raises(ValidationError):
        ModelConfig.model_validate({"allowlist": {"other/test": None}})


@pytest.mark.parametrize(
    ("model", "error", "calls"),
    [
        (OPEN, {"code": "insufficient_quota"}, 1),
        (OPEN, {"type": "insufficient_quota"}, 1),
        (OPEN, {"code": "rate_limit_exceeded"}, 2),
        (CLAUDE, {"type": "rate_limit_error"}, 2),
        (CLAUDE, {"type": "billing_error"}, 1),
    ],
)
def test_quota_classification(model: str, error: dict[str, str], calls: int) -> None:
    responses = [
        httpx.Response(429, json={"error": {**error, "message": "private insufficient_quota"}})
        for _ in range(2)
    ]
    flow = setup_flow(model, responses)
    run_id = flow.create(RunRequest(objective="test", model=model), Limits())
    result = flow.execute(run_id)
    assert result["model_calls"] == 2 - len(responses) == calls
    assert result["failure_code"] == ("provider_error" if calls == 1 else "attempt_limit_exceeded")
    attempts = [a for a in result["attempts"] if a["model"]]
    assert all(
        a["error_code"] == ("provider_error" if calls == 1 else "transient_provider_error")
        for a in attempts
    )
    assert result["charged_tokens"] == sum(a["reserved_tokens"] for a in attempts)
    assert result["usage"]["unknown_usage_calls"] == calls
    assert "private" not in str(result)


@pytest.mark.parametrize("background", [False, True])
@pytest.mark.parametrize("model", [OPEN, CLAUDE])
def test_invalid_gzip(model: str, background: bool) -> None:
    response = httpx.Response(
        200, headers={"content-encoding": "gzip"}, stream=httpx.ByteStream(b"bad gzip")
    )
    flow = setup_flow(model, [response])
    run_id = flow.create(RunRequest(objective="test", model=model), Limits(), background=background)
    generation = 1 if background else None
    result = flow.execute(run_id, generation)
    assert response.is_closed
    assert result["status"] == "failed" and result["failure_code"] == "provider_error"
    attempt = result["attempts"][-1]
    assert attempt["status"] == "failed" and attempt["finished_at"] is not None
    assert result["charged_tokens"] == attempt["reserved_tokens"]
    assert result["usage"]["estimated_cost_usd"] is None
    snapshot = flow.graph.get_state({"configurable": {"thread_id": run_id}})
    assert "planner" not in snapshot.values["refs"]
    assert result["steps"][-1]["output"] is None
    assert flow.execute(run_id, generation) == result


@pytest.mark.parametrize(
    ("inputs", "outputs", "expected"), [(200, -1, (200, None)), (True, 5, (None, 5))]
)
def test_partial_invalid_usage(
    inputs: int, outputs: int, expected: tuple[int | None, int | None]
) -> None:
    response = httpx.Response(
        200, json={"usage": {"prompt_tokens": inputs, "completion_tokens": outputs}}
    )
    flow = setup_flow(OPEN, [response])
    result = flow.execute(flow.create(RunRequest(objective="test", model=OPEN), Limits()))
    assert result["failure_code"] == "invalid_usage" and result["model_calls"] == 1
    attempt = result["attempts"][-1]
    assert (attempt["input_tokens"], attempt["output_tokens"]) == expected
    assert result["charged_tokens"] == attempt["reserved_tokens"]
    for totals in (result["usage"], result["usage"]["by_agent"]["planner"]):
        assert totals["known_input_tokens"] == (expected[0] or 0)
        assert totals["known_output_tokens"] == (expected[1] or 0)
        assert totals["unknown_usage_calls"] == 1 and totals["estimated_cost_usd"] is None


def test_temporary_rate_limit_resumes_after_backoff() -> None:
    flow = setup_flow(
        OPEN, [httpx.Response(429, json={"error": {"code": "rate_limit_exceeded"}}), *outputs()]
    )
    now = [100.0]
    flow.clock = lambda: now[0]
    run_id = flow.create(RunRequest(objective="test", model=OPEN), Limits(), background=True)
    first = flow.execute(run_id, 1)
    assert first["status"] == "queued"
    assert flow.execute(run_id, 2)["model_calls"] == 1
    now[0] += 2
    resumed = flow.execute(run_id, 2)
    assert resumed["status"] == "awaiting_approval" and resumed["model_calls"] == 2
    assert resumed["charged_tokens"] == first["charged_tokens"] + 15
    assert resumed["usage"]["unknown_usage_calls"] == 1


@pytest.mark.parametrize("model", [OPEN, CLAUDE])
def test_credentials_and_provider_errors_stay_private(
    model: str, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("INFO")
    flow = setup_flow(model, [401])
    with TestClient(create_app(flow, publisher=lambda *_: None)) as client:
        root = "/api/v1/runs"
        created = client.post(root, json={"objective": "test", "model": model})
        rid = created.json()["id"]
        assert flow.execute(rid, 1)["status"] == "failed"
        events = flow.store.events(rid, 0)
        assert events and "private" not in json.dumps(events)
        for url in ("/api/v1/models", root, f"{root}/{rid}", f"{root}/{rid}/events"):
            response = client.get(url)
            assert response.status_code == 200 and "private" not in response.text
    assert "private" not in caplog.text
