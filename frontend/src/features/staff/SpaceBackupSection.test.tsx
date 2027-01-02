import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { activatePseudoLocale, pseudo } from "../../test/pseudoLocale";
import { SpaceBackupSection } from "./SpaceBackupSection";
import { SpaceRestoreFlow } from "./SpaceRestoreFlow";
import { BackupRestorePanel } from "./BackupRestorePanel";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest }));
vi.mock("../deployment/DeploymentNotices", () => ({ DeploymentNotices: () => <p>Managed</p> }));

const SCHEDULE = {
  automatic_backups_enabled: true, platform_nightly: "Every night at 02:00", spaces_nightly: "Nightly",
  spaces_per_tick: 2, daily_keep_days: 7, weekly_keep_weeks: 4, on_demand_keep_days: 30,
  server_restore_key_configured: true, last_platform_success_at: null, upload_pause_minutes: 15,
  one_space_pause: "space", move_pause_minutes: 15, spaces_missed: 0,
  spaces: [{ makerspace_id: 7, slug: "lab", name: "Lab", last_nightly_at: null, last_backup_at: null }],
};
const POINT = { id: "a-1", scope: "makerspace", makerspace: 7, status: "available", manifest: {}, size_bytes: 2048,
  age_encrypted: true, failure_detail: "", expires_at: null, created_at: "2026-10-29T01:00:00Z",
  completed_at: "2026-10-29T01:05:00Z", purge_warning: "", trigger: "nightly", format: "tenant_slice_v1", restorable_in_app: true };
const PREVIEW = { snapshot_at: "2026-10-29T01:00:00Z", models: [{ label: "hardware_requests.HardwareRequest", live: 3, archived: 2, removed: 1, added: 0 }],
  totals: { archived_rows: 2, live_rows: 3, removed_rows: 1, added_rows: 0 }, memberships: { removed: 0, restored: 0 },
  accounts: { referenced: 1, reattributed: 0, erased_since: 0 },
  money_after_restore_point: [{ model: "payments.Payment", pk: "9", created_at: "2026-10-29T02:00:00Z", amount: "5.00", currency: "usd", status: "pending" }],
  money_kept: [{ label: "payments.LedgerEntry", live: 4, returned: 0 }, { label: "payments.Payment", live: 6, returned: 2 }],
  not_in_backup: [{ label: "events.EventStageForm", live: 3 }],
  evidence_after_restore_point: 1, objects: { count: 1, bytes: 10 }, inbound_relinked: 0, blocking: [], blocking_count: 0, blocked: false };
const RESTORE = { id: "r-1", makerspace: 7, makerspace_slug: "lab", makerspace_name: "Lab", archive: "a-1", source: "space_archive",
  safety_archive: null, stage: "preview_ready", snapshot_at: PREVIEW.snapshot_at, preview: PREVIEW, progress: {}, report: {},
  error_code: "", error_detail: "", blocked: false, created_at: "2026-10-30T00:00:00Z", finished_at: null };

function mount() {
  return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <BackupRestorePanel makerspaceId={7} isSuperadmin />
  </QueryClientProvider>);
}

beforeEach(() => {
  staffRequest.mockReset();
  staffRequest.mockImplementation((path: string, options?: RequestInit) => {
    if (options?.method === "POST" && path === "/admin/makerspace/7/restores") return Promise.resolve(RESTORE);
    if (options?.method === "POST" && path === "/admin/makerspace/7/backups") return Promise.resolve(POINT);
    if (path === "/admin/platform/dashboard") return Promise.resolve({ deployment: { mode: "managed", profile: "full" } });
    if (path === "/admin/platform/backup-schedule") return Promise.resolve(SCHEDULE);
    if (path === "/admin/makerspace/7/backups") return Promise.resolve([POINT]);
    if (path === "/admin/makerspace/7/restores") return Promise.resolve([]);
    if (path === "/admin/space-restores/r-1") return Promise.resolve(RESTORE);
    if (path === "/admin/space-restores/r-1/confirm") return Promise.resolve({ ...RESTORE, stage: "applying", progress: { percent: 30, step: "safety_backup" } });
    return Promise.resolve(RESTORE);
  });
});

describe("one-space backup and restore", () => {
  const scheduled = (over: object) => {
    const answer = staffRequest.getMockImplementation()!;
    staffRequest.mockImplementation((path: string, options?: RequestInit) =>
      path === "/admin/platform/backup-schedule" ? Promise.resolve({ ...SCHEDULE, ...over }) : answer(path, options));
    mount();
  };

  it("says what stands still while a backup waits: the server, or one space", async () => {
    mount();
    expect(await screen.findByText(/nobody can use this server for about 15 minutes/)).toBeVisible();
    fireEvent.change(screen.getByLabelText(/scope/i), { target: { value: "7" } });
    expect(await screen.findByText(/nobody can save changes for about 15 minutes/)).toBeVisible();
    expect(screen.queryByText(/nobody can use this server/)).toBeNull();
  });

  it("says nothing about waiting where the storage keeps versions", async () => {
    scheduled({ upload_pause_minutes: 0, one_space_pause: "none" });
    await screen.findByRole("option", { name: "One space: Lab" });
    expect(screen.queryByText(/Before the data is copied/)).toBeNull();
  });

  it("warns about the spaces the last night did not reach", async () => {
    scheduled({ spaces_missed: 3 });
    expect(await screen.findByText(/^3 spaces have no finished automatic backup from the last night/)).toBeVisible();
  });

  it("previews, then confirms only with the typed slug", async () => {
    mount();
    await screen.findByRole("option", { name: "One space: Lab" });
    fireEvent.change(screen.getByLabelText(/scope/i), { target: { value: "7" } });
    fireEvent.click(await screen.findByRole("button", { name: "Restore…" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/makerspace/7/restores",
      { method: "POST", body: JSON.stringify({ archive: "a-1" }) }));
    expect(await screen.findByText(/after the restore point”: 1\./)).toBeVisible();
    // B16 F2, F3: the money that stays, and the record types this backup does not hold.
    expect(screen.getByText(/stay as they are now: events\.EventStageForm/)).toBeVisible();
    fireEvent.click(screen.getByText("Money records kept as they are now"));
    expect(screen.getByText("payments.LedgerEntry: 4 kept")).toBeVisible();
    expect(screen.getByText("payments.Payment: 6 kept, 2 missing ones come back")).toBeVisible();
    const restore = screen.getByRole("button", { name: "Restore this space" });
    // Blocked with a reason: focusable (aria-disabled), and a click confirms nothing.
    expect(restore).toHaveAttribute("aria-disabled", "true");
    fireEvent.click(restore);
    expect(staffRequest).not.toHaveBeenCalledWith("/admin/space-restores/r-1/confirm", expect.anything());
    fireEvent.change(screen.getByLabelText(/to confirm/i), { target: { value: "lab" } });
    fireEvent.click(screen.getByRole("button", { name: "Restore this space" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/space-restores/r-1/confirm",
      { method: "POST", body: JSON.stringify({ confirm_slug: "lab", without_missing_files: false }) }));
  });

  const flow = (over: object) => {
    staffRequest.mockResolvedValue({ ...RESTORE, ...over });
    render(<QueryClientProvider client={new QueryClient()}><SpaceRestoreFlow restoreId="r-1" onClose={vi.fn()} /></QueryClientProvider>);
  };

  // B16-r2 F12: what the screen says about a failure and a refusal is what happened.
  it("does not say that nothing changed once the records are back", async () => {
    flow({ stage: "failed", error_code: "objects_incomplete", error_detail: "The records are back. Some files are missing." });
    expect(await screen.findByText(/Some files are missing/)).toBeVisible();
    expect(screen.queryByText(/Nothing was changed/)).toBeNull();
  });

  it("says that nothing changed exactly once for any other failure", async () => {
    flow({ stage: "failed", error_code: "archive_key_mismatch", error_detail: "No key. Nothing was changed." });
    expect(await screen.findByText("No key. Nothing was changed.")).toBeVisible();
  });

  it("names the person, the record and the reason that block a restore", async () => {
    const block = { model: "events.Event", pk: "4", field: "space", references: "x.Y", model_name: "Events", references_name: "Rooms" };
    flow({ blocked: true, preview: { ...PREVIEW, blocked: true, blocking_count: 3, blocking: [
      { ...block, pk: "9", field: "track", reason: "staff_after_restore_point", username: "mira" }, { ...block, reason: "target_deleted" }] } });
    expect(await screen.findByText(/^mira got a staff role after the restore point/)).toBeVisible();
    expect(screen.getByText("Events #4 is in the backup but needs a record that was deleted since (Rooms).")).toBeVisible();
    expect(screen.getByText("More that are not shown: 1")).toBeVisible();
    expect(screen.queryByText(/other spaces that point/)).toBeNull();
  });

  it("lists payments, shop items and counts that the restore changes", async () => {
    flow({ preview: { ...PREVIEW, seats_reopened: 2, archive_references_cleared: { "a.B.c": 1 }, archive_rows_skipped: { "a.D": 4 },
      not_in_backup: [{ label: "events.EventStageForm", name: "Stage forms", live: 3 }],
      payments_without_subject: { count: 2, rows: [{ kind: "Laser job", name: "Sign", person: "Bo", amount: "7.00", currency: "usd", status: "paid", outcome: "refunded" }, { kind: "Event", name: "Workshop", person: "Ada", amount: "5.00", currency: "usd", status: "paid", outcome: "removed" }] },
      variants_unlinked: [{ pk: 1, name: "Filament - 1 kg", held: 2 }],
      shop_counts_to_check: [{ pk: 3, name: "Glue - big", items: ["PLA", "Tape"] }],
      tickets_cancelled: [{ pk: 4, kind: "Booking", name: "Welding", person: "Mira" }],
      promo_uses_kept: [{ pk: 5, name: "Open day", backup: 0, uses: 1, limit: 1 }],
      broadcasts_cancelled: [{ pk: 6, name: "Laser night", written_at: "", backup: "sending", now: "sent" }],
      shop_sales_reapplied: [{ pk: 1, name: "Screws", backup: 3, change: -5, after: 0, missing: 2 }] } });
    expect(await screen.findByText(/Workshop · Ada .*removed by the restore/)).toBeVisible();
    expect(screen.getByText(/Filament - 1 kg \(2 held/)).toBeVisible();
    expect(screen.getByText(/Screws: 3 in the backup → 0\. .*: 2/)).toBeVisible();
    expect(screen.getByText(/Laser job · Sign · Bo .*was refunded, or has a refund waiting, and comes back as paid/)).toBeVisible();
    // B16-r3: what stays decides about what comes back, and each case is named.
    for (const line of ["Glue - big: PLA, Tape", "Booking · Welding · Mira", "Open day: 1 of 1 used (0 in the backup)", "Laser night"])
      expect(screen.getByText(line)).toBeVisible();
    expect(screen.getByText(/1 come back without that link, 4 do not come back/)).toBeVisible();
    expect(screen.getByText(/open to be filled again: 2/)).toBeVisible();
    expect(screen.getByText(/as they are now: Stage forms\./)).toBeVisible();
  });

  it("counts what people withdrew or gave up, and says when no manager is left", async () => {
    const kept = [{ label: "makerspaces.MakerspaceMembership", name: "Memberships", count: 2 }, { label: "events.EventRegistration", count: 1 }];
    flow({ preview: { ...PREVIEW, withdrawals_kept: kept, no_manager_left: true } });
    expect(await screen.findByText("Memberships: 2")).toBeVisible();
    expect(screen.getByText("events.EventRegistration: 1")).toBeVisible();
    expect(screen.getByText(/After this restore nobody can manage the whole space/)).toBeVisible();
    expect(screen.getByText(/with Transfer ownership/)).toBeVisible();
    expect(screen.getByText(/nothing shows who changed an answer, so those come back as in the backup/)).toBeVisible();
  });

  it("names the payment accounts that go back to the backup's", async () => {
    flow({ preview: { ...PREVIEW, payment_accounts_changed: ["stripe", "connect"] } });
    expect(await screen.findByText(/changes where online payments go/)).toBeVisible();
    expect(screen.getByText(/in the backup for: Stripe, Stripe Connect\. The people who manage payments are told/)).toBeVisible();
  });

  it("repeats both after the restore", async () => {
    flow({ stage: "completed", report: { withdrawals_kept: [{ label: "x.Y", name: "Memberships", count: 2 }], no_manager_left: true } });
    expect(await screen.findByText("Memberships: 2")).toBeVisible();
    expect(screen.getByText(/Nobody can manage the whole space now/)).toBeVisible();
  });

  it("names what is deleted along with it and a value another record took", async () => {
    flow({ blocked: true, preview: { ...PREVIEW, blocked: true, also_deleted: [{ label: "events.EventOrder", name: "Ticket orders", count: 2 }],
      blocking: [{ model: "makerspaces.Makerspace", model_name: "Makerspaces", pk: "1", field: "slug", references: "makerspaces.Makerspace", reason: "value_taken" }] } });
    expect(await screen.findByText(/Also deleted, because they belong to records that go/)).toBeVisible();
    expect(screen.getByText("Ticket orders: 2")).toBeVisible();
    expect(screen.getByText(/Makerspaces #1 is in the backup, but its slug is used by another record now/)).toBeVisible();
  });

  it("asks for a tick before restoring without missing files, and says how many stations need setting up", async () => {
    flow({ preview: { ...PREVIEW, stations_to_set_up: 3, damaged_files: { count: 2, names: ["evidence/a.jpg"],
      records: [{ label: "evidence.EvidencePhoto", name: "Evidence photos", count: 2, first: ["#4", "#9"] }] } } });
    expect(await screen.findByText(/Files that would be missing after this restore: 2/)).toBeVisible();
    expect(screen.getByText(/Evidence photos: 2 \(#4, #9\)/)).toBeVisible();
    expect(screen.getByText(/Stations: 3\./)).toBeVisible();
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "lab" } });
    const restore = screen.getByRole("button", { name: "Restore this space" });
    expect(restore).toHaveAttribute("aria-disabled", "true");
    fireEvent.click(screen.getByRole("checkbox", { name: "Restore without these 2 files" }));
    fireEvent.click(restore);
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/space-restores/r-1/confirm",
      { method: "POST", body: JSON.stringify({ confirm_slug: "lab", without_missing_files: true }) }));
  });

  it("says after the restore how many files are missing", async () => {
    flow({ stage: "completed", report: { files_missing: 2, safety_backup_lacks: 3 } });
    expect(await screen.findByText(/Restored without files that were damaged or missing/)).toBeVisible();
    expect(screen.getByText(/Files: 2\./)).toBeVisible();
    expect(screen.getByText(/the safety backup taken before this restore lacks them: 3\./)).toBeVisible();
  });

  it("names the payments that lost what they were for on the done screen too", async () => {
    flow({ stage: "completed", report: { payments_without_subject: { count: 1, rows: [{ kind: "Ticket order", name: "Later", person: "Ada",
      amount: "20.000", currency: "usd", status: "paid_online", outcome: "removed" }] } } });
    expect(await screen.findByText(/Ticket order · Later · Ada .*removed by the restore/)).toBeVisible();
    expect(screen.getByText(/These people are not told automatically/)).toBeVisible();
  });

  it("starts a one-space backup now", async () => {
    mount();
    await screen.findByRole("option", { name: "One space: Lab" });
    fireEvent.change(screen.getByLabelText(/scope/i), { target: { value: "7" } });
    const backUp = await screen.findByRole("button", { name: "Back up now" });
    await waitFor(() => { expect(backUp).toBeEnabled(); expect(backUp).not.toHaveAttribute("aria-disabled"); });
    fireEvent.click(backUp);
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/makerspace/7/backups", { method: "POST", body: "{}" }));
  });

  it("polls an in-progress backup while disabling another start", async () => {
    const running = { ...POINT, status: "running", restorable_in_app: false, completed_at: null };
    let complete = false;
    staffRequest.mockImplementation(async (path: string) =>
      path.endsWith("/backups") ? [complete ? POINT : running] : []);
    render(<QueryClientProvider client={new QueryClient()}><SpaceBackupSection makerspaceId={7} /></QueryClientProvider>);
    expect(await screen.findByText("Backup in progress.")).toBeVisible();
    expect(screen.getByRole("button", { name: "Back up now" })).toBeDisabled();
    complete = true;
    const ready92 = await screen.findByRole("button", { name: "Restore…" }, { timeout: 3500 });
    expect(ready92).toBeEnabled();
    expect(ready92).not.toHaveAttribute("aria-disabled");
  });

  it("refreshes space queries and the safety-backup list when restore polling completes", async () => {
    const client = new QueryClient();
    const scopedKey = ["inventory", 7];
    const otherKey = ["inventory", 8];
    client.setQueryData(scopedKey, []);
    client.setQueryData(otherKey, []);
    const invalidate = vi.spyOn(client, "invalidateQueries");
    staffRequest.mockResolvedValue({ ...RESTORE, stage: "applying" });
    render(<QueryClientProvider client={client}><SpaceRestoreFlow restoreId="r-1" onClose={vi.fn()} /></QueryClientProvider>);
    await screen.findByText(/Restoring ·/);
    act(() => client.setQueryData(["space-restore", "r-1"], { ...RESTORE, stage: "completed" }));
    await waitFor(() => expect(client.getQueryState(scopedKey)?.isInvalidated).toBe(true));
    expect(client.getQueryState(otherKey)?.isInvalidated).toBe(false);
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["space-backups", 7] });
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["staff", "makerspaces"] });
  });

  it("uses the translated stage label in restore history", async () => {
    const restore = activatePseudoLocale(["Failed"]);
    try {
      staffRequest.mockImplementation(async (path: string) =>
        path.endsWith("/restores") ? [{ ...RESTORE, stage: "failed" }] : []);
      render(<QueryClientProvider client={new QueryClient()}><SpaceBackupSection makerspaceId={7} /></QueryClientProvider>);
      expect(await screen.findByText(`Restore ${pseudo("Failed")}`)).toBeVisible();
    } finally { restore(); }
  });

  it("keeps the space backup controls from a Space Manager", async () => {
    render(<QueryClientProvider client={new QueryClient()}><BackupRestorePanel makerspaceId={7} isSuperadmin={false} /></QueryClientProvider>);
    expect(await screen.findByText(/For your own copy/i)).toBeVisible();
    expect(screen.queryByRole("button", { name: "Back up now" })).toBeNull();
    expect(staffRequest).not.toHaveBeenCalledWith("/admin/platform/backup-schedule");
  });
});

it("starts no restore while nobody knows whether one is already running", async () => {
  const answer = staffRequest.getMockImplementation()!;
  let down = true;
  staffRequest.mockImplementation((path: string, options?: RequestInit) =>
    down && path === "/admin/makerspace/7/restores" ? Promise.reject(new Error("offline")) : answer(path, options));
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><SpaceBackupSection makerspaceId={7} /></QueryClientProvider>);
  expect(await screen.findByText(/Couldn't load the restores of this space/)).toBeVisible();
  expect(await screen.findByRole("button", { name: "Restore…" })).toBeDisabled();
  down = false;
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  await waitFor(() => expect(screen.getByRole("button", { name: "Restore…" })).toBeEnabled());
});
