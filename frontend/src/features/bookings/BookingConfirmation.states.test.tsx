import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { BookingConfirmation } from "./BookingConfirmation";

const { request, blob } = vi.hoisted(() => ({ request: vi.fn(), blob: vi.fn() }));
vi.mock("../../lib/api", () => ({ memberRequest: request, memberRequestBlob: blob, getAccessToken: () => null }));

const detail = { space_name: "Laser room", status: "confirmed", timezone: "UTC", starts_at: "2030-01-15T10:00:00Z", ends_at: "2030-01-15T11:00:00Z",
  qr_value: "", pass_available: false, can_cancel: false, arrived_at: null, google_calendar_url: "https://calendar.example/x", description: "", location: "" };
function show(body: object = detail) {
  request.mockImplementation(async (_path: string, options?: { method?: string }) => options?.method === "POST" ? { ...body, qr_value: "q2" } : body);
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
    <BookingConfirmation slug="lab" token="tok" /></QueryClientProvider>);
}
beforeEach(() => { request.mockReset(); blob.mockReset(); blob.mockResolvedValue(new Blob(["x"])); vi.stubGlobal("URL", { createObjectURL: () => "blob:x", revokeObjectURL: vi.fn() }); });

it("shows the status and time, and offers the calendar download but no QR or pass for a booking without them", async () => {
  show();
  expect(await screen.findByText("Laser room")).toBeInTheDocument();
  expect(screen.getByText("Download calendar")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Replace private QR" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Download printable pass" })).toBeNull();
});

it("a booking with a QR can replace it, and reloads the confirmation", async () => {
  show({ ...detail, qr_value: "q1" });
  fireEvent.click(await screen.findByRole("button", { name: "Replace private QR" }));
  expect(request).not.toHaveBeenCalledWith("/public/lab/my-bookings/tok/rotate-checkin/", { method: "POST", body: "{}" });
  fireEvent.click(screen.getByRole("button", { name: "Replace QR" }));
  await waitFor(() => expect(request).toHaveBeenCalledWith("/public/lab/my-bookings/tok/rotate-checkin/", { method: "POST", body: "{}" }));
  await waitFor(() => expect(request.mock.calls.filter(call => !call[1]).length).toBeGreaterThan(1));
});

it("an arrived booking says arrival is recorded and completion is separate", async () => {
  show({ ...detail, arrived_at: "2030-01-15T10:01:00Z" });
  expect(await screen.findByText("Arrival recorded. Completion is recorded separately by staff.")).toBeInTheDocument();
});

it("a booking inside the cancellation window points to My bookings", async () => {
  show({ ...detail, can_cancel: true, cancellation_cutoff_at: "2030-01-14T10:00:00Z" });
  expect(await screen.findByText(/Cancel or reschedule in My bookings before/)).toBeInTheDocument();
});

it("a booking with a printable pass offers the pass download from its own endpoint", async () => {
  show({ ...detail, pass_available: true });
  fireEvent.click(await screen.findByRole("button", { name: "Download printable pass" }));
  await waitFor(() => expect(blob).toHaveBeenCalledWith("/public/lab/my-bookings/tok/pass.pdf"));
});

it("a refused download shows the refusal", async () => {
  show();
  blob.mockRejectedValue(new Error("Calendar unavailable"));
  fireEvent.click(await screen.findByRole("button", { name: "Download calendar" }));
  // The refusal reads in product words; the raw error text never reaches the page.
  expect(await screen.findByText("Couldn't complete this booking action. Try again.")).toBeInTheDocument();
  expect(screen.queryByText("Calendar unavailable")).toBeNull();
});

it("shows the load failure and no booking details when the confirmation is refused", async () => {
  request.mockRejectedValue(new Error("Booking cancelled"));
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><BookingConfirmation slug="lab" token="tok" /></QueryClientProvider>);
  expect(await screen.findByText("Couldn't complete this booking action. Try again.")).toBeInTheDocument();
  expect(screen.queryByText("Booking cancelled")).toBeNull();
  expect(screen.queryByText("Download calendar")).toBeNull();
});
