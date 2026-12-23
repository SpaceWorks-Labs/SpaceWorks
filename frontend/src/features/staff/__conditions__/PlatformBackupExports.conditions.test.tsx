import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../lib/api/errors";
import { BackupRestorePanel } from "../BackupRestorePanel";
import { DataExportsPanel } from "../DataExportsPanel";

// UI-GAP-PLAT: the platform backup page (host mode, superadmin) and a space's data export.
const mocks = vi.hoisted(() => ({
  dash: vi.fn(), list: vi.fn(), create: vi.fn(), download: vi.fn(), restores: vi.fn(), settings: vi.fn(), start: vi.fn(),
  exportsList: vi.fn(), exportRequest: vi.fn(), exportDownload: vi.fn(),
}));
vi.mock("../platformMonitoringApi", () => ({ getPlatformDashboard: mocks.dash }));
vi.mock("../backupApi", async original => ({ ...(await original<object>()), listDeploymentBackups: mocks.list,
  requestDeploymentBackup: mocks.create, issueBackupDownload: mocks.download, listRestores: mocks.restores,
  getBackupSettings: mocks.settings, requestRestore: mocks.start }));
vi.mock("../dataExportsApi", () => ({ listDataExports: mocks.exportsList, requestDataExport: mocks.exportRequest,
  issueDataExportDownload: mocks.exportDownload }));
vi.mock("../BackupScheduleSettings", () => ({ BackupScheduleSettings: () => <p>Host backup schedule</p> }));
vi.mock("../BackupScheduleView", () => ({ BackupScheduleView: () => <p>Schedule view</p> }));
vi.mock("../SpaceBackupSection", () => ({ SpaceBackupSection: () => <p>Space restore points</p> }));
vi.mock("../SelfHostMoveCard", () => ({ SelfHostMoveCard: () => <p>Move to self-host card</p> }));
vi.mock("../panels/DashboardArchiveStatus", () => ({ BackupStatusCard: () => <p>Last backup card</p> }));
vi.mock("../spaceRestoreApi", () => ({ getBackupSchedule: vi.fn().mockResolvedValue({ spaces: [] }) }));

const archive = (over: object = {}) => ({ id: "a1", scope: "deployment", makerspace: null, status: "available", manifest: {}, size_bytes: 10,
  age_encrypted: true, failure_detail: "", expires_at: null, created_at: "2026-11-01T00:00:00Z", completed_at: "2026-11-01T00:01:00Z",
  purge_warning: "", trigger: "on_demand", format: "tar", restorable_in_app: false, ...over });
function client() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return { qc, invalidate: vi.spyOn(qc, "invalidateQueries") };
}
function backup(mode: "host" | "managed", isSuperadmin: boolean, archives: object[] = []) {
  mocks.dash.mockResolvedValue({ deployment: { mode, profile: "full", scanner: "none", media_validation_available: true } });
  mocks.list.mockResolvedValue(archives);
  mocks.restores.mockResolvedValue([]);
  mocks.settings.mockResolvedValue({ automatic_backups_enabled: false, retention_days: 30 });
  const { qc, invalidate } = client();
  render(<QueryClientProvider client={qc}><BackupRestorePanel makerspaceId={isSuperadmin ? undefined : 3} isSuperadmin={isSuperadmin} /></QueryClientProvider>);
  return invalidate;
}
beforeEach(() => { Object.values(mocks).forEach(mock => mock.mockReset()); });

describe("backup and restore by role and deployment mode", () => {
  it("a space manager sees the last-backup line and the self-host card, never an archive or restore control", async () => {
    backup("host", false);
    expect(await screen.findByText("Last backup card")).toBeVisible();
    expect(screen.getByText("Move to self-host card")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Create full deployment archive" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Restore from a backup…" })).toBeNull();
    expect(mocks.list).not.toHaveBeenCalled();
  });
  it("a superadmin on a host with no archive cannot restore and is told to create one first", async () => {
    backup("host", true);
    const restore = await screen.findByRole("button", { name: "Restore from a backup…" });
    // Blocked with a visible reason: focusable (aria-disabled), and a click opens no restore dialog.
    expect(restore).toHaveAttribute("aria-disabled", "true");
    expect(await screen.findByText("Create a full deployment archive before restoring.")).toBeInTheDocument();
    expect(restore).toHaveAccessibleDescription("Create a full deployment archive before restoring.");
    fireEvent.click(restore);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });
  it("an available archive enables Restore, which names that it replaces live data", async () => {
    backup("host", true, [archive()]);
    await waitFor(() => expect(screen.getByRole("button", { name: "Restore from a backup…" })).not.toHaveAttribute("aria-disabled"));
    expect(screen.getByRole("button", { name: "Restore from a backup…" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Restore from a backup…" })).not.toHaveAttribute("aria-disabled");
    expect(screen.getByText(/A restore replaces live deployment data/)).toBeVisible();
  });
  it("a failed archive does not count as restorable", async () => {
    backup("host", true, [archive({ status: "failed", failure_detail: "disk full" })]);
    await screen.findByText("Host backup schedule");
    expect(screen.getByRole("button", { name: "Restore from a backup…" })).toHaveAttribute("aria-disabled", "true");
  });
  it("creating an archive sends one POST while the first is pending, then reloads the archive list", async () => {
    let finish: (value: unknown) => void = () => undefined;
    mocks.create.mockReturnValue(new Promise(resolve => { finish = resolve; }));
    const invalidate = backup("host", true);
    const create = await screen.findByRole("button", { name: "Create full deployment archive" });
    fireEvent.click(create);
    await waitFor(() => expect(screen.getByRole("button", { name: /Requesting/ })).toBeDisabled());
    fireEvent.click(screen.getByRole("button", { name: /Requesting/ }));
    expect(mocks.create).toHaveBeenCalledTimes(1);
    finish({ id: "a2", status: "pending" });
    await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: ["deployment-backups"] }));
  });
  it("a refused archive request shows the server's sentence in an alert", async () => {
    mocks.create.mockRejectedValue(new StructuredApiError(409, { detail: "A backup is already running.", code: "backup_in_progress" }));
    backup("host", true);
    fireEvent.click(await screen.findByRole("button", { name: "Create full deployment archive" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("A backup is already running.");
  });
  it("a refused download link shows the server's sentence in an alert", async () => {
    mocks.download.mockRejectedValue(new StructuredApiError(410, { detail: "This archive has expired.", code: "archive_expired" }));
    backup("host", true, [archive()]);
    fireEvent.click(await screen.findByRole("button", { name: /Download/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("This archive has expired.");
  });
  it("a managed deployment shows its recovery notice and none of the host controls", async () => {
    backup("managed", true);
    await waitFor(() => expect(mocks.dash).toHaveBeenCalled());
    expect(screen.queryByRole("button", { name: "Create full deployment archive" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Restore from a backup…" })).toBeNull();
    expect(mocks.list).not.toHaveBeenCalled();
  });
});

const job = (over: object = {}) => ({ id: "j1", fidelity: "REDACTED", status: "available", manifest: { total_rows: 12 }, failure_code: "", failure_detail: "",
  snapshot_at: null, completed_at: null, expires_at: "2999-01-01T00:00:00Z", created_at: "2026-11-01T00:00:00Z", ...over });
function exportsPanel(rows: object[]) {
  mocks.exportsList.mockResolvedValue(rows);
  const { qc, invalidate } = client();
  render(<QueryClientProvider client={qc}><DataExportsPanel makerspaceId={7} /></QueryClientProvider>);
  return invalidate;
}

describe("data export by job state", () => {
  it("no exports yet: the empty line shows and Request export is offered", async () => {
    exportsPanel([]);
    expect(await screen.findByText(/No exports yet/)).toBeVisible();
    await waitFor(() => { expect(screen.getByRole("button", { name: "Request export" })).toBeEnabled(); expect(screen.getByRole("button", { name: "Request export" })).not.toHaveAttribute("aria-disabled"); });
  });
  it("a ready export shows its row count and a Download button", async () => {
    exportsPanel([job()]);
    expect(await screen.findByText("Ready")).toBeVisible();
    expect(screen.getByText(/12 rows/)).toBeVisible();
    expect(screen.getByRole("button", { name: "Download" })).toBeVisible();
  });
  it("an export being built disables Request export and says why", async () => {
    exportsPanel([job({ status: "running", manifest: {} })]);
    expect(await screen.findByText("Building snapshot")).toBeVisible();
    const request = screen.getByRole("button", { name: "Request export" });
    expect(request).toHaveAttribute("aria-disabled", "true");
    expect(request).toHaveAccessibleDescription(/.+/);
    expect(screen.queryByRole("button", { name: "Download" })).toBeNull();
  });
  it("a failed export reads the plain reason in an alert and still allows a new request", async () => {
    exportsPanel([job({ status: "failed", failure_code: "deadline_exceeded" })]);
    expect(await screen.findByRole("alert")).toHaveTextContent("This export took too long. Try again at a quieter time.");
    expect(screen.getByRole("button", { name: "Request export" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Request export" })).not.toHaveAttribute("aria-disabled");
  });
  it("the member-data disclosure is open before the first request and can be hidden", async () => {
    exportsPanel([]);
    expect(await screen.findByText("Read this disclosure before requesting an export")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: /^Hide what's included/ }));
    expect(screen.queryByText("Read this disclosure before requesting an export")).toBeNull();
  });
  it("requesting sends one POST while pending, then reloads the history", async () => {
    let finish: (value: unknown) => void = () => undefined;
    mocks.exportRequest.mockReturnValue(new Promise(resolve => { finish = resolve; }));
    const invalidate = exportsPanel([]);
    const request = await screen.findByRole("button", { name: "Request export" });
    await waitFor(() => { expect(request).toBeEnabled(); expect(request).not.toHaveAttribute("aria-disabled"); });
    fireEvent.click(request);
    await waitFor(() => expect(screen.getByRole("button", { name: /Requesting/ })).toBeDisabled());
    fireEvent.click(screen.getByRole("button", { name: /Requesting/ }));
    expect(mocks.exportRequest).toHaveBeenCalledTimes(1);
    finish(job({ status: "pending", manifest: {} }));
    await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: ["data-exports", 7] }));
  });
  it("a refused request shows the server's sentence in an alert", async () => {
    mocks.exportRequest.mockRejectedValue(new StructuredApiError(409, { detail: "An export is already being built.", code: "export_in_progress" }));
    exportsPanel([]);
    const request = await screen.findByRole("button", { name: "Request export" });
    await waitFor(() => { expect(request).toBeEnabled(); expect(request).not.toHaveAttribute("aria-disabled"); });
    fireEvent.click(request);
    expect(await screen.findByRole("alert")).toHaveTextContent("An export is already being built.");
  });
  it("a refused download link shows the server's sentence in an alert", async () => {
    mocks.exportDownload.mockRejectedValue(new StructuredApiError(410, { detail: "This export has expired.", code: "expired" }));
    exportsPanel([job()]);
    fireEvent.click(await screen.findByRole("button", { name: "Download" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("This export has expired.");
  });
});
