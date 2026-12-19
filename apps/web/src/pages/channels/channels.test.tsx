import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { createMemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";
import { App, makeQueryClient } from "../../app/App";
import { routes } from "../../app/routes";
import { resetTestApi, testChannel } from "../../mocks/testApi";

function renderAt(path: string) {
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  render(<App router={router} queryClient={makeQueryClient()} />);
  return router;
}

describe("Channel Manager (real API)", () => {
  it("lists channels with state, mode and token badges, and the bell shows real counts", async () => {
    renderAt("/channels");
    const card = await screen.findByTestId("channel-card");
    expect(card).toHaveTextContent("Calm Science");
    expect(within(card).getByTestId("channel-state")).toHaveTextContent("Connected");
    expect(card).toHaveTextContent("YouTube connected");
    expect(await screen.findByTestId("bell-count")).toHaveTextContent("1");
  });

  it("validates and adds a channel, then opens its setup", async () => {
    const router = renderAt("/channels");
    await screen.findByTestId("channel-card");
    fireEvent.click(screen.getByRole("button", { name: "Add channel" }));
    const dialog = await screen.findByTestId("add-channel-dialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "Create and start setup" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent("Enter a name");
    fireEvent.change(within(dialog).getByLabelText(/Channel name/), { target: { value: "Test Lab" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Create and start setup" }));
    await waitFor(() => expect(router.state.location.pathname).toBe("/channels/ch-2/onboarding"));
  });

  it("shows the empty state", async () => {
    resetTestApi({ channels: [] });
    renderAt("/channels");
    expect(await screen.findByTestId("state-empty")).toBeInTheDocument();
    expect(screen.getAllByTestId("channel-switcher")[0]).toHaveTextContent("Add a channel");
  });
});

describe("Channel Onboarding (real API)", () => {
  it("shows the 11 steps with help links, saves the OAuth client and marks steps done", async () => {
    resetTestApi({ channels: [testChannel({ state: "ONBOARDING", oauth_status: "NOT_CONNECTED" })] });
    renderAt("/channels/ch-1/onboarding");
    await screen.findByTestId("step-VERIFY_PHONE");
    expect(screen.getAllByTestId(/^step-/)).toHaveLength(11);
    const verify = screen.getByTestId("step-VERIFY_PHONE");
    expect(within(verify).getByRole("link")).toHaveAttribute(
      "href",
      "https://support.google.com/youtube/answer/171664",
    );
    fireEvent.click(within(verify).getByRole("button", { name: "Mark step done" }));
    await waitFor(() =>
      expect(within(screen.getByTestId("step-VERIFY_PHONE")).getByText("Done")).toBeInTheDocument(),
    );

    const form = screen.getByTestId("oauth-client-form");
    fireEvent.change(within(form).getByLabelText("Client ID"), { target: { value: "not an id" } });
    fireEvent.click(within(form).getByRole("button", { name: "Save OAuth client" }));
    expect(await within(form).findByRole("alert")).toHaveTextContent("apps.googleusercontent.com");
    fireEvent.change(within(form).getByLabelText("Client ID"), {
      target: { value: "123-abc.apps.googleusercontent.com" },
    });
    fireEvent.click(within(form).getByRole("button", { name: "Save OAuth client" }));
    expect(await screen.findByTestId("oauth-client-registered")).toHaveTextContent("TubeForge desktop");
    // System steps have no manual buttons.
    expect(
      within(screen.getByTestId("step-TEST_UPLOAD")).queryByRole("button", { name: "Mark step done" }),
    ).toBeNull();
  });

  it("step 2 shows the YouTube setup kit: name, suggested handles and the blueprint description", async () => {
    resetTestApi({ channels: [testChannel({ state: "ONBOARDING", oauth_status: "NOT_CONNECTED" })] });
    renderAt("/channels/ch-1/onboarding");
    const step = await screen.findByTestId("step-CREATE_CHANNEL");
    const kit = await within(step).findByTestId("setup-kit");
    expect(within(kit).getByTestId("kit-name")).toHaveTextContent("Calm Science");
    expect(within(kit).getByTestId("kit-handles")).toHaveTextContent("@CalmScience");
    expect(within(kit).getByTestId("kit-description")).toHaveTextContent("Calm, clear science explainers");
    expect(within(kit).getByTestId("kit-banner")).toHaveTextContent("1546 × 423");
    expect(within(kit).getAllByRole("button", { name: "Copy" }).length).toBeGreaterThanOrEqual(3);
    // Phase 8: the drawn, picked channel art sits in the kit too (none picked yet here).
    const art = await within(kit).findByTestId("kit-art");
    expect(art).toHaveTextContent("No logo or banner picked yet.");
    expect(within(art).getByRole("link", { name: /Draw or change your channel art/ })).toHaveAttribute(
      "href",
      "/strategies/st-1#channel-art",
    );
  });

  it("the Logo, banner and description step shows the art, the description and the YouTube Studio steps", async () => {
    resetTestApi({ channels: [testChannel({ state: "ONBOARDING", oauth_status: "NOT_CONNECTED" })] });
    renderAt("/channels/ch-1/onboarding");
    const step = await screen.findByTestId("step-BRAND_CHANNEL");
    expect(step).toHaveTextContent("Logo, banner and description");
    expect(within(step).getAllByRole("link")[0]).toHaveAttribute(
      "href",
      "https://support.google.com/youtube/answer/2972003",
    );
    const panel = await within(step).findByTestId("brand-channel");
    expect(await within(panel).findByTestId("brand-description")).toHaveTextContent(
      "Calm, clear science explainers",
    );
    expect(await within(panel).findByTestId("kit-art")).toBeInTheDocument();
    expect(within(panel).getByRole("button", { name: "Draw logo and banner" })).toBeInTheDocument();
    expect(within(panel).getByTestId("brand-steps")).toHaveTextContent("Customization");
    expect(panel).toHaveTextContent("Thumbnail Creator");
  });

  it("runs the private test upload and shows progress until done", async () => {
    renderAt("/channels/ch-1/onboarding");
    const button = await screen.findByTestId("test-upload");
    fireEvent.click(button);
    const progress = await screen.findByTestId("upload-progress");
    await waitFor(() => expect(progress).toHaveTextContent("Done · 100%"), { timeout: 5000 });
    expect(within(progress).getByRole("link", { name: "Open in YouTube Studio" })).toHaveAttribute(
      "href",
      "https://studio.youtube.com/video/vid-1/edit",
    );
  });

  it("Notifications page marks everything read", async () => {
    renderAt("/notifications");
    expect(await screen.findByTestId("notification")).toHaveTextContent("sign in again");
    fireEvent.click(screen.getByRole("button", { name: "Mark all read" }));
    await waitFor(() => expect(screen.queryByRole("button", { name: "Mark read" })).toBeNull());
  });
});
