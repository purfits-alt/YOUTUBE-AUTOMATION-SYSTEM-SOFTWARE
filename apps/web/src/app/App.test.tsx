import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { createMemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";
import { setScenario } from "../lib/scenario";
import { resetTestApi } from "../mocks/testApi";
import { App, makeQueryClient } from "./App";
import { ProjectHeader } from "../components/ProjectHeader";
import { content } from "../mocks/contentApi";
import { PROJECT } from "../mocks/data";
import { routes } from "./routes";

function renderAt(path: string) {
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  return render(<App router={router} queryClient={makeQueryClient()} />);
}

describe("app shell", () => {
  it("renders the overview with mocked data and the global elements", async () => {
    renderAt("/");
    expect(await screen.findByRole("heading", { level: 1, name: "Overview Dashboard" })).toBeInTheDocument();
    expect(await screen.findByTestId("state-success")).toBeInTheDocument();
    expect(screen.getByTestId("emergency-stop")).toHaveTextContent("Emergency Stop");
    expect(await screen.findAllByTestId("mode-badge")).not.toHaveLength(0);
    expect(screen.getAllByTestId("private-only-badge")[0]).toHaveTextContent("Private-only");
    expect(await screen.findByText(/Private-only mode is ON for Calm Science/)).toBeInTheDocument();
  });

  it("shows the empty state", async () => {
    // The Overview is the last page on sample data (every other page is on the real API).
    setScenario("empty");
    renderAt("/");
    expect(await screen.findByTestId("state-empty")).toBeInTheDocument();
  });

  it("shows problem+json errors with code and request id, and retries", async () => {
    setScenario("error");
    renderAt("/");
    const error = await screen.findByTestId("state-error");
    expect(error).toHaveTextContent("Service unavailable");
    expect(error).toHaveTextContent("MOCK_ERROR");
    expect(error).toHaveTextContent("req-mock-mock_error");
    setScenario("success");
    fireEvent.click(within(error).getByRole("button", { name: "Retry" }));
    expect(await screen.findByTestId("state-success")).toBeInTheDocument();
  });

  it("shows a skeleton while loading", async () => {
    setScenario("loading");
    renderAt("/");
    expect(await screen.findByTestId("state-loading")).toBeInTheDocument();
  });

  it("shows the shared project header (pages on mock data)", () => {
    // Every project page is on the real API since Phase 10 step C; the header is still shared.
    render(<ProjectHeader project={PROJECT} />);
    const header = screen.getByTestId("project-header");
    expect(header).toHaveTextContent("Why octopuses dream");
    expect(within(header).getByText("SCRIPTING").closest("li")).toHaveAttribute("aria-current", "step");
  });

  it("Emergency Stop: stop with a reason, then clearing needs re-authentication", async () => {
    renderAt("/");
    const button = await screen.findByTestId("emergency-stop");
    fireEvent.click(button);
    const dialog = await screen.findByTestId("estop-dialog");
    fireEvent.change(within(dialog).getByLabelText("Reason (optional)"), { target: { value: "testing" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Stop everything" }));
    expect(
      await screen.findByText(/Emergency Stop is active — all automation is paused. Reason: testing/),
    ).toBeInTheDocument();
    await waitFor(() => expect(button).toHaveTextContent("STOPPED"));

    fireEvent.click(button);
    const clear = await screen.findByTestId("estop-clear-dialog");
    fireEvent.click(within(clear).getByRole("button", { name: "Resume" }));
    const reauth = await screen.findByTestId("reauth-modal");
    await waitFor(() => expect(reauth).toHaveAttribute("open"));
    fireEvent.change(within(reauth).getByLabelText("Password"), { target: { value: "wrong" } });
    fireEvent.click(within(reauth).getByRole("button", { name: "Confirm" }));
    expect(await within(reauth).findByRole("alert")).toHaveTextContent("not accepted");
    fireEvent.change(within(reauth).getByLabelText("Password"), { target: { value: "owner-password" } });
    fireEvent.click(within(reauth).getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(button).toHaveTextContent("Emergency Stop"));
    expect(screen.queryByText(/all automation is paused/)).not.toBeInTheDocument();
  });

  it("Upload Manager: Stop uploads with a reason; letting them run again asks for the password", async () => {
    // Owner request 2027-01-01 (Phase 16): a button for the publishing kill switch.
    renderAt("/uploads");
    const button = await screen.findByTestId("publishing-switch-button");
    expect(button).toHaveTextContent("Stop uploads");
    fireEvent.click(button);
    const on = await screen.findByTestId("publishing-switch-on");
    const confirm = within(on).getByRole("button", { name: "Stop uploads" });
    expect(confirm).toBeDisabled();
    fireEvent.change(within(on).getByLabelText("Reason (at least 3 characters)"), {
      target: { value: "holiday" },
    });
    fireEvent.click(confirm);
    expect(await screen.findByText(/Publishing kill switch is ON/)).toBeInTheDocument();
    await waitFor(() => expect(button).toHaveTextContent("Let uploads run again"));
    expect(screen.getByText("Uploads stopped")).toBeInTheDocument();

    fireEvent.click(button);
    const off = await screen.findByTestId("publishing-switch-off");
    fireEvent.click(within(off).getByRole("button", { name: "Let uploads run again" }));
    const reauth = await screen.findByTestId("reauth-modal");
    await waitFor(() => expect(reauth).toHaveAttribute("open"));
    fireEvent.change(within(reauth).getByLabelText("Password"), { target: { value: "owner-password" } });
    fireEvent.click(within(reauth).getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(button).toHaveTextContent("Stop uploads"));
    expect(screen.queryByText(/Publishing kill switch is ON/)).not.toBeInTheDocument();
  });

  it("opens global search with Ctrl+K and finds pages", async () => {
    renderAt("/");
    await screen.findByTestId("state-success");
    fireEvent.keyDown(window, { key: "k", ctrlKey: true });
    const dialog = await screen.findByTestId("search-dialog");
    fireEvent.change(within(dialog).getByRole("searchbox"), { target: { value: "render" } });
    expect(await within(dialog).findByRole("button", { name: /Render Manager/ })).toBeInTheDocument();
  });

  it("opens the project's current page from /projects/<id> (owner report 2026-12-20)", async () => {
    const router = createMemoryRouter(routes, { initialEntries: ["/projects/p-101"] });
    render(<App router={router} queryClient={makeQueryClient()} />);
    await waitFor(() =>
      expect(router.state.location.pathname).toMatch(/^\/(projects\/p-101\/[a-z]+|approvals|uploads)$/),
    );
    expect(screen.queryByTestId("page-not-found")).not.toBeInTheDocument();
  });

  it("opens the channel list from /channels/<id>", async () => {
    const router = createMemoryRouter(routes, { initialEntries: ["/channels/ch-1"] });
    render(<App router={router} queryClient={makeQueryClient()} />);
    await waitFor(() => expect(router.state.location.pathname).toBe("/channels"));
    expect(screen.queryByTestId("page-not-found")).not.toBeInTheDocument();
  });

  it("shows a not-found page for unknown routes", async () => {
    renderAt("/nope");
    expect(await screen.findByTestId("page-not-found")).toBeInTheDocument();
  });

  it("shows the sign-in screen when signed out, rejects a wrong password, then opens the app", async () => {
    resetTestApi({ signedIn: false });
    renderAt("/");
    const form = await screen.findByTestId("login-form");
    fireEvent.change(within(form).getByLabelText("E-mail"), { target: { value: "owner@example.com" } });
    fireEvent.change(within(form).getByLabelText("Password"), { target: { value: "nope" } });
    fireEvent.click(within(form).getByRole("button", { name: "Sign in" }));
    expect(await within(form).findByRole("alert")).toHaveTextContent("not correct");
    fireEvent.change(within(form).getByLabelText("Password"), { target: { value: "right password" } });
    fireEvent.click(within(form).getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Overview Dashboard" })).toBeInTheDocument();
  });

  it("Settings saves with If-Match and shows the version conflict message", async () => {
    renderAt("/settings#general");
    const form = await screen.findByTestId("settings-form");
    await waitFor(() => expect(within(form).getByLabelText(/Disk budget/)).toHaveValue(200));
    fireEvent.change(within(form).getByLabelText(/Disk budget/), { target: { value: "150" } });
    fireEvent.click(within(form).getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Settings saved.")).toBeInTheDocument();
    // The form still holds version 1 → the next save conflicts until reloaded.
    resetTestApi({ settings: { ...(await import("../mocks/testApi")).testSettings(), version: 5 } });
    fireEvent.click(within(form).getByRole("button", { name: "Save" }));
    expect(await within(form).findByText(/changed in another window/)).toBeInTheDocument();
  });

  it("Security verifies the audit chain", async () => {
    renderAt("/security");
    await screen.findByTestId("state-success");
    expect(screen.getByText("auth.login")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("verify-chain"));
    expect(await screen.findByTestId("chain-result")).toHaveTextContent("2 rows intact");
  });

  it("Security shows the posture checks and runs them on request", async () => {
    renderAt("/security#posture");
    const checks = await screen.findByTestId("posture-checks");
    expect(checks).toHaveTextContent("Two-factor sign-in");
    expect(checks).toHaveTextContent("What to do: Turn on Extended Security Updates");
    expect(screen.getByTestId("posture-no-anomalies")).toHaveTextContent("Nothing unusual");
    fireEvent.click(screen.getByTestId("posture-run"));
    expect(await screen.findByText(/Checks started/)).toBeInTheDocument();
  });

  it("Security › Weekly health shows the goals for 7 and 30 days", async () => {
    renderAt("/security#health");
    const report = await screen.findByTestId("health-report");
    expect(await within(report).findByTestId("health-money")).toHaveTextContent("Good");
    expect(within(report).getByTestId("health-disk")).toHaveTextContent("Fix now");
    expect(within(report).getByTestId("health-disk")).toHaveTextContent("Free some space (runbook 5).");
    expect(within(report).getByTestId("health-growth")).toHaveTextContent("Not yet");
    expect(report).toHaveTextContent("3 test-channel uploads are not counted here.");
    fireEvent.click(screen.getByTestId("health-days-30"));
    expect(await within(report).findByText("90% (9 of 10)")).toBeInTheDocument();
    expect(within(report).getByTestId("health-reliability")).toHaveTextContent("Look at");
  });

  it("Sign out returns to the sign-in screen", async () => {
    renderAt("/");
    fireEvent.click(await screen.findByTestId("sign-out"));
    expect(await screen.findByTestId("login-form")).toBeInTheDocument();
  });

  it("Channel Trending: own outliers, Replicate (own videos only) and New Ideas", async () => {
    renderAt("/channels/ch-1/trending");
    expect(await screen.findByRole("heading", { level: 1, name: "Channel Trending" })).toBeInTheDocument();
    const ok = await screen.findByTestId("state-success");
    expect(ok).toHaveTextContent("Outlier ×");
    const rows = screen.getAllByTestId("outlier-row");
    expect(rows[0]).toHaveTextContent("My 30-day student budget");
    expect(rows[0]).toHaveTextContent("×5.6 · big outlier");
    expect(rows[0]).toHaveTextContent("median 860 of 12 videos like it");
    expect(rows[2]).toHaveTextContent("not made in TubeForge");
    expect(rows[2]).toHaveTextContent("(all formats)");
    expect(within(rows[2] as HTMLElement).queryByRole("button")).not.toBeInTheDocument();
    expect(ok).toHaveTextContent("4 older videos are not ranked");
    expect(screen.getByText(/Only your own channels/)).toBeInTheDocument();
    // Exactly one menu item is active (Channel Manager "/channels" must not match this page too).
    const nav = screen.getAllByRole("navigation", { name: "Main navigation" })[0];
    expect(
      nav &&
        within(nav)
          .getAllByRole("link")
          .filter((a) => a.getAttribute("aria-current") === "page"),
    ).toHaveLength(1);

    fireEvent.click(screen.getByRole("tab", { name: "Replicate / Milk" }));
    expect(screen.getByRole("tab", { name: "Replicate / Milk" })).toHaveAttribute("aria-selected", "true");
    const winners = await screen.findByTestId("winners");
    expect(winners).toHaveTextContent("My 30-day student budget");
    expect(screen.getByTestId("idea-list")).toHaveTextContent("48% alike to the original");
    fireEvent.click(within(winners).getByRole("button", { name: "Replicate this" }));
    const dialog = await screen.findByTestId("replicate-dialog");
    fireEvent.change(within(dialog).getByLabelText("Kind of variation"), { target: { value: "NEW_ANGLE" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Create variation idea" }));
    expect(
      await screen.findByText(/Variations of “My 30-day student budget” are being written/),
    ).toBeInTheDocument();
    expect(content.replicated).toEqual([
      expect.objectContaining({ youtube_video_id: "abcDEF12345", kind: "NEW_ANGLE" }),
    ]);

    fireEvent.click(screen.getByRole("tab", { name: "New Ideas" }));
    expect(await screen.findByTestId("idea-list")).toHaveTextContent("I tested 5 free AI note apps");
  });
});
