import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../lib/api/errors";
import { RecoveryQuarantinePanel, type RecoveryState } from "../RecoveryQuarantinePanel";
import { SpaceBackupSection } from "../SpaceBackupSection";

// UIEB-EP: the recovery quarantine acknowledgement and one space's backup and restore controls (superadmin).
const api = vi.hoisted(() => ({ staffRequest: vi.fn(), list: vi.fn(), restores: vi.fn(), backup: vi.fn(), start: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));
vi.mock("../spaceRestoreApi", async original => ({ ...(await original<object>()), listSpaceBackups: api.list, listSpaceRestores: api.restores,
  requestSpaceBackup: api.backup, startSpaceRestore: api.start }));
vi.mock("../SpaceRestoreFlow", () => ({ SpaceRestoreFlow: ({ restoreId }: { restoreId: string }) => <p>Restore flow {restoreId}</p> }));

function client() { return new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } }); }
beforeEach(() => { for (const mock of Object.values(api)) mock.mockReset(); });

describe("recovery quarantine", () => {
  const state: RecoveryState = { mode: "quarantined", quarantine_reason: "A restore finished with warnings.", quarantined_at: null, residual_risk: "Two uploads could not be verified." };
  const show = (onAcknowledged = vi.fn()) => { render(<MemoryRouter><QueryClientProvider client={client()}><RecoveryQuarantinePanel state={state} onAcknowledged={onAcknowledged} /></QueryClientProvider></MemoryRouter>); return onAcknowledged; };
  it("names the reason and the exact residual risk, and lifting is off until it is accepted", () => {
    show();
    expect(screen.getByText("A restore finished with warnings.")).toBeVisible();
    expect(screen.getByText("Two uploads could not be verified.")).toBeVisible();
    // Blocked with its reason: focusable (aria-disabled), and a click lifts nothing.
    expect(screen.getByRole("button", { name: "Lift quarantine" })).toHaveAttribute("aria-disabled", "true");
    fireEvent.click(screen.getByRole("button", { name: "Lift quarantine" }));
    expect(api.staffRequest).not.toHaveBeenCalled();
  });
  it("accepting sends that exact risk text back and hands the new state to the caller", async () => {
    api.staffRequest.mockResolvedValue({ ...state, mode: "normal" });
    const done = show();
    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.click(screen.getByRole("button", { name: "Lift quarantine" }));
    await waitFor(() => expect(done).toHaveBeenCalled());
    expect(done.mock.calls[0][0]).toEqual({ ...state, mode: "normal" });
    expect(JSON.parse(api.staffRequest.mock.calls[0][1].body)).toEqual({ acknowledgement: "Two uploads could not be verified." });
  });
  it("a refusal (the risk text changed meanwhile) shows the server's sentence and does not lift", async () => {
    api.staffRequest.mockRejectedValue(new StructuredApiError(409, { detail: "The residual risk changed. Reload and review it.", code: "risk_changed" }));
    const done = show();
    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.click(screen.getByRole("button", { name: "Lift quarantine" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The residual risk changed. Reload and review it.");
    expect(done).not.toHaveBeenCalled();
  });
  it("acknowledges once while the request is in flight", async () => {
    let finish: (value: unknown) => void = () => undefined;
    api.staffRequest.mockReturnValue(new Promise(resolve => { finish = resolve; }));
    show();
    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.click(screen.getByRole("button", { name: "Lift quarantine" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Acknowledging…" })).toBeDisabled());
    expect(api.staffRequest).toHaveBeenCalledTimes(1);
    finish({ ...state, mode: "normal" });
  });
});

describe("a space's backups and restores", () => {
  const point = (over: object = {}) => ({ id: "a1", status: "available", trigger: "nightly", created_at: "2026-11-01T00:00:00Z", completed_at: "2026-11-01T00:05:00Z", size_bytes: 2097152, restorable_in_app: true, ...over });
  function show(points: unknown[] = [point()], restores: unknown[] = []) {
    api.list.mockResolvedValue(points); api.restores.mockResolvedValue(restores);
    const c = client(); const spy = vi.spyOn(c, "invalidateQueries");
    render(<MemoryRouter><QueryClientProvider client={c}><SpaceBackupSection makerspaceId={7} /></QueryClientProvider></MemoryRouter>);
    return spy;
  }
  it("no restore points: says so and points to Back up now", async () => {
    show([]);
    expect(await screen.findByText(/No restore points for this space yet/)).toBeVisible();
  });
  it("a point that cannot be restored here says so instead of offering Restore", async () => {
    show([point({ restorable_in_app: false })]);
    expect(await screen.findByText("Not restorable here")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Restore…" })).toBeNull();
  });
  it("Back up now starts a backup and reloads the restore points", async () => {
    const started = point({ id: "a2", status: "running", trigger: "on_demand", completed_at: null });
    api.backup.mockResolvedValue(started);
    const spy = show();
    await screen.findByRole("button", { name: "Restore…" });
    api.list.mockResolvedValue([started, point()]);
    fireEvent.click(screen.getByRole("button", { name: "Back up now" }));
    expect(await screen.findByText("Backup in progress.")).toHaveRole("status");
    expect(await screen.findByRole("button", { name: "Back up now" })).toBeDisabled();
    expect(api.backup).toHaveBeenCalledExactlyOnceWith(7);
    expect(spy).toHaveBeenCalledWith({ queryKey: ["space-backups", 7] });
  });
  it("Restore opens the restore flow for the operation it started and reloads the restores", async () => {
    api.start.mockResolvedValue({ id: "op-9" });
    const spy = show();
    fireEvent.click(await screen.findByRole("button", { name: "Restore…" }));
    expect(await screen.findByText("Restore flow op-9")).toBeVisible();
    expect(api.start).toHaveBeenCalledWith(7, "a1");
    expect(spy).toHaveBeenCalledWith({ queryKey: ["space-restores", 7] });
  });
  it("while a restore is running no second one can be started", async () => {
    show([point()], [{ id: "op-1", stage: "applying", created_at: "2026-11-02T00:00:00Z", finished_at: null, error_detail: "" }]);
    expect(await screen.findByText("Restore in progress")).toBeVisible();
    expect(screen.getByRole("button", { name: "Restore…" })).toBeDisabled();
  });
  it("a refused restore start shows the server's sentence", async () => {
    api.start.mockRejectedValue(new StructuredApiError(409, { detail: "This backup was made by a newer version.", code: "version_mismatch" }));
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Restore…" }));
    expect(await screen.findByText("This backup was made by a newer version.")).toBeVisible();
  });
  it("Back up now sends once while it is starting", async () => {
    let finish: (value: unknown) => void = () => undefined;
    api.backup.mockReturnValue(new Promise(resolve => { finish = resolve; }));
    show();
    await screen.findByRole("button", { name: "Restore…" });
    fireEvent.click(screen.getByRole("button", { name: "Back up now" }));
    await waitFor(() => expect(screen.getByRole("button", { name: /Starting backup/ })).toBeDisabled());
    expect(api.backup).toHaveBeenCalledTimes(1);
    finish({});
  });
});
