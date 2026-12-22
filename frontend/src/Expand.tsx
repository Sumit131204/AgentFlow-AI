import { useState } from "react";
import { create, message } from "./api";
import type { Run } from "./contracts";
import { Sources, validUrls } from "./NewRun";
import { Problem } from "./ui";
export function Expand({ run }: { run: Run }) {
  const [values, set] = useState([""]);
  const [error, fail] = useState("");
  const [busy, lock] = useState(false);
  async function expand() {
    const sources = [
      ...new Set(values.filter((v) => v && !run.sources.includes(v))),
    ];
    if (
      !sources.length ||
      !validUrls(sources) ||
      sources.length + run.sources.length > 5
    )
      return fail("Add new valid URLs, up to five sources in total.");
    lock(true);
    try {
      await create("/runs/" + run.id + "/expand", { sources });
    } catch (e) {
      fail(message(e));
      lock(false);
    }
  }
  return (
    <details className="card">
      <summary>Expand research scope</summary>
      <div className="stack mt-4">
        <p>
          Add up to {5 - run.sources.length} new URLs to the existing scope.
          This creates a separate run requiring a new approval.{" "}
          {!run.model.startsWith("mock/") &&
            "Your context and evidence will be sent to " +
              run.model +
              ". Charges may apply."}
        </p>
        <Sources values={values} onChange={set} />
        {error && <Problem error={error} />}
        <button disabled={busy} onClick={expand}>
          Request expanded plan
        </button>
      </div>
    </details>
  );
}
