import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, vi, afterEach } from "vitest";
import { App } from "./App";
import { render, screen, fireEvent } from "@testing-library/react";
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
  request.mockResolvedValue(Response.json([]));
  vi.stubGlobal("fetch", request);
  const container = document.createElement("div");
  const root = createRoot(container);
  await act(async () => root.render(<App />));
  expect(request.mock.calls[0][0]).toBe("/health/ready");
  for (let i = 0; i < 2; i++) {
    expect(container.textContent).toContain("Unable to confirm");
    await act(async () =>
      container
        .querySelector<HTMLButtonElement>('[aria-label="Check again"]')!
        .click(),
    );
  }
  expect(container.textContent).toContain("API and database connected");
  act(() => root.unmount());
});

it("keeps a draft when the root URL resolves to the New workflow link", async () => {
  vi.stubGlobal("scrollTo", vi.fn());
  vi.stubGlobal(
    "fetch",
    vi
      .fn()
      .mockResolvedValueOnce(Response.json({ status: "ok", database: "ok" }))
      .mockResolvedValueOnce(
        Response.json([
          { model: "mock/fixture-v1", provider: "mock", external: false },
        ]),
      ),
  );
  const view = render(<App />);
  await screen.findByRole("combobox");
  fireEvent.change(screen.getByLabelText(/Research objective/), {
    target: { value: "Keep this draft" },
  });
  act(() => {
    history.replaceState(null, "", "#/new");
    window.dispatchEvent(new HashChangeEvent("hashchange"));
  });
  expect(screen.getByDisplayValue("Keep this draft")).toBeTruthy();
  view.unmount();
  history.replaceState(null, "", "/");
});

it("contains mobile drawer focus and restores the opener on Escape and dismissal", async () => {
  vi.stubGlobal("matchMedia", () => ({
    matches: true,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  }));
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(Response.json({ status: "offline" })),
  );
  const view = render(<App />);
  try {
    await screen.findByText(/Unable to confirm/);
    const toggle = screen.getByRole("button", { name: "Toggle navigation" });
    const drawer = view.container.querySelector("aside")!;
    toggle.focus();
    fireEvent.click(toggle);
    expect(drawer.contains(document.activeElement)).toBe(true);
    expect(toggle.closest("[inert]")).toBeTruthy();
    const links = drawer.querySelectorAll("a,button");
    const first = links[0] as HTMLElement;
    const last = links[links.length - 1] as HTMLElement;
    last.focus();
    fireEvent.keyDown(last, { key: "Tab" });
    expect(document.activeElement).toBe(first);
    fireEvent.keyDown(first, { key: "Tab", shiftKey: true });
    expect(document.activeElement).toBe(last);
    fireEvent.keyDown(last, { key: "Escape" });
    expect(document.activeElement).toBe(toggle);
    expect(toggle.closest("[inert]")).toBeNull();
    fireEvent.click(toggle);
    fireEvent.click(screen.getByRole("button", { name: "Close navigation" }));
    expect(document.activeElement).toBe(toggle);
  } finally {
    view.unmount();
  }
});
