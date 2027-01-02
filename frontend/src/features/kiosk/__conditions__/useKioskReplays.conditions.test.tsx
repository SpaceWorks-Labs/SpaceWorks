import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, renderHook, screen, waitFor } from "@testing-library/react";
import type { PropsWithChildren } from "react";
import { beforeEach, expect, it, vi } from "vitest";

import { staffRequest } from "../../../lib/api";
import { StructuredApiError } from "../../../lib/api/errors";
import { KioskReplayResolution } from "../KioskReplayResolution";
import { useResolveReplay, type RecoveryReplay } from "../useKioskReplays";

vi.mock("../../../lib/api", () => ({ staffRequest: vi.fn() }));
const request = vi.mocked(staffRequest);
const id = "65932d3e-ea96-4782-84ea-e07dca70ce56";
const replacementId = "25b756c0-58fb-496d-b9f6-93f1af100e39";
const path = `/admin/kiosk-replays/${id}/resolve/`;
const failed = { id, makerspace_id: 3, resolution_code: null, recovery_request_id: 20 } as RecoveryReplay;
beforeEach(() => { request.mockReset(); });

function setup() {
  const client = new QueryClient({ defaultOptions: { mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  const wrapper = ({ children }: PropsWithChildren) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  return { wrapper, invalidate };
}

it("confirms review without changing the handover and refreshes all affected views", async () => {
  let finish!: (value: RecoveryReplay) => void;
  request.mockImplementation(() => new Promise(resolve => { finish = resolve; }));
  const { wrapper, invalidate } = setup();
  render(<KioskReplayResolution row={failed} />, { wrapper });
  const start = screen.getByRole("button", { name: "Acknowledge — no change occurred" });
  fireEvent.click(start);
  expect(screen.getByText("Confirm you verified that no physical change occurred. This records review only and does not alter inventory, the request or the failed evidence.")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(request).not.toHaveBeenCalled();
  fireEvent.click(start);
  const acknowledge = screen.getByRole("button", { name: "Confirm acknowledgement" });
  act(() => { fireEvent.click(acknowledge); fireEvent.click(acknowledge); });
  const pending = await screen.findByRole("button", { name: "Recording review…" });
  expect(pending).toBeDisabled();
  fireEvent.click(pending);
  expect(request).toHaveBeenCalledExactlyOnceWith(path, { method: "POST", body: JSON.stringify({ resolution_code: "acknowledged_no_change" }) });
  finish({ ...failed, resolution_code: "acknowledged_no_change" });
  await waitFor(() => {
    for (const queryKey of [["kiosk-replays", 3], ["kiosk-replay", id], ["direct-loans", 3], ["inventory", 3]]) {
      expect(invalidate).toHaveBeenCalledWith({ queryKey });
    }
  });
});

it("links a replacement command using only its UUID and resolution code", async () => {
  request.mockResolvedValue({ ...failed, resolution_code: "replaced_online", replacement_command_id: replacementId });
  const { wrapper, invalidate } = setup();
  const { result } = renderHook(() => useResolveReplay(3), { wrapper });
  await result.current.mutateAsync({ id, resolution_code: "replaced_online", replacement_command_id: replacementId });
  expect(request).toHaveBeenCalledExactlyOnceWith(path, { method: "POST", body: JSON.stringify({
    resolution_code: "replaced_online", replacement_command_id: replacementId,
  }) });
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["kiosk-replay", id] });
});

it("has no resolution controls once a review is recorded", () => {
  const { wrapper } = setup();
  const view = render(<KioskReplayResolution row={{ ...failed, resolution_code: "acknowledged_no_change" }} />, { wrapper });
  expect(view.container).toBeEmptyDOMElement();
  expect(request).not.toHaveBeenCalled();
});

it.each([
  [404, "not_found", "Not found.", "This item doesn't exist or you can't access it."],
  [423, "tenant_migration_quiesced", "This makerspace is temporarily frozen for tenant migration.", "This makerspace is temporarily frozen for tenant migration."],
  [403, "permission_denied", "You do not have permission to perform this action.", "You do not have permission to perform this action."],
  [409, "replay_resolution_conflict", "This failure has already been reviewed with a different resolution.", "This failure has already been reviewed with a different resolution."],
  [423, "space_read_only", "Read only.", "This space is read-only: you can view and export, but nothing new can be created."],
] as const)("preserves %s %s from the resolution endpoint without changing cached rows", async (status, code, detail, message) => {
  request.mockRejectedValue(new StructuredApiError(status, { code, detail }));
  const { wrapper, invalidate } = setup();
  const { result } = renderHook(() => useResolveReplay(3), { wrapper });
  await expect(result.current.mutateAsync({ id, resolution_code: "acknowledged_no_change" }))
    .rejects.toMatchObject({ status, code, message });
  expect(request).toHaveBeenCalledExactlyOnceWith(path, { method: "POST", body: JSON.stringify({ resolution_code: "acknowledged_no_change" }) });
  expect(invalidate).not.toHaveBeenCalled();
});
