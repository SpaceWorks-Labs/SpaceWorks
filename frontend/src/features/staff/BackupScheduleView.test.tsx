import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { BackupScheduleView } from "./BackupScheduleView";
import { getBackupSchedule } from "./spaceRestoreApi";

vi.mock("./spaceRestoreApi", () => ({ getBackupSchedule: vi.fn() }));

function show(over: object) {
  vi.mocked(getBackupSchedule).mockResolvedValue({ automatic_backups_enabled: true, server_restore_key_configured: true, spaces: [], spaces_missed: 0,
    platform_nightly: "00:05", spaces_nightly: "01:00", daily_keep_days: 7, weekly_keep_weeks: 4, on_demand_keep_days: 30, ...over } as never);
  render(<QueryClientProvider client={new QueryClient()}><BackupScheduleView onPickSpace={vi.fn()} /></QueryClientProvider>);
}

it("says in plain words how to add a missing restore key (persona-fx-backup F3)", async () => {
  show({ server_restore_key_configured: false, automatic_backups_enabled: false });
  expect(await screen.findByText(/Run the installer again and choose Update to add it/)).toBeVisible();
  expect(screen.getByRole("link", { name: /How to update/ })).toBeVisible();
  expect(screen.getByText("Automatic backups are off.")).toBeVisible();
});

it("says nothing about a key that is there", async () => {
  show({});
  expect(await screen.findByText("Automatic backups are on.")).toBeVisible();
  expect(screen.queryByText(/restore key/)).not.toBeInTheDocument();
});

it("says why a space that moved is not backed up instead of showing a missed night (F74)", async () => {
  show({ spaces: [{ makerspace_id: 1, slug: "left", name: "Left", last_nightly_at: null, last_backup_at: null, not_backed_up_here: true }] });
  expect(await screen.findByText("Not backed up here: it is being moved or has moved.")).toBeVisible();
});

it("says what to do about a move that stopped (F83)", async () => {
  show({ spaces: [{ makerspace_id: 1, slug: "stuck", name: "Stuck", last_nightly_at: null, last_backup_at: null, move_stopped: true }] });
  expect(await screen.findByText(/Finish the move, or reopen the space/)).toBeVisible();
});
