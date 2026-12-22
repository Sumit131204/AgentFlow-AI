import { useCallback, useEffect, useRef, useState } from "react";
import { message, request, terminal } from "./api";
import type { Run, RunEvent } from "./contracts";

// The API emits one JSON data line per numbered event and a heartbeat every second.
async function stream(
  id: string,
  after: number,
  signal: AbortSignal,
  accept: (event: RunEvent) => void,
  connected: () => void,
) {
  const c = new AbortController();
  let timer = setTimeout(() => c.abort(), 15000);
  try {
    const res = await fetch("/api/v1/runs/" + id + "/events?after=" + after, {
      signal: AbortSignal.any([signal, c.signal]),
      cache: "no-store",
      headers: { Accept: "text/event-stream" },
    });
    if (
      !res.ok ||
      !res.body ||
      !res.headers.get("content-type")?.startsWith("text/event-stream")
    )
      throw Error();
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    connected();
    while (!signal.aborted) {
      const { done, value } = await reader.read();
      if (done) return;
      clearTimeout(timer);
      timer = setTimeout(() => c.abort(), 15000);
      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split("\n");
      buffer = lines.pop()!;
      for (const line of lines)
        if (line.startsWith("data:")) accept(JSON.parse(line.slice(5)));
    }
  } finally {
    clearTimeout(timer);
    c.abort();
  }
}

export function useRun(id: string) {
  const [run, set] = useState<Run>();
  const [error, fail] = useState("");
  const [events, add] = useState<RunEvent[]>([]);
  const [connection, status] = useState("Connecting");
  const [revision, bump] = useState(0);
  const latest = useRef<AbortController | null>(null);
  const cursor = useRef(0);
  const mounted = useRef(false);
  const refresh = useCallback(async () => {
    if (!mounted.current) return;
    latest.current?.abort();
    const c = new AbortController();
    latest.current = c;
    try {
      const response = await request("/runs/" + id, undefined, c.signal);
      const data: Run = await response.json();
      if (!c.signal.aborted) {
        set((old) =>
          old && old.event_sequence > data.event_sequence ? old : data,
        );
        fail("");
        return data;
      }
    } catch (e) {
      if (!c.signal.aborted) fail(message(e));
    }
  }, [id]);
  useEffect(() => {
    mounted.current = true;
    const lifetime = new AbortController();
    const { signal } = lifetime;
    let retry: ReturnType<typeof setTimeout> | undefined;
    let debounce: ReturnType<typeof setTimeout> | undefined;
    let failures = 0;
    function scheduleRefresh() {
      clearTimeout(debounce);
      debounce = setTimeout(() => void refresh(), 100);
    }
    function receive(event: RunEvent) {
      if (signal.aborted || event.sequence <= cursor.current) return;
      if (event.sequence !== cursor.current + 1) throw Error("Sequence gap");
      cursor.current = event.sequence;
      add((old) => [...old, event]);
      scheduleRefresh();
    }
    async function connect() {
      status(failures ? "Reconnecting" : "Connecting");
      try {
        await stream(id, cursor.current, signal, receive, () => {
          if (signal.aborted) return;
          status("Live");
          // A recovered stream may send only heartbeats. Coalesce with any replay.
          if (failures > 0) scheduleRefresh();
        });
      } catch {
        /* Transport errors and sequence gaps both require a durable replay. */
      }
      if (signal.aborted) return;
      clearTimeout(debounce);
      const snapshot = await refresh();
      if (signal.aborted) return;
      if (
        snapshot &&
        terminal(snapshot.status) &&
        snapshot.event_sequence === cursor.current
      ) {
        status("Synced");
        return;
      }
      if (failures >= 5) {
        status("Disconnected");
        return;
      }
      status("Reconnecting");
      retry = setTimeout(connect, 500 * 2 ** failures++);
    }
    void refresh().then((initial) => {
      if (signal.aborted) return;
      if (!initial) {
        status("Disconnected");
        return;
      }
      if (
        !initial.background ||
        (terminal(initial.status) && initial.event_sequence === cursor.current)
      )
        status("Synced");
      else void connect();
    });
    return () => {
      mounted.current = false;
      lifetime.abort();
      latest.current?.abort();
      clearTimeout(retry);
      clearTimeout(debounce);
    };
  }, [id, revision, refresh]);
  return {
    run,
    refresh,
    error,
    events,
    connection,
    reconnect: () => bump((n) => n + 1),
  };
}
