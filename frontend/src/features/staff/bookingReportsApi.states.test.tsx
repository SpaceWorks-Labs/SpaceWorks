import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, renderHook, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";
import { useBookingResourceReports } from "./bookingReportsApi";
import { BookingResourceAnalytics } from "./BookingResourceAnalytics";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest: request }));

beforeEach(() => { request.mockReset(); request.mockResolvedValue({ rows: [["Room", 2]] }); });
function wrapper({ children }: { children: ReactNode }) {
  return <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>{children}</QueryClientProvider>;
}

it("estimates and queues the PDF for the resource and period without loading analytics", async () => {
  request.mockImplementation(async (url, options) => {
    if (url.includes("/estimate?")) return { row_count: 1, at_least: false, background_available: true };
    return options?.method === "POST"
      ? { id: "pdf-job", status: "ready", expires_at: "2030-02-01T00:00:00Z" }
      : { results: [] };
  });
  render(<BookingResourceAnalytics makerspaceId={3} spaceId={9} features={["pdf"]} />, { wrapper });
  fireEvent.change(screen.getByLabelText("Start date"), { target: { value: "2030-01-01" } });
  fireEvent.change(screen.getByLabelText("End date (inclusive)"), { target: { value: "2030-01-31" } });
  fireEvent.click(screen.getByRole("button", { name: "Utilization PDF" }));
  expect(await screen.findByText("1 estimated row.")).toBeVisible();
  fireEvent.click(await screen.findByRole("button", { name: "Prepare PDF in background" }));
  const path = "/admin/makerspace/3/reports/booking-resource-utilization-pdf/export";
  const query = "subject_kind=bookable_space&subject_id=9&start=2030-01-01&end=2030-01-31&format=pdf";
  await waitFor(() => expect(request).toHaveBeenCalledWith(`${path}/jobs?${query}`, { method: "POST" }));
  expect(request.mock.calls.some(([url]) => url.includes("/analytics/"))).toBe(false);
});

it("shows the refusal when the export is refused", async () => {
  request.mockRejectedValue(new Error("Reports are switched off"));
  render(<BookingResourceAnalytics makerspaceId={3} spaceId={9} features={["exports"]} />, { wrapper });
  fireEvent.click(screen.getByRole("button", { name: "Custom answers CSV" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Reports are switched off");
  expect(request).toHaveBeenCalledWith("/admin/makerspace/3/reports/booking-answers/export/estimate?subject_kind=bookable_space&subject_id=9&format=csv");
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
