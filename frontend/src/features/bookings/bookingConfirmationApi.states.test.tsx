import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";
import { downloadBookingFile, useBookingConfirmation } from "./bookingConfirmationApi";

const { request, blob } = vi.hoisted(() => ({ request: vi.fn(), blob: vi.fn() }));
vi.mock("../../lib/api", () => ({ memberRequest: request, memberRequestBlob: blob, getAccessToken: () => null }));

beforeEach(() => { request.mockReset(); blob.mockReset(); request.mockResolvedValue({ qr_value: "q1" }); });
function setup() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  return { invalidate, wrapper: ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider> };
}

it("replaces the private QR and reloads the confirmation", async () => {
  const { invalidate, wrapper } = setup();
  const { result } = renderHook(() => useBookingConfirmation("lab", "tok/1"), { wrapper });
  await waitFor(() => expect(result.current.detail.isSuccess).toBe(true));
  await act(() => result.current.rotate.mutateAsync());
  expect(request).toHaveBeenCalledWith("/public/lab/my-bookings/tok%2F1/rotate-checkin/", { method: "POST", body: "{}" });
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["member", "lab", "booking-confirmation", "signed-out", "tok/1"] });
});

it("keeps the old QR and surfaces the refusal when replacing it is refused", async () => {
  const { invalidate, wrapper } = setup();
  const { result } = renderHook(() => useBookingConfirmation("lab", "tok"), { wrapper });
  await waitFor(() => expect(result.current.detail.isSuccess).toBe(true));
  request.mockRejectedValueOnce(new Error("Arrival already recorded"));
  await act(async () => { await result.current.rotate.mutateAsync().catch(() => undefined); });
  await waitFor(() => expect(result.current.rotate.error?.message).toBe("Arrival already recorded"));
  expect(invalidate).not.toHaveBeenCalled();
});

it("does not retry or cache a confirmation the server refused", async () => {
  const { wrapper } = setup();
  request.mockRejectedValue(new Error("Booking cancelled"));
  const { result } = renderHook(() => useBookingConfirmation("lab", "tok"), { wrapper });
  await waitFor(() => expect(result.current.detail.isError).toBe(true));
  expect(request).toHaveBeenCalledOnce();
});

it.each([["png", "confirmation.png"], ["ics", "calendar.ics"], ["pdf", "pass.pdf"]] as const)("downloads the %s file from its own endpoint", async (kind, file) => {
  blob.mockResolvedValue(new Blob(["x"]));
  vi.stubGlobal("URL", { createObjectURL: () => "blob:x", revokeObjectURL: vi.fn() });
  const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
  try {
    await downloadBookingFile("lab", "tok", kind);
    expect(blob).toHaveBeenCalledWith(`/public/lab/my-bookings/tok/${file}`);
    expect(click).toHaveBeenCalledOnce();
  } finally { vi.unstubAllGlobals(); click.mockRestore(); }
});

it("downloads nothing when the file is refused", async () => {
  blob.mockRejectedValue(new Error("Pass not available"));
  const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
  try {
    await expect(downloadBookingFile("lab", "tok", "pdf")).rejects.toThrow("Pass not available");
    expect(click).not.toHaveBeenCalled();
  } finally { click.mockRestore(); }
});
