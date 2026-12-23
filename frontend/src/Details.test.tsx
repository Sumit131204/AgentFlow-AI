import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { Controls, Details } from "./Details";
import { History } from "./History";
import type { Run } from "./contracts";
const refresh = vi.fn().mockResolvedValue(undefined);
export const run = {
  id: "abc",
  background: true,
  model: "mock/fixture-v1",
  status: "queued",
  control: null,
} as Run;
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});
it("shows history loading, empty and error states", async () => {
  vi.stubGlobal(
    "fetch",
    vi
      .fn()
      .mockResolvedValueOnce(Response.json({ items: [], has_more: false }))
      .mockRejectedValueOnce(Error()),
  );
  const view = render(<History page={1} />);
  expect(screen.getByRole("status")).toBeTruthy();
  await screen.findByText("No workflows yet");
  view.rerender(<History key="next" page={2} />);
  await screen.findByRole("alert");
});
it("distinguishes the selected run status from multiple completed history rows", async () => {
  const selected = {
    ...run,
    id: "selected",
    objective: "Solar research",
    created_at: 1,
    updated_at: 2,
    status: "completed" as const,
  };
  const completed: Run = {
    ...selected,
    background: false,
    context: "",
    sources: [],
    sources_metadata: [],
    evidence: [],
    steps: [],
    attempts: [],
    usage: {
      calls: 0,
      known_input_tokens: 0,
      known_output_tokens: 0,
      unknown_usage_calls: 0,
      missing_rate_calls: 0,
      estimated_cost_usd: 0,
      by_agent: {},
    },
    event_sequence: 0,
    approval: null,
    failure_code: null,
  };
  vi.stubGlobal(
    "fetch",
    vi
      .fn()
      .mockResolvedValueOnce(
        Response.json({
          items: [
            selected,
            { ...selected, id: "smoke", objective: "Persistence smoke" },
          ],
          has_more: false,
        }),
      )
      .mockResolvedValueOnce(Response.json(completed))
      .mockResolvedValueOnce(
        Response.json({
          report: "# Report",
          review: { passed: true, issues: [] },
          evidence: [],
          sources_metadata: [],
          citations: [],
        }),
      ),
  );
  const view = render(<History page={1} />);
  expect(await screen.findAllByText("completed", { exact: true })).toHaveLength(
    2,
  );
  expect(screen.getByRole("link", { name: /Solar research/ })).toBeTruthy();
  expect(screen.getByRole("link", { name: /Persistence smoke/ })).toBeTruthy();
  expect(screen.queryByTestId("run-details-status")).toBeNull();

  view.rerender(<Details id={selected.id} />);
  await screen.findByRole("heading", { name: selected.objective });
  const detailStatus = await screen.findByTestId("run-details-status");
  expect(detailStatus.querySelector(".badge.completed")?.textContent).toBe(
    "completed",
  );
  await screen.findByRole("button", { name: "Download Markdown" });
});
it("limits controls to authoritative transitions and refreshes after requests", async () => {
  const fetch = vi.fn().mockResolvedValue(Response.json({}));
  vi.stubGlobal("fetch", fetch);
  const controls = (props: Partial<Run>) => (
    <Controls run={{ ...run, ...props }} refresh={refresh} />
  );
  const view = render(controls({}));
  fireEvent.click(screen.getByText("Pause"));
  await waitFor(() => expect(refresh).toHaveBeenCalled());
  expect(fetch.mock.calls[0][0]).toBe("/api/v1/runs/abc/pause");
  view.rerender(controls({ status: "running", control: "pause" }));
  expect(screen.queryByText("Resume")).toBeNull();
  expect(screen.getByText(/pause requested/)).toBeTruthy();
  expect(screen.getByText("Cancel run")).toBeTruthy();
  view.rerender(controls({ status: "running", control: "cancel" }));
  expect(screen.queryByText("Cancel run")).toBeNull();
  view.rerender(controls({ status: "paused" }));
  fireEvent.click(screen.getByText("Resume"));
  await waitFor(() => expect(refresh).toHaveBeenCalledTimes(2));
  for (const status of ["failed", "cancelled", "completed"] as const) {
    view.rerender(controls({ status }));
    expect(screen.queryByText("Cancel run")).toBeNull();
    expect(screen.queryByText("Resume")).toBeNull();
    expect(screen.queryByText("Pause")).toBeNull();
  }
});
it.each(["approve", "reject"])(
  "sends one %s decision and reconciles stale state",
  async (decision) => {
    const fetch = vi
      .fn()
      .mockResolvedValue(
        Response.json({}, { status: decision === "reject" ? 409 : 200 }),
      );
    vi.stubGlobal("fetch", fetch);
    HTMLDialogElement.prototype.showModal = function (this: HTMLDialogElement) {
      this.open = true;
    };
    HTMLDialogElement.prototype.close = function (this: HTMLDialogElement) {
      this.open = false;
    };
    render(
      <Controls
        run={{
          ...run,
          status: "awaiting_approval",
          approval: {
            id: "approval",
            requested_at: 1,
            decision: null,
            plan_ordinal: 1,
          },
        }}
        refresh={refresh}
      />,
    );
    expect(screen.queryByText("Resume")).toBeNull();
    const button = screen.getByText(
      decision === "approve" ? "Approve plan" : "Reject plan",
    );
    fireEvent.click(button);
    if (decision === "reject")
      fireEvent.click(screen.getByText("Confirm reject"));
    fireEvent.click(button);
    await waitFor(() => expect(refresh).toHaveBeenCalledTimes(1));
    expect(fetch.mock.calls[0][0]).toBe(
      "/api/v1/runs/abc/approvals/approval/decision",
    );
    expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual({ decision });
    if (decision === "reject") expect(screen.getByRole("alert")).toBeTruthy();
    vi.restoreAllMocks();
  },
);
