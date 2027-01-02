import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../lib/api/errors";
import { SpacePacksPanel } from "../SpacePacksPanel";
import { SpaceRestoreFlow } from "../SpaceRestoreFlow";
import { IGNORE_ANNOUNCER } from "../../../test/announcer";
// Decision 2178: the always-mounted announcer region repeats status text; these queries read the screen's own node.

// UIEB-EP: the per-space restore flow (preview, typed slug, confirm, abort, progress) and space packs (export,
// preview, apply, save profile). Mocked at the feature APIs.
const api = vi.hoisted(() => ({ get: vi.fn(), confirm: vi.fn(), abort: vi.fn(), exportPack: vi.fn(), importPack: vi.fn(), saveProfile: vi.fn(), listProfiles: vi.fn() }));
vi.mock("../spaceRestoreApi", async original => ({ ...(await original<object>()), getSpaceRestore: api.get, confirmSpaceRestore: api.confirm, abortSpaceRestore: api.abort }));
vi.mock("../spacePacksApi", async original => ({ ...(await original<object>()), exportSpacePack: api.exportPack, importSpacePack: api.importPack,
  savePackProfile: api.saveProfile, listPackProfiles: api.listProfiles }));

function client() { return new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } }); }
beforeEach(() => { for (const mock of Object.values(api)) mock.mockReset(); api.listProfiles.mockResolvedValue({ count: 0, next: null, previous: null, results: [] }); });

const restore = (over: object = {}) => ({ id: "r1", makerspace: 7, makerspace_slug: "north-lab", makerspace_name: "North Lab", stage: "preview_ready", blocked: false,
  preview: { snapshot_at: "2026-11-01T00:00:00Z", totals: { removed_rows: 4, added_rows: 2 }, memberships: { removed: 1, restored: 0 }, accounts: {}, models: [], money_after_restore_point: [], blocking_count: 0 },
  progress: {}, report: {}, error_detail: "", ...over });
function flow(op = restore()) {
  api.get.mockResolvedValue(op);
  const c = client(); const spy = vi.spyOn(c, "invalidateQueries"); const onClose = vi.fn();
  render(<MemoryRouter><QueryClientProvider client={c}><SpaceRestoreFlow restoreId="r1" onClose={onClose} /></QueryClientProvider></MemoryRouter>);
  return { spy, onClose };
}
const slugBox = async () => screen.findByRole("textbox");

describe("space restore by stage", () => {
  it("preview ready: confirm stays off until the exact slug is typed", async () => {
    flow();
    const box = await slugBox();
    // Blocked with its reason: focusable (aria-disabled), and a click confirms nothing.
    const restoreButton = () => screen.getByRole("button", { name: "Restore this space" });
    expect(restoreButton()).toHaveAttribute("aria-disabled", "true");
    fireEvent.change(box, { target: { value: "north" } });
    expect(restoreButton()).toHaveAttribute("aria-disabled", "true");
    fireEvent.click(restoreButton());
    expect(api.confirm).not.toHaveBeenCalled();
    fireEvent.change(box, { target: { value: "north-lab" } });
    expect(restoreButton()).toBeEnabled();
    expect(restoreButton()).not.toHaveAttribute("aria-disabled");
  });
  it("a blocked restore says why and cannot be confirmed even with the slug", async () => {
    flow(restore({ blocked: true, preview: { ...restore().preview, blocking_count: 3 } }));
    fireEvent.change(await slugBox(), { target: { value: "north-lab" } });
    expect(screen.getByText("This restore is blocked.")).toBeVisible();
    expect(screen.getByRole("button", { name: "Restore this space" })).toHaveAttribute("aria-disabled", "true");
    fireEvent.click(screen.getByRole("button", { name: "Restore this space" }));
    expect(api.confirm).not.toHaveBeenCalled();
  });
  it("confirming sends the typed slug and reloads the space's restores", async () => {
    api.confirm.mockResolvedValue(restore({ stage: "applying", progress: { percent: 10, step: "safety_backup" } }));
    const { spy } = flow();
    fireEvent.change(await slugBox(), { target: { value: "north-lab" } });
    fireEvent.click(screen.getByRole("button", { name: "Restore this space" }));
    await waitFor(() => expect(api.confirm).toHaveBeenCalledWith("r1", "north-lab", false));
    await waitFor(() => expect(spy).toHaveBeenCalledWith({ queryKey: ["space-restores", 7] }));
    expect(await screen.findByText(/taking a safety backup/, { ignore: IGNORE_ANNOUNCER })).toBeVisible();
  });
  it("a stage that moved on (stage_conflict) shows the sentence and reloads where the restore is now", async () => {
    api.confirm.mockRejectedValue(new StructuredApiError(409, { detail: "This restore is not waiting for confirmation.", code: "stage_conflict" }));
    flow();
    fireEvent.change(await slugBox(), { target: { value: "north-lab" } });
    fireEvent.click(screen.getByRole("button", { name: "Restore this space" }));
    expect(await screen.findByText(/not waiting for confirmation/)).toBeVisible();
    await waitFor(() => expect(api.get.mock.calls.length).toBeGreaterThan(1));
    expect(screen.queryByText("stage_conflict")).toBeNull();
  });
  it("cancelling aborts the restore and reloads", async () => {
    api.abort.mockResolvedValue(restore({ stage: "aborted" }));
    flow();
    await slugBox();
    fireEvent.click(screen.getByRole("button", { name: "Cancel this restore" }));
    await waitFor(() => expect(api.abort).toHaveBeenCalledWith("r1"));
    expect(await screen.findByText("This restore was cancelled.")).toBeVisible();
  });
  it("applying shows progress and offers no cancel; completed says what was kept; failed says nothing changed", async () => {
    flow(restore({ stage: "applying", progress: { percent: 40, step: "objects" } }));
    expect(await screen.findByText("Restoring · 40%")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Cancel this restore" })).toBeNull();
  });
  it("a completed restore says it is back at its restore point", async () => {
    flow(restore({ stage: "completed", report: { objects_restored: 5, money_after_restore_point: [] } }));
    expect(await screen.findByText("Restored.")).toBeVisible();
  });
  it("a failed restore says nothing was changed", async () => {
    flow(restore({ stage: "failed", error_detail: "The archive could not be read." }));
    expect(await screen.findByText(/The archive could not be read\. Nothing was changed\./)).toBeVisible();
  });
  it("confirm sends once while it is starting", async () => {
    let finish: (value: unknown) => void = () => undefined;
    api.confirm.mockReturnValue(new Promise(resolve => { finish = resolve; }));
    flow();
    fireEvent.change(await slugBox(), { target: { value: "north-lab" } });
    fireEvent.click(screen.getByRole("button", { name: "Restore this space" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Starting…" })).toBeDisabled());
    expect(api.confirm).toHaveBeenCalledTimes(1);
    finish(restore({ stage: "applying" }));
  });
});

describe("space packs", () => {
  const pack = { format: "spaceworks-space-pack", version: 1, configuration: {}, checksum: "c" };
  function show(isSuperadmin = false) {
    const c = client(); const spy = vi.spyOn(c, "invalidateQueries");
    render(<MemoryRouter><QueryClientProvider client={c}><SpacePacksPanel makerspaceId={7} isSuperadmin={isSuperadmin} /></QueryClientProvider></MemoryRouter>);
    return spy;
  }
  it("invalid JSON is refused with a plain sentence and nothing is sent", async () => {
    show();
    fireEvent.change(screen.getByLabelText("Space pack JSON"), { target: { value: "{nope" } });
    fireEvent.click(screen.getByRole("button", { name: "Preview import" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Enter valid JSON or export a pack first.");
    expect(api.importPack).not.toHaveBeenCalled();
  });
  it("applying needs a preview with changes; a preview with none cannot be applied", async () => {
    api.importPack.mockResolvedValue({ base_checksum: "b", applied: false, changes: [] });
    show();
    fireEvent.change(screen.getByLabelText("Space pack JSON"), { target: { value: JSON.stringify(pack) } });
    expect(screen.getByRole("button", { name: "Apply reviewed pack" })).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Preview import" }));
    expect(await screen.findByText("Preview ready. No configuration changed.")).toBeVisible();
    expect(screen.getByRole("button", { name: "Apply reviewed pack" })).toBeDisabled();
  });
  it("apply sends the previewed checksum and reloads server state", async () => {
    api.importPack.mockResolvedValueOnce({ base_checksum: "b1", applied: false, changes: [{ section: "policies", key: "loans", before: 1, after: 2 }] }).mockResolvedValueOnce({ applied: true });
    const spy = show();
    fireEvent.change(screen.getByLabelText("Space pack JSON"), { target: { value: JSON.stringify(pack) } });
    fireEvent.click(screen.getByRole("button", { name: "Preview import" }));
    fireEvent.click(await screen.findByRole("button", { name: "Apply reviewed pack" }));
    expect(await screen.findByText("Pack applied.")).toBeVisible();
    expect(api.importPack.mock.calls[1][2]).toBe("b1");
    expect(spy).toHaveBeenCalled();
  });
  it("a refused apply (the space changed since the preview) shows the sentence and drops the preview so it must be reviewed again", async () => {
    api.importPack.mockResolvedValueOnce({ base_checksum: "b1", applied: false, changes: [{ section: "policies", key: "loans", before: 1, after: 2 }] })
      .mockRejectedValueOnce(new StructuredApiError(409, { detail: "The space changed since the preview. Preview again.", code: "checksum_mismatch" }));
    show();
    fireEvent.change(screen.getByLabelText("Space pack JSON"), { target: { value: JSON.stringify(pack) } });
    fireEvent.click(screen.getByRole("button", { name: "Preview import" }));
    fireEvent.click(await screen.findByRole("button", { name: "Apply reviewed pack" }));
    expect(await screen.findByText("The space changed since the preview. Preview again.")).toBeVisible();
    expect(screen.getByRole("button", { name: "Apply reviewed pack" })).toBeDisabled();
  });
  it("the platform profile controls are for a superadmin only", async () => {
    show(false);
    expect(screen.queryByRole("button", { name: "Save platform profile" })).toBeNull();
  });
  it("a superadmin can save the pack as an install profile and the profile list reloads", async () => {
    api.saveProfile.mockResolvedValue({ id: 1, name: "Starter", pack });
    const spy = show(true);
    fireEvent.change(screen.getByLabelText("Space pack JSON"), { target: { value: JSON.stringify(pack) } });
    fireEvent.change(screen.getByLabelText("New install profile name"), { target: { value: " Starter " } });
    fireEvent.click(screen.getByRole("button", { name: "Save platform profile" }));
    expect(await screen.findByText("Install profile saved.")).toBeVisible();
    expect(api.saveProfile.mock.calls[0][0]).toBe("Starter");
    expect(spy).toHaveBeenCalledWith({ queryKey: ["space-pack-profiles"] });
  });
  it("every pack control is off while one is running", async () => {
    let finish: (value: unknown) => void = () => undefined;
    api.exportPack.mockReturnValue(new Promise(resolve => { finish = resolve; }));
    show();
    fireEvent.click(screen.getByRole("button", { name: "Export configuration" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Export configuration" })).toBeDisabled());
    expect(api.exportPack).toHaveBeenCalledTimes(1);
    finish(pack);
  });
});
