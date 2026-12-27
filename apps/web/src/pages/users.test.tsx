import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { createMemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";
import { App, makeQueryClient } from "../app/App";
import { routes } from "../app/routes";
import {
  AUTHOR_ME,
  FOREIGN_ADMIN_PC,
  LOCKED_PC,
  resetTestApi,
  userRequests,
  usersMock,
} from "../mocks/testApi";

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

describe("PC licences (Phase 15T step T2)", () => {
  it("the Admin makes a licence for a team member's PC, copies it and can revoke it", async () => {
    const team = usersMock();
    team.items.push({
      id: "u-7",
      email: "aisha@example.com",
      display_name: "Aisha",
      role: "AUTHOR",
      admin: false,
      channels: [],
      two_step: false,
      last_login_at: null,
      created_at: "2026-12-27T08:00:00Z",
      licences: [],
    });
    resetTestApi({ users: team });
    renderAt("/settings");
    const card = await screen.findByTestId("users-card");
    expect(await within(card).findByTestId("admin-key")).toHaveTextContent("4F2A-91C0-7D3B-E6A8");
    const row = await within(card).findByTestId("user-aisha@example.com");
    fireEvent.click(within(row).getByRole("button", { name: "PC licences" }));
    const dialog = await screen.findByTestId("user-licences");
    fireEvent.change(within(dialog).getByLabelText("Their PC's code"), { target: { value: "not a code" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Make the licence" }));
    expect(await within(dialog).findByText(/A PC code has 20 letters/)).toBeInTheDocument();
    fireEvent.change(within(dialog).getByLabelText("Their PC's code"), {
      target: { value: "biwkm-m3yl3-4yaqj-7ihk2" },
    });
    fireEvent.change(within(dialog).getByLabelText("Ends"), { target: { value: "90" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Make the licence" }));
    const made = await within(dialog).findByTestId("licence-issued");
    expect(made).toHaveTextContent("Licence made for PC BIWKM-M3YL3-4YAQJ-7IHK2");
    expect(within(made).getByLabelText(/The licence/)).toHaveValue("TFL1.eyJzYW1wbGUiOnRydWV9.c2lnbmF0dXJl");
    expect(userRequests().at(-1)).toMatchObject({
      kind: "licence",
      id: "u-7",
      body: { pc_code: "biwkm-m3yl3-4yaqj-7ihk2", days: 90 },
    });
    fireEvent.click(
      within(within(dialog).getByTestId("licence-row")).getByRole("button", { name: "Revoke" }),
    );
    await waitFor(() => expect(within(dialog).getByTestId("licence-row")).toHaveTextContent("Revoked"));
    // Every key is saved on the Admin PC and can be shown again (owner, 2026-12-27).
    fireEvent.click(
      within(within(dialog).getByTestId("licence-row")).getByRole("button", { name: "Show key" }),
    );
    const saved = await within(dialog).findByTestId("licence-issued");
    expect(saved).toHaveTextContent("Saved key for PC BIWKM-M3YL3-4YAQJ-7IHK2");
    expect(within(saved).getByLabelText(/The licence/)).toHaveValue("TFL1.saved.sample");
    expect(userRequests().at(-1)).toMatchObject({ kind: "key" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Make a licence for another PC" }));
    expect(within(dialog).getByLabelText("Their PC's code")).toBeInTheDocument();
  });

  it("a worker PC without its licence shows its code and opens with the pasted licence", async () => {
    resetTestApi({ team: LOCKED_PC, signedIn: false });
    renderAt("/");
    const form = await screen.findByTestId("activate-form");
    expect(within(form).getByTestId("pc-code")).toHaveTextContent("BIWKM-M3YL3-4YAQJ-7IHK2");
    expect(form).toHaveTextContent("This PC has no licence yet");
    fireEvent.change(within(form).getByLabelText("Paste the licence"), {
      target: { value: "hello there friend" },
    });
    fireEvent.change(within(form).getByLabelText(/Choose your password/), {
      target: { value: "a long worker pass phrase" },
    });
    fireEvent.change(within(form).getByLabelText("The same password again"), {
      target: { value: "a long worker pass phrase" },
    });
    fireEvent.click(within(form).getByRole("button", { name: "Open this PC" }));
    expect(await within(form).findByRole("alert")).toHaveTextContent("This is not a TubeForge licence.");
    fireEvent.change(within(form).getByLabelText("Paste the licence"), {
      target: { value: "TFL1.eyJzYW1wbGUiOnRydWV9.c2lnbmF0dXJl" },
    });
    fireEvent.click(within(form).getByRole("button", { name: "Open this PC" }));
    expect(await screen.findByTestId("login-form")).toBeInTheDocument();
    expect(userRequests().at(-1)).toMatchObject({
      kind: "activate",
      body: { licence: "TFL1.eyJzYW1wbGUiOnRydWV9.c2lnbmF0dXJl", password: "a long worker pass phrase" },
    });
  });

  it("a copy that is not the owner's Admin PC stays locked and says how to install", async () => {
    resetTestApi({ team: FOREIGN_ADMIN_PC, signedIn: false });
    renderAt("/");
    const page = await screen.findByTestId("not-admin-pc");
    expect(page).toHaveTextContent("This is not the Admin PC");
    expect(page).toHaveTextContent("its Admin key is 0000-1111-2222-3333");
    expect(page).toHaveTextContent("TEAM MEMBER PC");
    expect(screen.queryByTestId("login-form")).not.toBeInTheDocument();
  });
});
