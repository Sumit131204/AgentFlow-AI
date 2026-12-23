// Run only against a disposable stack. Exercises real API and worker interruptions.
import assert from "node:assert/strict";
import { execFileSync, execFile } from "node:child_process";
import { promisify } from "node:util";
import { readFile, mkdir } from "node:fs/promises";
import { chromium } from "playwright";
import { createServer } from "vite";
assert.match(process.env.COMPOSE_PROJECT_NAME ?? "", /^af6[a-z0-9-]+test$/);
const dir = "../.cache/phase6";
await mkdir(dir, { recursive: true });
const compose = (...args) =>
  execFileSync("docker", ["compose", ...args], {
    timeout: 90000,
    stdio: "inherit",
  });
const server = await createServer();
let browser,
  stopped = false;
try {
  await server.listen();
  browser = await chromium.launch({ channel: "chrome", headless: true });
  const page = await browser.newPage({
    viewport: { width: 1440, height: 980 },
    acceptDownloads: true,
  });
  page.setDefaultTimeout(30000);
  const errors = [],
    streams = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("request", (req) => {
    if (req.url().includes("/events?")) streams.push(req.url());
  });
  const button = (name) => page.getByRole("button", { name, exact: true });
  const click = async (name) => button(name).click();
  const shot = (name) =>
    page.screenshot({ path: dir + "/" + name + ".png", fullPage: true });
  const detailStatus = page.getByTestId("run-details-status");
  const status = async (s) => detailStatus.locator(".badge." + s).waitFor();
  const submit = async (title, source = false) => {
    await page
      .getByRole("link", { name: "New workflow", exact: true })
      .first()
      .click();
    await page.getByLabel(/Research objective/).fill(title);
    await page.getByRole("combobox").selectOption("mock/fixture-v1");
    if (source) {
      await click("Add source");
      await page.getByLabel("Source URL 1").fill("fixture://solar");
      await shot("submission");
    }
    await click("Create workflow");
    await page.waitForURL(/#\/runs\//);
    return page.url().split("/").at(-1);
  };
  const http = async (path) => {
    const r = await page.request.get(
      server.resolvedUrls.local[0] + "api/v1/runs/" + path,
    );
    assert.equal(r.status(), 200);
    return r.json();
  };
  await page.goto(server.resolvedUrls.local[0]);
  const id = await submit(
    "How do solar panels convert sunlight into electricity?",
    true,
  );
  await status("awaiting_approval");
  await page.locator("[data-sequence]").first().waitFor();
  await page.getByText("Live", { exact: true }).waitFor();
  await shot("approval");
  console.log("Submitted mock task and received plan");
  await Promise.all([
    page.waitForRequest(
      (r) => r.url().includes("events?after=") && !r.url().endsWith("after=0"),
      { timeout: 50000 },
    ),
    promisify(execFile)("docker", ["compose", "restart", "-t", "2", "api"], {
      timeout: 60000,
    }),
  ]);
  assert.ok(streams.some((s) => /after=[1-9]/.test(s)));
  await page.getByText("Live", { exact: true }).waitFor();
  await click("Approve plan");
  await status("completed");
  await page.getByText("Synced", { exact: true }).waitFor();
  const run = await http(id),
    report = await http(id + "/report");
  const seq = await page
    .locator("[data-sequence]")
    .evaluateAll((nodes) => nodes.map((n) => Number(n.dataset.sequence)));
  assert.deepEqual(
    seq,
    Array.from(
      { length: run.event_sequence },
      (_, i) => run.event_sequence - i,
    ),
  );
  console.log(
    "Reconnected after API restart and verified",
    seq.length,
    "unique contiguous events",
  );
  await page.locator("article .cite").first().click();
  assert.ok(
    await page
      .locator(".publication .evidence")
      .innerText()
      .then((text) => text.includes("fixture://solar")),
  );
  const download = page.waitForEvent("download");
  await click("Download Markdown");
  const file = await download;
  assert.equal(file.suggestedFilename(), "agentflow-" + id + ".md");
  assert.deepEqual(await readFile(await file.path()), Buffer.from(run.report));
  assert.equal(report.report, run.report);
  assert.ok(
    report.citations.length &&
      report.citations.every((ref) => run.report.includes("[" + ref + "]")),
  );
  await shot("report");
  console.log("Downloaded matching Markdown and citations", report.citations);
  await page.reload();
  await status("completed");
  await button("Download Markdown").waitFor();
  await page.getByRole("navigation").getByText("Run history").click();
  await page.reload();
  const historyRun = page.locator('a[href="#/runs/' + id + '"]');
  await historyRun.locator(".badge.completed").waitFor();
  const completedRows = await page
    .locator(".historyRow .badge.completed")
    .count();
  assert.equal(await detailStatus.count(), 0);
  // Start the detail-status wait while history is still rendered.
  await Promise.all([status("completed"), historyRun.click()]);
  await page.waitForURL("**/#/runs/" + id);
  await page
    .getByRole("heading", { level: 1, name: run.objective, exact: true })
    .waitFor();
  await button("Download Markdown").waitFor();
  console.log(
    "Refresh and history verified; completed history rows:",
    completedRows,
  );
  await submit("Review the synthetic research plan");
  await status("awaiting_approval");
  await click("Reject plan");
  await click("Confirm reject");
  await status("failed");
  console.log("Approval rejection verified");
  compose("stop", "worker");
  stopped = true;
  const cancelled = await submit("Check workflow controls on a queued task");
  await status("queued");
  await click("Pause");
  await status("paused");
  await click("Resume");
  await status("queued");
  await click("Cancel run");
  await click("Confirm cancel");
  await status("cancelled");
  await click("Retry as new run");
  await click("Confirm retry");
  await status("queued");
  assert.ok(!page.url().endsWith(cancelled));
  await page.getByText("View original run").waitFor();
  await click("Cancel run");
  await click("Confirm cancel");
  await status("cancelled");
  console.log("Pause, resume, cancellation and linked retry verified");
  await page.getByRole("navigation").getByText("Run history").click();
  await page.locator(".historyRow").first().waitFor();
  await shot("history");
  await page.setViewportSize({ width: 390, height: 844 });
  await page.reload();
  await page.locator(".historyRow").first().waitFor();
  assert.ok(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  );
  await shot("mobile");
  assert.deepEqual(errors, []);
  console.log("Browser acceptance passed");
} finally {
  await browser?.close();
  await server.close();
  if (stopped) compose("start", "worker");
}
