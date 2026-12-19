import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { createMemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";
import { App, makeQueryClient } from "../app/App";
import { routes } from "../app/routes";
import { resetTestApi } from "../mocks/testApi";

function renderAt(path: string) {
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  render(<App router={router} queryClient={makeQueryClient()} />);
  return router;
}

describe("Growth & Optimization Center (real API, Phase 13 C)", () => {
  it("shows each suggestion with the measured facts it is based on", async () => {
    renderAt("/growth");
    const ok = await screen.findByTestId("state-success");
    expect(ok).toHaveTextContent("Waiting for your decision (2)");
    const cards = screen.getAllByTestId("growth-suggestion");
    const hook = cards[0] as HTMLElement;
    const topic = cards[1] as HTMLElement;
    expect(within(hook).getByText("Hook & retention")).toBeInTheDocument();
    expect(within(hook).getByTestId("growth-evidence")).toHaveTextContent(
      "audience drop at 31% of 'How a calm morning routine changes your focus': -9.5 points of viewers",
    );
    expect(hook).toHaveTextContent("nearest re-hook at 35% (open loop)");
    expect(hook).toHaveTextContent("Try this: In the next script, place a re-hook at about 25%");
    expect(within(topic).getByTestId("growth-idea")).toHaveTextContent(
      "The 90-minute sleep cycle, explained",
    );
    expect(screen.getByTestId("comments-later")).toHaveTextContent("Comment moderation");
  });

  it("accepts a topic into Ideas and rejects another; each moves to Decided", async () => {
    renderAt("/growth");
    await screen.findByTestId("state-success");
    fireEvent.click(screen.getByRole("button", { name: "Accept: add to Ideas" }));
    expect(await screen.findByText("Accepted. The video idea is in Ideas.")).toBeInTheDocument();
    await waitFor(() =>
      expect(screen.getByTestId("state-success")).toHaveTextContent("Waiting for your decision (1)"),
    );
    expect(screen.getByRole("link", { name: "Open Ideas" })).toHaveAttribute("href", "/channels/ch-1/ideas");
    fireEvent.click(screen.getByRole("button", { name: "Reject" }));
    expect(await screen.findByText("Rejected.")).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByText(/Waiting for your decision/)).not.toBeInTheDocument());
    expect(screen.getByText("Decided earlier")).toBeInTheDocument();
  });

  it("asks for a run now", async () => {
    renderAt("/growth");
    await screen.findByTestId("state-success");
    fireEvent.click(screen.getByTestId("run-growth"));
    expect(await screen.findByText(/The Growth Analyst is working/)).toBeInTheDocument();
  });

  it("explains missing permission and not enough data", async () => {
    resetTestApi({ growth: "permission" });
    renderAt("/growth");
    expect(await screen.findByTestId("growth-permission")).toHaveTextContent("Allow analytics");
    expect(screen.getByRole("link", { name: "Open Analytics" })).toHaveAttribute("href", "/analytics");
    expect(screen.getByTestId("run-growth")).toBeDisabled();
  });

  it("says how much data is still missing", async () => {
    resetTestApi({ growth: "notReady" });
    renderAt("/growth");
    expect(await screen.findByTestId("state-empty")).toHaveTextContent(
      "Not enough data yet: Suggestions need at least 3 videos with 7 days of analytics each (1 so far).",
    );
    expect(screen.getByTestId("run-growth")).toBeDisabled();
  });
});
