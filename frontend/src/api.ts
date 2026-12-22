import { useEffect, useState } from "react";
export type Model = { model: string; provider: string; external: boolean };
export type Status =
  | "queued"
  | "running"
  | "awaiting_approval"
  | "paused"
  | "completed"
  | "failed"
  | "cancelled";
export type Summary = {
  id: string;
  objective: string;
  model: string;
  created_at: number;
  status: Status;
};
export type Page = {
  items: (Summary & { updated_at: number })[];
  has_more: boolean;
};
export const terminal = (s: Status) =>
  ["completed", "failed", "cancelled"].includes(s);
export const date = (s: number) => new Date(s * 1000).toLocaleString();
export const label = (s: string) => s.replaceAll("_", " ");
export const go = (id: string) => {
  location.hash = "/runs/" + id;
};
export function message(e: unknown) {
  return e instanceof ApiError
    ? e.message
    : "Connection failed. Check the local services and try again.";
}
class ApiError extends Error {}
export async function request(
  path: string,
  body?: object,
  signal?: AbortSignal,
) {
  const timeout = AbortSignal.timeout(15000);
  const response = await fetch("/api/v1" + path, {
    cache: "no-store",
    signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
    ...(body && {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  });
  if (!response.ok)
    throw new ApiError(
      (
        {
          404: "Run not found in this workspace.",
          409: "This action is no longer available. Check the latest run status.",
          422: "Check the model, objective and source URLs. Use canonical public URLs or supported fixtures.",
        } as Record<number, string>
      )[response.status] ?? "Request failed. Check the service and try again.",
    );
  return response;
}
export async function create(path: string, body: object) {
  const res = await request(path, body);
  if (res.status !== 202)
    throw new ApiError(
      "Unexpected response. Check run history before submitting again.",
    );
  const data: { id: string } = await res.json();
  go(data.id);
}
export function useData<T>(path: string) {
  const [data, set] = useState<T>();
  const [error, fail] = useState("");
  const [revision, bump] = useState(0);
  useEffect(() => {
    const c = new AbortController();
    fail("");
    set(undefined);
    request(path, undefined, c.signal)
      .then((r) => r.json())
      .then((value) => {
        if (!c.signal.aborted) set(value);
      })
      .catch((e) => {
        if (!c.signal.aborted) fail(message(e));
      });
    return () => c.abort();
  }, [path, revision]);
  return { data, error, retry: () => bump((n) => n + 1) };
}
