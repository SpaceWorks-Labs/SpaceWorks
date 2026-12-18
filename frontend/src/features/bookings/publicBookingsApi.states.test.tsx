import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";
import { useSubmitPublicBooking } from "./publicBookingsApi";
import { StructuredApiError } from "../../lib/api/errors";

const { member } = vi.hoisted(() => ({ member: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), tenantMemberRequest: member }));

const input = { starts_at: "2030-01-01T10:00:00Z", ends_at: "2030-01-01T11:00:00Z", quote_digest: "d1" };
beforeEach(() => { member.mockReset(); });
function setup() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  return { invalidate, wrapper: ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider> };
}

it("an instant booking is confirmed: it refreshes the member area and the space's availability", async () => {
  const { invalidate, wrapper } = setup();
  member.mockResolvedValue({ status: "confirmed" });
  const { result } = renderHook(() => useSubmitPublicBooking("lab", "sp 1"), { wrapper });
  await act(() => result.current.mutateAsync(input));
  expect(member).toHaveBeenCalledWith("lab", "/public/lab/spaces/sp%201/book/", {
    method: "POST", headers: { "Idempotency-Key": expect.any(String) }, body: JSON.stringify(input),
  });
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["member", "lab"] });
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["public-space-availability", "lab", "sp 1"] });
});

it("retains an operation key after an outage and changes it when the requested slot changes", async () => {
  const { wrapper } = setup();
  member.mockRejectedValue(new StructuredApiError(503, { code: "unavailable", detail: "Try again." }));
  const { result } = renderHook(() => useSubmitPublicBooking("lab", "sp1"), { wrapper });
  for (const booking of [input, input, { ...input, ends_at: "2030-01-01T12:00:00Z" }]) {
    await act(async () => { await expect(result.current.mutateAsync(booking)).rejects.toMatchObject({ status: 503, code: "unavailable" }); });
  }
  const keys = member.mock.calls.map(([, , init]) => init.headers["Idempotency-Key"]);
  expect(keys[0]).toEqual(expect.any(String));
  expect(keys[1]).toBe(keys[0]);
  expect(keys[2]).not.toBe(keys[0]);
});

it("a request that awaits approval refreshes the member area but leaves availability alone", async () => {
  const { invalidate, wrapper } = setup();
  member.mockResolvedValue({ status: "pending" });
  const { result } = renderHook(() => useSubmitPublicBooking("lab", "sp1"), { wrapper });
  await act(() => result.current.mutateAsync(input));
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["member", "lab"] });
  expect(invalidate).not.toHaveBeenCalledWith({ queryKey: ["public-space-availability", "lab", "sp1"] });
});

it.each(["booking_conflict", "price_changed", "membership_required"])("a refused booking (%s) keeps the form's caches as they were", async (code) => {
  const { invalidate, wrapper } = setup();
  member.mockRejectedValue(Object.assign(new Error(code), { status: code === "membership_required" ? 403 : 409, code }));
  const { result } = renderHook(() => useSubmitPublicBooking("lab", "sp1"), { wrapper });
  await act(async () => { await result.current.mutateAsync(input).catch(() => undefined); });
  await waitFor(() => expect(result.current.error?.message).toBe(code));
  expect(invalidate).not.toHaveBeenCalled();
});
