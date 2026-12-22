import assert from "node:assert/strict";

// Vite runs in this process. Listening alone doesn't mean the first transform is ready.
export async function waitForVite(server, timeoutMs = 45000) {
  const controller = new AbortController();
  const { signal } = controller;
  let stage = "binding the development server";
  const closed = () =>
    controller.abort(new Error(`Vite closed prematurely while ${stage}`));
  const failed = (error) => controller.abort(error);
  const timer = setTimeout(() => {
    controller.abort(
      new Error(
        `Vite startup timed out after ${timeoutMs} ms while ${stage}. Check Vite dependency optimization and transform errors.`,
      ),
    );
  }, timeoutMs);
  const interrupted = new Promise((_, reject) => {
    signal.addEventListener("abort", () => reject(signal.reason), {
      once: true,
    });
  });
  server.httpServer.once("close", closed);
  server.httpServer.once("error", failed);
  async function start() {
    await server.listen();
    signal.throwIfAborted();
    const web = server.resolvedUrls.local[0];
    for (const path of ["", "src/main.tsx"]) {
      stage = `loading ${web}${path}`;
      const response = await fetch(web + path, { signal, redirect: "error" });
      assert.ok(response.ok, `Vite HTTP ${response.status} while ${stage}`);
      const body = await response.text();
      if (!path) assert.match(body, /AgentFlow AI/);
      else {
        assert.match(response.headers.get("content-type") ?? "", /javascript/);
        assert.ok(body.trim(), "Vite returned an empty entry module");
      }
    }
    return web;
  }
  try {
    return await Promise.race([start(), interrupted]);
  } finally {
    clearTimeout(timer);
    server.httpServer.off("close", closed);
    server.httpServer.off("error", failed);
    controller.abort();
  }
}
