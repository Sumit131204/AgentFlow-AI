// @vitest-environment node
import { EventEmitter } from "node:events";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { waitForVite } from "./vite-readiness.mjs";

const web = "http://127.0.0.1:5173/";
let server, entry;

beforeEach(() => {
  vi.useFakeTimers();
  server = {
    httpServer: new EventEmitter(),
    listen: vi.fn().mockResolvedValue(undefined),
    resolvedUrls: { local: [web] },
  };
  entry = Promise.withResolvers();
  vi.stubGlobal(
    "fetch",
    vi
      .fn()
      .mockResolvedValueOnce(new Response("AgentFlow AI"))
      .mockReturnValue(entry.promise),
  );
});

afterEach(() => {
  expect(server.httpServer.eventNames()).toEqual([]);
  expect(vi.getTimerCount()).toBe(0);
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

it("waits for a cold transform beyond the normal eight-second request budget", async () => {
  const ready = waitForVite(server);
  await vi.advanceTimersByTimeAsync(9000);
  expect(fetch).toHaveBeenCalledTimes(2);
  expect(fetch.mock.calls[1][1].signal.aborted).toBe(false);
  entry.resolve(
    new Response("export {}", {
      headers: { "Content-Type": "text/javascript" },
    }),
  );
  await expect(ready).resolves.toBe(web);
});

it("surfaces listener failures immediately", async () => {
  server.listen.mockRejectedValue(new Error("port occupied"));
  await expect(waitForVite(server)).rejects.toThrow("port occupied");
  expect(fetch).not.toHaveBeenCalled();
});

it("rejects premature shutdown and cancels the pending transform request", async () => {
  const ready = waitForVite(server);
  await vi.advanceTimersByTimeAsync(1);
  server.httpServer.emit("close");
  await expect(ready).rejects.toThrow(/closed prematurely.*main.tsx/);
  expect(fetch.mock.calls[1][1].signal.aborted).toBe(true);
});

it("bounds startup and identifies the stalled resource", async () => {
  const result = expect(waitForVite(server, 100)).rejects.toThrow(
    /100 ms.*main.tsx/,
  );
  await vi.advanceTimersByTimeAsync(100);
  await result;
  expect(fetch.mock.calls[1][1].signal.aborted).toBe(true);
});

it("fails on transform errors without retrying", async () => {
  entry.resolve(new Response("error", { status: 500 }));
  await expect(waitForVite(server)).rejects.toThrow(/500.*main.tsx/);
  expect(fetch).toHaveBeenCalledTimes(2);
});
