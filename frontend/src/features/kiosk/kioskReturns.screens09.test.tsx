import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { StructuredApiError } from "../../lib/api/errors";
import { KioskOnlineHandover } from "./KioskOnlineHandover";
import { KioskOfflineHandover } from "./KioskOfflineHandover";
import * as api from "./kioskApi";
import { enqueueCommand } from "./offlineQueueStore";
import { countedReturn, kitForReturn, linesStillOut } from "./kioskReturns";
import { lease, session, work as baseWork } from "./offlineTestFixtures";
import type { LocalCommand, OfflineQueue } from "./offlineQueueTypes";

vi.mock("./kioskApi", async original => ({ ...await original<typeof import("./kioskApi")>(), loadWorkPackage: vi.fn(), prepareEvidence: vi.fn(), runOnlineCommand: vi.fn() }));
vi.mock("./offlineQueueStore", () => ({ enqueueCommand: vi.fn() }));
vi.mock("./offlineEvidence", () => ({ normalizeEvidence: vi.fn(async (file: File) => file) }));
vi.mock("./useKioskQueue", () => ({ registerKioskSync: vi.fn(async () => undefined) }));
vi.mock("../staff/panels/EvidenceUpload", () => ({ EvidenceUpload: ({ onUploaded }: { onUploaded: (id: number) => void }) =>
  <button type="button" onClick={() => onUploaded(7)}>Upload photo</button> }));

const line = (over: object) => ({ item_id: 5, label: "Clamp", quantity: 5, returned: 0, requires_asset_qr: false, ...over });
const loaded = (over: Partial<api.KioskWorkPackage>): api.KioskWorkPackage => ({ ...baseWork, id: 4, display_label: "Request #4", box: "Tool box", ...over });
beforeEach(() => { vi.clearAllMocks(); vi.mocked(api.runOnlineCommand).mockResolvedValue({ kind: "x", result: {} }); });

async function openOnline(work: api.KioskWorkPackage) {
  vi.mocked(api.loadWorkPackage).mockResolvedValue(work);
  render(<KioskOnlineHandover token="desk" makerspaceId={1} lease={{ ...lease, lease_token: "lease" }} />);
  fireEvent.change(screen.getByRole("textbox", { name: "Request number" }), { target: { value: "4" } });
  fireEvent.click(screen.getByRole("button", { name: "Load request" }));
  fireEvent.click(await screen.findByRole("button", { name: "Upload photo" }));
}

describe("online issue of tracked tools (screens-09 F1)", () => {
  const meter = loaded({ status: "accepted", lines: [line({ label: "Meter", quantity: 1, requires_asset_qr: true })] });

  it("blocks the issue until each tracked tool's label is scanned, then sends the labels", async () => {
    await openOnline(meter);
    const issue = screen.getByRole("button", { name: "Issue items" });
    expect(issue).toHaveAccessibleDescription("Scan the label of 1 more tool to continue.");
    fireEvent.click(issue);
    expect(api.runOnlineCommand).not.toHaveBeenCalled();
    const field = screen.getByRole("textbox", { name: "Tool label" });
    fireEvent.change(field, { target: { value: " METER-1 " } });
    fireEvent.keyDown(field, { key: "Enter" });
    expect(api.runOnlineCommand).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Issue items" }));
    await waitFor(() => expect(api.runOnlineCommand).toHaveBeenCalledWith("desk", "lease", "reviewed_issue",
      expect.objectContaining({ evidence_id: 7, asset_qr_payloads: ["METER-1"] })));
  });

  it("asks for no label when nothing is tracked one by one", async () => {
    await openOnline(loaded({ status: "accepted", lines: [line({})] }));
    expect(screen.queryByRole("textbox", { name: "Tool label" })).toBeNull();
    expect(screen.getByRole("button", { name: "Issue items" })).not.toHaveAttribute("aria-disabled");
  });

  it.each([
    [400, "validation_error", "qr_mismatch", /not one of the tools on this request/],
    [409, "invalid_transition", "qr_mismatch", /not one of the tools on this request/],
    [400, "validation_error", "qr_revoked", /no longer in use. Ask a manager for the current label/],
    [400, "validation_error", "evidence_invalid", /Take a new photo/],
  ])("names what is wrong for %s %s %s", (status, code, reason, text) => {
    expect(api.kioskOperationError(new StructuredApiError(status, { code, reason, detail: "x" }), "fallback")).toMatch(text);
  });
});

describe("online return (screens-09 F2, F19)", () => {
  it("records the counted quantity, never everything by default, and Next clears the desk", async () => {
    await openOnline(loaded({ status: "issued", lines: [line({})] }));
    fireEvent.change(screen.getByRole("textbox", { name: "Scan the box" }), { target: { value: "BOX" } });
    fireEvent.change(screen.getByRole("textbox", { name: "Remark" }), { target: { value: "ok" } });
    const submit = screen.getByRole("button", { name: "Return items" });
    expect(submit).toHaveAccessibleDescription("Enter how many of each item came back to continue.");
    fireEvent.change(screen.getByRole("spinbutton", { name: /Clamp: returned, of 5 still out/ }), { target: { value: "3" } });
    fireEvent.click(submit);
    await waitFor(() => expect(api.runOnlineCommand).toHaveBeenCalledWith("desk", "lease", "reviewed_return",
      expect.objectContaining({ resolutions: [{ item_id: 5, returned: 3 }] }), expect.any(String)));
    fireEvent.click(await screen.findByRole("button", { name: "Next" }));
    expect(screen.queryByRole("heading", { name: "Request #4" })).toBeNull();
    expect(screen.getByRole("textbox", { name: "Request number" })).toHaveValue("");
    expect(screen.getByRole("textbox", { name: "Request number" })).toHaveFocus();
  });
});

describe("offline return (screens-09 F2)", () => {
  const queueOf = (work: api.KioskWorkPackage): OfflineQueue => ({ version: 1, scope: "s", token: "t", apiBase: "/api/v1", session,
    lease: { ...lease, permitted_operations: ["reviewed_return", "direct_return"] }, commands: [], works: [{ id: "one", aggregateId: "a", work }] });
  function open(queue: OfflineQueue) {
    vi.mocked(enqueueCommand).mockResolvedValue(queue);
    const view = render(<KioskOfflineHandover queue={queue} onChange={vi.fn()} retry={vi.fn()} acknowledge={vi.fn()} />);
    if (queue.works[0].work.kind !== "direct_loan") fireEvent.change(screen.getByLabelText("Operation"), { target: { value: "reviewed_return" } });
    fireEvent.change(screen.getByLabelText("Scan box or return QR"), { target: { value: "BOX" } });
    fireEvent.change(screen.getByLabelText("Remark"), { target: { value: "two still out" } });
    fireEvent.change(screen.getByLabelText("Evidence photo"), { target: { files: [new File(["x"], "a.jpg", { type: "image/jpeg" })] } });
    return view;
  }

  it("shows each line and queues only what was counted", async () => {
    open(queueOf(loaded({ status: "issued", lines: [line({})] })));
    const submit = screen.getByRole("button", { name: "Queue return" });
    fireEvent.click(submit);
    expect(enqueueCommand).not.toHaveBeenCalled();
    fireEvent.change(screen.getByRole("spinbutton", { name: /Clamp/ }), { target: { value: "3" } });
    fireEvent.click(submit);
    await waitFor(() => expect(enqueueCommand).toHaveBeenCalled());
    const [, , envelope, photo] = vi.mocked(enqueueCommand).mock.calls[0];
    expect(envelope.payload).toEqual({ request_id: 4, box_code: "BOX", remark: "two still out",
      resolutions: [{ item_id: 5, returned: 3 }], seen_outstanding: 5, kit_checklist: [] });
    expect(photo).toBeTruthy();
  });

  it("marks a part return of a direct loan so the server accepts it", async () => {
    open(queueOf(loaded({ kind: "direct_loan", status: "checked_out", lines: [line({})] })));
    fireEvent.change(screen.getByRole("spinbutton", { name: /Clamp/ }), { target: { value: "3" } });
    fireEvent.click(screen.getByRole("button", { name: "Queue return" }));
    await waitFor(() => expect(enqueueCommand).toHaveBeenCalled());
    expect(vi.mocked(enqueueCommand).mock.calls[0][2].payload).toMatchObject({ allow_partial: true, resolutions: [{ item_id: 5, returned: 3 }] });
  });
});

describe("counting", () => {
  it("subtracts returns already queued for the same handover, but not failed ones", () => {
    const queued = (status: string, returned: number) => ({ status, envelope: { kind: "reviewed_return", payload: { resolutions: [{ item_id: 5, returned }] } } }) as unknown as LocalCommand;
    const work = loaded({ lines: [line({ returned: 1 })] });
    expect(linesStillOut(work, [queued("queued", 2), queued("failed", 1)])[0].left).toBe(2);
  });
  it("returns tracked lines whole and refuses an empty, partial-typed or oversized count", () => {
    const lines = linesStillOut(loaded({ lines: [line({}), line({ item_id: 6, quantity: 2, requires_asset_qr: true })] }));
    expect(countedReturn(lines, {})).toBeNull();
    expect(countedReturn(lines, { 5: "0" })).toBeNull();
    expect(countedReturn(lines, { 5: "6" })).toBeNull();
    expect(countedReturn(lines, { 5: "0", 6: "2" })).toEqual({ resolutions: [{ item_id: 6, returned: 2 }], everything: false });
  });
  it("recounts kit parts for a part return, and refuses to guess for an older saved package", () => {
    const lines = linesStillOut(loaded({ lines: [line({})] }));
    const bits = { key: "bits", label: "Bits", owner_label: "Clamp", quantity: 10, per_unit: 2, item_id: 5 };
    const lid = { key: "lid", label: "Lid", owner_label: "Box", quantity: 1, per_unit: 1, item_id: null };
    expect(kitForReturn([bits, lid], countedReturn(lines, { 5: "3" }))).toEqual([{ ...bits, quantity: 6 }]);
    expect(kitForReturn([bits, lid], countedReturn(lines, { 5: "5" }))).toEqual([bits, lid]);
    const old = [{ key: "bits", label: "Bits", owner_label: "Clamp", quantity: 10 }];
    expect(kitForReturn(old, countedReturn(lines, { 5: "3" }))).toBeNull();
    expect(kitForReturn(old, countedReturn(lines, { 5: "5" }))).toEqual(old);
  });
});
