import { render, screen, cleanup, fireEvent } from "@testing-library/react";
import { it, expect, afterEach, vi } from "vitest";
import { Publication } from "./Report";
import { Usage } from "./Usage";
import type { Run } from "./contracts";
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
it("renders inert Markdown with resolvable evidence, safe links and export errors", async () => {
  const report = {
    report:
      "# Title\n## Findings\n- [E1] <script>bad()</script> [click](javascript:evil) ![pic](https://example.org/)",
    review: { passed: true },
    evidence: [
      {
        id: "E1",
        title: "Source",
        source: "javascript:alert(1)",
        excerpt: "<img src=x>",
      },
      {
        id: "E2",
        title: "Other",
        source: "https://example.org",
        excerpt: "excerpt",
      },
    ],
    citations: ["E1"],
  };
  vi.stubGlobal(
    "fetch",
    vi
      .fn()
      .mockResolvedValueOnce(Response.json(report))
      .mockResolvedValueOnce(Response.json({}, { status: 409 })),
  );
  const { container } = render(<Publication id="abc" />);
  await screen.findByText("Title");
  expect(container.querySelector("img,script,iframe")).toBeNull();
  expect(screen.getAllByRole("link")).toHaveLength(1);
  expect(screen.getByRole("link").getAttribute("rel")).toContain("noopener");
  fireEvent.click(screen.getByText("[E1]"));
  expect(document.activeElement?.id).toBe("ref-E1");
  fireEvent.click(screen.getByText("Download Markdown"));
  await screen.findByRole("alert");
});
it("separates unknown usage and missing rates from zero", () => {
  const totals = {
    calls: 1,
    known_input_tokens: 0,
    known_output_tokens: 0,
    unknown_usage_calls: 1,
    missing_rate_calls: 1,
    estimated_cost_usd: null,
  };
  render(
    <Usage
      run={
        {
          attempts: [],
          usage: {
            ...totals,
            by_agent: {
              planner: {
                ...totals,
                unknown_usage_calls: 0,
                missing_rate_calls: 0,
                estimated_cost_usd: 0,
              },
            },
          },
        } as unknown as Run
      }
    />,
  );
  expect(screen.getAllByText("Unknown").length).toBe(4);
  expect(screen.getByText(/Missing pricing/)).toBeTruthy();
  expect(screen.getByText("$0.00")).toBeTruthy();
});
