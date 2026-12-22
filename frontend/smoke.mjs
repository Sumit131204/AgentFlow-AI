import assert from "node:assert/strict";
import { execFileSync, spawnSync } from "node:child_process";
import { setTimeout as delay } from "node:timers/promises";
import { createServer } from "vite";
import { waitForVite } from "./vite-readiness.mjs";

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
  const web = await waitForVite(server);
  assert.equal((await request("/health")).status, "ok");
  const ready = await fetch(web + "health/ready", {
    signal: AbortSignal.timeout(8000),
  });
  assert.deepEqual(await ready.json(), {
    status: "ok",
    database: "ok",
  });
  console.log("Vite, proxy, API and database ready");
  const { id } = await request("/api/v1/runs", {
    objective: "Foundation persistence smoke test",
  });
  const path = "/api/v1/runs/" + id;
  const before = await waitFor(path, "awaiting_approval");
  if (/^af6[a-z0-9-]+test$/.test(process.env.COMPOSE_PROJECT_NAME ?? "")) {
    // An open TCP listener returning a non-200 must fail the installed probe.
    const container = execFileSync(
      "docker",
      ["compose", "ps", "-q", "chroma"],
      {
        encoding: "utf8",
        timeout: 10000,
      },
    ).trim();
    const [mode, shell, flags, probe] = JSON.parse(
      execFileSync(
        "docker",
        ["inspect", "--format", "{{json .Config.Healthcheck.Test}}", container],
        { encoding: "utf8", timeout: 10000 },
      ),
    );
    assert.equal(mode, "CMD");
    assert.ok(probe.includes("/api/v2/heartbeat"));
    const negative = spawnSync(
      "docker",
      [
        "exec",
        container,
        shell,
        flags,
        probe.replace("/api/v2/heartbeat", "/api/v2/not-found"),
      ],
      { timeout: 10000 },
    );
    assert.equal(negative.status, 1);
    compose("down");
  } else {
    compose("stop", "beat", "worker", "api");
    compose("restart", "db");
  }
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
