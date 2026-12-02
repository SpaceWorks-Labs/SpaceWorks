import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";
import { useBookingResourceReports } from "./bookingReportsApi";

const { request, blob } = vi.hoisted(() => ({ request: vi.fn(), blob: vi.fn() }));
vi.mock("../../lib/api", () => ({ staffRequest: request, staffRequestBlob: blob }));

beforeEach(() => { request.mockReset(); blob.mockReset(); request.mockResolvedValue({ rows: [["Room", 2]] }); });
function wrapper({ children }: { children: ReactNode }) {
  return <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>{children}</QueryClientProvider>;
}

it("exports a CSV for the resource and period without loading the report", async () => {
  blob.mockResolvedValue(new Blob(["a,b"]));
  const { result } = renderHook(() => useBookingResourceReports(3, 9, "2030-01-01", "2030-01-31", false), { wrapper });
  await act(() => result.current.download.mutateAsync({ key: "booking-reservations", format: "csv" }));
  const url = blob.mock.calls[0][0] as string;
  expect(url).toContain("/admin/makerspace/3/reports/booking-reservations/export?");
  expect(url).toContain("subject_id=9");
  expect(url).toContain("start=2030-01-01");
  expect(url).toContain("format=csv");
  expect(request).not.toHaveBeenCalled();
});

it("shows the refusal when the export is refused", async () => {
  blob.mockRejectedValue(new Error("Reports are switched off"));
  const { result } = renderHook(() => useBookingResourceReports(3, 9, "", "", false), { wrapper });
  await act(async () => { await result.current.download.mutateAsync({ key: "booking-answers", format: "pdf" }).catch(() => undefined); });
  await waitFor(() => expect(result.current.download.error?.message).toBe("Reports are switched off"));
});

it("does not load the report for an inverted period and says the period is invalid", async () => {
  const { result } = renderHook(() => useBookingResourceReports(3, 9, "2030-02-01", "2030-01-01", true), { wrapper });
  expect(result.current.validPeriod).toBe(false);
  expect(result.current.query.fetchStatus).toBe("idle");
  expect(request).not.toHaveBeenCalled();
});

it("rejects a report cell that is not a scalar before it reaches the table", async () => {
  request.mockResolvedValue({ rows: [[{ nested: true }]] });
  const { result } = renderHook(() => useBookingResourceReports(3, 9, "", "", true), { wrapper });
  await waitFor(() => expect(result.current.query.isError).toBe(true));
  await waitFor(() => expect(result.current.query.error?.message).toBe("Invalid resource report cell."));
});
