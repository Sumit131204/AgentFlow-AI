import { useEffect, useState } from "react";
const messages = {
  checking: "Checking connection…",
  ready: "API and database connected",
  offline: "Unable to confirm API and database connection",
};
export function App() {
  const [status, setStatus] = useState<keyof typeof messages>("checking");
  useEffect(() => {
    if (status !== "checking") return;
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 5000);
    let active = true;
    async function check() {
      try {
        const response = await fetch("/health/ready", {
          signal: controller.signal,
          cache: "no-store",
        });
        const data = await response.json();
        if (active)
          setStatus(
            response.ok && data.status === "ok" && data.database === "ok"
              ? "ready"
              : "offline",
          );
      } catch {
        if (active) setStatus("offline");
      } finally {
        clearTimeout(timer);
      }
    }
    void check();
    return () => {
      active = false;
      controller.abort();
      clearTimeout(timer);
    };
  }, [status]);
  return (
    <main className="grid min-h-screen place-items-center bg-slate-950 p-6 text-slate-100">
      <section className="w-full max-w-md rounded-2xl border border-slate-700 bg-slate-900 p-8 shadow-xl">
        <p className="font-mono text-xs tracking-widest text-teal-300">
          LOCAL WORKSPACE
        </p>
        <h1 className="mt-2 text-3xl font-semibold">AgentFlow AI</h1>
        <p
          role="status"
          className="my-6 flex items-center gap-3 text-slate-200"
        >
          <span
            className={`size-2.5 shrink-0 rounded-full ${status === "ready" ? "bg-teal-300" : status === "offline" ? "bg-amber-400" : "bg-slate-400"}`}
          />
          {messages[status]}
        </p>
        <button
          className="cursor-pointer rounded-lg bg-teal-300 px-4 py-2 font-medium text-slate-950 hover:bg-teal-200 disabled:opacity-50"
          disabled={status === "checking"}
          onClick={() => setStatus("checking")}
        >
          Check again
        </button>
      </section>
    </main>
  );
}
