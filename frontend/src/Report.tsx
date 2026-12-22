import { useState } from "react";
import { Download, ExternalLink, ShieldCheck } from "lucide-react";
import { date, message, request, useData } from "./api";
import type { Evidence, Report, Run } from "./contracts";
import { Loading, Problem } from "./ui";

function SourceLink({ url }: { url: string }) {
  try {
    const link = new URL(url);
    if (
      ["http:", "https:"].includes(link.protocol) &&
      !link.username &&
      !link.password
    )
      return (
        <a
          href={link.href}
          target="_blank"
          rel="noopener noreferrer"
          referrerPolicy="no-referrer"
        >
          {url} <ExternalLink />
        </a>
      );
  } catch {
    /* Plain text for non-URLs. */
  }
  return <span>{url}</span>;
}
export function EvidenceList({
  items,
  prefix = "ref-",
}: {
  items: Evidence[];
  prefix?: string;
}) {
  return (
    <div className="evidence">
      {items.map((item) => (
        <div id={prefix + item.id} key={item.id} tabIndex={-1}>
          <h3>
            [{item.id}] {item.title}
          </h3>
          <SourceLink url={item.source} />
          <blockquote>{item.excerpt}</blockquote>
        </div>
      ))}
    </div>
  );
}
// The versioned writer emits headings, bullets, escaped text and [E#] citations.
// All other syntax stays inert, including images, inline HTML and arbitrary links.
export function Markdown({ data }: { data: Report }) {
  const text = (s: string) =>
    s.split(/((?<!\\)\[E[1-9]\d{0,3}\])/g).map((part, i) => {
      const id = part.slice(1, -1);
      return i % 2 &&
        data.citations.includes(id) &&
        data.evidence.some((e) => e.id === id) ? (
        <button
          className="cite"
          key={i}
          onClick={() => document.getElementById("ref-" + id)?.focus()}
        >
          {part}
        </button>
      ) : (
        part.replace(/\\([`*_{}[\]<>()#+.!|\-])/g, "$1")
      );
    });
  return (
    <article>
      {data.report.split("\n").map((line, i) => {
        if (line.startsWith("# "))
          return <h2 key={i}>{text(line.slice(2))}</h2>;
        if (line.startsWith("## "))
          return <h3 key={i}>{text(line.slice(3))}</h3>;
        if (line.startsWith("- "))
          return (
            <p className="bullet" key={i}>
              {text(line.slice(2))}
            </p>
          );
        return line && <p key={i}>{text(line)}</p>;
      })}
    </article>
  );
}
export function Publication({ id }: { id: string }) {
  const path = "/runs/" + id + "/report";
  const { data, error, retry } = useData<Report>(path);
  const [busy, set] = useState(false);
  const [problem, fail] = useState("");
  async function download() {
    set(true);
    fail("");
    try {
      const res = await request(path + "/export");
      if (!res.headers.get("content-type")?.startsWith("text/markdown"))
        throw Error();
      const blob = await res.blob();
      if ((await blob.text()) !== data?.report) {
        fail("Download differs from the displayed report. Refresh this page.");
        return;
      }
      const url = URL.createObjectURL(blob);
      try {
        const a = document.createElement("a");
        a.href = url;
        a.download = "agentflow-" + id + ".md";
        a.click();
      } finally {
        setTimeout(() => URL.revokeObjectURL(url), 1000);
      }
    } catch (e) {
      fail(message(e));
    } finally {
      set(false);
    }
  }
  if (error) return <Problem error={error} retry={retry} />;
  if (!data) return <Loading />;
  return (
    <section className="card publication">
      <div className="actions justify-between">
        <span className="actions ready">
          <ShieldCheck />
          {data.review.passed ? "Quality review passed" : "Review failed"}
        </span>
        {data.review.passed && (
          <button className="primary" disabled={busy} onClick={download}>
            <Download />
            Download Markdown
          </button>
        )}
      </div>
      {problem && <Problem error={problem} />}
      <Markdown data={data} />
      <h2>Sources & evidence</h2>
      <EvidenceList items={data.evidence} />
    </section>
  );
}
export function Research({ run }: { run: Run }) {
  const research = run.steps.find((s) => s.agent === "research");
  const reviews = run.steps.filter((s) => s.agent === "reviewer");
  return (
    <>
      {run.status === "completed" && <Publication id={run.id} />}
      {reviews.map(
        (s) =>
          s.output &&
          !s.output.passed && (
            <div className="card" key={s.ordinal}>
              <h3>Review failed · Step {s.ordinal + 1}</h3>
              {s.output.issues.map((issue, i) => (
                <p key={i}>{issue}</p>
              ))}
            </div>
          ),
      )}
      {(run.sources_metadata.length > 0 ||
        (research?.output?.gaps.length ?? 0) > 0) && (
        <details className="card">
          <summary>Research records</summary>
          {run.sources_metadata.map((s) => (
            <p key={s.id}>
              <SourceLink url={s.final_url} /> · {date(s.retrieved_at)}
            </p>
          ))}
          {research?.output?.gaps.map((gap, i) => (
            <p key={i}>{gap}</p>
          ))}
          <EvidenceList
            prefix="record-"
            items={run.evidence.map((e) => ({
              id: e.id,
              title: "Recorded excerpt",
              source:
                run.sources_metadata.find((s) => s.id === e.source_id)
                  ?.final_url ?? e.source_id,
              excerpt: e.excerpt,
            }))}
          />
        </details>
      )}
    </>
  );
}
