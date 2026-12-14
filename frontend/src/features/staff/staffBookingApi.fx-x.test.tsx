import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
import { expect, it, vi } from "vitest";
import { StructuredApiError } from "../../lib/api/errors";
import { useStaffCreateBooking } from "./staffBookingApi";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), staffRequest }));

it("reuses the key for a recurring series retry after an outage", async () => {
  const failure = new StructuredApiError(503, { code: "unavailable", detail: "Try again." });
  staffRequest.mockRejectedValueOnce(failure).mockResolvedValueOnce({ occurrences: [] });
  const client = new QueryClient({ defaultOptions: { mutations: { retry: false } } });
  const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  const { result } = renderHook(() => useStaffCreateBooking(2, 4), { wrapper });
  const payload = { count: 3, member_id: 5, note: "", starts_at: "2030-01-01T10:00:00Z", ends_at: "2030-01-01T11:00:00Z" };
  await act(async () => {
    await expect(result.current.mutateAsync(payload)).rejects.toMatchObject({ status: 503, code: "unavailable" });
  });
  await act(async () => { await result.current.mutateAsync(payload); });
  expect(staffRequest.mock.calls).toHaveLength(2);
  expect(staffRequest.mock.calls[0]).toEqual(["/admin/spaces/4/recurring-bookings/", {
    method: "POST", headers: { "Idempotency-Key": expect.any(String) }, body: JSON.stringify(payload),
  }]);
  expect(staffRequest.mock.calls[1]).toEqual(staffRequest.mock.calls[0]);
});
