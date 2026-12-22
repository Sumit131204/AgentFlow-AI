import json
from copy import deepcopy
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from types import MappingProxyType
from typing import Annotated, Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, SecretStr

from app.contracts import Agent, Contract, Draft, Research, complete_quotes, draft_issues

MOCK = "mock/fixture-v1"


class Rate(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    effective_date: date
    input_usd_per_million: Decimal = Field(ge=0, max_digits=14, decimal_places=8)
    output_usd_per_million: Decimal = Field(ge=0, max_digits=14, decimal_places=8)

    def estimate(self, inputs: int, outputs: int) -> Decimal:
        return (
            inputs * self.input_usd_per_million + outputs * self.output_usd_per_million
        ) / 1000000


class ModelConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    openai_key: SecretStr | None = None
    anthropic_key: SecretStr | None = None
    allowlist: dict[
        Annotated[str, Field(pattern=r"^(openai|anthropic)/[a-zA-Z0-9._-]+$", max_length=80)],
        Rate | None,
    ] = {}

    def key(self, model: str) -> SecretStr | None:
        if model not in self.allowlist:
            return None
        secret = self.openai_key if model.startswith("openai/") else self.anthropic_key
        if secret and all(33 <= ord(c) <= 126 for c in secret.get_secret_value()):
            return secret
        return None

    def available(self) -> list[str]:
        return [MOCK, *(name for name in self.allowlist if self.key(name))]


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
        estimate = sum(len(message.content.encode()) + 8 for message in self.messages)
        if self.model != MOCK:
            # Include the JSON contract and provider framing in live reservations.
            estimate += len(json.dumps(self.output_type.model_json_schema()).encode()) + 256
        return estimate


@dataclass(frozen=True)
class ProviderResult:
    payload: Any
    input_tokens: int | None
    output_tokens: int | None
    refused: bool = False


class ProviderError(Exception):
    def __init__(self, retryable: bool, *, timeout: bool = False):
        self.timeout = timeout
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
        inputs = json.loads(request.messages[-1].content)
        if inputs.get("grounded"):
            payload = self.grounded(request.agent, inputs)
        elif request.agent == "reviewer":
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

    def grounded(self, agent: Agent, inputs: dict[str, Any]) -> dict[str, Any]:
        if agent == "planner":
            plan = self.fixture("planner")
            plan["tasks"][0]["goal"] = "Retrieve only the approved sources."
            return {**plan, "research_scope": "approved-sources", "requests": inputs["requests"]}
        if agent == "reviewer":
            draft = Draft.model_validate(inputs["writer"])
            evidence = Research.model_validate(inputs["research"])
            issues = draft_issues(draft, evidence)
            if any(gap not in draft.limitations for gap in evidence.gaps):
                issues.append("Include all retrieval gaps in the limitations.")
            return {"passed": not issues, "issues": list(dict.fromkeys(issues))[:16]}
        research = inputs["research"]
        item = research["evidence"][0]
        quote = next(
            (
                q
                for q in complete_quotes(
                    item["excerpt"],
                    item.get("partial_start", False),
                    item.get("partial_end", False),
                )
                if len(q.encode()) <= 240
            ),
            None,
        )
        finding = {
            "text": quote or "No concise complete quotation is available.",
            "citations": [item["id"]],
            "uncertain": quote is None,
        }
        limits = research["gaps"] or ["Limited to the approved source excerpts."]
        if agent == "analysis":
            return {"findings": [finding], "limitations": limits}
        finding = inputs["analysis"]["findings"][0]
        return {
            "title": "Evidence report",
            "summary": finding,
            "scope": "Approved sources only",
            "findings": [finding],
            "analysis": [finding],
            "limitations": limits,
            "conclusion": finding,
        }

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
