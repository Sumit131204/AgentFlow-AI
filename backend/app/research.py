"""Execute the approved plan outside database transactions, with durable tool reservations."""

from collections.abc import Callable

from sqlalchemy import select

from app.contracts import Limits, Research
from app.memory import SOURCE_STRIDE, Memory, digest
from app.store import Approval, Chunk, Run, RunSuspended, Source, Step, Store, WorkflowFailure
from app.tools import RetrievalError, call_for, dispatch


def collect(store: Store, run: Run, memory: Memory, clock: Callable[[], float]) -> Research:
    limits = Limits.model_validate(run.limits)
    gaps = []
    if run.workspace != store.workspace:
        raise WorkflowFailure("workspace_mismatch")
    for index, url in enumerate(run.sources):
        store.boundary(run.id, clock())
        call = call_for(url)
        with store.sessions.begin() as session:
            current = store._get(session, run.id, True)
            approval = session.scalar(select(Approval).where(Approval.run_id == run.id))
            if (
                not current.background
                or not approval
                or approval.decision != "approve"
                or current.sources != run.sources
            ):
                raise WorkflowFailure("approval_mismatch")
            plan = session.get(Step, (run.id, approval.plan_ordinal))
            if (
                plan is None
                or plan.agent != "planner"
                or not plan.output
                or plan.output.get("requests")
                != [call_for(u).model_dump() for u in current.sources]
            ):
                raise WorkflowFailure("approval_mismatch")
            if current.control or current.status != "running":
                raise RunSuspended()
            previous = [entry for entry in current.tool_log if entry["url"] == url]
            if previous and previous[-1]["status"] == "completed":
                continue
            if previous and previous[-1]["status"] == "failed":
                gaps.append(previous[-1]["error"])
                continue
            if len(current.tool_log) >= limits.max_tools or len(previous) >= limits.max_attempts:
                raise WorkflowFailure("tool_budget_exceeded")
            timeout = min(limits.tool_timeout, store.remaining(current, clock()))
            log = current.tool_log
            if previous:
                log = [
                    {**entry, "status": "interrupted", "finished_at": clock()}
                    if entry["status"] == "running"
                    else entry
                    for entry in log
                ]
            entry = {**call.model_dump(), "started_at": clock(), "status": "running"}
            current.tool_log = [*log, entry]
        try:
            doc = dispatch(call, run.sources, timeout)
        except RetrievalError as exc:
            doc = None
            gaps.append(f"Source {index + 1}: {exc}")
        with store.sessions.begin() as session:
            current = store._get(session, run.id, True)
            entry["finished_at"] = clock()
            if doc is None:
                entry.update(status="failed", error=gaps[-1])
            elif current.control == "cancel":
                entry.update(status="cancelled")
            else:
                key = digest(run.id + ":" + url)
                source = Source(
                    id=key,
                    run_id=run.id,
                    workspace=run.workspace,
                    original_url=url,
                    final_url=doc.final_url,
                    retrieved_at=clock(),
                    content_type=doc.content_type,
                    redirects=doc.redirects,
                    content=doc.text,
                    digest=digest(doc.text),
                )
                session.add(source)
                session.flush()
                seen = set(session.scalars(select(Chunk.digest).where(Chunk.run_id == run.id)))
                for i in range(0, len(doc.text), limits.chunk_size):
                    excerpt = doc.text[i : i + limits.chunk_size].strip()
                    h = digest(excerpt)
                    if excerpt and h not in seen:
                        seen.add(h)
                        session.add(
                            Chunk(
                                run_id=run.id,
                                id=f"E{index * SOURCE_STRIDE + i // limits.chunk_size + 1}",
                                source_id=key,
                                excerpt=excerpt,
                                digest=h,
                            )
                        )
                entry.update(status="completed", source_id=key)
            current.tool_log = [*current.tool_log[:-1], entry]
    store.boundary(run.id, clock())
    if len(gaps) == len(run.sources):
        raise WorkflowFailure("retrieval_failed")
    selected = memory.search(store, run, limits.top_k, min(30, store.remaining(run, clock())))
    if not selected:
        raise WorkflowFailure("missing_evidence")
    return Research(evidence=selected, gaps=gaps)
