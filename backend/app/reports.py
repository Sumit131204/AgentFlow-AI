from typing import Any

from pydantic import ValidationError

from app.contracts import Draft, Research, Review, draft_issues, report_lines
from app.memory import records
from app.store import RunConflict, Store


def validated_report(store: Store, run_id: str) -> dict[str, Any]:
    """Read only the persisted publication. Fail closed on inconsistent ledger data."""
    run = store.get(run_id)
    if run.status != "completed" or not run.report:
        raise RunConflict()
    detail = store.details(run_id)
    if run.background and (not detail["approval"] or detail["approval"]["decision"] != "approve"):
        raise RunConflict()
    steps = {s["agent"]: s for s in detail["steps"]}
    try:
        research = Research.model_validate(steps["research"]["output"])
        draft = Draft.model_validate(steps["writer"]["output"])
        review = Review.model_validate(steps["reviewer"]["output"])
    except (KeyError, ValidationError):
        raise RunConflict() from None
    if not review.passed or steps["writer"]["ordinal"] >= steps["reviewer"]["ordinal"]:
        raise RunConflict()
    if run.sources:
        evidence = records(store, run)
        if any(evidence.get(item.id) != item for item in research.evidence):
            raise RunConflict()
    if draft_issues(draft, research) or run.report.split("\n") != report_lines(
        draft, research, run.objective
    ):
        raise RunConflict()
    return {
        "report": run.report,
        "review": review,
        "evidence": research.evidence,
        "sources_metadata": detail["sources_metadata"],
        "citations": sorted(
            {
                ref
                for finding in [draft.summary, *draft.findings, *draft.analysis, draft.conclusion]
                for ref in finding.citations
            }
        ),
    }
