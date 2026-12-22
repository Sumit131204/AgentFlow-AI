import type { Run, Totals } from "./contracts";
function cost(value: number | string | null | undefined) {
  return value == null
    ? "Unknown"
    : "$" + (Number(value) === 0 ? "0.00" : String(value));
}
function counts(input: number | null, output: number | null) {
  return (
    <>
      <td>{input ?? "Unknown"}</td>
      <td>{output ?? "Unknown"}</td>
      <td>{input == null || output == null ? "Unknown" : input + output}</td>
    </>
  );
}
function Aggregate({ name, data }: { name: string; data: Totals }) {
  const unknown = data.unknown_usage_calls > 0;
  return (
    <tr>
      <th>{name}</th>
      <td>{data.calls}</td>
      {counts(
        unknown ? null : data.known_input_tokens,
        unknown ? null : data.known_output_tokens,
      )}
      <td>
        {cost(data.estimated_cost_usd)}
        {data.missing_rate_calls > 0 && (
          <p>Missing pricing · {data.missing_rate_calls}</p>
        )}
      </td>
    </tr>
  );
}
const headings = (
  <>
    <th>Input</th>
    <th>Output</th>
    <th>Total</th>
    <th>Est. USD</th>
  </>
);
export function Usage({ run }: { run: Run }) {
  return (
    <section className="card">
      <h2>Usage & cost</h2>
      <p className="hint">
        Token counts and estimated API costs. Estimates are not billing totals.
      </p>
      <div className="scroll" tabIndex={0}>
        <table>
          <thead>
            <tr>
              <th>Agent</th>
              <th>Calls</th>
              {headings}
            </tr>
          </thead>
          <tbody>
            <Aggregate name="Entire run" data={run.usage} />
            {Object.entries(run.usage.by_agent).map(([name, data]) => (
              <Aggregate key={name} name={name} data={data} />
            ))}
          </tbody>
        </table>
      </div>
      <details>
        <summary>Model invocations ({run.usage.calls})</summary>
        <div className="scroll" tabIndex={0}>
          <table>
            <thead>
              <tr>
                <th>Agent / model</th>
                <th>Outcome / usage</th>
                {headings}
                <th>Rate per 1M · in / out</th>
              </tr>
            </thead>
            <tbody>
              {run.attempts
                .filter((a) => a.model)
                .map((a) => (
                  <tr key={a.ordinal + "-" + a.number}>
                    <td>
                      {a.agent} · #{a.number}
                      <br />
                      {a.model}
                    </td>
                    <td>
                      {a.status}
                      <br />
                      {a.usage_source}
                    </td>
                    {counts(a.input_tokens, a.output_tokens)}
                    <td>{cost(a.estimated_cost_usd)}</td>
                    <td>
                      {a.rate ? (
                        <>
                          {a.rate.effective_date}
                          <br />${a.rate.input_usd_per_million} / $
                          {a.rate.output_usd_per_million}
                        </>
                      ) : a.provider === "mock" ? (
                        "Local fixture"
                      ) : (
                        "Missing pricing"
                      )}
                    </td>
                  </tr>
                ))}
            </tbody>
          </table>
        </div>
      </details>
    </section>
  );
}
