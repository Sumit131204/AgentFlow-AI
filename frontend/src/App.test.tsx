import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, vi, afterEach } from "vitest";
import { App } from "./App";
afterEach(() => vi.unstubAllGlobals());
it("reports unavailability and retries the readiness check", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const request = vi
    .fn()
    .mockRejectedValueOnce(new Error("offline"))
    .mockResolvedValueOnce(
      Response.json({ status: "ok", database: "ok" }, { status: 503 }),
    )
    .mockResolvedValueOnce(Response.json({ status: "ok", database: "ok" }));
  vi.stubGlobal("fetch", request);
  const container = document.createElement("div");
  const root = createRoot(container);
  await act(async () => root.render(<App />));
  expect(request.mock.calls[0][0]).toBe("/health/ready");
  for (let i = 0; i < 2; i++) {
    expect(container.textContent).toContain("Unable to confirm");
    await act(async () => container.querySelector("button")!.click());
  }
  expect(container.textContent).toContain("API and database connected");
  act(() => root.unmount());
});
