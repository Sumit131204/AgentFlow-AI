import { useState, type FormEvent } from "react";
import {
  ArrowRight,
  Workflow,
  ClipboardList,
  Search,
  ChartNoAxesColumn,
  PenLine,
  ShieldCheck,
  Link2,
  Cpu,
  Plus,
  X,
  FileText,
} from "lucide-react";
import { create, message, useData, type Model } from "./api";
import { Loading, Problem } from "./ui";

const stages = [
  [Workflow, "Supervisor", "Routes work between agents"],
  [ClipboardList, "Planner", "Proposes a plan for your approval"],
  [Search, "Research", "Collects evidence from allowed sources"],
  [ChartNoAxesColumn, "Analysis", "Connects findings to evidence"],
  [PenLine, "Writer", "Drafts the cited Markdown report"],
  [ShieldCheck, "Reviewer", "Checks quality and citations"],
] as const;
export function Sources({
  values,
  onChange,
}: {
  values: string[];
  onChange: (urls: string[]) => void;
}) {
  return (
    <fieldset>
      <legend>
        <Link2 />
        Permitted sources <small>{values.filter(Boolean).length} / 5</small>
      </legend>
      {values.map((url, i) => (
        <div key={i} className="flex gap-2 mb-2">
          <input
            type="url"
            aria-label={"Source URL " + (i + 1)}
            maxLength={2048}
            placeholder="https://example.com/research"
            value={url}
            onChange={(e) =>
              onChange(values.map((v, j) => (i === j ? e.target.value : v)))
            }
          />
          <button
            type="button"
            className="icon"
            aria-label={"Remove source " + (i + 1)}
            onClick={() => onChange(values.filter((_, j) => i !== j))}
          >
            <X />
          </button>
        </div>
      ))}
      {values.length < 5 && (
        <button type="button" onClick={() => onChange([...values, ""])}>
          <Plus />
          Add source
        </button>
      )}
      <p className="hint">
        Leave empty for local fixtures. Only approved URLs may be retrieved.
      </p>
    </fieldset>
  );
}
export function validUrls(urls: string[]) {
  return urls.every((url) => {
    try {
      const u = new URL(url);
      return (
        ["fixture://solar", "fixture://wind", "fixture://hostile"].includes(
          url,
        ) ||
        (["http:", "https:"].includes(u.protocol) &&
          !u.username &&
          !u.password &&
          !u.hash &&
          !u.port &&
          !/[\\#\s]/.test(url))
      );
    } catch {
      return false;
    }
  });
}
export function NewRun() {
  const models = useData<Model[]>("/models");
  const [selection, select] = useState("");
  const [urls, setUrls] = useState<string[]>([]);
  const [objective, setObjective] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, fail] = useState("");
  const model =
    models.data?.find((m) => m.model === (selection || "mock/fixture-v1")) ??
    models.data?.[0];
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!model || busy) return;
    const sources = [...new Set(urls.filter(Boolean))];
    if (!objective.trim()) return fail("Enter a research objective.");
    if (!validUrls(sources))
      return fail(
        "Use HTTP, HTTPS or a supported fixture URL without credentials or fragments.",
      );
    setBusy(true);
    fail("");
    try {
      await create("/runs", {
        objective: objective.trim(),
        model: model.model,
        context: new FormData(e.currentTarget).get("context"),
        sources,
      });
    } catch (err) {
      fail(message(err));
      setBusy(false);
    }
  }
  return (
    <>
      <h1>New workflow</h1>
      <p className="subtitle">
        Define your research objective and choose how your agents will work.
      </p>
      <div className="split">
        <form className="card form" onSubmit={submit}>
          <label>
            <span>
              <FileText />
              Research objective{" "}
              <small>{objective.length.toLocaleString()} / 4,000</small>
            </span>
            <textarea
              required
              maxLength={4000}
              value={objective}
              onChange={(e) => setObjective(e.target.value)}
              rows={4}
              placeholder="What should the agents investigate?"
            />
          </label>
          <label>
            <span>
              Additional context <small>Optional</small>
            </span>
            <textarea
              name="context"
              rows={2}
              maxLength={4000}
              placeholder="Audience, constraints, or specific questions…"
            />
          </label>
          <Sources values={urls} onChange={setUrls} />
          {models.error ? (
            <Problem {...models} />
          ) : !models.data ? (
            <Loading />
          ) : !model ? (
            <p>No models available. Check server configuration.</p>
          ) : (
            <div>
              <label>
                <span>
                  <Cpu />
                  Model <small className="ready">Available</small>
                </span>
                <select
                  value={model.model}
                  onChange={(e) => select(e.target.value)}
                >
                  {models.data.map((m) => (
                    <option key={m.model} value={m.model}>
                      {m.model}
                    </option>
                  ))}
                </select>
              </label>
              <p className={model.external ? "warning" : "hint"}>
                {model.external
                  ? "Your objective, context and evidence will be sent to " +
                    model.provider +
                    ". Provider charges may apply."
                  : "Deterministic mock provider · No API key or model charges"}
              </p>
            </div>
          )}
          {error && <Problem error={error} />}
          <footer>
            <span>Plan approval required</span>
            <button className="primary" disabled={!model || busy}>
              {busy ? "Creating…" : "Create workflow"}
              <ArrowRight />
            </button>
          </footer>
        </form>
        <section className="card path">
          <h2>Workflow sequence</h2>
          {stages.map(([Icon, name, desc]) => (
            <div className="stageRow" key={name}>
              <span>
                <Icon />
              </span>
              <div>
                <strong>{name}</strong>
                <p>{desc}</p>
              </div>
            </div>
          ))}
          <div className="note">
            <ShieldCheck />
            You review the plan before research starts.
          </div>
        </section>
      </div>
    </>
  );
}
