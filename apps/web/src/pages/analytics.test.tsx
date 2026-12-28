import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { createMemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App, makeQueryClient } from "../app/App";
import { routes } from "../app/routes";
import { resetTestApi } from "../mocks/testApi";

function renderAt(path: string) {
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  render(<App router={router} queryClient={makeQueryClient()} />);
  return router;
}

afterEach(() => vi.unstubAllGlobals());

describe("Analytics Dashboard (real API, Phase 13 B)", () => {
  it("shows totals against the previous period, daily views, sources and top videos", async () => {
    renderAt("/analytics");
    const ok = await screen.findByTestId("state-success");
    expect(ok).toHaveTextContent("Views");
    expect(ok).toHaveTextContent("Engaged views");
    expect(ok).toHaveTextContent(/\+\d+%/); // change against the previous 28 days
    fireEvent.click(screen.getByTestId("section-tab-sources"));
    expect(
      within(await screen.findByTestId("traffic-sources")).getByText(/YouTube search · 41%/),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("section-tab-top-videos"));
    await screen.findByTestId("section-top-videos");
    expect(ok).toHaveTextContent("How a calm morning routine changes your focus");
    expect(ok).toHaveTextContent("Video vid00000002 (not made in TubeForge)");
    expect(screen.getByTestId("no-ctr")).toHaveTextContent(
      "click-through rate are not in the YouTube Analytics API",
    );
  });

  it("switches the period and queues one refresh", async () => {
    renderAt("/analytics");
    await screen.findByTestId("state-success");
    fireEvent.click(screen.getByRole("button", { name: "7 days" }));
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "7 days" })).toHaveAttribute("aria-pressed", "true"),
    );
    await waitFor(() =>
      expect(screen.getByTestId("analytics-range")).toHaveTextContent("2026-12-12 to 2026-12-18"),
    );
    fireEvent.click(screen.getByTestId("refresh-analytics"));
    expect(await screen.findByText(/Fetching the latest numbers/)).toBeInTheDocument();
  });

  it("asks for the analytics permission and sends the owner to Google", async () => {
    resetTestApi({ analytics: "permission" });
    const assign = vi.fn();
    vi.stubGlobal("location", { ...window.location, assign });
    renderAt("/analytics");
    const card = await screen.findByTestId("analytics-permission");
    expect(card).toHaveTextContent("YouTube Analytics API");
    expect(screen.getByTestId("refresh-analytics")).toBeDisabled();
    fireEvent.click(within(card).getByTestId("allow-analytics"));
    await waitFor(() =>
      expect(assign).toHaveBeenCalledWith(expect.stringContaining("yt-analytics.readonly")),
    );
  });

  it("explains an unconnected channel and a channel with no data yet", async () => {
    resetTestApi({ analytics: "notConnected" });
    renderAt("/analytics");
    expect(await screen.findByTestId("state-empty")).toHaveTextContent("not connected to YouTube yet");
    expect(screen.getByRole("link", { name: "Open Channel Setup" })).toHaveAttribute(
      "href",
      "/channels/ch-1/onboarding",
    );
  });

  it("shows the empty state when YouTube has not reported a day yet", async () => {
    resetTestApi({ analytics: "empty" });
    renderAt("/analytics");
    expect(await screen.findByTestId("state-empty")).toHaveTextContent("No analytics yet");
  });
});
