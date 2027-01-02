import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { BookingArrivalScanner } from "./BookingArrivalScanner";

const { staff } = vi.hoisted(() => ({ staff: vi.fn() }));
vi.mock("../../lib/api", () => ({ staffRequest: staff, staffRequestBlob: vi.fn() }));
vi.mock("../../components/ui/QrScanner", () => ({ default: () => null }));

const base = { booking_id: 12, display_name: "Booker", space_name: "Room", timezone: "UTC", starts_at: "2030-01-01T10:00:00Z",
  ends_at: "2030-01-01T11:00:00Z", status: "confirmed", arrived_at: null, waiver_state: "not_required", can_arrive: true,
  can_print_pass: false, can_reverse: false, can_depart: false };

function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(<QueryClientProvider client={client}><BookingArrivalScanner makerspaceId={3} spaceId={9} /></QueryClientProvider>);
  return invalidate;
}
function find() {
  fireEvent.change(screen.getByRole("searchbox", { name: "Booking QR" }), { target: { value: "spaceworks-booking:private" } });
  fireEvent.click(screen.getByRole("button", { name: "Find" }));
}
beforeEach(() => { staff.mockReset(); });

it("resolves a booking that can arrive and confirms it, refreshing the lists", async () => {
  staff.mockImplementation(async (path: string) => path.endsWith("/confirm/") ? { ...base, arrived_at: "2030-01-01T10:01:00Z", can_arrive: false, can_reverse: true } : base);
  const invalidate = show();
  find();
  fireEvent.click(await screen.findByRole("button", { name: "Confirm arrival" }));
  expect(await screen.findByText("Booker arrived")).toBeInTheDocument();
  expect(staff).toHaveBeenCalledWith("/admin/spaces/9/arrival/confirm/", { method: "POST", body: JSON.stringify({ credential: "spaceworks-booking:private" }) });
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["bookings", 3] });
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["booking-space", 9] });
  expect(screen.queryByRole("button", { name: "Confirm arrival" })).toBeNull();
});

it("offers only the reversal for a booking that already arrived, and records it", async () => {
  const arrived = { ...base, arrived_at: "2030-01-01T10:01:00Z", can_arrive: false, can_reverse: true };
  staff.mockImplementation(async (path: string) => path.endsWith("/reverse/") ? { ...arrived, arrived_at: null, can_reverse: false } : arrived);
  show();
  find();
  expect(await screen.findByText(/Arrival recorded/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Confirm arrival" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Reverse recorded arrival" }));
  expect(staff).not.toHaveBeenCalledWith("/admin/spaces/9/arrival/12/reverse/", expect.anything()); // screens-01a F17: it asks first
  fireEvent.click(screen.getByRole("button", { name: "Reverse arrival" }));
  expect(await screen.findByText("Booker arrival reversed")).toBeInTheDocument();
  expect(staff).toHaveBeenCalledWith("/admin/spaces/9/arrival/12/reverse/", { method: "POST", body: "{}" });
});

it("does not offer to confirm a booking the server says cannot arrive yet", async () => {
  staff.mockResolvedValue({ ...base, can_arrive: false, status: "pending" });
  show();
  find();
  expect(await screen.findByText(/No active arrival/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Confirm arrival" })).toBeNull();
  expect(screen.getByRole("button", { name: "Scan another" })).toBeInTheDocument();
});

it("shows the refusal when the QR does not resolve, and offers another scan", async () => {
  staff.mockRejectedValue(new Error("This QR is for another space"));
  show();
  find();
  expect(await screen.findByText("Couldn’t record arrival")).toBeInTheDocument();
  expect(screen.getByText("This QR is for another space")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Scan another" })).toBeInTheDocument();
});

it("drops the resolved booking and says why when confirming is refused", async () => {
  staff.mockImplementation(async (path: string) => {
    if (path.endsWith("/confirm/")) throw new Error("Arrival window is closed");
    return base;
  });
  show();
  find();
  fireEvent.click(await screen.findByRole("button", { name: "Confirm arrival" }));
  expect(await screen.findByText("Arrival window is closed")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Confirm arrival" })).toBeNull();
});

it("shows the check-out form for a booking that can depart and records it", async () => {
  const arrived = { ...base, arrived_at: "2030-01-01T10:01:00Z", can_arrive: false, can_depart: true };
  staff.mockImplementation(async (path: string) => path.endsWith("/depart/") ? { ...arrived, departed_at: "2030-01-01T10:50:00Z", can_depart: false } : arrived);
  const invalidate = show();
  find();
  fireEvent.click(await screen.findByRole("button", { name: "Record check-out" }));
  expect(await screen.findByText("Booker checked out")).toBeInTheDocument();
  expect(staff).toHaveBeenCalledWith("/admin/spaces/9/arrival/12/depart/", { method: "POST", body: JSON.stringify({ outcome: "all_good", remark: "" }) });
  await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: ["booking-issues", 3] }));
});

it("screens-01a F17: a failed check-out for one guest is gone when the next guest is scanned", async () => {
  let scans = 0;
  staff.mockImplementation(async (path: string) => {
    if (path.endsWith("/depart/")) throw new Error("The check-out failed.");
    scans += 1;
    return { ...base, display_name: scans === 1 ? "Asha" : "Ben", arrived_at: "2030-01-01T10:01:00Z", can_arrive: false, can_depart: true };
  });
  show();
  find();
  fireEvent.click(await screen.findByRole("button", { name: /Check out|Record check-out/ }));
  expect(await screen.findByText("The check-out failed.")).toBeInTheDocument();
  find();
  expect(await screen.findByText("Ben")).toBeInTheDocument();
  expect(screen.queryByText("The check-out failed.")).toBeNull();
});
