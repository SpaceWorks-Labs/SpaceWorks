import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, renderHook, screen, waitFor, within } from "@testing-library/react";
import type { PropsWithChildren } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";

import { staffRequest } from "../../../lib/api";
import { StructuredApiError } from "../../../lib/api/errors";
import { useQuickDecision, type HubRow } from "../requestsHubApi";
import { RequestsHubRow } from "../RequestsHubRow";
// What the server answers: `backend/tests/answer_contracts/test_hub_registration.py`.
import served from "../../../../../backend/tests/answer_contracts/fixtures/hub-registration-row.json";

vi.mock("../../../lib/api", async original => ({ ...await original<object>(), staffRequest: vi.fn() }));
const request = vi.mocked(staffRequest);
beforeEach(() => { request.mockReset(); });

function setup() {
  const client = new QueryClient({ defaultOptions: { mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  const wrapper = ({ children }: PropsWithChildren) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  return { ...renderHook(() => useQuickDecision(4), { wrapper }), invalidate };
}

const row: HubRow = {
  type: "loan_request", area: "lending", id: "12", title: "Oscilloscope", subtitle: "",
  status: "pending_approval", created_at: "2026-11-18T10:00:00Z", due_at: null, overdue: false,
  requester: null, assignee: null, link: { tab: "requests", filters: { id: "12" } }, quick_actions: ["accept", "reject"],
};
function showRow(shown = row) {
  const client = new QueryClient({ defaultOptions: { mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter>
    <RequestsHubRow row={shown} makerspaceId={4} routing={{ slug: "lab", guestOnly: false, singleTenantLocked: false }}
      onOnlyRequester={vi.fn()} />
  </MemoryRouter></QueryClientProvider>);
  return client;
}

it("approving a registration names the version on screen and links to its answers (decision 2359)", async () => {
  request.mockRejectedValue(new StructuredApiError(409, { code: "bulk_failed", detail: "Nothing was changed", failed_id: 31,
    cause: { code: "stale_version", detail: "This registration changed after you opened the list." } }));
  showRow(served);
  const answers = screen.getByRole("link", { name: "Read the answers: Partner workshop" });
  expect(answers.getAttribute("href")).toContain("event=4");
  fireEvent.click(screen.getByRole("button", { name: "Approve: Partner workshop" }));
  expect(await screen.findByText(/This registration changed after you opened the list/)).toBeVisible();
  expect(JSON.parse(String(request.mock.calls[0][1]?.body))).toEqual({ ids: [31], reason: "", versions: { 31: 7 } });
});

it("a row without answers says nothing about them", () => {
  showRow({ ...served, has_answers: false });
  expect(screen.queryByRole("link", { name: /Read the answers/ })).toBeNull();
});

it("cancels a rejection without a request and submits only one fast acceptance", async () => {
  let finish!: (value: unknown) => void;
  request.mockImplementation(() => new Promise(resolve => { finish = resolve; }));
  showRow();
  fireEvent.click(screen.getByRole("button", { name: "Reject: Oscilloscope" }));
  const dialog = screen.getByRole("dialog");
  fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
  expect(request).not.toHaveBeenCalled();

  const accept = screen.getByRole("button", { name: "Accept: Oscilloscope" });
  act(() => { fireEvent.click(accept); fireEvent.click(accept); });
  await waitFor(() => expect(accept).toBeDisabled());
  expect(request).toHaveBeenCalledExactlyOnceWith("/admin/bulk/requests/accept", {
    method: "POST", body: JSON.stringify({ ids: [12], reason: "" }),
  });
  finish({ decided: 1, ids: [12] });
  await waitFor(() => expect(accept).toBeEnabled());
});

it("renders the canonical concealed decision copy without Retry", async () => {
  request.mockRejectedValue(new StructuredApiError(404, { code: "not_found", detail: "Not found." }));
  const client = showRow();
  fireEvent.click(screen.getByRole("button", { name: "Accept: Oscilloscope" }));
  expect(await screen.findByText("This item doesn't exist or you can't access it.")).toBeVisible();
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 404, code: "not_found" });
  expect(screen.queryByRole("button", { name: /retry|try again/i })).not.toBeInTheDocument();
});

it.each([
  ["booking", "approve", "", "/admin/bulk/bookings/approve"],
  ["event_registration", "approve", "", "/admin/bulk/event-registrations/approve"],
  ["refund_case", "decline", "Outside policy", "/admin/makerspaces/4/refund-cases/bulk/decline"],
] as const)("routes a %s decision to its bulk endpoint and refreshes the queues", async (type, decision, reason, path) => {
  request.mockResolvedValue({ decided: 1, ids: [12] });
  const { result, invalidate } = setup();
  await result.current.mutateAsync({ row: { type, id: "12" } as HubRow, decision, reason });
  expect(request).toHaveBeenCalledExactlyOnceWith(path, { method: "POST", body: JSON.stringify({ ids: [12], reason }) });
  for (const key of ["requests-hub", "dashboard", "booking-queue", "event-registration-queue", "refund-cases"]) {
    expect(invalidate).toHaveBeenCalledWith({ queryKey: [key, 4] });
  }
});

it.each([
  [404, "not_found", "Not found.", "This item doesn't exist or you can't access it."],
  [403, "permission_denied", "You do not have permission to perform this action.", "You do not have permission to perform this action."],
  [409, "bulk_failed", "Nothing was changed: one item could not be decided.", "Nothing was changed: one item could not be decided."],
  [503, "service_unavailable", "Requests are unavailable.", "Requests are unavailable."],
] as const)("keeps %s %s available to the caller and refreshes stale decisions", async (status, code, detail, message) => {
  request.mockRejectedValue(new StructuredApiError(status, { code, detail }));
  const { result, invalidate } = setup();
  await expect(result.current.mutateAsync({ row: { type: "loan_request", id: "12" } as HubRow, decision: "accept", reason: "" }))
    .rejects.toMatchObject({ status, code, message });
  expect(request).toHaveBeenCalledTimes(1);
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["requests-hub", 4] });
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["pending", 4] });
});

it("refuses unsupported row types locally without sending a decision", async () => {
  const { result } = setup();
  await expect(result.current.mutateAsync({ row: { type: "volunteer_hours", id: "12" } as HubRow, decision: "approve", reason: "" }))
    .rejects.toThrow("No inline decision for this type.");
  expect(request).not.toHaveBeenCalled();
});
