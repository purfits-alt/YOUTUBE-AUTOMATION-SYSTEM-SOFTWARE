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
  it("lists every section A to Z, numbered, in the sticky top bar", async () => {
    resetTestApi();
    renderAt("/settings");
    const menu = await screen.findByTestId("page-menu");
    expect(menu.closest("header")).not.toBeNull();
    const names = within(menu)
      .getAllByRole("tab")
      .map((tab) => tab.textContent);
    expect(names).toEqual([
      "1.Admin licences",
      "2.Backups",
      "3.Branding",
      "4.General",
      "5.Invitations",
      "6.My voice",
      "7.Sign-in & security",
      "8.Team channels",
      "9.Team hub",
      "10.Users and roles",
      "11.Video editors",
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
