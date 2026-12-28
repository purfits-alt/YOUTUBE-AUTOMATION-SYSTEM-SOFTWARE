import { fireEvent, render, screen, within } from "@testing-library/react";
import { createMemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";
import { App, makeQueryClient } from "../app/App";
import { routes } from "../app/routes";
import { AUTHOR_ME, LOCKED_PC, resetTestApi, userRequests, usersMock } from "../mocks/testApi";
import type { components } from "../lib/api/schema";

type PortalChannel = components["schemas"]["PortalChannelOut"];

function renderAt(path: string) {
  render(
    <App router={createMemoryRouter(routes, { initialEntries: [path] })} queryClient={makeQueryClient()} />,
  );
}

const WAITING: PortalChannel = {
  id: "req-1",
  user_id: "u-bilal",
  user_name: "Bilal",
  youtube_channel_id: "UCportalTest0123456789ab",
  title: "Nature Facts",
  handle: "@naturefacts",
  status: "PENDING",
  owner_confirmed: false,
  requested_at: "2026-12-28T09:00:00Z",
  decided_at: null,
  connected_here: true,
  channel_id: "ch-9",
  earnings_allowed: true,
  views_28d: 1200,
  watch_minutes_28d: 3400,
  subscribers_28d: 25,
  earnings_last_day: 1.25,
  earnings_last_day_date: "2026-12-27",
  earnings_month: 30.5,
  earnings_lifetime: 80,
  work: { made: 4, approved: 3, published: 2 },
};

describe("Client portals and earnings (Phase 15T step T5)", () => {
  it("the Admin approves a member's channel only with the Owner tick", async () => {
    resetTestApi({ portalRequests: [{ ...WAITING }] });
    renderAt("/settings#team-channels");
    const card = await screen.findByTestId("portal-queue");
    expect(await within(card).findByTestId("portal-pending")).toHaveTextContent("1 waiting for approval");
    const approve = within(card).getByRole("button", { name: "Approve" });
    expect(approve).toBeDisabled();
    fireEvent.click(within(card).getByTestId("owner-tick"));
    fireEvent.click(approve);
    expect(await within(card).findByText("Approved")).toBeInTheDocument();
    expect(within(card).getByTestId("earn-month")).toHaveTextContent("$30.50");
    expect(within(card).getByTestId("earn-lifetime")).toHaveTextContent("$80.00");
    expect(within(card).getByRole("button", { name: "Remove" })).toBeInTheDocument();
  });

  it("a channel not connected on the Admin PC cannot be approved yet", async () => {
    resetTestApi({ portalRequests: [{ ...WAITING, connected_here: false }] });
    renderAt("/settings#team-channels");
    const card = await screen.findByTestId("portal-queue");
    expect(await within(card).findByText("Not connected on this PC")).toBeInTheDocument();
    expect(within(card).getByText(/First connect “Nature Facts” on this PC/)).toBeInTheDocument();
    fireEvent.click(within(card).getByTestId("owner-tick"));
    fireEvent.click(within(card).getByRole("button", { name: "Approve" }));
    expect(await screen.findByText(/pick “Nature Facts”/)).toBeInTheDocument();
  });

  it("Users and roles › person › Client portal shows their channels, earnings and PC", async () => {
    const users = usersMock();
    const [admin] = users.items;
    if (!admin) throw new Error("the users mock has the owner");
    users.items.push({
      ...admin,
      id: "u-bilal",
      email: "bilal@gmail.com",
      display_name: "Bilal",
      role: "EDITOR",
      admin: false,
    });
    resetTestApi({ users, portalRequests: [{ ...WAITING, status: "APPROVED", owner_confirmed: true }] });
    renderAt("/settings#users");
    const row = await screen.findByTestId("user-bilal@gmail.com");
    fireEvent.click(within(row).getByRole("button", { name: "Client portal" }));
    const dialog = await screen.findByTestId("person-portal");
    expect(await within(dialog).findByTestId("person-totals")).toHaveTextContent("$80.00");
    expect(within(dialog).getByTestId("person-pc")).toHaveTextContent("ABCD-EFGH-IJKL-MNOP-QRST");
    expect(within(dialog).getByText("4 / 3 / 2")).toBeInTheDocument();
  });

  it("a team member sends a connected channel from Settings › Client portal", async () => {
    resetTestApi({
      team: { ...LOCKED_PC, licensed: true, code: null, message: null, has_account: true },
      signedIn: true,
      me: { ...AUTHOR_ME, permissions: [...AUTHOR_ME.permissions, "channel.manage"] },
      myPortal: {
        linked: true,
        channels: [
          {
            id: "ch-1",
            name: "Nature Facts",
            youtube_channel_id: "UCportalTest0123456789ab",
            youtube_handle: "@naturefacts",
            status: "NOT_SENT",
            sent_at: null,
            problem: null,
            can_upload: false,
          },
        ],
      },
    });
    renderAt("/settings#my-portal");
    const card = await screen.findByTestId("my-portal");
    expect(await within(card).findByText("Not approved yet: no uploads from this PC.")).toBeInTheDocument();
    fireEvent.click(within(card).getByRole("button", { name: "Send for approval" }));
    expect(await within(card).findByText("Waiting for your Admin")).toBeInTheDocument();
    expect(userRequests().at(-1)).toMatchObject({ kind: "portal-send", id: "ch-1" });
  });
});
