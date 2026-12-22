import {
  render,
  screen,
  fireEvent,
  cleanup,
  waitFor,
} from "@testing-library/react";
import { afterEach, it, vi, expect } from "vitest";
import { NewRun } from "./NewRun";
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  location.hash = "";
});
it("validates input, discloses live transfers and navigates on 202", async () => {
  const fetch = vi
    .fn()
    .mockResolvedValueOnce(
      Response.json([
        { model: "mock/fixture-v1", external: false, provider: "mock" },
        { model: "openai/sample", external: true, provider: "openai" },
      ]),
    )
    .mockResolvedValueOnce(Response.json({ id: "created" }, { status: 202 }));
  vi.stubGlobal("fetch", fetch);
  render(<NewRun />);
  fireEvent.change(await screen.findByRole("combobox"), {
    target: { value: "openai/sample" },
  });
  expect(screen.getByText(/sent to openai/)).toBeTruthy();
  const field = screen.getByLabelText(/Research objective/);
  fireEvent.change(field, { target: { value: "  " } });
  const submit = screen.getByText("Create workflow");
  fireEvent.click(submit);
  expect(screen.getByRole("alert")).toBeTruthy();
  fireEvent.change(field, { target: { value: "Research solar" } });
  fireEvent.click(submit);
  fireEvent.click(submit);
  await waitFor(() => expect(location.hash).toBe("#/runs/created"));
  expect(fetch).toHaveBeenCalledTimes(2);
  expect(JSON.parse(fetch.mock.calls[1][1].body).model).toBe("openai/sample");
});
