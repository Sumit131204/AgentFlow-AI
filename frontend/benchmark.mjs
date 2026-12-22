// Run only against the disposable acceptance project. Leave one active run at a time.
import assert from "node:assert/strict";
import { setTimeout as delay } from "node:timers/promises";

assert.match(process.env.COMPOSE_PROJECT_NAME ?? "", /^af6[a-z0-9-]+test$/);
const create = [],
  progress = [];
async function request(path, body, samples) {
  const start = performance.now();
  const response = await fetch("http://127.0.0.1:8000/api/v1/runs" + path, {
    signal: AbortSignal.timeout(8000),
    ...(body && {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  });
  assert.ok(response.ok, String(response.status));
  const value = await response.json();
  samples?.push(performance.now() - start);
  return value;
}
for (let i = 0; i <= 20; i++) {
  const { id } = await request(
    "",
    {
      objective: "Measure fixture research",
      sources: ["fixture://solar"],
    },
    i ? create : undefined,
  );
  const path = "/" + id;
  let run;
  for (let j = 0; j < 200; j++) {
    run = await request(path, undefined, i ? progress : undefined);
    if (run.status === "awaiting_approval") break;
    await delay(50);
  }
  assert.equal(run.status, "awaiting_approval");
  await request(path + "/approvals/" + run.approval.id + "/decision", {
    decision: "approve",
  });
  for (let j = 0; j < 200; j++) {
    run = await request(path, undefined, i ? progress : undefined);
    if (run.status === "completed") break;
    await delay(50);
  }
  assert.equal(run.status, "completed");
  assert.ok(run.evidence.length && run.sources_metadata.length && run.report);
}
for (const samples of [create, progress]) {
  samples.sort((a, b) => a - b);
  console.log(
    samples === create ? "create" : "progress",
    samples.length,
    "p95 ms",
    samples[Math.ceil(samples.length * 0.95) - 1],
    "max ms",
    samples.at(-1),
  );
}
