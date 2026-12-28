import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { createMemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";
import { App, makeQueryClient } from "../app/App";
import { routes } from "../app/routes";
import {
  AUTHOR_ME,
  FOREIGN_ADMIN_PC,
  LOCKED_PC,
  NEW_ADMIN_PC,
  resetTestApi,
  userRequests,
  usersMock,
} from "../mocks/testApi";
import { brandLabel } from "../components/Brand";

function renderAt(path: string) {
  render(
    <App router={createMemoryRouter(routes, { initialEntries: [path] })} queryClient={makeQueryClient()} />,
  );
}

describe("Settings › Users and roles (Phase 15T step T1)", () => {
  it("the Admin adds a team member with a role and channels, changes and removes them", async () => {
    resetTestApi();
    renderAt("/settings#users");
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
    renderAt("/settings#users");
    const card = await screen.findByTestId("users-card");
    expect(await within(card).findByTestId("admin-key")).toHaveTextContent("4F2A-91C0-7D3B-E6A8");
    const row = await within(card).findByTestId("user-aisha@example.com");
    fireEvent.click(within(row).getByRole("button", { name: "PC licences" }));
    const dialog = await screen.findByTestId("user-licences");
    fireEvent.change(within(dialog).getByLabelText(/Their PC's code/), { target: { value: "not a code" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Make the licence" }));
    expect(await within(dialog).findByText(/A PC code has 20 letters/)).toBeInTheDocument();
    fireEvent.change(within(dialog).getByLabelText(/Their PC's code/), {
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
    expect(within(dialog).getByLabelText(/Their PC's code/)).toBeInTheDocument();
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

  it("a new Admin PC shows its code and opens with the owner's Admin licence (D-18)", async () => {
    resetTestApi({ team: NEW_ADMIN_PC, signedIn: false });
    renderAt("/");
    const page = await screen.findByTestId("not-admin-pc");
    expect(within(page).getByTestId("pc-code")).toHaveTextContent("QX7KM-M3YL3-4YAQJ-7IHK2");
    expect(page).toHaveTextContent("send this code to the owner");
    fireEvent.change(within(page).getByLabelText("Paste the Admin licence"), {
      target: { value: ["TFA1", "sample", "signature"].join(".") },
    });
    fireEvent.change(within(page).getByLabelText(/Choose your password/), {
      target: { value: "a long new admin pass" },
    });
    fireEvent.change(within(page).getByLabelText("The same password again"), {
      target: { value: "a long new admin pass" },
    });
    fireEvent.click(within(page).getByRole("button", { name: "Open this Admin PC" }));
    expect(await screen.findByTestId("login-form")).toBeInTheDocument();
    expect(userRequests()).toContainEqual({
      kind: "admin-activate",
      body: { licence: "TFA1.sample.signature", password: "a long new admin pass" },
    });
  });
});

describe("Settings › Admin licences and Name and logo (Phase 15T T2c, D-18)", () => {
  it("the owner makes an Admin licence for a new Admin PC, sees it again and revokes it", async () => {
    resetTestApi();
    renderAt("/settings#admin-licences");
    const card = await screen.findByTestId("admin-licences-card");
    expect(await within(card).findByText("No Admin licences yet.")).toBeInTheDocument();
    fireEvent.change(within(card).getByLabelText(/^Their name$/), { target: { value: "Sara" } });
    fireEvent.change(within(card).getByLabelText(/Their Gmail/), { target: { value: "sara@gmail.com" } });
    fireEvent.change(within(card).getByLabelText(/Their PC's code/), { target: { value: "bad" } });
    fireEvent.click(within(card).getByRole("button", { name: "Make the Admin licence" }));
    expect(await within(card).findByText(/A PC code has 20 letters/)).toBeInTheDocument();
    fireEvent.change(within(card).getByLabelText(/Their PC's code/), {
      target: { value: "qx7km-m3yl3-4yaqj-7ihk2" },
    });
    fireEvent.change(within(card).getByLabelText(/Their name for TubeForge/), {
      target: { value: "Sara Studio" },
    });
    fireEvent.click(within(card).getByRole("button", { name: "Make the Admin licence" }));
    const issued = await within(card).findByTestId("admin-licence-issued");
    expect(issued).toHaveTextContent("Admin licence made for sara@gmail.com (PC QX7KM-M3YL3-4YAQJ-7IHK2)");
    expect(within(issued).getByLabelText(/The Admin licence/)).toHaveValue("TFA1.sample.signature");
    expect(userRequests()).toContainEqual({
      kind: "admin-licence",
      body: {
        display_name: "Sara",
        email: "sara@gmail.com",
        brand_name: "Sara Studio",
        pc_code: "qx7km-m3yl3-4yaqj-7ihk2",
        days: 365,
      },
    });
    const row = await within(card).findByTestId("admin-licence-row");
    expect(row).toHaveTextContent("Sara Studio");
    fireEvent.click(within(row).getByRole("button", { name: "Show licence" }));
    expect(await within(card).findByText(/Saved Admin licence for sara@gmail.com/)).toBeInTheDocument();
    fireEvent.click(within(row).getByRole("button", { name: "Revoke" }));
    expect(await within(card).findByText("Revoked")).toBeInTheDocument();
  });

  it("a new Admin PC cannot make Admin licences and shows its own licence", async () => {
    resetTestApi({
      adminLicences: {
        owner_pc: false,
        this_pc: {
          email: "sara@gmail.com",
          display_name: "Sara",
          expires_at: "2027-12-27T09:00:00Z",
          owner_key: "19F3-BF81-300C-2FE0",
        },
        items: [],
      },
    });
    renderAt("/settings#admin-licences");
    const card = await screen.findByTestId("admin-licences-card");
    expect(await within(card).findByTestId("admin-licences-not-owner")).toHaveTextContent(
      "Only the owner's Admin PC makes Admin licences",
    );
    expect(within(card).getByTestId("admin-licence-this-pc")).toHaveTextContent("19F3-BF81-300C-2FE0");
    expect(within(card).queryByRole("button", { name: "Make the Admin licence" })).not.toBeInTheDocument();
  });

  it('an Admin PC sets its own name, shown as "<name> TubeForge"', async () => {
    resetTestApi();
    renderAt("/settings#branding");
    const card = await screen.findByTestId("brand-card");
    expect(within(card).getByLabelText(/Logo/)).toBeDisabled();
    fireEvent.change(within(card).getByLabelText(/Your name/), {
      target: { value: "Sara Studio" },
    });
    fireEvent.click(within(card).getByRole("button", { name: "Save the name" }));
    await waitFor(() => expect(within(card).getByLabelText(/Logo/)).toBeEnabled());
    expect(userRequests()).toContainEqual({ kind: "brand", body: { name: "Sara Studio" } });
    expect((await screen.findAllByText("Sara Studio TubeForge")).length).toBeGreaterThan(1);
  });

  it("a brand that already says TubeForge is shown once", () => {
    expect(brandLabel("SEMRS")).toBe("SEMRS TubeForge");
    expect(brandLabel("SEMRS TubeForge")).toBe("SEMRS TubeForge");
    expect(brandLabel("  ")).toBe("TubeForge");
    expect(brandLabel(null)).toBe("TubeForge");
  });
});

describe("Settings › Invitations (Phase 15T T3)", () => {
  it("the Admin invites by Gmail, reads the e-mail, sends it on a press, then turns the reply into a licence", async () => {
    resetTestApi();
    renderAt("/settings#invitations");
    const card = await screen.findByTestId("invitations-card");
    expect(await within(card).findByTestId("invite-sender")).toHaveTextContent("owner@gmail.com");
    expect(card).toHaveTextContent("No invitations yet.");
    fireEvent.change(within(card).getByLabelText("Their name"), { target: { value: "Bilal" } });
    fireEvent.change(within(card).getByLabelText("Their Gmail"), { target: { value: "bilal@gmail.com" } });
    fireEvent.change(within(card).getByLabelText("Role"), { target: { value: "EDITOR" } });
    fireEvent.change(within(card).getByLabelText("Their licence ends"), { target: { value: "90" } });
    fireEvent.click(within(card).getByLabelText("Calm Science"));
    fireEvent.click(within(card).getByRole("button", { name: "Make the invitation" }));
    const dialog = await screen.findByTestId("shown-invite");
    expect(within(dialog).getByTestId("invite-code")).toHaveTextContent("TFI-ABCD-EFGH-JKMN-7KQ2");
    expect(dialog).toHaveTextContent("To: bilal@gmail.com");
    expect(userRequests().at(-1)).toMatchObject({
      kind: "invite",
      body: { email: "bilal@gmail.com", role: "EDITOR", channel_ids: ["ch-1"], licence_days: 90 },
    });
    expect(userRequests().some((r) => (r as { kind: string }).kind === "invite-send")).toBe(false);
    fireEvent.click(within(dialog).getByRole("button", { name: "Send from my Gmail" }));
    expect(await within(dialog).findByRole("status")).toHaveTextContent("Sent from owner@gmail.com.");
    fireEvent.click(within(dialog).getByRole("button", { name: "Close" }));
    const row = await within(card).findByTestId("invite-row");
    await waitFor(() => expect(row).toHaveTextContent("E-mailed"));
    expect(row).toHaveTextContent("Invited");

    fireEvent.change(within(card).getByLabelText("Reply code"), { target: { value: "not a reply code" } });
    fireEvent.click(within(card).getByRole("button", { name: "Make their licence" }));
    expect(await within(card).findByRole("alert")).toHaveTextContent("not a whole reply code");
    fireEvent.change(within(card).getByLabelText("Reply code"), {
      target: { value: ["TFR1", "sample-reply"].join(".") },
    });
    fireEvent.click(within(card).getByRole("button", { name: "Make their licence" }));
    const licence = await screen.findByTestId("shown-licence");
    expect(licence).toHaveTextContent("BIWKM-M3YL3-4YAQJ-7IHK2");
    expect(within(licence).getByLabelText("The licence (send all of it)")).toHaveValue(
      ["TFL1", "invited", "sample"].join("."),
    );
    fireEvent.click(within(licence).getByRole("button", { name: "Send the licence by e-mail" }));
    expect(await within(licence).findByRole("status")).toHaveTextContent("Sent");
    expect(userRequests().at(-1)).toMatchObject({ kind: "licence-send", id: "l-inv" });
    fireEvent.click(within(licence).getByRole("button", { name: "Close" }));
    await waitFor(() => expect(within(card).getByTestId("invite-row")).toHaveTextContent("Licence made"));
    expect(within(card).getByTestId("invite-row")).toHaveTextContent("BILAL-PC");
  });

  it("without a working Gmail it says where to connect one and Send stays off", async () => {
    resetTestApi({
      invitations: { items: [], sender: null, sender_problem: "No Gmail is connected for sending." },
    });
    renderAt("/settings#invitations");
    const card = await screen.findByTestId("invitations-card");
    expect(await within(card).findByTestId("invite-sender")).toHaveTextContent("No Gmail is connected");
    fireEvent.change(within(card).getByLabelText("Their name"), { target: { value: "Bilal" } });
    fireEvent.change(within(card).getByLabelText("Their Gmail"), { target: { value: "bilal@gmail.com" } });
    fireEvent.click(within(card).getByRole("button", { name: "Make the invitation" }));
    const dialog = await screen.findByTestId("shown-invite");
    expect(within(dialog).getByRole("button", { name: "Send from my Gmail" })).toBeDisabled();
    expect(within(dialog).getByRole("button", { name: "Copy the e-mail" })).toBeEnabled();
  });

  it("a team member PC turns the invitation code into a reply code for the Admin", async () => {
    resetTestApi({ team: LOCKED_PC, signedIn: false });
    renderAt("/");
    const box = await screen.findByTestId("invite-reply");
    fireEvent.change(within(box).getByLabelText("Invitation code"), { target: { value: "hello there" } });
    fireEvent.click(within(box).getByRole("button", { name: "Make my reply code" }));
    expect(await within(box).findByRole("alert")).toHaveTextContent("Check the invitation code.");
    fireEvent.change(within(box).getByLabelText("Invitation code"), {
      target: { value: "tfi-abcd-efgh-jkmn-7kq2" },
    });
    fireEvent.click(within(box).getByRole("button", { name: "Make my reply code" }));
    expect(await within(box).findByLabelText("Your reply code (send all of it)")).toHaveValue(
      ["TFR1", "sample-reply"].join("."),
    );
    expect(within(box).getByRole("button", { name: "Copy the reply code" })).toBeInTheDocument();
    expect(screen.getByTestId("pc-code")).toHaveTextContent("BIWKM-M3YL3-4YAQJ-7IHK2");
  });
});
