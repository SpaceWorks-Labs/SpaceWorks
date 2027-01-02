/** Decision 2306: a staff booking, its date filters and the check-out issues list use the SPACE's clock. Pacific/Chatham
 *  (+13:45 in summer, +12:45 after the April clock change) is nobody's reader zone here, so the old code differed. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, renderHook, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";

import { BookingIssuesList } from "./BookingIssuesList";
import { useSpaceBookings, type BookableSpace } from "./bookingsApi";
import { StaffBookingForm } from "./StaffBookingForm";
import { StaffListContext } from "./StaffListContext";

const mock = vi.hoisted(() => ({ request: vi.fn(), previewPrice: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), staffRequest: mock.request }));
vi.mock("./StaffBookingAvailability", () => ({ StaffBookingAvailability: () => null }));
vi.mock("./BookingReadiness", () => ({ StaffBookingReadiness: () => null }));
vi.mock("./staffBookingApi", () => ({
  useBookingEligibleMembers: () => ({ data: { results: [{ member_id: 8, display_name: "Ada" }], next: null, previous: null }, isLoading: false, error: null }),
  useStaffCreateBooking: () => ({ mutate: vi.fn(), isPending: false, isSuccess: false, error: null }),
  getBookingMachineTypes: vi.fn(), previewStaffBookingPrice: mock.previewPrice,
}));

const zone = "Pacific/Chatham";
const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <StaffListContext.Provider value={{ ownerName: "", canShare: false, makerspace: { id: 2, timezone: zone } }}>{children}</StaffListContext.Provider>
</QueryClientProvider>;

beforeEach(() => { mock.request.mockReset(); mock.previewPrice.mockReset(); });

it("types a staff booking on the space's clock and names it", async () => {
  mock.previewPrice.mockResolvedValue({ charges: "off", quote: null, price_confirmation: "a".repeat(64) });
  render(<StaffBookingForm makerspaceId={2} space={{ id: 4, makerspace_id: 2, custom_form: null } as BookableSpace} />, { wrapper });
  fireEvent.focus(screen.getByRole("combobox", { name: "Member" }));
  fireEvent.mouseDown(screen.getByRole("option", { name: "Ada" }));
  fireEvent.change(screen.getByLabelText(`Starts (space time, ${zone})`), { target: { value: "2030-04-08T10:00" } });
  fireEvent.change(screen.getByLabelText(`Ends (space time, ${zone})`), { target: { value: "2030-04-08T11:00" } });
  fireEvent.click(screen.getByRole("button", { name: "Review price" }));
  await waitFor(() => expect(mock.previewPrice).toHaveBeenCalledWith(4, {
    member_id: 8, starts_at: "2030-04-07T21:15:00.000Z", ends_at: "2030-04-07T22:15:00.000Z" }));
});

it("reads typed date filters on the space's clock and keeps a full instant as it is", async () => {
  mock.request.mockResolvedValue({ count: 0, next: null, previous: null, results: [] });
  renderHook(() => useSpaceBookings(8, { starts_at: "2030-01-01T10:00", ends_at: "2030-04-08T10:00:00.000Z" }), { wrapper });
  await waitFor(() => expect(mock.request).toHaveBeenCalled());
  const query = new URLSearchParams(String(mock.request.mock.calls[0][0]).split("?")[1]);
  expect([query.get("starts_at"), query.get("ends_at")]).toEqual(["2029-12-31T20:15:00.000Z", "2030-04-08T10:00:00.000Z"]);
});

it("shows when an issue's booking was on the space's clock", async () => {
  mock.request.mockResolvedValue({ count: 1, next: null, previous: null, open_count: 1, results: [{ id: 1, booking_id: 4, space_id: 8,
    space_name: "Lab", booker_name: "Ada", starts_at: "2026-12-19T12:30:00Z", ends_at: "2026-12-19T13:30:00Z", outcome: "damaged",
    remark: "Scratched", source: "staff", created_at: "2026-12-19T14:00:00Z", resolved_at: null, resolution_note: "" }] });
  render(<BookingIssuesList makerspaceId={2} />, { wrapper });
  expect(await screen.findByText(/Dec 20, 2026,? 2:15\sAM GMT\+13:45/)).toBeVisible();
});
