import { fireEvent, render, screen } from "@testing-library/react";
import { createMemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";
import { App, makeQueryClient } from "../app/App";
import { PageView } from "./PageView";
import { getPage } from "./registry";

describe("pages still on preview data", () => {
  it("say plainly that a button did nothing yet", async () => {
    // Every routed page has its own component since Phase 13 step C; the generic preview view stays
    // for pages a later phase adds, so it is rendered here directly (sample outliers, US-4.6).
    const router = createMemoryRouter(
      [{ path: "/channels/:id/preview", element: <PageView page={getPage("trending")} /> }],
      { initialEntries: ["/channels/ch-1/preview"] },
    );
    render(<App router={router} queryClient={makeQueryClient()} />);
    fireEvent.click(await screen.findByRole("button", { name: "Refresh analytics" }));
    expect(
      await screen.findByText(
        "Refresh analytics: preview only — this page is built in a later phase, so nothing was done.",
      ),
    ).toBeInTheDocument();
  });
});
