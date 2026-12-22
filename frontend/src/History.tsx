import { ArrowRight, History as Clock, Plus } from "lucide-react";
import { date, useData, type Page } from "./api";
import { Badge, Loading, Problem } from "./ui";
export function History({ page }: { page: number }) {
  const result = useData<Page>("/runs?page=" + page + "&size=10");
  const data = result.data;
  return (
    <>
      <div className="actions justify-between">
        <h1>Run history</h1>
        <a className="button primary" href="#/new">
          <Plus />
          New workflow
        </a>
      </div>
      <p className="subtitle">Research workflows saved in this workspace.</p>
      {result.error ? (
        <Problem {...result} />
      ) : !data ? (
        <Loading />
      ) : !data.items.length ? (
        <div className="card text-center">
          <Clock className="mx-auto mb-3" />
          <h2>{page === 1 ? "No workflows yet" : "No runs on this page"}</h2>
          <p className="muted">
            Start a workflow to track its progress and revisit its report.
          </p>
        </div>
      ) : (
        <div className="card rows">
          {data.items.map((run) => (
            <a className="historyRow" key={run.id} href={"#/runs/" + run.id}>
              <div>
                <strong>{run.objective}</strong>
                <p>{run.model}</p>
              </div>
              <Badge status={run.status} />
              <div className="dates">
                Created {date(run.created_at)}
                <br />
                Updated {date(run.updated_at)}
              </div>
              <ArrowRight />
            </a>
          ))}
        </div>
      )}
      <div className="actions mt-5">
        <span className="muted mr-auto">Page {page}</span>
        {page > 1 && (
          <a className="button" href={"#/history/" + (page - 1)}>
            Previous
          </a>
        )}
        {data?.has_more && (
          <a className="button" href={"#/history/" + (page + 1)}>
            Next
          </a>
        )}
      </div>
    </>
  );
}
