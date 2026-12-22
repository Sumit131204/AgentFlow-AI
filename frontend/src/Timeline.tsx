import { Radio } from "lucide-react";
import { date, label } from "./api";
import type { RunEvent } from "./contracts";
export function Timeline({
  events,
  connection,
  reconnect,
}: {
  events: RunEvent[];
  connection: string;
  reconnect: () => void;
}) {
  return (
    <section className="card">
      <div className="actions justify-between">
        <h2>Event timeline</h2>
        <span
          role="status"
          className={
            "actions " +
            (connection === "Live" || connection === "Synced"
              ? "ready"
              : "warning")
          }
        >
          <Radio />
          {connection}
        </span>
        {connection === "Disconnected" && (
          <button onClick={reconnect}>Reconnect</button>
        )}
      </div>
      {!events.length ? (
        <p className="muted mt-3">No recorded events yet.</p>
      ) : (
        <ol className="timeline" tabIndex={0} aria-label="Workflow events">
          {events
            .slice()
            .reverse()
            .map((e) => (
              <li key={e.sequence} data-sequence={e.sequence}>
                <span className="muted">#{e.sequence}</span>
                <div>
                  <strong className="capitalize">
                    {e.agent && e.agent + " · "}
                    {label(e.kind)}
                  </strong>{" "}
                  {e.outcome || e.decision} {e.code && label(e.code)}
                  {e.attempt && " · Attempt " + e.attempt}
                </div>
                <small>{date(e.timestamp)}</small>
              </li>
            ))}
        </ol>
      )}
    </section>
  );
}
