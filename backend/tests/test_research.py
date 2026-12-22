import os
import re
from typing import Any
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from app.contracts import Finding, Limits, Research, RunRequest, citation_issues
from app.main import create_app
from app.memory import Memory, MemorySettings, digest, records
from app.providers import MockProvider
from app.store import Base, Store, WorkflowFailure
from app.workflow import Workflow

SOLAR = "fixture://solar"
WIND = "fixture://wind"


def setup_flow(port: int = 1) -> Workflow:
    engine = create_engine(
        "sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(engine)
    return Workflow(
        Store(engine), InMemorySaver(), MockProvider(), memory=Memory(MemorySettings(port=port))
    )


def approved(flow: Workflow, sources: list[str], limits: Limits = Limits()) -> str:
    rid = flow.create(
        RunRequest(objective="Solar panels sunlight", sources=sources), limits, background=True
    )
    first = flow.execute(rid, 1)
    assert first["status"] == "awaiting_approval" and not first["tool_log"]
    flow.store.decide_approval(rid, first["approval"]["id"], "approve", flow.clock())
    return rid


def test_failure_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    flow = setup_flow()
    rid = approved(flow, [SOLAR, WIND], Limits(max_tools=1))
    result = flow.execute(rid, 2)
    assert result["failure_code"] == "tool_budget_exceeded" and len(result["tool_log"]) == 1

    async def unavailable(*args: Any, **kwargs: Any) -> None:
        raise httpx.ReadTimeout("private")

    monkeypatch.setattr(httpx.AsyncClient, "post", unavailable)
    rid = approved(flow, [SOLAR])
    result = flow.execute(rid, 2)
    assert result["failure_code"] == "memory_unavailable" and result["status"] == "failed"
    assert result["tool_log"][0]["status"] == "completed"
    assert all(a["status"] != "running" for a in result["attempts"])


def test_rejected_scope_and_tool() -> None:
    flow = setup_flow()

    class Rogue(MockProvider):
        def grounded(self, agent: Any, inputs: dict[str, Any]) -> dict[str, Any]:
            return {
                **super().grounded(agent, inputs),
                "requests": [{"name": "fixture", "url": WIND}],
            }

    flow.provider = Rogue()
    rid = flow.create(RunRequest(objective="test", sources=[SOLAR]), Limits(), True)
    result = flow.execute(rid, 1)
    assert result["failure_code"] == "outside_scope" and not result["tool_log"]


@pytest.fixture
def chroma() -> int:
    if not os.getenv("AGENTFLOW_TEST_CHROMA_PORT"):
        pytest.skip("Requires a dedicated ChromaDB v2 server")
    return int(os.environ["AGENTFLOW_TEST_CHROMA_PORT"])


def test_grounded_api(chroma: int) -> None:
    flow = setup_flow(chroma)
    jobs = []

    def publish(store: Store, rid: str) -> None:
        jobs.extend(store.claim_publications(flow.clock(), rid))

    with TestClient(create_app(flow, publisher=publish)) as api:
        created = api.post(
            "/api/v1/runs",
            json={
                "objective": "Solar panels sunlight",
                "sources": [WIND, SOLAR, SOLAR, "fixture://hostile"],
            },
        )
        assert created.status_code == 202
        rid = created.json()["id"]
        base = "/api/v1/runs/" + rid
        first = flow.execute(*jobs.pop())
        assert first["status"] == "awaiting_approval" and not first["tool_log"]
        path = base + "/approvals/" + first["approval"]["id"] + "/decision"
        assert api.post(path, json={"decision": "approve"}).status_code == 200
        assert isinstance(flow.graph.checkpointer, InMemorySaver)
        resumed = Workflow(flow.store, flow.graph.checkpointer, MockProvider(), memory=flow.memory)
        resumed.execute(*jobs.pop())
        run = api.get(base).json()
        assert run["status"] == "completed", run["failure_code"]
        assert len(run["tool_log"]) == len(run["sources_metadata"]) == 3
        assert all(a["status"] == "completed" for a in run["tool_log"])
        refs = set(re.findall(r"\[(E\d+)\]", run["report"]))
        assert refs == {"E101"} and "Solar panels" in run["report"]
        stored = flow.store.get(rid)
        rows = records(flow.store, stored)
        assert refs <= rows.keys()
        for chunk in run["evidence"]:
            assert chunk["digest"] == digest(chunk["excerpt"])
            assert any(
                s["id"] == chunk["source_id"] and s["final_url"] == rows[chunk["id"]].source
                for s in run["sources_metadata"]
            )
        assert flow.execute(rid, 2)["tool_log"] == run["tool_log"]
        for ref in ("E999", "E101"):
            assert citation_issues(
                [Finding(text="The moon is green", citations=[ref])],
                Research(evidence=list(rows.values()), gaps=[]),
            )
        assert (
            api.post(base + "/expand", json={"sources": ["https://example.org/"]}).status_code
            == 202
        )
        pending = flow.execute(*jobs.pop())
        assert pending["status"] == "awaiting_approval" and not pending["tool_log"]
        flow.store.decide_approval(pending["id"], pending["approval"]["id"], "reject", flow.clock())
        assert not flow.store.details(pending["id"])["tool_log"]


def test_scope_rebuild(chroma: int) -> None:
    flow = setup_flow(chroma)
    for sources in ([SOLAR, WIND], [WIND]):
        rid = approved(flow, list(sources))
        assert flow.execute(rid, 2)["status"] == "completed"
        run = flow.store.get(rid)
        mem = flow.memory
        mem.search(flow.store, run, 2, rebuild=True)
        assert len(mem.search(flow.store, run, 2)) == len(sources)
        assert mem.search(flow.store, run, 1)[0].source == sources[0]
        with httpx.Client(trust_env=False) as client:
            cid = client.get(mem.base + "/" + mem.name).json()["id"]
            rows = client.post(
                mem.base + "/" + cid + "/get",
                json={"where": {"run": rid}, "include": ["metadatas"]},
            ).json()
            assert sum(m["kind"] == "evidence" for m in rows["metadatas"]) == len(sources)
        with pytest.raises(WorkflowFailure):
            Memory(MemorySettings(port=chroma, workspace=str(uuid4()))).search(flow.store, run, 1)


@pytest.mark.postgres
def test_postgres_research_restart(chroma: int) -> None:
    from app.runtime import Settings, initialize_database, open_workflow

    dsn = os.getenv("AGENTFLOW_TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("Requires a dedicated PostgreSQL test database")
    settings = Settings.model_validate({"database_url": dsn, "memory": {"port": chroma}})
    initialize_database(settings)
    with open_workflow(settings) as flow:
        rid = approved(flow, [SOLAR, WIND])
    with open_workflow(settings) as restored:
        result = restored.execute(rid, 2)
        assert result["status"] == "completed" and "[E1]" in result["report"]
        assert len(result["evidence"]) == len(result["sources_metadata"]) == 2
        assert restored.execute(rid, 2)["tool_log"] == result["tool_log"]


def test_review_feedback(chroma: int) -> None:
    flow = setup_flow(chroma)

    class Unsupported(MockProvider):
        def grounded(self, agent: Any, inputs: dict[str, Any]) -> dict[str, Any]:
            payload = super().grounded(agent, inputs)
            if agent == "writer":
                payload["summary"] = {"text": "Solar panels produce coal.", "citations": ["E1"]}
            return payload

    flow.provider = Unsupported()
    rid = approved(flow, [SOLAR])
    run = flow.execute(rid, 2)
    assert run["failure_code"] == "review_revision_exhausted" and not run["report"]
    reviews = [s["output"] for s in run["steps"] if s["agent"] == "reviewer"]
    assert len(reviews) == 2 and all(not r["passed"] and r["issues"] for r in reviews)


def test_embedding_failure(chroma: int) -> None:
    class Broken:
        async def encode(self, client: httpx.AsyncClient, texts: list[str]) -> list[list[float]]:
            raise TimeoutError

    flow = setup_flow(chroma)
    flow.memory.encoder = Broken()
    rid = approved(flow, [SOLAR])
    assert flow.execute(rid, 2)["failure_code"] == "memory_unavailable"


def test_retrieval_gap(monkeypatch: pytest.MonkeyPatch, chroma: int) -> None:
    from app.tools import RetrievalError, dispatch

    def fail_http(call: Any, scope: list[str], timeout: float) -> Any:
        if call.name == "http":
            raise RetrievalError("timeout")
        return dispatch(call, scope, timeout)

    monkeypatch.setattr("app.research.dispatch", fail_http)
    flow = setup_flow(chroma)
    rid = approved(flow, [SOLAR, "https://example.org/"])
    result = flow.execute(rid, 2)
    assert result["status"] == "completed" and "timeout" in result["report"]
    assert result["tool_log"][1]["status"] == "failed"
    rid = approved(flow, ["https://example.org/"])
    assert flow.execute(rid, 2)["failure_code"] == "retrieval_failed"


def test_cancel_during_retrieval(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.tools import dispatch

    flow = setup_flow()
    rid = approved(flow, [SOLAR, WIND])

    def interrupt(call: Any, scope: list[str], timeout: float) -> Any:
        flow.store.control_run(rid, "cancel", flow.clock())
        return dispatch(call, scope, timeout)

    monkeypatch.setattr("app.research.dispatch", interrupt)
    result = flow.execute(rid, 2)
    assert result["status"] == "cancelled" and not result["evidence"]
    assert len(result["tool_log"]) == 1 and result["tool_log"][0]["status"] == "cancelled"


def test_scope_changed_after_approval() -> None:
    from app.store import Run

    flow = setup_flow()
    rid = approved(flow, [SOLAR])
    with flow.store.sessions.begin() as session:
        run = session.get(Run, rid)
        assert run
        run.sources = [WIND]
    result = flow.execute(rid, 2)
    assert result["failure_code"] == "approval_mismatch" and not result["tool_log"]


def test_workspace_boundary(chroma: int) -> None:
    from app.store import RunNotFound

    flow = setup_flow(chroma)
    rid = approved(flow, [SOLAR])
    assert flow.execute(rid, 2)["status"] == "completed"
    other = Store(flow.store.engine, workspace="other")
    with pytest.raises(RunNotFound):
        other.details(rid)
    with pytest.raises(WorkflowFailure):
        records(other, flow.store.get(rid))
    isolated = Workflow(
        other,
        InMemorySaver(),
        MockProvider(),
        memory=Memory(MemorySettings(port=chroma, workspace="other")),
    )
    second = approved(isolated, [WIND])
    result = isolated.execute(second, 2)
    assert result["status"] == "completed" and "Solar panels convert" not in result["report"]
    assert [item.source for item in isolated.memory.search(other, other.get(second), 5)] == [WIND]


@pytest.mark.parametrize(
    "claim",
    ["solar panels produce coal.", "It is false that solar panels", "Wind power is reliable"],
)
def test_qualified_claim(claim: str) -> None:
    from app.contracts import Evidence

    text = "It is false that solar panels produce coal. Wind power is reliable only with storage."
    research = Research(
        evidence=[Evidence(id="E1", source=SOLAR, title="Sample", excerpt=text)], gaps=[]
    )
    assert citation_issues([Finding(text=claim, citations=["E1"])], research)
    assert not citation_issues(
        [Finding(text=text.split(". ")[0] + ".", citations=["E1"])], research
    )
    assert not citation_issues([Finding(text=claim, citations=["E1"], uncertain=True)], research)


def test_negation_revision(chroma: int, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.tools import FIXTURES

    monkeypatch.setitem(FIXTURES, SOLAR, "It is false that solar panels produce coal.")

    class Misleading(MockProvider):
        def grounded(self, agent: Any, inputs: dict[str, Any]) -> dict[str, Any]:
            if agent == "reviewer":
                return {"passed": True, "issues": []}
            payload = super().grounded(agent, inputs)
            if agent == "writer":
                payload["summary"] = {"text": "solar panels produce coal.", "citations": ["E1"]}
            return payload

    flow = setup_flow(chroma)
    flow.provider = Misleading()
    result = flow.execute(approved(flow, [SOLAR]), 2)
    assert result["failure_code"] == "review_revision_exhausted" and not result["report"]
    assert (
        len([s for s in result["steps"] if s["agent"] == "reviewer" and not s["output"]["passed"]])
        == 2
    )


def test_chunk_boundary_negation(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.tools import FIXTURES

    monkeypatch.setitem(
        FIXTURES,
        SOLAR,
        "x" * 238
        + " It is false that "
        + "solar panels produce coal. A complete sentence follows.",
    )
    flow = setup_flow()
    rid = approved(flow, [SOLAR, WIND], Limits(chunk_size=256, max_tools=1))
    flow.execute(rid, 2)
    item = records(flow.store, flow.store.get(rid))["E2"]
    assert item.excerpt.startswith("solar") and item.partial_start
    research = Research(evidence=[item], gaps=[])
    assert citation_issues([Finding(text="solar panels produce coal.", citations=["E2"])], research)
    assert not citation_issues(
        [Finding(text="A complete sentence follows.", citations=["E2"])], research
    )


def test_negation_finalization(chroma: int, monkeypatch: pytest.MonkeyPatch) -> None:
    from sqlalchemy import select

    from app.store import Step
    from app.tools import FIXTURES

    monkeypatch.setitem(FIXTURES, SOLAR, "It is false that solar panels produce coal.")
    flow = setup_flow(chroma)
    rid = approved(flow, [SOLAR])

    def alter_draft(agent: str, ordinal: int) -> None:
        if agent == "reviewer":
            with flow.store.sessions.begin() as session:
                draft = session.scalar(
                    select(Step).where(Step.run_id == rid, Step.agent == "writer")
                )
                assert draft and draft.output
                draft.output = {
                    **draft.output,
                    "summary": {"text": "solar panels produce coal.", "citations": ["E1"]},
                }

    flow.after_step = alter_draft
    result = flow.execute(rid, 2)
    assert result["failure_code"] == "invalid_report" and result["report"] is None


@pytest.mark.parametrize(
    "suffix,valid", [("9 units per hour.", False), (" Next measurement.", True), ("", True)]
)
def test_numeric_boundary(monkeypatch: pytest.MonkeyPatch, suffix: str, valid: bool) -> None:
    from app.contracts import Draft, draft_issues
    from app.tools import FIXTURES

    claim = "The observed value was 1."
    intact = "The earlier reading was 2.75 units."
    prefix = intact + " "
    text = prefix + "x" * (256 - len(prefix) - len(claim) - 2) + ". " + claim + suffix
    monkeypatch.setitem(FIXTURES, SOLAR, text)
    flow = setup_flow()
    rid = approved(flow, [SOLAR, WIND], Limits(chunk_size=256, max_tools=1))
    flow.execute(rid, 2)
    item = records(flow.store, flow.store.get(rid))["E1"]
    research = Research(evidence=[item], gaps=[])
    assert not citation_issues([Finding(text=intact, citations=["E1"])], research)
    finding = Finding(text=claim, citations=["E1"])
    assert bool(citation_issues([finding], research)) is not valid
    provider = MockProvider()
    inputs = {"research": research.model_dump(), "analysis": {"findings": [finding.model_dump()]}}
    draft = provider.grounded("writer", inputs)
    assert provider.grounded("reviewer", {**inputs, "writer": draft})["passed"] is valid
    assert bool(draft_issues(Draft.model_validate(draft), research)) is not valid


def test_numeric_mock_extract(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.tools import FIXTURES

    claim = "The observed value was 1."
    monkeypatch.setitem(FIXTURES, SOLAR, "x. " * 77 + claim + "9 units per hour.")
    flow = setup_flow()
    rid = approved(flow, [SOLAR, WIND], Limits(chunk_size=256, max_tools=1))
    flow.execute(rid, 2)
    rows = records(flow.store, flow.store.get(rid))
    assert rows["E1"].excerpt.endswith(claim)
    for item in rows.values():
        result = MockProvider().grounded(
            "analysis", {"research": Research(evidence=[item], gaps=[]).model_dump()}
        )
        assert result["findings"][0]["uncertain"]


def test_numeric_revision(chroma: int, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.tools import FIXTURES

    claim = "The observed value was 1."
    monkeypatch.setitem(FIXTURES, SOLAR, "x. " * 77 + claim + "9 units per hour.")

    class ClippedWriter(MockProvider):
        def grounded(self, agent: Any, inputs: dict[str, Any]) -> dict[str, Any]:
            if agent == "reviewer":
                return {"passed": True, "issues": []}
            payload = super().grounded(agent, inputs)
            if agent == "writer":
                payload["summary"] = {"text": claim, "citations": ["E1"]}
            return payload

    flow = setup_flow(chroma)
    flow.provider = ClippedWriter()
    result = flow.execute(approved(flow, [SOLAR], Limits(chunk_size=256)), 2)
    assert result["failure_code"] == "review_revision_exhausted" and result["report"] is None
    assert len([step for step in result["steps"] if step["agent"] == "writer"]) == 2
