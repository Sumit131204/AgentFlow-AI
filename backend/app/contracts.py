from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
Agent = Literal["supervisor", "planner", "research", "analysis", "writer", "reviewer"]
Route = Literal["planner", "research", "analysis", "writer", "reviewer", "completed", "failed"]
Status = Literal[
    "queued", "running", "awaiting_approval", "paused", "completed", "failed", "cancelled"
]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    schema_version: Literal[1] = 1


class Limits(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    max_steps: int = Field(default=24, ge=1, le=24)
    max_calls: int = Field(default=16, ge=1, le=16)
    max_tokens: int = Field(default=40000, ge=1, le=40000)
    max_attempts: int = Field(default=2, ge=1, le=2)
    max_revisions: int = Field(default=1, ge=0, le=1)
    max_active_seconds: float = Field(default=600, gt=0, le=600)
    call_timeout: float = Field(default=60, gt=0, le=60)
    max_output_tokens: int = Field(default=2048, ge=1, le=2048)


class RunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    objective: Text
    context: str = Field(default="", max_length=4000)
    model: str = Field(
        default="mock/fixture-v1",
        max_length=80,
        pattern=r"^(mock/fixture-v1|(openai|anthropic)/[a-zA-Z0-9._-]+)$",
        description="Live selections send objective, context and evidence to the configured provider.",
    )


class SupervisorDecision(Contract):
    route: Route
    reason: Text


class Task(Contract):
    id: Literal["research", "analysis", "writer", "reviewer"]
    goal: Text


class Plan(Contract):
    tasks: list[Task] = Field(min_length=4, max_length=4)
    research_scope: Literal["local-fixtures"]

    @model_validator(mode="after")
    def validate_order(self) -> "Plan":
        if [task.id for task in self.tasks] != ["research", "analysis", "writer", "reviewer"]:
            raise ValueError("invalid task order")
        return self


class Evidence(Contract):
    id: Annotated[str, StringConstraints(pattern=r"^E[1-9][0-9]{0,3}$")]
    source: Literal["fixture://workflow-sample"]
    title: Text
    excerpt: Text


class Research(Contract):
    evidence: list[Evidence] = Field(max_length=5)
    gaps: list[Text] = Field(max_length=5)

    @model_validator(mode="after")
    def unique_evidence(self) -> "Research":
        if len({item.id for item in self.evidence}) != len(self.evidence):
            raise ValueError("duplicate evidence id")
        return self


class Finding(Contract):
    text: Text
    citations: list[str] = Field(max_length=5)
    uncertain: bool = False


class Analysis(Contract):
    findings: list[Finding] = Field(min_length=1, max_length=8)
    limitations: list[Text] = Field(min_length=1, max_length=5)


class Draft(Contract):
    title: Text
    summary: Finding
    scope: Text
    findings: list[Finding] = Field(min_length=1, max_length=8)
    analysis: list[Finding] = Field(min_length=1, max_length=8)
    limitations: list[Text] = Field(min_length=1, max_length=5)
    conclusion: Finding


class Review(Contract):
    passed: bool
    issues: list[Text] = Field(max_length=16)

    @model_validator(mode="after")
    def consistent(self) -> "Review":
        if self.passed == bool(self.issues):
            raise ValueError("passing reviews have no issues; failing reviews require issues")
        return self


OUTPUT_TYPES: dict[Agent, type[Contract]] = {
    "supervisor": SupervisorDecision,
    "planner": Plan,
    "research": Research,
    "analysis": Analysis,
    "writer": Draft,
    "reviewer": Review,
}


def citation_issues(findings: list[Finding], research: Research) -> list[str]:
    ids = {evidence.id for evidence in research.evidence}
    issues = []
    if any(not finding.citations and not finding.uncertain for finding in findings):
        issues.append("A factual finding is missing citations.")
    if any(ref not in ids for finding in findings for ref in finding.citations):
        issues.append("A citation does not resolve to recorded evidence.")
    if not any(finding.citations for finding in findings):
        issues.append("The output contains no cited evidence.")
    return issues


def draft_issues(draft: Draft, research: Research) -> list[str]:
    return citation_issues(
        [draft.summary, *draft.findings, *draft.analysis, draft.conclusion], research
    )


def render_report(draft: Draft, research: Research, objective: str) -> str:
    def markdown_text(value: str) -> str:
        # The development report is plain text plus application-generated Markdown.
        value = " ".join(value.split())
        return "".join("\\" + char if char in r"\`*_{}[]<>()#+-.!|" else char for char in value)

    def finding(value: Finding) -> str:
        citations = " ".join(f"[{ref}]" for ref in value.citations)
        uncertainty = " (uncertain)" if value.uncertain else ""
        return f"{markdown_text(value.text)}{uncertainty} {citations}".rstrip()

    cited = {
        ref
        for item in [draft.summary, *draft.findings, *draft.analysis, draft.conclusion]
        for ref in item.citations
    }
    lines = [
        f"# {markdown_text(draft.title)}",
        "",
        "## Executive summary",
        finding(draft.summary),
        "",
        "## Research objective and scope",
        markdown_text(objective),
        markdown_text(draft.scope),
        "",
        "## Key findings",
        *[f"- {finding(item)}" for item in draft.findings],
        "",
        "## Analysis",
        *[f"- {finding(item)}" for item in draft.analysis],
        "",
        "## Limitations",
        *[f"- {markdown_text(item)}" for item in draft.limitations],
        "",
        "## Conclusion",
        finding(draft.conclusion),
        "",
        "## References",
        *[
            f"- [{item.id}] {markdown_text(item.title)} ({item.source})"
            for item in research.evidence
            if item.id in cited
        ],
        "",
    ]
    return "\n".join(lines)
