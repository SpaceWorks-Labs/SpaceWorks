import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { wallTimeToIso } from "../../lib/format";
import { PublicBookingForm } from "./PublicBookingForm";
import type { PublicBookableSpace } from "./publicBookingsApi";

// UIUX-AUDIT-1.0.0 (UX-A, decision 627): the availability calendar shows the space's clock, but the
// time inputs were read on the device's clock, so a member in another zone booked the wrong slot.
const { mutate } = vi.hoisted(() => ({ mutate: vi.fn() }));
vi.mock("./publicBookingsApi", () => ({
  useSubmitPublicBooking: () => ({ error: null, data: undefined, isPending: false, mutate }),
}));
vi.mock("../payments/PricePreview", () => ({ PricePreview: () => null }));

const space = { public_token: "room", name: "Laser bay", approval_mode: "instant", custom_form: null } as unknown as PublicBookableSpace;

describe("wallTimeToIso", () => {
  it("reads the value on the given zone's clock, across daylight saving", () => {
    expect(wallTimeToIso("2030-01-15T09:30", "Asia/Kolkata")).toBe("2030-01-15T04:00:00.000Z");
    expect(wallTimeToIso("2030-07-15T09:30", "Europe/London")).toBe("2030-07-15T08:30:00.000Z");
    expect(wallTimeToIso("2030-01-15T09:30", "Europe/London")).toBe("2030-01-15T09:30:00.000Z");
    expect(wallTimeToIso("2030-03-10T12:00", "America/New_York")).toBe("2030-03-10T16:00:00.000Z");
  });

  it("falls back to the device clock with no zone and rejects junk", () => {
    expect(wallTimeToIso("2030-01-15T09:30")).toBe(new Date(2030, 0, 15, 9, 30).toISOString());
    expect(wallTimeToIso("")).toBeUndefined();
  });
});

describe("PublicBookingForm in the space's zone", () => {
  beforeEach(() => { mutate.mockReset(); });

  it("names the zone and submits the space's wall-clock time", () => {
    render(<PublicBookingForm makerspaceSlug="lab" space={space} showCalendar={false} timeZone="Asia/Kolkata" />);
    expect(screen.getByText("Times are in the space's time zone (Asia/Kolkata).")).toBeVisible();
    fireEvent.change(screen.getByLabelText("Starts"), { target: { value: "2030-01-15T09:30" } });
    fireEvent.change(screen.getByLabelText("Ends"), { target: { value: "2030-01-15T10:30" } });
    fireEvent.submit(screen.getByLabelText("Starts").closest("form")!);
    expect(mutate).toHaveBeenCalledWith(expect.objectContaining({ starts_at: "2030-01-15T04:00:00.000Z", ends_at: "2030-01-15T05:00:00.000Z" }));
  });

  it("keeps the input and places the error on the field when the end is before the start", () => {
    render(<PublicBookingForm makerspaceSlug="lab" space={space} showCalendar={false} timeZone="Asia/Kolkata" />);
    fireEvent.change(screen.getByLabelText("Starts"), { target: { value: "2030-01-15T10:30" } });
    fireEvent.change(screen.getByLabelText("Ends"), { target: { value: "2030-01-15T09:30" } });
    fireEvent.submit(screen.getByLabelText("Starts").closest("form")!);
    expect(screen.getByText("End time must be after start time.")).toBeVisible();
    expect(screen.getByLabelText("Starts")).toHaveValue("2030-01-15T10:30");
    expect(mutate).not.toHaveBeenCalled();
  });

  // DEFECTS-UXA B4: the bookable space now names its own zone; it wins over the tenant bootstrap fallback.
  it("reads the inputs on the space's own zone when the resource sends one", () => {
    render(<PublicBookingForm makerspaceSlug="lab" space={{ ...space, timezone: "Europe/London" }} showCalendar={false} timeZone="Asia/Kolkata" />);
    expect(screen.getByText("Times are in the space's time zone (Europe/London).")).toBeVisible();
    fireEvent.change(screen.getByLabelText("Starts"), { target: { value: "2030-07-15T09:30" } });
    fireEvent.change(screen.getByLabelText("Ends"), { target: { value: "2030-07-15T10:30" } });
    fireEvent.submit(screen.getByLabelText("Starts").closest("form")!);
    expect(mutate).toHaveBeenCalledWith(expect.objectContaining({ starts_at: "2030-07-15T08:30:00.000Z", ends_at: "2030-07-15T09:30:00.000Z" }));
  });

  it("uses the resource zone with no bootstrap fallback at all", () => {
    render(<PublicBookingForm makerspaceSlug="lab" space={{ ...space, timezone: "Asia/Kolkata" }} showCalendar={false} />);
    expect(screen.getByText("Times are in the space's time zone (Asia/Kolkata).")).toBeVisible();
  });
});
