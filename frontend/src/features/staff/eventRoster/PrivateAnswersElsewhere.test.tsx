import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

// What the server answers: `backend/tests/answer_contracts/test_private_answers_elsewhere.py`.
import served from "../../../../../backend/tests/answer_contracts/fixtures/private-answers-elsewhere.json";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...await original<object>(), staffRequest }));
vi.mock("../EquipmentSubjectReport", () => ({ EquipmentSubjectReport: () => null }));
vi.mock("../RelatedFactsPanel", () => ({ RelatedFactsPanel: () => null }));
vi.mock("../BookingReadiness", () => ({ ExistingBookingReadiness: () => null }));
vi.mock("../BookingCheckout", () => ({ BookingCheckout: () => null }));

import { BookingRequests } from "../BookingRequests";
import { BookingReservationEditor } from "../BookingReservationEditor";
import { MembershipAdmissionReview, type ReviewMembershipRequest } from "../MembershipAdmissionReview";
import type { BookableSpace, Booking } from "../bookingsApi";
import { renderStaffPanel } from "../staffPanelTestkit";

beforeEach(() => { staffRequest.mockReset().mockImplementation((path: string) => Promise.resolve(
  path === "/admin/bookings/12/private-answers/" ? served.booking.detail
    : path === "/admin/membership-requests/21/private-answers" ? served.application.detail
      : { count: 0, next: null, previous: null, results: [] })); });

const bookingList = (row: object) => renderStaffPanel(<BookingRequests makerspaceId={9} spaceId={3} space={{ id: 3, kind: "meeting", staff_permissions: [] } as never} canReconcile={false}
  bookings={{ isSuccess: true, data: { count: 1, next: null, previous: null, results: [row] } } as never}
  list={{ values: { ordering: "starts_at" }, setFilter: vi.fn() } as never} filters={{}} setFilter={vi.fn()} page={1} setPage={vi.fn()} onAction={vi.fn()} />);
const review = (row: object) => renderStaffPanel(<MembershipAdmissionReview row={row as ReviewMembershipRequest} makerspaceId={9} manageable canViewFinance={false} canRecordPayment={false}
  canWaive={false} approvePending={false} declinePending={false} selectedRole={1} onApprove={vi.fn()} onDecline={vi.fn()} />);

it.each([["a booking", bookingList, served.booking.finance_row, "/admin/bookings/12/private-answers/"],
  ["an application", review, served.application.finance_row, "/admin/membership-requests/21/private-answers"]] as const)(
  "finance staff open the private answers of %s, and only then are they asked for", async (_what, show, row, path) => {
    show(row);
    const open = await screen.findByRole("button", { name: /Read the private answers of/ });
    expect(staffRequest).not.toHaveBeenCalledWith(path);
    fireEvent.click(open);
    expect(await within(await screen.findByRole("dialog")).findByText("Ramp")).toBeVisible();
    expect(staffRequest.mock.calls.filter(([asked]) => asked === path)).toHaveLength(1);
  });

it.each([["a booking", bookingList, served.booking.staff_row], ["an application", review, served.application.staff_row]] as const)(
  "other staff are told that %s has private answers", async (_what, show, row) => {
    show(row);
    expect(await screen.findByText("Has private answers. Staff with finance access can read them.")).toBeVisible();
    expect(screen.queryByRole("button", { name: /private answers/i })).toBeNull();
  });

it("an application names its private answers, and its file still opens for the reviewer", () => {
  review(served.application.staff_row);
  expect(screen.getAllByText("An answer is stored. It is private.")).toHaveLength(2);
  expect(screen.getByText("CV")).toBeInTheDocument();
});

it("staff change a visible answer of a booking; a required private one stays without being asked for again", async () => {
  staffRequest.mockResolvedValue(served.booking.staff_row);
  const space = { id: 3, makerspace_id: 9, kind: "meeting", cancellation_cutoff_hours: 0, custom_form: served.booking.form } as unknown as BookableSpace;
  renderStaffPanel(<BookingReservationEditor space={space} booking={served.booking.staff_row as unknown as Booking} />);
  fireEvent.click(screen.getByRole("button", { name: "Edit note and answers" }));
  expect(screen.getAllByText("An answer is stored. It stays unless you enter a new one.")).toHaveLength(2);
  fireEvent.change(screen.getByLabelText(/Purpose/), { target: { value: "Build a desk" } });
  fireEvent.click(screen.getByRole("button", { name: "Save reservation details" }));
  await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/bookings/12/details/", {
    method: "PATCH", body: JSON.stringify({ custom_answers: { purpose: "Build a desk" } }) }));
});
