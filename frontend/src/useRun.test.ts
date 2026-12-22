import { renderHook, waitFor, act } from "@testing-library/react";
import { expect, it, vi, afterEach } from "vitest";
import { useRun } from "./useRun";
afterEach(() => vi.unstubAllGlobals());
const state = (status: string, event_sequence: number) =>
  Response.json({ status, event_sequence, background: true });
function stream(...seq: number[]) {
  return new Response(
    seq
      .map(
        (n) =>
          "id: " +
          n +
          "\nevent: run_running\ndata: " +
          JSON.stringify({ sequence: n, kind: "run_running" }) +
          "\n\n",
      )
      .join(""),
    { headers: { "content-type": "text/event-stream" } },
  );
}
it("reconciles on disconnect, replays only missing events and stops at terminal state", async () => {
  const fetch = vi
    .fn()
    .mockResolvedValueOnce(state("queued", 0))
    .mockResolvedValueOnce(stream(1))
    .mockResolvedValueOnce(state("running", 2))
    .mockResolvedValueOnce(stream(1, 2, 2, 3))
    .mockResolvedValueOnce(state("completed", 3));
  vi.stubGlobal("fetch", fetch);
  const { result, unmount } = renderHook(() => useRun("id"));
  await waitFor(() => expect(result.current.connection).toBe("Reconnecting"));
  expect(result.current.run?.status).toBe("running");
  await waitFor(() => expect(result.current.connection).toBe("Synced"), {
    timeout: 3000,
  });
  expect(fetch.mock.calls[3][0]).toContain("after=1");
  expect(result.current.events.map((e) => e.sequence)).toEqual([1, 2, 3]);
  expect(result.current.run?.status).toBe("completed");
  expect(fetch).toHaveBeenCalledTimes(5);
  unmount();
});
it("ignores an older response arriving after reconciliation", async () => {
  let resolve!: (v: Response) => void;
  const delayed = new Promise<Response>((r) => (resolve = r));
  vi.stubGlobal(
    "fetch",
    vi
      .fn()
      .mockResolvedValueOnce(state("completed", 0))
      .mockReturnValueOnce(delayed)
      .mockResolvedValueOnce(state("completed", 4)),
  );
  const { result, unmount } = renderHook(() => useRun("id"));
  await waitFor(() => expect(result.current.connection).toBe("Synced"));
  await act(async () => {
    const old = result.current.refresh();
    await result.current.refresh();
    resolve(state("queued", 1));
    await old;
  });
  expect(result.current.run?.event_sequence).toBe(4);
  unmount();
});

it("reconciles a quiet reconnect after a failed snapshot without clearing errors early", async () => {
  let resolve!: (response: Response) => void;
  const recovery = new Promise<Response>((done) => (resolve = done));
  let close!: () => void;
  const idle = new ReadableStream({
    start(controller) {
      close = () => controller.close();
    },
  });
  const fetch = vi
    .fn()
    .mockResolvedValueOnce(state("queued", 1))
    .mockResolvedValueOnce(stream(1))
    .mockRejectedValueOnce(new Error("offline"))
    .mockResolvedValueOnce(
      new Response(idle, { headers: { "content-type": "text/event-stream" } }),
    )
    .mockReturnValueOnce(recovery);
  vi.stubGlobal("fetch", fetch);
  const { result, unmount } = renderHook(() => useRun("id"));
  try {
    await waitFor(() => expect(result.current.connection).toBe("Reconnecting"));
    await waitFor(() => expect(result.current.connection).toBe("Live"), {
      timeout: 2000,
    });
    expect(result.current.error).toBeTruthy();
    expect(fetch.mock.calls[3][0]).toContain("after=1");
    await waitFor(() =>
      expect(fetch.mock.calls[4]?.[0]).toBe("/api/v1/runs/id"),
    );
    expect(result.current.error).toBeTruthy();
    await act(async () => resolve(state("queued", 1)));
    expect(result.current.error).toBe("");
    expect(result.current.run?.status).toBe("queued");
    expect(result.current.events.map((e) => e.sequence)).toEqual([1]);
  } finally {
    unmount();
    close();
  }
});
