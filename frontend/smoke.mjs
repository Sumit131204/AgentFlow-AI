import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { setTimeout as delay } from "node:timers/promises";
import { createServer } from "vite";

function compose(...args) {
  execFileSync("docker", ["compose", ...args], {
    stdio: "inherit",
    timeout: 120000,
  });
}
const api = "http://127.0.0.1:8000";
async function request(path, body) {
  const res = await fetch(api + path, {
    // The API process is replaced between reads.
    headers: { Connection: "close", "Content-Type": "application/json" },
    signal: AbortSignal.timeout(8000),
    ...(body && {
      method: "POST",
      body: JSON.stringify(body),
    }),
  });
  assert.ok(res.ok, `${path}: ${res.status}`);
  return res.json();
}
async function waitFor(path, status) {
  for (let attempt = 0; attempt < 60; attempt++) {
    const run = await request(path);
    if (run.status === status) return run;
    assert.notEqual(run.status, "failed");
    await delay(500);
  }
  assert.fail("Timed out waiting for " + status);
}
const server = await createServer();
try {
  await server.listen();
  const web = server.resolvedUrls.local[0];
  const get = (path) =>
    fetch(web + path, { signal: AbortSignal.timeout(8000) });
  assert.match(await (await get("")).text(), /AgentFlow AI/);
  assert.ok((await get("src/main.tsx")).ok);
  assert.equal((await request("/health")).status, "ok");
  assert.deepEqual(await (await get("health/ready")).json(), {
    status: "ok",
    database: "ok",
  });
  console.log("Vite, proxy, API and database ready");
  const { id } = await request("/api/v1/runs", {
    objective: "Foundation persistence smoke test",
  });
  const path = "/api/v1/runs/" + id;
  const before = await waitFor(path, "awaiting_approval");
  compose("stop", "beat", "worker", "api");
  compose("restart", "db");
  compose("up", "-d", "--wait", "--wait-timeout", "90");
  assert.equal((await request(path)).approval.id, before.approval.id);
  await request(path + "/approvals/" + before.approval.id + "/decision", {
    decision: "approve",
  });
  assert.ok((await waitFor(path, "completed")).report);
  compose(
    "exec",
    "-T",
    "worker",
    "python",
    "-m",
    "app.cli",
    "rebuild-memory",
    id,
  );
  console.log("Restart, mock worker and ChromaDB checks passed");
} finally {
  await server.close();
}
