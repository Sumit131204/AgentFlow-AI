import { useRef, useState } from "react";
import { ChevronLeft, Pause, Play, Square, RotateCw } from "lucide-react";
import { create, date, label, message, request, terminal } from "./api";
import type { Run } from "./contracts";
import { Badge, Loading, Problem } from "./ui";
import { useRun } from "./useRun";
import { Research } from "./Report";
import { Usage } from "./Usage";
import { Expand } from "./Expand";
import { Timeline } from "./Timeline";

export function Controls({
  run,
  refresh,
}: {
  run: Run;
  refresh: () => Promise<unknown>;
}) {
  const [busy, lock] = useState(false);
  const [error, fail] = useState("");
  const [confirm, ask] = useState("");
  const dialog = useRef<HTMLDialogElement>(null);
  const path = "/runs/" + run.id;
  async function perform(action: string) {
    if (busy) return;
    lock(true);
    fail("");
    try {
      if (action === "retry") await create(path + "/retry", {});
      else if (action === "approve" || action === "reject") {
        if (run.approval)
          await request(path + "/approvals/" + run.approval.id + "/decision", {
            decision: action,
          });
      } else await request(path + "/" + action, {});
    } catch (e) {
      fail(message(e));
    } finally {
      await refresh();
      lock(false);
    }
  }
  function check(action: string) {
    ask(action);
    dialog.current?.showModal();
  }
  return (
    <>
      <div className="actions">
        {run.control && (
          <span className="warning capitalize">
            {run.control} requested · Waiting for a safe boundary
          </span>
        )}
        {run.background && !terminal(run.status) && (
          <>
            {run.status === "awaiting_approval" &&
              run.approval &&
              !run.approval.decision && (
                <>
                  <button
                    className="primary"
                    disabled={busy}
                    onClick={() => perform("approve")}
                  >
                    Approve plan
                  </button>
                  <button
                    className="danger"
                    disabled={busy}
                    onClick={() => check("reject")}
                  >
                    Reject plan
                  </button>
                </>
              )}
            {!run.control && ["queued", "running"].includes(run.status) && (
              <button disabled={busy} onClick={() => perform("pause")}>
                <Pause />
                Pause
              </button>
            )}
            {run.status === "paused" && (
              <button disabled={busy} onClick={() => perform("resume")}>
                <Play />
                Resume
              </button>
            )}
            {run.control !== "cancel" && (
              <button
                className="danger"
                disabled={busy}
                onClick={() => check("cancel")}
              >
                <Square />
                Cancel run
              </button>
            )}
          </>
        )}
        {["failed", "cancelled"].includes(run.status) && (
          <button disabled={busy} onClick={() => check("retry")}>
            <RotateCw />
            Retry as new run
          </button>
        )}
      </div>
      {error && <Problem error={error} />}
      <dialog aria-labelledby="question" ref={dialog}>
        <h2 id="question">
          {confirm === "retry"
            ? "Create a linked workflow?"
            : confirm === "reject"
              ? "Reject this plan?"
              : "Cancel this workflow?"}
        </h2>
        <p className="my-4 muted">
          {confirm === "retry"
            ? "The original run stays unchanged. The same inputs will be submitted for a new plan."
            : "This ends the workflow permanently at the next safe boundary."}{" "}
          {!run.model.startsWith("mock/") &&
            confirm === "retry" &&
            "Context and evidence will be sent to " +
              run.model +
              ". Charges may apply."}
        </p>
        <div className="actions justify-end">
          <button onClick={() => dialog.current?.close()}>Go back</button>
          <button
            className="primary"
            disabled={busy}
            onClick={() => {
              dialog.current?.close();
              void perform(confirm);
            }}
          >
            Confirm {confirm}
          </button>
        </div>
      </dialog>
    </>
  );
}
export function Details({ id }: { id: string }) {
  const { run, error, refresh, events, connection, reconnect } = useRun(id);
  if (!run)
    return error ? <Problem error={error} retry={reconnect} /> : <Loading />;
  const active = run.attempts.find((a) => a.status === "running");
  const current = run.steps.find((s) => s.ordinal === active?.ordinal);
  return (
    <div className="stack">
      <a className="actions muted w-fit" href="#/history">
        <ChevronLeft />
        Run history
      </a>
      <div>
        <div className="actions mb-3" data-testid="run-details-status">
          <Badge status={run.status} />
          <span className="muted">{run.model}</span>
        </div>
        <h1>{run.objective}</h1>
        <p className="muted mt-2">
          Created {date(run.created_at)} · {run.id}
        </p>
        {current && <p>Current agent · {current.agent}</p>}
      </div>
      {error && <Problem error={error} retry={refresh} />}
      {run.failure_code && (
        <Problem error={"Workflow failed · " + label(run.failure_code)} />
      )}
      {events[0]?.retry_of && (
        <a className="muted underline" href={"#/runs/" + events[0].retry_of}>
          View original run
        </a>
      )}
      <section className="card stack">
        <h2>Research scope</h2>
        {run.context && <p>{run.context}</p>}
        <div>
          {run.sources.length
            ? run.sources.map((url) => <p key={url}>{url}</p>)
            : "Local fixtures only"}
        </div>
        {run.steps.map(
          (s) =>
            s.agent === "planner" &&
            s.output && (
              <div key={s.ordinal}>
                <h3>Proposed plan · {s.output.research_scope}</h3>
                {s.output.tasks.map((task) => (
                  <p className="mt-2" key={task.id}>
                    <strong className="capitalize">{task.id}</strong> ·{" "}
                    {task.goal}
                  </p>
                ))}
                {s.output.requests.map((r) => (
                  <p key={r.url}>
                    {r.name} · {r.url}
                  </p>
                ))}
              </div>
            ),
        )}
        {run.approval && (
          <p className="muted">
            Plan decision ·{" "}
            {run.approval.decision ??
              (run.status === "awaiting_approval"
                ? "Review tasks and permitted sources before approving."
                : "No decision")}{" "}
            · Requested {date(run.approval.requested_at)}
          </p>
        )}
        <Controls run={run} refresh={refresh} />
      </section>
      <Research run={run} />
      <Timeline events={events} connection={connection} reconnect={reconnect} />
      <section className="card">
        <h2>Agent execution</h2>
        {!run.steps.length && (
          <p className="muted">Waiting for the worker to start.</p>
        )}
        {run.steps.map((s) => (
          <div className="step" key={s.ordinal}>
            <strong className="capitalize">
              {s.ordinal + 1}. {s.agent}
            </strong>
            <div>
              {run.attempts
                .filter((a) => a.ordinal === s.ordinal)
                .map((a) => (
                  <p key={a.number}>
                    Attempt {a.number} · {a.status}{" "}
                    {a.error_code && label(a.error_code)}
                    <br />
                    <small>
                      {date(a.started_at)}
                      {a.finished_at && " → " + date(a.finished_at)}
                    </small>
                  </p>
                ))}
            </div>
          </div>
        ))}
      </section>
      <Usage run={run} />
      {terminal(run.status) && run.sources.length < 5 && <Expand run={run} />}
    </div>
  );
}
