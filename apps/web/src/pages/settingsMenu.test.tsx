import { fireEvent, render, screen, within } from "@testing-library/react";
import { createMemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";
import { App, makeQueryClient } from "../app/App";
import { routes } from "../app/routes";
import { resetTestApi } from "../mocks/testApi";

function renderAt(path: string) {
  render(
    <App router={createMemoryRouter(routes, { initialEntries: [path] })} queryClient={makeQueryClient()} />,
  );
}

describe("Settings header menu (owner request 2026-12-28)", () => {
  it("lists every section A to Z in the sticky top bar", async () => {
    resetTestApi();
    renderAt("/settings");
    const menu = await screen.findByTestId("page-menu");
    expect(menu.closest("header")).not.toBeNull();
    const names = within(menu)
      .getAllByRole("tab")
      .map((tab) => tab.textContent);
    expect(names).toEqual([
      "Admin licences",
      "Backups",
      "Branding",
      "General",
      "Invitations",
      "My voice",
      "Sign-in & security",
      "Team channels",
      "Team hub",
      "Users and roles",
      "Video editors",
    ]);
  });

  it("opens General first, and each item shows only its own section", async () => {
    resetTestApi();
    renderAt("/settings");
    const menu = await screen.findByTestId("page-menu");
    expect(within(menu).getByRole("tab", { name: /General/ })).toHaveAttribute("aria-selected", "true");
    expect(await screen.findByTestId("settings-form")).toBeInTheDocument();
    expect(screen.queryByTestId("settings-backups")).toBeNull();
    fireEvent.click(within(menu).getByRole("tab", { name: /Backups/ }));
    expect(await screen.findByTestId("settings-backups")).toBeInTheDocument();
    expect(screen.queryByTestId("settings-form")).toBeNull();
    expect(within(menu).getByRole("tab", { name: /Backups/ })).toHaveAttribute("aria-selected", "true");
  });

  it("an address with #section opens that section (links from notifications)", async () => {
    resetTestApi();
    renderAt("/settings#team-hub");
    expect(await screen.findByTestId("team-hub-card")).toBeInTheDocument();
    expect(screen.queryByTestId("settings-form")).toBeNull();
  });
});

describe("Header menus on the other pages (owner request 2026-12-28)", () => {
  const sorted = (xs: string[]) => [...xs].sort((a, b) => a.localeCompare(b));

  it.each([
    ["/agents", ["Agents", "Recent runs"]],
    ["/security", ["Audit log", "Security events", "Security posture"]],
    ["/notifications", ["Channels", "Deliveries", "Inbox", "What goes where"]],
  ])("%s lists its sections A to Z in the top bar", async (path, expected) => {
    resetTestApi();
    renderAt(path);
    const menu = await screen.findByTestId("page-menu");
    expect(menu.closest("header")).not.toBeNull();
    const names = within(menu)
      .getAllByRole("tab")
      .map((tab) => tab.textContent ?? "");
    expect(names).toEqual(sorted(names));
    for (const name of expected) expect(names.join("|").toLowerCase()).toContain(name.toLowerCase());
  });

  it("a page that had tabs keeps the open tab in the address", async () => {
    resetTestApi();
    const router = createMemoryRouter(routes, { initialEntries: ["/notifications?tab=deliveries"] });
    render(<App router={router} queryClient={makeQueryClient()} />);
    const menu = await screen.findByTestId("page-menu");
    expect(within(menu).getByTestId("section-tab-deliveries")).toHaveAttribute("aria-selected", "true");
    fireEvent.click(within(menu).getByTestId("section-tab-events"));
    expect(router.state.location.search).toBe("?tab=events");
    expect(within(menu).getByTestId("section-tab-events")).toHaveAttribute("aria-selected", "true");
  });
});

describe("Pages with one section show their sidebar group (owner report 2026-12-28)", () => {
  it("Render Manager lists the Publish pages A to Z and opens another one", async () => {
    resetTestApi();
    const router = createMemoryRouter(routes, { initialEntries: ["/renders"] });
    render(<App router={router} queryClient={makeQueryClient()} />);
    const menu = await screen.findByTestId("page-menu");
    expect(menu.closest("header")).not.toBeNull();
    const ids = within(menu)
      .getAllByRole("button")
      .map((tab) => tab.getAttribute("data-testid"));
    expect(ids).toEqual(
      expect.arrayContaining([
        "section-tab-approvals",
        "section-tab-renders",
        "section-tab-schedule",
        "section-tab-uploads",
      ]),
    );
    expect(within(menu).getByTestId("section-tab-renders")).toHaveAttribute("aria-current", "page");
    fireEvent.click(within(menu).getByTestId("section-tab-uploads"));
    expect(router.state.location.pathname).toBe("/uploads");
  });

  it("a video's editor opens the other editors for the same video", async () => {
    resetTestApi();
    const router = createMemoryRouter(routes, { initialEntries: ["/projects/p-101/studio"] });
    render(<App router={router} queryClient={makeQueryClient()} />);
    const menu = await screen.findByTestId("page-menu");
    expect(within(menu).getByTestId("section-tab-studio")).toHaveAttribute("aria-current", "page");
    fireEvent.click(within(menu).getByTestId("section-tab-voice"));
    expect(router.state.location.pathname).toBe("/projects/p-101/voice");
  });
});

describe("Channel row in the top bar (owner request 2026-12-28)", () => {
  it("shows the channel picker in its own row of the sticky top bar", async () => {
    resetTestApi();
    renderAt("/renders");
    const row = await screen.findByTestId("channel-row");
    expect(row.closest("header")).not.toBeNull();
    expect(await within(row).findByTestId("channel-switcher")).toBeInTheDocument();
  });
});
