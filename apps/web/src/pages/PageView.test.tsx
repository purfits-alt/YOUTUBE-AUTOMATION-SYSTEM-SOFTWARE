import { fireEvent, render, screen } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { createMemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";
import { App, makeQueryClient } from "../app/App";
import { API_BASE } from "../lib/api/client";
import { pageData } from "../mocks/data";
import { server } from "../test-setup";
import { PageView } from "./PageView";
import { getPage } from "./registry";

describe("pages still on preview data", () => {
  it("say plainly that a button did nothing yet", async () => {
    // Every routed page is on the real API since Phase 13 step E; the generic preview view stays for
    // pages a later phase adds, so it is rendered here directly with a preview page of its own.
    const preview = { ...getPage("trending"), api: "/preview-test" };
    server.use(http.get(API_BASE + "/preview-test", () => HttpResponse.json(pageData(preview, false))));
    const router = createMemoryRouter(
      [{ path: "/channels/:id/preview", element: <PageView page={preview} /> }],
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
