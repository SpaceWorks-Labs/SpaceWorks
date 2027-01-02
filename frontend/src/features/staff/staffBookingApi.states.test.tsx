import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";
import { useStaffCreateBooking } from "./staffBookingApi";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest: request }));

const payload = { member_id: 5, starts_at: "2030-01-01T10:00:00Z", ends_at: "2030-01-01T11:00:00Z", note: "" };
beforeEach(() => { request.mockReset(); });
function setup() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  return { invalidate, wrapper: ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider> };
}

it("books once for a member and refreshes bookings, availability and reports", async () => {
  const { invalidate, wrapper } = setup();
  request.mockResolvedValue({ id: 1 });
  const { result } = renderHook(() => useStaffCreateBooking(3, 9), { wrapper });
  await act(() => result.current.mutateAsync(payload));
  expect(request).toHaveBeenCalledWith("/admin/spaces/9/bookings/", { method: "POST", body: JSON.stringify(payload),
    headers: { "Idempotency-Key": expect.stringMatching(/^[0-9a-f-]{36}$/) } });
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["public-space-availability"] });
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["operations-report"] });
});

it("uses the recurring endpoint when a count is given", async () => {
  const { wrapper } = setup();
  request.mockResolvedValue({ occurrences: [] });
  const { result } = renderHook(() => useStaffCreateBooking(3, 9), { wrapper });
  await act(() => result.current.mutateAsync({ ...payload, count: 4, interval_weeks: 1 }));
  expect(request.mock.calls[0][0]).toBe("/admin/spaces/9/recurring-bookings/");
});

it("sends a house booking with no member", async () => {
  const { wrapper } = setup();
  request.mockResolvedValue({ id: 2 });
  const { result } = renderHook(() => useStaffCreateBooking(3, 9), { wrapper });
  await act(() => result.current.mutateAsync({ house: true, starts_at: payload.starts_at, ends_at: payload.ends_at, note: "" }));
  expect(JSON.parse(request.mock.calls[0][1].body)).toEqual({ house: true, starts_at: payload.starts_at, ends_at: payload.ends_at, note: "" });
});

it.each(["booking_conflict", "price_changed"])("surfaces a 409 %s and refreshes nothing", async (code) => {
  const { invalidate, wrapper } = setup();
  request.mockRejectedValue(Object.assign(new Error(code), { status: 409, code }));
  const { result } = renderHook(() => useStaffCreateBooking(3, 9), { wrapper });
  await act(async () => { await result.current.mutateAsync({ ...payload, price_confirmation: "old" }).catch(() => undefined); });
  await waitFor(() => expect(result.current.error?.message).toBe(code));
  expect(invalidate).not.toHaveBeenCalled();
});
