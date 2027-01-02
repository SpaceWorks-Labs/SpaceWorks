import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { BackupArchiveRows } from "./BackupArchiveRows";
import { BackupRestoreDialog } from "./BackupRestoreDialog";

const OLD = "1.0.0-main.7.abcdef012345";
const archive = (over: object) => ({ id: "a1", scope: "deployment", status: "available", size_bytes: 1048576,
  created_at: "2026-12-01T10:00:00Z", failure_detail: "", made_with_release: OLD, restores_on_this_release: true,
  release_command: "", ...over }) as never;
const other = archive({ restores_on_this_release: false, release_command: `curl -fsSL x | sh -s -- --version ${OLD}` });

it("names the release of each whole-server backup, and the command when this server runs another", () => {
  const { rerender } = render(<BackupArchiveRows rows={[archive({})]} onDownload={vi.fn()} />);
  expect(screen.getByText(`Restores only on release ${OLD}, which made it.`)).toBeInTheDocument();
  expect(screen.queryByText(/This server runs another release/)).toBeNull();
  rerender(<BackupArchiveRows rows={[other]} onDownload={vi.fn()} />);
  expect(screen.getByText(/Get the right one on the server first/)).toBeInTheDocument();
  expect(screen.getByText(`curl -fsSL x | sh -s -- --version ${OLD}`)).toBeInTheDocument();
  expect(screen.getByText(/Use a new, empty server/)).toBeInTheDocument();
});

it("says nothing about the release of a one-space backup", () => {
  render(<BackupArchiveRows rows={[archive({ scope: "makerspace", restores_on_this_release: null })]} onDownload={vi.fn()} />);
  expect(screen.queryByText(/Restores only on release/)).toBeNull();
});

it("shows a backup without lost files as complete with a warning", () => {
  const { rerender } = render(<BackupArchiveRows rows={[archive({ files_missing: 3 })]} onDownload={vi.fn()} />);
  expect(screen.getByText("Complete, 3 files missing")).toBeInTheDocument();
  expect(screen.queryByText("Available")).toBeNull();
  expect(screen.getByRole("button", { name: "Download" })).toBeEnabled();
  rerender(<BackupArchiveRows rows={[archive({ files_missing: 0 })]} onDownload={vi.fn()} />);
  expect(screen.getByText("Available")).toBeInTheDocument();
});

it("does not start a restore that needs another release", () => {
  const onRestore = vi.fn();
  render(<BackupRestoreDialog archives={[other]} pending={false} error={null} onCancel={vi.fn()} onRestore={onRestore} />);
  fireEvent.change(screen.getByLabelText("Type deployment to confirm"), { target: { value: "deployment" } });
  const start = screen.getByRole("button", { name: /Start restore/ });
  expect(start).toHaveAttribute("aria-disabled", "true");
  fireEvent.click(start);
  expect(onRestore).not.toHaveBeenCalled();
});
