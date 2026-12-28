import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { createMemoryRouter } from "react-router";
import { describe, expect, it, vi } from "vitest";
import { App, makeQueryClient } from "../app/App";
import { routes } from "../app/routes";
import { backupsMock, resetTestApi } from "../mocks/testApi";

function renderSettings() {
  render(
    <App
      router={createMemoryRouter(routes, { initialEntries: ["/settings#backups"] })}
      queryClient={makeQueryClient()}
    />,
  );
}

describe("Settings › Backups (Phase 15 step A)", () => {
  it("a long backup history shows 6 rows, then folds (owner rule 2026-12-28)", async () => {
    const base = backupsMock();
    const one = base.items[0];
    if (!one) throw new Error("the backups mock has a row");
    const items = Array.from({ length: 10 }, (_, i) => ({
      ...one,
      id: `b-${i}`,
      file_name: `db-daily-${i}.dump`,
    }));
    resetTestApi({ backups: { ...base, items } });
    renderSettings();
    const card = await screen.findByTestId("settings-backups");
    await waitFor(() => expect(within(card).getAllByTestId("backup-row")).toHaveLength(6));
    const more = within(card).getByRole("button", { name: "Show 4 more (all 10)" });
    expect(more).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(more);
    expect(within(card).getAllByTestId("backup-row")).toHaveLength(10);
    fireEvent.click(within(card).getByRole("button", { name: "Show fewer" }));
    expect(within(card).getAllByTestId("backup-row")).toHaveLength(6);
  });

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

  it("folders: main and extra copy, a bad path is refused, the restore command can be copied", async () => {
    resetTestApi();
    const wrote = vi.fn(() => Promise.resolve());
    Object.assign(navigator, { clipboard: { writeText: wrote } });
    renderSettings();
    const folders = await screen.findByTestId("backup-folders");
    expect(folders).toHaveTextContent("No extra copy yet");
    const copyInput = within(folders).getByTestId("backup-copy-input");
    fireEvent.input(copyInput, { target: { value: "TubeForge backups" } });
    fireEvent.click(within(folders).getByTestId("backup-folders-save"));
    expect(await screen.findByText("Start with a drive, for example E:\\.")).toBeInTheDocument();
    fireEvent.input(copyInput, { target: { value: "E:\\TubeForge backups" } });
    fireEvent.click(within(folders).getByTestId("backup-folders-save"));
    expect(await screen.findByText("Saved.")).toBeInTheDocument();
    await waitFor(() => expect(folders).toHaveTextContent("Extra copy goes to: E:\\TubeForge backups"));

    const row = screen.getByTestId("backup-row");
    expect(row).toHaveTextContent("Saved in D:\\YOUTUBE AUTOMATION SYSTEM SOFTWARE\\data\\backups");
    const command = within(row).getByTestId("backup-restore-command");
    expect(command).toHaveTextContent('tubeforge.ps1 restore -File "D:\\YOUTUBE');
    fireEvent.click(within(within(row).getByTestId("backup-restore-how")).getByText("Copy"));
    await waitFor(() => expect(wrote).toHaveBeenCalledWith(command.textContent));
  });

  it("lists backups found in the folders and adds one with a test", async () => {
    resetTestApi();
    renderSettings();
    const found = await screen.findByTestId("backup-found");
    expect(found).toHaveTextContent("db-manual-20261101-090000.dump");
    expect(found).toHaveTextContent("main folder");
    fireEvent.click(within(found).getByTestId("backup-found-test"));
    expect(await screen.findByText("Restore test started.")).toBeInTheDocument();
  });

  it("folds its sections and keeps only the newest backups when asked", async () => {
    resetTestApi();
    renderSettings();
    const list = await screen.findByTestId("backup-list");
    expect(list).toHaveAttribute("open");
    expect(list).toHaveTextContent("Your backups(1)");
    expect(screen.getByTestId("backup-folders")).not.toHaveAttribute("open");
    expect(screen.getByTestId("backup-key")).toHaveAttribute("open"); // no key file yet: open

    const keep = screen.getByTestId("backup-keep");
    expect(keep).not.toHaveAttribute("open");
    fireEvent.change(within(keep).getByTestId("backup-keep-select"), { target: { value: "5" } });
    fireEvent.click(within(keep).getByTestId("backup-keep-save"));
    expect(await screen.findByText("Saved. Keeps the newest 5.")).toBeInTheDocument();
    await waitFor(() =>
      expect(screen.getByTestId("settings-backups")).toHaveTextContent("Keeps the newest 5 backups"),
    );
  });

  it("deletes a backup after asking, but never the only one", async () => {
    resetTestApi();
    renderSettings();
    const row = await screen.findByTestId("backup-row");
    fireEvent.click(within(row).getByTestId("backup-delete"));
    const dialog = await screen.findByTestId("backup-delete-dialog");
    expect(dialog).toHaveTextContent("db-daily-20261225-220000.dump and its extra copy are deleted");
    fireEvent.click(within(dialog).getByRole("button", { name: "Delete" }));
    expect(await screen.findByText("Make a new backup first, then delete this one.")).toBeInTheDocument();
    expect(screen.getByTestId("backup-row")).toBeInTheDocument();
  });
});
