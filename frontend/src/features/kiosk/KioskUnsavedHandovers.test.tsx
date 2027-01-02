import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { KioskUnsavedHandovers } from "./KioskUnsavedHandovers";
import { readEvidence } from "./offlineQueueStore";
import { session, lease, work } from "./offlineTestFixtures";
import type { OfflineQueue } from "./offlineQueueTypes";
import type { ReplayEnvelope } from "./kioskReplayApi";

vi.mock("./offlineQueueStore", () => ({ readEvidence: vi.fn() }));
afterEach(() => { vi.unstubAllGlobals(); });

const queue: OfflineQueue = { version: 1, scope: "scope", token: "token", apiBase: "/api/v1", session, lease,
  works: [{ id: "work", aggregateId: "aggregate", work }], commands: [
    { envelope: { kind: "reviewed_issue", version: 1, client_command_id: "a", aggregate_id: "aggregate", sequence: 1,
      client_created_at: new Date().toISOString(), payload: { request_id: 7, remark: "Left with Ana", asset_qr_payloads: [], rejects: [] },
      evidence: { evidence_type: "issue", content_type: "image/png", size_bytes: 5 } } as unknown as ReplayEnvelope,
    workPackageId: "work", evidenceRecordId: "photo", status: "queued", attempts: 0, nextRetryAt: 0, lastFailure: null, result: null, uploaded: false },
    { envelope: { kind: "assign_box", version: 1, client_command_id: "b", aggregate_id: "aggregate", sequence: 2,
      client_created_at: new Date().toISOString(), payload: { request_id: 7, box_code: "box" } },
    workPackageId: "work", evidenceRecordId: null, status: "succeeded", attempts: 1, nextRetryAt: 0, lastFailure: null, result: null, uploaded: false },
  ] };

it("lists each unsaved handover in task language and clears only after confirmation", async () => {
  const onDiscard = vi.fn().mockResolvedValue(undefined);
  render(<KioskUnsavedHandovers queue={queue} onDiscard={onDiscard} />);
  expect(screen.getAllByText("1 handover was not saved.").length).toBeGreaterThan(0);
  expect(screen.getByText(/Issue request · Request #7/)).toBeTruthy();
  expect(screen.getByText(/Borrower: PRIVATE-HUMAN/)).toBeTruthy();
  expect(screen.getByText("Remark: Left with Ana")).toBeTruthy();
  expect(screen.getByRole("button", { name: "Show photo" })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Clear these handovers from this device" }));
  expect(onDiscard).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Clear from this device" }));
  await waitFor(() => expect(onDiscard).toHaveBeenCalledTimes(1));
});

// persona-fx-lending-r2 F2: the decrypted photo never becomes a file in the shared kiosk's Downloads folder; it goes,
// in memory, to the online handover's photo step.
it("never offers an evidence download and hands the kept photo to the online handover in memory", async () => {
  vi.mocked(readEvidence).mockImplementation(async () => new TextEncoder().encode("bytes").buffer as ArrayBuffer);
  vi.stubGlobal("URL", Object.assign(Object.create(URL), { createObjectURL: vi.fn(() => "blob:photo"), revokeObjectURL: vi.fn() }));
  const onUsePhoto = vi.fn();
  const { container } = render(<KioskUnsavedHandovers queue={queue} onDiscard={vi.fn()} onUsePhoto={onUsePhoto} />);
  fireEvent.click(screen.getByRole("button", { name: "Show photo" }));
  expect(await screen.findByRole("img", { name: "Photo taken for this handover" })).toBeTruthy();
  expect(container.querySelector("a[download]")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Use this photo" }));
  await waitFor(() => expect(onUsePhoto).toHaveBeenCalledTimes(1));
  const file = onUsePhoto.mock.calls[0][0] as File;
  expect(file).toBeInstanceOf(File);
  expect(file.type).toBe("image/png");
  expect(await file.text()).toBe("bytes");
  expect(screen.getByText("The photo is in the handover form. Load the request there to record it.")).toBeTruthy();
});

it("keeps the photo view-only while no online handover is open", () => {
  render(<KioskUnsavedHandovers queue={queue} onDiscard={vi.fn()} />);
  expect(screen.queryByRole("button", { name: "Use this photo" })).toBeNull();
});

// offline-423 M2: a handover refused because something was already recorded must not be recorded again unchecked.
it("says to check what is recorded before recording a handover refused as already recorded", () => {
  const refused = { ...queue, commands: [{ ...queue.commands[0], status: "failed" as const, lastFailure: "return_recorded_meanwhile" }] };
  render(<KioskUnsavedHandovers queue={refused} onDiscard={vi.fn()} />);
  expect(screen.getByText(/Check what is recorded before you record this one/)).toBeTruthy();
});
