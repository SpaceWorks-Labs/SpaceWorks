import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../lib/api/errors";
import { downloadBookingFile } from "./bookingConfirmationApi";
import { usePublicBookingResource } from "./bookingWebsiteApi";
import { useSubmitPublicBooking } from "./publicBookingsApi";

const { member, pub, blob } = vi.hoisted(() => ({ member: vi.fn(), pub: vi.fn(), blob: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(),
  tenantMemberRequest: member, tenantPublicRequest: pub, memberRequestBlob: blob }));

beforeEach(() => { member.mockReset(); pub.mockReset(); blob.mockReset(); });
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); vi.restoreAllMocks(); });

function setup() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  return { invalidate, wrapper: ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider> };
}

it("P1-F13 encodes the slug and resource token in the public resource path", async () => {
  pub.mockResolvedValue({});
  const { wrapper } = setup();
  renderHook(() => usePublicBookingResource("lab", "a/b?c"), { wrapper });
  await waitFor(() => expect(pub).toHaveBeenCalled());
  expect(pub.mock.calls[0][1]).toBe("/public/lab/spaces/a%2Fb%3Fc/");
});

it("P1-F13 revokes the download URL after the click has been handled, not in the same tick", async () => {
  vi.useFakeTimers();
  blob.mockResolvedValue(new Blob(["x"]));
  const revoke = vi.fn();
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
  vi.stubGlobal("URL", { createObjectURL: () => "blob:x", revokeObjectURL: revoke });
  await downloadBookingFile("lab", "tok", "ics");
  expect(revoke).not.toHaveBeenCalled();
  await vi.runAllTimersAsync();
  expect(revoke).toHaveBeenCalledWith("blob:x");
});

it("P1-F13 refetches the availability calendar after a 409 booking_conflict", async () => {
  const { invalidate, wrapper } = setup();
  member.mockRejectedValue(new StructuredApiError(409, { code: "booking_conflict", detail: "Taken." }));
  const { result } = renderHook(() => useSubmitPublicBooking("lab", "sp1"), { wrapper });
  await act(async () => { await result.current.mutateAsync({ starts_at: "2030-01-01T10:00:00Z", ends_at: "2030-01-01T11:00:00Z" }).catch(() => undefined); });
  await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: ["public-space-availability", "lab", "sp1"] }));
});
