import json
from copy import deepcopy
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Literal, Protocol

from app.contracts import Agent, Contract, Draft


@dataclass(frozen=True)
class Message:
    role: Literal["system", "user"]
    content: str


@dataclass(frozen=True)
class ProviderRequest:
    agent: Agent
    model: str
    messages: tuple[Message, ...]
    output_type: type[Contract]
    timeout_seconds: float
    output_limit: int

    @property
    def input_estimate(self) -> int:
        # Byte counts provide deterministic, conservative estimates for the fixture adapter.
        return sum(len(message.content.encode()) + 8 for message in self.messages)


@dataclass(frozen=True)
class ProviderResult:
    payload: Any
    input_tokens: int | None
    output_tokens: int | None


class ProviderError(Exception):
    def __init__(self, retryable: bool):
        super().__init__("model invocation failed")
        self.retryable = retryable


class Provider(Protocol):
    def invoke(self, request: ProviderRequest) -> ProviderResult:
        """Respect the request timeout and output limit or raise a normalized error."""
        ...


FIXTURE = MappingProxyType(
    {
        "id": "E1",
        "source": "fixture://workflow-sample",
        "title": "Synthetic workflow sample",
        "excerpt": "In a synthetic example, 8 of 10 research tasks passed the first review.",
    }
)
FIXTURE_FINDING = {
    "text": "Eight of ten tasks in the synthetic sample passed the first review.",
    "citations": ["E1"],
}
LIMITATION = "This sample is synthetic and cannot establish facts about the requested topic."


class MockProvider:
    """Deterministic offline adapter using explicit synthetic evidence."""

    def invoke(self, request: ProviderRequest) -> ProviderResult:
        if request.agent == "reviewer":
            draft = Draft.model_validate(json.loads(request.messages[-1].content)["writer"])
            claims = [draft.summary, *draft.findings, *draft.analysis, draft.conclusion]
            issues = []
            if any(item.text != FIXTURE_FINDING["text"] and not item.uncertain for item in claims):
                issues.append("A factual claim does not match the synthetic evidence.")
            if LIMITATION not in draft.limitations:
                issues.append("The synthetic evidence limitation is missing.")
            payload = {"passed": not issues, "issues": issues}
        else:
            payload = self.fixture(request.agent)
        output_tokens = len(json.dumps(payload).encode())
        if output_tokens > request.output_limit:
            raise ProviderError(retryable=False)
        return ProviderResult(payload, request.input_estimate, output_tokens)

    def fixture(self, agent: Agent) -> dict[str, Any]:
        if agent == "planner":
            return {
                "research_scope": "local-fixtures",
                "tasks": [
                    {"id": "research", "goal": "Read the synthetic workflow evidence."},
                    {"id": "analysis", "goal": "Summarize the supported observation."},
                    {"id": "writer", "goal": "Write a structured, cited demonstration report."},
                    {"id": "reviewer", "goal": "Check completeness and fixture grounding."},
                ],
            }
        if agent == "research":
            return {"evidence": [dict(FIXTURE)], "gaps": [LIMITATION]}
        if agent == "analysis":
            return {"findings": [deepcopy(FIXTURE_FINDING)], "limitations": [LIMITATION]}
        if agent == "writer":
            return {
                "title": "Mock research report",
                "summary": deepcopy(FIXTURE_FINDING),
                "scope": "Offline demonstration using a synthetic workflow sample.",
                "findings": [deepcopy(FIXTURE_FINDING)],
                "analysis": [deepcopy(FIXTURE_FINDING)],
                "limitations": [LIMITATION],
                "conclusion": deepcopy(FIXTURE_FINDING),
            }
        raise ValueError("agent does not have a static fixture response")
