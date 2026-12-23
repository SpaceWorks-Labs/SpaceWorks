import { screen } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async (original) => ({ ...(await original<object>()), staffRequest }));
vi.mock("./EquipmentSubjectReport", () => ({ EquipmentSubjectReport: () => null }));
vi.mock("./RelatedFactsPanel", () => ({ RelatedFactsPanel: () => null }));
vi.mock("./BookingReadiness", () => ({ ExistingBookingReadiness: () => null }));
vi.mock("./BookingCheckout", () => ({ BookingCheckout: () => null }));
vi.mock("./StaffEquipmentProposal", () => ({ StaffEquipmentProposal: () => null }));

import { BookingRequests } from "./BookingRequests";
import { renderStaffPanel } from "./staffPanelTestkit";

const booking = (id: number, email: string, phone: string, is_house = false) => ({ id, name: `Booking ${id}`, email, phone, is_house,
  status: "completed", starts_at: "2030-01-01T10:00:00Z", ends_at: "2030-01-01T11:00:00Z", custom_answers: {}, note: "", payment: null });

beforeEach(() => { staffRequest.mockReset().mockResolvedValue({ count: 0, next: null, previous: null, results: [] }); });

it("screens-01a F22: a booking without contact details shows no empty or placeholder links", () => {
  const results = [booking(1, "asha@example.org", "+911234"), booking(2, "", ""), booking(3, "house@spaceworks.invalid", "", true)];
  renderStaffPanel(<BookingRequests makerspaceId={7} spaceId={9} space={{ id: 9, kind: "meeting", staff_permissions: [] } as never} canReconcile={false}
    bookings={{ isSuccess: true, data: { count: 3, next: null, previous: null, results } } as never}
    list={{ values: { ordering: "starts_at" }, setFilter: vi.fn() } as never} filters={{}} setFilter={vi.fn()} page={1} setPage={vi.fn()} onAction={vi.fn()} />);
  expect(screen.getByText("Booking 3")).toBeInTheDocument();
  const contacts = [...document.querySelectorAll('a[href^="mailto:"], a[href^="tel:"]')].map((link) => link.getAttribute("href"));
  expect(contacts).toEqual(["mailto:asha@example.org", "tel:+911234"]);
});
