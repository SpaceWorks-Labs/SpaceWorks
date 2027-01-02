import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { enqueueCommand } from "./offlineQueueStore";
import { KioskOfflineHandover } from "./KioskOfflineHandover";
import { lease, session, work } from "./offlineTestFixtures";
import type { LocalCommand, OfflineQueue } from "./offlineQueueTypes";
import type { KioskWorkPackage } from "./kioskApi";
import { offlineRefusal } from "./offlineHandoverRules";

vi.mock("./offlineQueueStore", () => ({ enqueueCommand: vi.fn() }));
vi.mock("./offlineEvidence", () => ({ normalizeEvidence: vi.fn(async (file: File) => file) }));
vi.mock("./useKioskQueue", () => ({ registerKioskSync: vi.fn(async () => undefined) }));
beforeEach(() => { vi.clearAllMocks(); });

it("clears kit counts on cancel and asset scans when another handover is loaded", () => {
  const first = { ...work, box: "Box", lines: [{ ...work.lines[0], requires_asset_qr: true }], kit_components: [{ key: "case", label: "Case", owner_label: "Drill", quantity: 1 }] };
  const queue: OfflineQueue = { version: 1, scope: "station", token: "token", apiBase: "/api/v1", session, lease, commands: [],
    works: [{ id: "one", aggregateId: "a", work: first }, { id: "two", aggregateId: "b", work: { ...first, id: 8, display_label: "Request #8" } }],
  };
  render(<KioskOfflineHandover queue={queue} onChange={vi.fn()} retry={vi.fn()} acknowledge={vi.fn()} />);
  fireEvent.change(screen.getByLabelText("Operation"), { target: { value: "reviewed_issue" } });
  const count = () => screen.getByRole("spinbutton", { name: /Drill: Case/ });
  fireEvent.change(count(), { target: { value: "1" } });
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(count()).toHaveValue(null);
  const label = screen.getByRole("textbox", { name: "Tool label" });
  fireEvent.change(label, { target: { value: "asset-label" } });
  fireEvent.keyDown(label, { key: "Enter" });
  expect(screen.getByRole("button", { name: /^Remove ?asset-label$/ })).toBeVisible();
  fireEvent.change(screen.getByLabelText("Loaded handover"), { target: { value: "two" } });
  expect(screen.queryByRole("button", { name: /^Remove ?asset-label$/ })).toBeNull();
});

it("needs exactly one different label for each tracked tool before the borrower leaves (screens-09-r2 F4, F8)", async () => {
  const two = { ...work, box: "Box", lines: [{ ...work.lines[0], label: "Meter", quantity: 2, requires_asset_qr: true }] };
  const queue: OfflineQueue = { version: 1, scope: "station", token: "token", apiBase: "/api/v1", session, lease, commands: [], works: [{ id: "one", aggregateId: "a", work: two }] };
  vi.mocked(enqueueCommand).mockResolvedValue(queue);
  render(<KioskOfflineHandover queue={queue} onChange={vi.fn()} retry={vi.fn()} acknowledge={vi.fn()} />);
  fireEvent.change(screen.getByLabelText("Operation"), { target: { value: "reviewed_issue" } });
  fireEvent.change(screen.getByLabelText("Evidence photo"), { target: { files: [new File(["x"], "a.jpg", { type: "image/jpeg" })] } });
  const scan = (value: string) => {
    const field = screen.getByRole("textbox", { name: "Tool label" });
    field.focus();
    fireEvent.change(field, { target: { value } });
    fireEvent.keyDown(field, { key: "Enter" });
  };
  const submit = () => screen.getByRole("button", { name: "Queue handover" });
  scan("METER-1"); scan(" METER-1 ");
  expect(screen.getByText(/Tool labels scanned: 1 of 2/)).toHaveTextContent("This label is already in the list.");
  expect(submit()).toHaveAccessibleDescription("Scan the label of 1 more tool to continue.");
  fireEvent.click(submit());
  expect(enqueueCommand).not.toHaveBeenCalled();
  scan("METER-2");
  // The field is gone, so a third label cannot be added, and the focus stays in the group.
  expect(screen.queryByRole("textbox", { name: "Tool label" })).toBeNull();
  expect(screen.getByRole("group", { name: "Tool labels" })).toHaveFocus();
  fireEvent.click(submit());
  await waitFor(() => expect(enqueueCommand).toHaveBeenCalled());
  expect(vi.mocked(enqueueCommand).mock.calls[0][2].payload).toMatchObject({ asset_qr_payloads: ["METER-1", "METER-2"] });
});

it("does not queue a return whose remark or box is only spaces (screens-09-r3 F3)", async () => {
  const queue: OfflineQueue = { version: 1, scope: "station", token: "token", apiBase: "/api/v1", session, lease, commands: [],
    works: [{ id: "one", aggregateId: "a", work: { ...work, status: "issued", box: "Box" } }] };
  vi.mocked(enqueueCommand).mockResolvedValue(queue);
  render(<KioskOfflineHandover queue={queue} onChange={vi.fn()} retry={vi.fn()} acknowledge={vi.fn()} />);
  const box = () => screen.getByLabelText("Scan box or return QR"), remark = () => screen.getByLabelText("Remark");
  fireEvent.change(screen.getByLabelText("Operation"), { target: { value: "reviewed_return" } });
  fireEvent.change(screen.getByLabelText("Evidence photo"), { target: { files: [new File(["x"], "a.jpg", { type: "image/jpeg" })] } });
  const submit = () => screen.getByRole("button", { name: "Queue return" });
  fireEvent.change(screen.getByRole("spinbutton"), { target: { value: "1" } });
  fireEvent.change(remark(), { target: { value: "   " } });
  fireEvent.change(box(), { target: { value: "   " } });
  expect(submit()).toHaveAccessibleDescription("Scan the box or return QR to continue.");
  fireEvent.change(box(), { target: { value: "BX01" } });
  expect(submit()).toHaveAccessibleDescription("Add a return remark to continue.");
  fireEvent.submit(remark().closest("form")!);
  expect(enqueueCommand).not.toHaveBeenCalled();
  fireEvent.change(remark(), { target: { value: " Fine " } });
  fireEvent.click(submit());
  await waitFor(() => expect(enqueueCommand).toHaveBeenCalled());
  expect(vi.mocked(enqueueCommand).mock.calls[0][2].payload).toMatchObject({ box_code: "BX01", remark: "Fine" });
});

it("refuses offline what the server would refuse at sync", () => {
  const line = { ...work.lines[0], quantity: 2, requires_asset_qr: true };
  const of = (over: Partial<KioskWorkPackage>) => ({ ...work, box: "Box", lines: [line], ...over });
  const queued = (kind: string, status = "queued") => ({ status, envelope: { kind, payload: {} } }) as unknown as LocalCommand;
  expect(offlineRefusal("reviewed_issue", of({}), [], 3)).toMatch(/Remove 1 tool label/);
  expect(offlineRefusal("reviewed_issue", of({}), [], 2)).toBeUndefined();
  expect(offlineRefusal("reviewed_issue", of({ box: null }), [], 2)).toMatch(/Assign a box/);
  expect(offlineRefusal("reviewed_issue", of({ box: null }), [queued("assign_box", "failed")], 2)).toMatch(/Assign a box/);
  expect(offlineRefusal("reviewed_issue", of({ box: null }), [queued("assign_box")], 2)).toBeUndefined();
  expect(offlineRefusal("reviewed_issue", of({}), [queued("reviewed_issue")], 2)).toMatch(/already issued/);
  // The borrower's own refusals come first, as at the server; assigning a box is still possible (screens-09-r3 F4).
  expect(offlineRefusal("reviewed_issue", of({ box: null, issue_blocked_reason: "deposit_due" }), [], 2)).toBe("The deposit is not paid yet. Reconnect to check it again.");
  expect(offlineRefusal("reviewed_issue", of({ issue_blocked_reason: "overdue" }), [], 2)).toMatch(/overdue loan/);
  expect(offlineRefusal("reviewed_issue", of({ issue_blocked_reason: "not_checked_in" }), [], 2)).toMatch(/not checked in/);
  expect(offlineRefusal("reviewed_issue", of({ issue_blocked_reason: "guest_pass" }), [], 2)).toMatch(/guest pass/);
  expect(offlineRefusal("reviewed_issue", of({ issue_blocked_reason: "borrow_limit" }), [], 2)).toMatch(/over the loan limit/);
  expect(offlineRefusal("reviewed_issue", of({ issue_blocked_reason: "waiver_missing" }), [], 2)).toMatch(/accept the current waiver/);
  expect(offlineRefusal("reviewed_issue", of({ issue_blocked_reason: "term_lapsed" }), [], 2)).toMatch(/term has ended/);
  expect(offlineRefusal("reviewed_issue", of({ issue_blocked_reason: "membership_paused" }), [], 2)).toMatch(/can't be issued right now/);
  // A restricted borrower reads like any other refusal: bystanders see this screen (screens-09-r4 F1).
  expect(offlineRefusal("reviewed_issue", of({ issue_blocked_reason: "borrower_blocked" }), [], 2))
    .toBe("This request can't be issued right now. Reconnect to check it again.");
  expect(offlineRefusal("reviewed_issue", of({ issue_blocked_reason: "something_new" }), [], 2)).toMatch(/can't be issued right now/);
  expect(offlineRefusal("reviewed_issue", of({ issue_blocked_reason: "" }), [], 2)).toBeUndefined();
  expect(offlineRefusal("assign_box", of({ issue_blocked_reason: "deposit_due" }), [], 0)).toBeUndefined();
  expect(offlineRefusal("assign_box", of({ status: "issued" }), [], 0)).toMatch(/already issued/);
  expect(offlineRefusal("reviewed_return", of({}), [], 0)).toMatch(/Issue these items first/);
  expect(offlineRefusal("reviewed_return", of({}), [queued("reviewed_issue")], 0)).toBeUndefined();
  expect(offlineRefusal("reviewed_return", of({ status: "partially_returned" }), [], 0)).toBeUndefined();
  expect(offlineRefusal("direct_return", of({ kind: "direct_loan", status: "checked_out" }), [], 0)).toBeUndefined();
  expect(offlineRefusal("reviewed_issue", of({ lines: [{ item_id: 5, label: "Old", quantity: 1, returned: 0 }] }), [], 0)).toMatch(/load this handover again/);
});
