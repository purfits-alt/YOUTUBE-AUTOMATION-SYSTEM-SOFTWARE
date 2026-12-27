import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { createMemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";
import { App, makeQueryClient } from "../app/App";
import { routes } from "../app/routes";
import { AUTHOR_ME, resetTestApi, userRequests } from "../mocks/testApi";

function renderAt(path: string) {
  render(
    <App router={createMemoryRouter(routes, { initialEntries: [path] })} queryClient={makeQueryClient()} />,
  );
}

describe("Settings › Users and roles (Phase 15T step T1)", () => {
  it("the Admin adds a team member with a role and channels, changes and removes them", async () => {
    resetTestApi();
    renderAt("/settings");
    const card = await screen.findByTestId("users-card");
    expect(await within(card).findByTestId("user-owner@example.com")).toHaveTextContent("Admin");
    fireEvent.change(within(card).getByLabelText("Name"), { target: { value: "Aisha" } });
    fireEvent.change(within(card).getByLabelText("E-mail"), { target: { value: "aisha@example.com" } });
    fireEvent.change(within(card).getByLabelText("Role"), { target: { value: "SUBSCRIBER" } });
    expect(card).toHaveTextContent("cannot add channels or publish");
    fireEvent.change(within(card).getByLabelText(/First password/), { target: { value: "short" } });
    fireEvent.click(within(card).getByRole("button", { name: "Add this person" }));
    expect(await within(card).findByText("Use at least 12 characters.")).toBeInTheDocument();
    fireEvent.change(within(card).getByLabelText(/First password/), {
      target: { value: "a long first pass phrase" },
    });
    fireEvent.click(within(card).getByLabelText("Calm Science"));
    fireEvent.click(within(card).getByRole("button", { name: "Add this person" }));
    const row = await within(card).findByTestId("user-aisha@example.com");
    expect(row).toHaveTextContent("Subscriber / worker");
    expect(row).toHaveTextContent("Calm Science");
    expect(userRequests()[0]).toMatchObject({
      kind: "add",
      body: { email: "aisha@example.com", role: "SUBSCRIBER", channel_ids: ["ch-1"] },
    });

    fireEvent.click(within(row).getByRole("button", { name: "Change" }));
    const dialog = await screen.findByTestId("user-edit");
    fireEvent.change(within(dialog).getByLabelText("Role"), { target: { value: "EDITOR" } });
    fireEvent.click(within(dialog).getByLabelText("Rainforest Wildlife"));
    fireEvent.click(within(dialog).getByRole("button", { name: "Save" }));
    await waitFor(() =>
      expect(within(card).getByTestId("user-aisha@example.com")).toHaveTextContent("Editor"),
    );
    expect(within(card).getByTestId("user-aisha@example.com")).toHaveTextContent(
      "Calm Science, Rainforest Wildlife",
    );

    fireEvent.click(
      within(within(card).getByTestId("user-aisha@example.com")).getByRole("button", { name: "Remove" }),
    );
    fireEvent.click(within(await screen.findByTestId("user-remove")).getByRole("button", { name: "Remove" }));
    await waitFor(() => expect(within(card).queryByTestId("user-aisha@example.com")).toBeNull());
  });

  it("a team member sees only their own sign-in settings and no admin pages", async () => {
    resetTestApi({ me: AUTHOR_ME });
    renderAt("/settings");
    expect(
      await screen.findByText(/The PC's settings, backups and users are the Admin's/),
    ).toBeInTheDocument();
    expect(screen.queryByTestId("users-card")).toBeNull();
    expect(screen.queryByTestId("settings-backups")).toBeNull();
    const links = screen.getAllByRole("link").map((a) => a.textContent ?? "");
    expect(links.some((l) => l.includes("Settings"))).toBe(true);
    expect(links.some((l) => l.includes("Security"))).toBe(false);
  });
});
