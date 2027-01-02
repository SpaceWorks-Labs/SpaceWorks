import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";
import { StructuredApiError } from "../../lib/api/errors";
import type { DirectLoan } from "./DirectLoanList";
import { useDirectLoanReturn } from "./useDirectLoanReturn";

// UI-EDIT-A (decision 1121): a direct handout returned at another desk while this return was open.
const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../lib/api")>("../../lib/api"), staffRequest }));

const loan: DirectLoan = { id: 8, request_id: 41, public_token: "t", status: "checked_out", target_label: "Ada", due_at: null,
  issued_by: null, items: [{ product_name: "Drill", quantity: 1 }], return_scan_required: false };
const makerspace = { id: 7, name: "Lab", slug: "lab", public_code: "LAB", telegram_group_chat_id: "", frontend_domain: null, hidden_from_central_directory: false };
let client: QueryClient;
const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
beforeEach(() => { staffRequest.mockReset(); client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } }); });

it("explains a handout already returned at another desk and refreshes the list", async () => {
  staffRequest.mockRejectedValue(new StructuredApiError(409, { code: "invalid_transition", detail: "Direct loan is not currently checked out." }));
  const invalidate = vi.spyOn(client, "invalidateQueries");
  const { result } = renderHook(() => useDirectLoanReturn(makerspace), { wrapper });
  act(() => { result.current.openReturnModal(loan); result.current.setReturnEvidenceId(3); result.current.setReturnNotes("Back on the shelf"); });
  act(() => result.current.submitReturn([{ item_id: 4, returned: 1, damaged: 0, missing: 0 }]));
  await waitFor(() => expect(result.current.error).toMatch(/already moved on/));
  expect(result.current.error).not.toContain("Direct loan is not currently checked out.");
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["direct-loans", 7] });
  // The modal keeps what staff typed, so nothing is lost while they check the refreshed list.
  expect(result.current.returnNotes).toBe("Back on the shelf");
  expect(result.current.returnEvidenceId).toBe(3);
});

it("explains a refused return that is not stale without refreshing the list", async () => {
  staffRequest.mockRejectedValue(new StructuredApiError(409, { code: "evidence_not_uploaded", detail: "Evidence has not been uploaded." }));
  const invalidate = vi.spyOn(client, "invalidateQueries");
  const { result } = renderHook(() => useDirectLoanReturn(makerspace), { wrapper });
  act(() => { result.current.openReturnModal(loan); result.current.setReturnEvidenceId(3); result.current.setReturnNotes("Back"); });
  act(() => result.current.submitReturn([{ item_id: 4, returned: 1, damaged: 0, missing: 0 }]));
  await waitFor(() => expect(result.current.error).toMatch(/photo hasn't finished uploading/));
  expect(invalidate).not.toHaveBeenCalled();
});

it("posts a partial return with its QR and refreshes lending data", async () => {
  staffRequest.mockResolvedValue(loan);
  const invalidate = vi.spyOn(client, "invalidateQueries");
  const { result } = renderHook(() => useDirectLoanReturn(makerspace), { wrapper });
  act(() => {
    result.current.openReturnModal({ ...loan, return_scan_required: true });
    result.current.setReturnEvidenceId(3);
    result.current.setReturnNotes("First unit back");
    result.current.setReturnQrPayload("DRILL-1", "camera");
  });
  act(() => result.current.submitReturn([{ item_id: 4, returned: 1, damaged: 0, missing: 0 }], [], true));
  await waitFor(() => expect(result.current.returningLoan).toBeNull());
  const [path, options] = staffRequest.mock.calls[0];
  expect(path).toBe("/admin/direct-loans/8/return");
  expect(options.headers["Idempotency-Key"]).toEqual(expect.any(String));
  expect(JSON.parse(options.body)).toMatchObject({ allow_partial: true, qr_payload: "DRILL-1", capture_source: "camera",
    resolutions: [{ item_id: 4, returned: 1, damaged: 0, missing: 0 }] });
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["direct-loans", 7] });
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["member", "borrowing-history", 7] });
});
