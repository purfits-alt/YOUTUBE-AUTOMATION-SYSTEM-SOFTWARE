import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { createMemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";
import { App, makeQueryClient } from "../app/App";
import { routes } from "../app/routes";
import type { NotificationOut } from "../lib/api/client";
import { resetTestApi } from "../mocks/testApi";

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
});
