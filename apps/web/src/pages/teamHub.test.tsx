import { fireEvent, render, screen, within } from "@testing-library/react";
import { createMemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";
import { App, makeQueryClient } from "../app/App";
import { routes } from "../app/routes";
import { LOCKED_PC, resetTestApi, userRequests } from "../mocks/testApi";
import type { components } from "../lib/api/schema";

type Invitation = components["schemas"]["InvitationOut"];

function renderAt(path: string) {
  render(
    <App router={createMemoryRouter(routes, { initialEntries: [path] })} queryClient={makeQueryClient()} />,
  );
}

const REPLIED: Invitation = {
  id: "inv-1",
  user_id: "u-bilal",
  email: "bilal@gmail.com",
  display_name: "Bilal",
  role: "EDITOR",
  channels: [],
  code_hint: "7KQ2",
  licence_days: 90,
  created_at: "2026-12-28T08:00:00Z",
  expires_at: "2027-01-04T08:00:00Z",
  sent_at: "2026-12-28T08:01:00Z",
  accepted_at: null,
  pc_name: "BILAL-PC",
  pc_code: "BIWKM-M3YL3-4YAQJ-7IHK2",
  licence_id: null,
  status: "REPLIED",
  reply_at: "2026-12-28T09:00:00Z",
};

describe("Team hub over Tailscale (Phase 15T step T4)", () => {
  it("the Admin sees Tailscale and turns the hub on", async () => {
    resetTestApi();
    renderAt("/settings#team-hub");
    const card = await screen.findByTestId("team-hub-card");
    expect(await within(card).findByTestId("hub-tailscale")).toHaveTextContent("100.101.102.103");
    fireEvent.click(within(card).getByRole("button", { name: "Turn the hub on" }));
    expect(await within(card).findByTestId("hub-address")).toHaveTextContent("100.101.102.103:8766");
    expect(within(card).getByTestId("hub-message")).toHaveTextContent("Tailscale only");
    expect(userRequests().at(-1)).toMatchObject({ kind: "hub-set", body: { enabled: true } });
  });

  it("without Tailscale the hub cannot be turned on", async () => {
    resetTestApi({
      teamHub: {
        enabled: false,
        address: null,
        detected: null,
        port: 8766,
        message: "Tailscale is not running.",
      },
    });
    renderAt("/settings#team-hub");
    const card = await screen.findByTestId("team-hub-card");
    expect(await within(card).findByTestId("hub-tailscale")).toHaveTextContent("not running");
    expect(within(card).getByRole("button", { name: "Turn the hub on" })).toBeDisabled();
  });

  it("a reply through the hub waits for the Admin's press: Make their licence", async () => {
    resetTestApi({ invitations: { items: [REPLIED], sender: "owner@gmail.com", sender_problem: null } });
    renderAt("/settings#invitations");
    const card = await screen.findByTestId("invitations-card");
    const row = await within(card).findByTestId("invite-row");
    expect(row).toHaveTextContent("Waiting for you");
    expect(row).toHaveTextContent("BILAL-PC");
    fireEvent.click(within(row).getByRole("button", { name: "Make their licence" }));
    expect(await screen.findByTestId("shown-licence")).toBeInTheDocument();
    expect(userRequests()).toContainEqual({ kind: "invite-approve", id: "inv-1" });
    expect(await within(card).findByText("Licence made")).toBeInTheDocument();
  });

  it("a team PC sends its reply to the hub, waits, and the licence arrives filled in", async () => {
    resetTestApi({ team: LOCKED_PC, signedIn: false });
    renderAt("/");
    const box = await screen.findByTestId("invite-reply");
    fireEvent.change(within(box).getByLabelText("Invitation code"), {
      target: { value: "TFI-ABCD-EFGH-JKMN-7KQ2" },
    });
    fireEvent.change(within(box).getByLabelText(/hub address/), { target: { value: "192.168.1.10" } });
    fireEvent.click(within(box).getByRole("button", { name: "Send my reply" }));
    expect(await within(box).findByRole("alert")).toHaveTextContent("Tailscale");
    fireEvent.change(within(box).getByLabelText(/hub address/), { target: { value: "100.101.102.103" } });
    fireEvent.click(within(box).getByRole("button", { name: "Send my reply" }));
    const panel = await screen.findByTestId("hub-panel");
    expect(panel).toHaveTextContent("Your reply reached your Admin");
    expect(screen.queryByTestId("invite-reply")).not.toBeInTheDocument();
    fireEvent.click(within(panel).getByRole("button", { name: "Check now" }));
    expect(await within(panel).findByText("Your licence arrived")).toBeInTheDocument();
    expect(await screen.findByLabelText(/licence/i, { selector: "textarea" })).toHaveValue(
      ["TFL1", "hub", "sample"].join("."),
    );
  });
});
