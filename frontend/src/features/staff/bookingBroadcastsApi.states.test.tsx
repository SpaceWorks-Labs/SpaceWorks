import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";
import { useBookingBroadcasts } from "./bookingBroadcastsApi";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../lib/api", () => ({ staffRequest: request }));

const input = { subject: "Closed", body: "Hi", statuses: ["confirmed" as const], window_start: "2030-01-01T00:00:00Z", window_end: "2030-01-08T00:00:00Z" };
beforeEach(() => { request.mockReset(); request.mockResolvedValue({ count: 0, next: null, previous: null, results: [] }); });
function setup() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  return { invalidate, wrapper: ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider> };
}

it("saves a draft broadcast for the space and refreshes the history", async () => {
  const { invalidate, wrapper } = setup();
  const { result } = renderHook(() => useBookingBroadcasts(3, 9, 1), { wrapper });
  await waitFor(() => expect(result.current.history.isSuccess).toBe(true));
  request.mockResolvedValueOnce({ id: 1, status: "draft" });
  await act(() => result.current.compose.mutateAsync(input));
  expect(request).toHaveBeenCalledWith("/admin/spaces/9/broadcasts/", { method: "POST", body: JSON.stringify(input) });
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["booking-broadcasts", 3, 9] });
});

it.each(["queue", "cancel"] as const)("sends the %s action for one broadcast and refreshes the history", async (action) => {
  const { invalidate, wrapper } = setup();
  const { result } = renderHook(() => useBookingBroadcasts(3, 9, 1), { wrapper });
  await waitFor(() => expect(result.current.history.isSuccess).toBe(true));
  request.mockResolvedValueOnce({ id: 7, status: "queued" });
  await act(() => result.current.action.mutateAsync({ id: 7, action }));
  expect(request).toHaveBeenCalledWith(`/admin/spaces/9/broadcasts/7/${action}/`, { method: "POST", body: "{}" });
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["booking-broadcasts", 3, 9] });
});

it("surfaces a refused draft and leaves the history alone", async () => {
  const { invalidate, wrapper } = setup();
  const { result } = renderHook(() => useBookingBroadcasts(3, 9, 1), { wrapper });
  await waitFor(() => expect(result.current.history.isSuccess).toBe(true));
  request.mockRejectedValueOnce(new Error("Window must end within 366 days"));
  await act(async () => { await result.current.compose.mutateAsync(input).catch(() => undefined); });
  await waitFor(() => expect(result.current.compose.error?.message).toBe("Window must end within 366 days"));
  expect(invalidate).not.toHaveBeenCalled();
});
