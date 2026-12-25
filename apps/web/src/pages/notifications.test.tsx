import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { createMemoryRouter } from "react-router";
import { describe, expect, it, vi } from "vitest";
import { App, makeQueryClient } from "../app/App";
import { routes } from "../app/routes";
import type { NotificationOut } from "../lib/api/client";
import { gmailMock, notifySettingsMock, resetTestApi } from "../mocks/testApi";

const fold = (i: number): HTMLElement => {
  const el = screen.getAllByTestId("notification-fold")[i];
  if (!el) throw new Error(`no fold ${i}`);
  return el;
};
const item = (els: HTMLElement[], i: number): HTMLElement => {
  const el = els[i];
  if (!el) throw new Error(`no item ${i}`);
  return el;
};

function note(i: number, read: boolean): NotificationOut {
  return {
    id: `n-${i}`,
    channel_id: null,
    event_type: "t",
    severity: "INFO",
    title: `Notice ${i}`,
    body: "Something happened.",
    link: null,
    created_at: "2026-12-01T09:00:00Z",
    read_at: read ? "2026-12-01T10:00:00Z" : null,
  };
}

function renderAt(path: string) {
  render(
    <App router={createMemoryRouter(routes, { initialEntries: [path] })} queryClient={makeQueryClient()} />,
  );
}

describe("Notification Center", () => {
  it("shows 10 at a time in groups that fold, and the next 10 below", async () => {
    resetTestApi({ notifications: Array.from({ length: 23 }, (_, i) => note(i + 1, i > 0)) });
    renderAt("/notifications");
    await waitFor(() => expect(screen.getAllByTestId("notification")).toHaveLength(10));
    expect(screen.getAllByTestId("notification-fold")).toHaveLength(1);
    expect(fold(0)).toHaveTextContent("Notifications 1–10 (page 1)");

    fireEvent.click(screen.getByTestId("notifications-next"));
    await waitFor(() => expect(screen.getAllByTestId("notification")).toHaveLength(20));
    expect(screen.getAllByTestId("notification-fold")[1]).toHaveTextContent("Notifications 11–20 (page 2)");

    // Fold page 1: its 10 disappear, page 2 stays open below it.
    fireEvent.click(fold(0));
    expect(screen.getAllByTestId("notification")).toHaveLength(10);
    expect(screen.getAllByTestId("notification-fold")[0]).toHaveAttribute("aria-expanded", "false");
    expect(screen.getAllByTestId("notification-fold")[0]).toHaveTextContent("1 unread");
    fireEvent.click(fold(0));
    expect(screen.getAllByTestId("notification")).toHaveLength(20);

    fireEvent.click(screen.getByTestId("notifications-next"));
    await waitFor(() => expect(screen.getAllByTestId("notification")).toHaveLength(23));
    expect(screen.getAllByTestId("notification-fold")[2]).toHaveTextContent("Notifications 21–23 (page 3)");
    expect(screen.queryByTestId("notifications-next")).toBeNull();
  });

  it("deletes a read notification; unread ones must be read first", async () => {
    resetTestApi({ notifications: [note(1, false), note(2, true)] });
    renderAt("/notifications");
    const items = await screen.findAllByTestId("notification");
    expect(within(item(items, 0)).queryByRole("button", { name: /Delete/ })).toBeNull();
    fireEvent.click(within(item(items, 1)).getByRole("button", { name: "Delete notification: Notice 2" }));
    await waitFor(() => expect(screen.getAllByTestId("notification")).toHaveLength(1));
    expect(screen.getByTestId("notification")).toHaveTextContent("Notice 1");
  });

  it("deletes all read notifications after a confirmation and keeps the unread", async () => {
    resetTestApi({ notifications: [note(1, false), note(2, true), note(3, true)] });
    renderAt("/notifications");
    await waitFor(() => expect(screen.getAllByTestId("notification")).toHaveLength(3));
    fireEvent.click(screen.getByTestId("delete-read"));
    const dialog = await screen.findByTestId("delete-read-dialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "Delete all read" }));
    await waitFor(() => expect(screen.getAllByTestId("notification")).toHaveLength(1));
    expect(await screen.findByText("2 read notifications deleted.")).toBeInTheDocument();
  });

  it("sets up Telegram in two steps: token, then the code sent to the bot", async () => {
    resetTestApi();
    renderAt("/notifications?tab=channels");
    const card = await screen.findByTestId("notify-card-TELEGRAM");
    expect(within(card).getByTestId("notify-status-TELEGRAM")).toHaveTextContent("Not set up");
    fireEvent.change(within(card).getByLabelText("Bot token from @BotFather"), {
      target: { value: "bad-token-123" },
    });
    fireEvent.click(within(card).getByRole("button", { name: "Add bot" }));
    expect(await screen.findByText("Paste the token @BotFather gave you.")).toBeInTheDocument();
    fireEvent.change(within(card).getByLabelText("Bot token from @BotFather"), {
      target: { value: "123456789:not-a-real-bot-token-just-for-tests" },
    });
    fireEvent.click(within(card).getByRole("button", { name: "Add bot" }));
    const code = await screen.findByTestId("notify-telegram-code");
    expect(code).toHaveTextContent("/start TF1234ABCD");
    expect(within(code).getByRole("link", { name: "Open the bot in Telegram" })).toHaveAttribute(
      "href",
      "https://t.me/tf_test_bot?start=TF1234ABCD",
    );
    fireEvent.click(screen.getByTestId("notify-telegram-check"));
    await waitFor(() => expect(screen.getByTestId("notify-status-TELEGRAM")).toHaveTextContent("Working"));
    expect(screen.getByTestId("notify-test-TELEGRAM")).toBeInTheDocument();
  });

  it("e-mail and SEMRS: checks the form, then saves and tests", async () => {
    resetTestApi();
    renderAt("/notifications?tab=channels");
    const email = await screen.findByTestId("notify-card-EMAIL");
    fireEvent.change(within(email).getByLabelText("SMTP server"), { target: { value: "smtp.example.com" } });
    fireEvent.change(within(email).getByLabelText("From address"), { target: { value: "me@example.com" } });
    fireEvent.change(within(email).getByLabelText("Send to"), { target: { value: "me@example.com" } });
    fireEvent.change(within(email).getByLabelText("Password or app password"), {
      target: { value: "right" },
    });
    fireEvent.click(within(email).getByRole("button", { name: "Save and send a test" }));
    await waitFor(() => expect(screen.getByTestId("notify-status-EMAIL")).toHaveTextContent("Working"));
    // The test button says which way it sends, and the Gmail box says that the mail server is in use.
    expect(screen.getByTestId("notify-test-EMAIL")).toHaveTextContent("Send a test (mail server)");
    expect(await screen.findByTestId("notify-gmail-smtp-in-use")).toHaveTextContent(
      "still uses the mail server",
    );

    const semrs = screen.getByTestId("notify-card-SEMRS");
    expect(semrs).toHaveTextContent("Send-only, to cs.semrs.com (ADR-0051)");
    fireEvent.change(within(semrs).getByLabelText("Push notification address"), {
      target: { value: "https://example.com/push" },
    });
    fireEvent.click(within(semrs).getByRole("button", { name: "Save and send a test" }));
    expect(await within(semrs).findByRole("alert")).toHaveTextContent("Only https://cs.semrs.com/");
    fireEvent.change(within(semrs).getByLabelText("Push notification address"), {
      target: { value: "https://cs.semrs.com/push" },
    });
    fireEvent.click(within(semrs).getByRole("button", { name: "Save and send a test" }));
    await waitFor(() => expect(screen.getByTestId("notify-status-SEMRS")).toHaveTextContent("Working"));
  });

  it("e-mail: Gmail needs its own Google client first; the secret is never shown", async () => {
    resetTestApi();
    renderAt("/notifications?tab=channels");
    const box = await screen.findByTestId("notify-gmail");
    expect(await within(box).findByText(/Google Auth Platform › Clients/)).toBeInTheDocument();
    expect(within(box).getByTestId("notify-gmail-connect")).toBeDisabled();
    fireEvent.change(within(box).getByLabelText("Client ID"), {
      target: { value: "222222222222-abcdef.apps.googleusercontent.com" },
    });
    fireEvent.change(within(box).getByLabelText("Client secret"), { target: { value: "fake-secret" } });
    fireEvent.change(within(box).getByLabelText("Project ID"), { target: { value: "my-gmail-project" } });
    fireEvent.click(within(box).getByTestId("notify-gmail-client-save"));
    expect(await within(box).findByTestId("notify-gmail-project")).toHaveTextContent("222222222222");
    expect(box).not.toHaveTextContent("fake-secret");
    expect(within(box).getByText("Saved (hidden)")).toBeInTheDocument();
    await waitFor(() => expect(within(box).getByTestId("notify-gmail-connect")).toBeEnabled());
  });

  it("e-mail: Connect a Gmail account opens Google's sign-in (no mail ports needed)", async () => {
    resetTestApi({
      gmail: {
        ...gmailMock(),
        client: {
          client_id_masked: "222222222222-abcd…",
          project_number: "222222222222",
          gcp_project_id: "my-gmail-project",
          publishing_status: "TESTING",
          has_secret: true,
          updated_at: "2026-12-25T10:00:00Z",
        },
      },
    });
    const assign = vi.fn();
    vi.stubGlobal("location", { ...window.location, assign });
    renderAt("/notifications?tab=channels");
    const box = await screen.findByTestId("notify-gmail");
    const connect = await within(box).findByTestId("notify-gmail-connect");
    await waitFor(() => expect(connect).toBeEnabled());
    fireEvent.click(connect);
    await waitFor(() => expect(assign).toHaveBeenCalledWith(expect.stringContaining("gmail.send")));
    vi.unstubAllGlobals();
  });

  it("e-mail: several Gmail accounts with status, sender choice and reconnect", async () => {
    const account = (email: string, status: "WORKING" | "RECONNECT", sender: boolean) => ({
      id: `acc-${email}`,
      email,
      status,
      is_sender: sender,
      last_problem: status === "RECONNECT" ? "Made with another Google client. Reconnect required." : null,
      connected_at: "2026-12-24T10:00:00Z",
      verified_at: status === "WORKING" ? "2026-12-24T10:00:00Z" : null,
      signin_ends: "2026-12-31T10:00:00Z",
    });
    const notify = notifySettingsMock();
    notify.channels = notify.channels.map((c) =>
      c.channel === "EMAIL"
        ? {
            ...c,
            connected: true,
            summary: "Gmail → s…@gmail.com",
            email_mode: "GMAIL" as const,
            email_to: "sender@gmail.com",
            last_problem: "Made with another Google client. Reconnect required.",
          }
        : c,
    );
    resetTestApi({
      notify,
      gmail: {
        ...gmailMock(),
        client: {
          client_id_masked: "222222222222-abcd…",
          project_number: "222222222222",
          gcp_project_id: null,
          publishing_status: "TESTING",
          has_secret: true,
          updated_at: "2026-12-25T10:00:00Z",
        },
        accounts: [
          account("other@gmail.com", "WORKING", false),
          account("sender@gmail.com", "RECONNECT", true),
        ],
      },
    });
    renderAt("/notifications?tab=channels");
    expect(await screen.findByTestId("notify-problem-EMAIL")).toHaveTextContent("Reconnect required");
    const stale = await screen.findByTestId("notify-gmail-account-sender@gmail.com");
    expect(stale).toHaveTextContent("Reconnect required");
    expect(stale).toHaveTextContent("Sends alerts");
    expect(within(stale).getByTestId("notify-gmail-reconnect-sender@gmail.com")).toBeInTheDocument();
    const other = screen.getByTestId("notify-gmail-account-other@gmail.com");
    expect(other).toHaveTextContent("Working");
    fireEvent.click(within(other).getByRole("button", { name: "Send alerts from this account" }));
    await waitFor(() =>
      expect(screen.getByTestId("notify-gmail-account-other@gmail.com")).toHaveTextContent("Sends alerts"),
    );
    expect(screen.getByTestId("notify-test-EMAIL")).toHaveTextContent("Send a test (Gmail)");
    expect(screen.queryByTestId("notify-gmail-smtp-in-use")).toBeNull();
  });

  it("what goes where: CRITICAL is locked, others change and save; quiet hours save", async () => {
    resetTestApi();
    renderAt("/notifications?tab=events");
    const rows = await screen.findAllByTestId("notify-event-row");
    expect(rows).toHaveLength(3);
    expect(within(item(rows, 2)).getAllByText("Always, at once")).toHaveLength(3);
    const choice = screen.getByLabelText("Growth suggestions ready on Telegram");
    expect(choice).toHaveValue("DAILY");
    expect(screen.getByTestId("notify-events-save")).toBeDisabled();
    fireEvent.change(choice, { target: { value: "NONE" } });
    fireEvent.click(screen.getByTestId("notify-events-save"));
    await waitFor(() =>
      expect(screen.getByLabelText("Growth suggestions ready on Telegram")).toHaveValue("NONE"),
    );
    fireEvent.change(screen.getByLabelText("From"), { target: { value: "22:00" } });
    fireEvent.click(screen.getByRole("button", { name: "Save quiet hours" }));
    expect(await screen.findByText("Saved.")).toBeInTheDocument();
  });

  it("what goes where: one button sends every alert by e-mail at once", async () => {
    resetTestApi();
    renderAt("/notifications?tab=events");
    expect(await screen.findByLabelText("Growth suggestions ready on E-mail")).toHaveValue("OFF");
    expect(screen.getByLabelText("Video failed on E-mail")).toHaveValue("DAILY");
    fireEvent.click(screen.getByTestId("notify-all-email"));
    expect(await screen.findByText("Every alert now goes by e-mail at once.")).toBeInTheDocument();
    expect(screen.getByLabelText("Growth suggestions ready on E-mail")).toHaveValue("NONE");
    expect(screen.getByLabelText("Video failed on E-mail")).toHaveValue("NONE");
    expect(screen.getByLabelText("Growth suggestions ready on Telegram")).toHaveValue("DAILY"); // others untouched
  });

  it("deliveries: empty state, then the log with failures", async () => {
    resetTestApi();
    renderAt("/notifications?tab=deliveries");
    expect(await screen.findByText(/Nothing sent outside TubeForge yet/)).toBeInTheDocument();
    resetTestApi({
      deliveries: [
        {
          id: "d-1",
          channel: "TELEGRAM",
          state: "FAILED",
          attempts: 5,
          last_error: "Telegram had a problem (HTTP 502).",
          sent_at: null,
          next_attempt_at: null,
          title: "Video failed",
          event_type: "render.failed",
          severity: "WARNING",
          created_at: "2026-12-21T07:00:00Z",
        },
      ],
    });
    fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
    const row = await screen.findByTestId("notify-delivery-row");
    expect(row).toHaveTextContent("Failed");
    expect(row).toHaveTextContent("5 tries");
    expect(row).toHaveTextContent("HTTP 502");
  });
});
