import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { createMemoryRouter } from "react-router";
import { describe, expect, it, vi } from "vitest";
import { App, makeQueryClient } from "../app/App";
import { routes } from "../app/routes";
import { resetTestApi } from "../mocks/testApi";

function renderSettings() {
  render(
    <App
      router={createMemoryRouter(routes, { initialEntries: ["/settings"] })}
      queryClient={makeQueryClient()}
    />,
  );
}

describe("Settings › Backups (Phase 15 step A)", () => {
  it("shows the last backup, the next one, and backs up now", async () => {
    resetTestApi();
    renderSettings();
    const card = await screen.findByTestId("settings-backups");
    await waitFor(() => expect(within(card).getByTestId("backup-summary")).toHaveTextContent("Last backup:"));
    expect(within(card).getByTestId("backup-summary")).toHaveTextContent("Next automatic backup:");
    expect(card).toHaveTextContent("14 daily + 8 weekly");
    const row = within(card).getByTestId("backup-row");
    expect(row).toHaveTextContent("db-daily-20261225-220000.dump");
    expect(row).toHaveTextContent("daily 12.0 MB");
    expect(row).toHaveTextContent("Done");
    fireEvent.click(within(card).getByTestId("backup-now"));
    expect(await screen.findByText("Backup started.")).toBeInTheDocument();
  });

  it("runs a restore test and shows that it passed", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    resetTestApi();
    renderSettings();
    const card = await screen.findByTestId("settings-backups");
    fireEvent.click(await within(card).findByTestId("backup-test"));
    expect(await screen.findByText("Restore test started.")).toBeInTheDocument();
    vi.advanceTimersByTime(3500);
    await waitFor(() =>
      expect(within(card).getByTestId("backup-row")).toHaveTextContent("Restore test passed"),
    );
    expect(within(card).getByTestId("backup-row")).toHaveTextContent("3 secret(s) opened with this key.");
    vi.useRealTimers();
  });

  it("key file: passphrase twice, 12+ characters, then a download; the passphrase is never shown", async () => {
    resetTestApi();
    const created = vi.fn(() => "blob:key");
    const revoked = vi.fn();
    Object.assign(URL, { createObjectURL: created, revokeObjectURL: revoked });
    const clicked = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
    renderSettings();
    const key = await screen.findByTestId("backup-key");
    expect(key).toHaveTextContent("No key file made yet");
    expect(key).toHaveTextContent("key a1b2c3d4e5f60718");
    const [pass, repeat] = within(key).getAllByLabelText(/passphrase/i);
    if (!pass || !repeat) throw new Error("no passphrase fields");
    expect(pass).toHaveAttribute("type", "password");

    fireEvent.input(pass, { target: { value: "short" } });
    fireEvent.click(within(key).getByTestId("backup-key-save"));
    expect(await within(key).findByText("Use at least 12 characters.")).toBeInTheDocument();

    fireEvent.input(pass, { target: { value: "blue river 2026 lantern" } });
    fireEvent.input(repeat, { target: { value: "blue river 2026 lanterm" } });
    fireEvent.click(within(key).getByTestId("backup-key-save"));
    expect(await within(key).findByText("The two passphrases are different.")).toBeInTheDocument();

    fireEvent.input(repeat, { target: { value: "blue river 2026 lantern" } });
    fireEvent.click(within(key).getByTestId("backup-key-save"));
    expect(await screen.findByText(/Key file downloaded/)).toBeInTheDocument();
    expect(created).toHaveBeenCalledOnce();
    expect(clicked).toHaveBeenCalledOnce();
    await waitFor(() => expect(key).toHaveTextContent("Last key file made"));
    expect(document.body).not.toHaveTextContent("blue river 2026 lantern");
    clicked.mockRestore();
  });
});
