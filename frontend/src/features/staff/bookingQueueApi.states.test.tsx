import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";
import { useRecordDeparture, useResolveIssue } from "./bookingQueueApi";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../lib/api", () => ({ staffRequest: request }));

beforeEach(() => { request.mockReset(); });
function setup() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  return { invalidate, wrapper: ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider> };
}
const keys = (invalidate: { mock: { calls: unknown[][] } }) => invalidate.mock.calls.map(call => (call[0] as { queryKey: unknown[] }).queryKey);

it("resolves an open issue with the note and refreshes the queue, issues, space and report caches", async () => {
  const { invalidate, wrapper } = setup();
  request.mockResolvedValue({ id: 4 });
  const { result } = renderHook(() => useResolveIssue(3), { wrapper });
  await act(() => result.current.mutateAsync({ id: 4, note: "Fixed the latch" }));
  expect(request).toHaveBeenCalledWith("/admin/booking-issues/4/resolve/", { method: "POST", body: JSON.stringify({ note: "Fixed the latch" }) });
  expect(keys(invalidate)).toEqual([["booking-queue", 3], ["booking-issues", 3], ["booking-space"], ["bookings", 3], ["operations-report"]]);
});

it("keeps every cache untouched and exposes the refusal when resolving an issue fails", async () => {
  const { invalidate, wrapper } = setup();
  request.mockRejectedValue(new Error("Issue already resolved"));
  const { result } = renderHook(() => useResolveIssue(3), { wrapper });
  await act(async () => { await result.current.mutateAsync({ id: 4, note: "" }).catch(() => undefined); });
  await waitFor(() => expect(result.current.error?.message).toBe("Issue already resolved"));
  expect(invalidate).not.toHaveBeenCalled();
});

it("records a staff check-out on the space arrival endpoint and refreshes the queues", async () => {
  const { invalidate, wrapper } = setup();
  request.mockResolvedValue({ departed_at: "2030-01-01T10:50:00Z", can_depart: false });
  const { result } = renderHook(() => useRecordDeparture(3, 9), { wrapper });
  await act(() => result.current.mutateAsync({ bookingId: 12, outcome: "damaged", remark: "Chair broke" }));
  expect(request).toHaveBeenCalledWith("/admin/spaces/9/arrival/12/depart/", { method: "POST", body: JSON.stringify({ outcome: "damaged", remark: "Chair broke" }) });
  expect(keys(invalidate)).toContainEqual(["booking-issues", 3]);
});

it("does not refresh anything when the check-out is refused", async () => {
  const { invalidate, wrapper } = setup();
  request.mockRejectedValue(new Error("Booking has not arrived"));
  const { result } = renderHook(() => useRecordDeparture(3, 9), { wrapper });
  await act(async () => { await result.current.mutateAsync({ bookingId: 12, outcome: "all_good", remark: "" }).catch(() => undefined); });
  await waitFor(() => expect(result.current.error?.message).toBe("Booking has not arrived"));
  expect(invalidate).not.toHaveBeenCalled();
});
