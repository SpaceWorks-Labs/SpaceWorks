import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { StructuredApiError } from "../../lib/api/errors";
import { BookingDecisionDialog } from "../staff/BookingDecisionDialog";
import { bookingEditRefusalText } from "../staff/bookingEditCopy";
import { bookingRefusalError, bookingRefusalText } from "./bookingRefusals";

// FLOW-MACH B4 (coordinator, 2026-12-01): every typed booking 409 reads as plain copy on staff and member pages.
const refuse = (code: string, status = 409) => new StructuredApiError(status, { code, detail: "raw server sentence" });

describe("booking refusal codes, by family", () => {
  it.each([
    ["status and decision", "booking_status_conflict", /just changed by someone else/],
    ["status and decision", "booking_ended", /already ended, so it can't be approved/],
    ["status and decision", "booking_not_ended", /hasn't ended yet/],
    ["status and decision", "booking_terminal", /can't be reopened/],
    ["status and decision", "booking_space_mismatch", /no longer belongs to this space/],
    ["edit and restore", "booking_not_editable", /Only a pending or confirmed booking can be edited/],
    ["edit and restore", "booking_owner_inactive", /no longer has an active account/],
    ["replacement", "booking_already_replaced", /already been replaced/],
    ["replacement", "replacement_status_ineligible", /Only a rejected or cancelled booking can be replaced/],
    ["space and machine", "space_inactive", /space is switched off/],
    ["space and machine", "space_already_inactive", /already switched off/],
    ["space and machine", "machine_retired", /machine behind this space is retired/],
    ["arrival and pass", "arrival_recorded", /already checked in\. Reverse the arrival first/],
    ["arrival and pass", "arrival_window_closed", /30 minutes before the start until the booking ends/],
    ["arrival and pass", "arrival_not_reversible", /Only an active arrival/],
    ["arrival and pass", "arrival_required_for_pass", /Record the booker's arrival before printing/],
    ["arrival and pass", "pass_status_ineligible", /Only a confirmed or completed booking has a printable pass/],
    ["reschedule and cancel", "reschedule_cutoff_passed", /reschedule cutoff has passed/],
    ["reschedule and cancel", "reschedule_before_cutoff", /starts after the reschedule cutoff/],
    ["reschedule and cancel", "reschedule_owner_only", /Only the person who made this booking can move it/],
    ["reschedule and cancel", "member_revoked", /membership has been revoked/],
    ["reschedule and cancel", "cancel_owner_only", /can cancel it/],
    ["reschedule and cancel", "cancel_cutoff_passed", /cancellation cutoff has passed/],
    ["departure", "departure_owner_only", /can check out/],
    ["departure", "departure_recorded", /check-out is already recorded/],
    ["departure", "departure_window_closed", /Check-out opens 30 minutes before/],
  ])("%s: %s", (_family, code, copy) => {
    expect(bookingRefusalText(refuse(code))).toMatch(copy);
    expect(bookingRefusalText(refuse(code))).not.toContain("raw server sentence");
  });

  it("leaves a code-less or unknown refusal, and non-409 errors, to the caller", () => {
    expect(bookingRefusalText(refuse("invalid_transition"))).toBeUndefined();
    expect(bookingRefusalText(refuse("something_new"))).toBeUndefined();
    expect(bookingRefusalText(refuse("booking_ended", 400))).toBeUndefined();
    expect(bookingRefusalError(new Error("plain"))?.message).toBe("plain");
  });

  it("the reservation editor says a not-editable booking in plain words, ahead of the server sentence", () => {
    expect(bookingEditRefusalText(refuse("booking_not_editable"))).toMatch(/Only a pending or confirmed booking can be edited/);
    expect(bookingEditRefusalText(refuse("reschedule_cutoff_passed"))).toMatch(/too late to move this booking/);
  });

  it("the decision dialog shows the plain refusal, not the raw sentence", () => {
    render(<BookingDecisionDialog action="reject" bookerName="Ada" open pending={false} onCancel={() => undefined} onConfirm={() => undefined} error={refuse("booking_status_conflict")} />);
    expect(screen.getByText(/just changed by someone else/)).toBeInTheDocument();
    expect(screen.queryByText("raw server sentence")).not.toBeInTheDocument();
  });
});
