import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import type { MemberActivity } from "./MemberActivity";
import { MemberComingUp, comingUp } from "./MemberComingUp";

const NOW = Date.parse("2026-11-19T09:00:00Z");
const activity = {
  active_hardware_loans: [
    { request_id: 1, label: "Oscilloscope", checked_out_at: "2026-11-10T09:00:00Z", due_at: "2026-11-18T09:00:00Z", overdue: true },
    { request_id: 2, label: "Drill", checked_out_at: "2026-11-15T09:00:00Z", due_at: "2026-11-25T09:00:00Z", overdue: false },
    { request_id: 3, label: "Ruler", checked_out_at: "2026-11-15T09:00:00Z", due_at: null, overdue: false },
  ],
  bookings: { upcoming: [{ space_name: "Laser room", starts_at: "2026-11-21T10:00:00Z", ends_at: "2026-11-21T11:00:00Z", status: "confirmed" }], past: [] },
  event_registrations: [
    { registration_id: 10, event_title: "Intro to CNC", starts_at: "2026-11-20T18:00:00Z", status: "registered", waitlist_position: null, checkin_token: null, feedback_available: false, feedback_path: null, certificate: null },
    { registration_id: 11, event_title: "Cancelled talk", starts_at: "2026-11-22T18:00:00Z", status: "cancelled", waitlist_position: null, checkin_token: null, feedback_available: false, feedback_path: null, certificate: null },
  ],
  recent_presence_sessions: [], currently_checked_in: false,
  accountability: { membership_active: true, waiver_acceptance_required: false, restriction_code: null },
} as unknown as MemberActivity;
const ALL = ["membership", "request_workflow", "bookings", "events"];

describe("DEEP-UX-6: member Coming up", () => {
  it("merges loans due back, bookings and going-to events by date, overdue first, leaving out cancelled and undated rows", () => {
    const rows = comingUp(activity, ALL, NOW);
    expect(rows.map(row => row.title)).toEqual(["Return Oscilloscope", "Intro to CNC", "Laser room", "Return Drill"]);
    expect(rows[0].status.label).toBe("Overdue");
  });

  it("drops a kind whose module is off, but keeps what is still out while lending is off (decision 2403)", () => {
    expect(comingUp(activity, ["membership", "bookings"], NOW).map(row => row.title)).toEqual(["Return Oscilloscope", "Laser room", "Return Drill"]);
    expect(comingUp({ ...activity, active_hardware_loans: [] }, ["membership", "bookings"], NOW).map(row => row.kind)).toEqual(["bookings"]);
  });

  it("links each row to its own tab and keeps the kind filter in the URL", () => {
    render(<MemoryRouter initialEntries={["/m/forge/member?coming=events"]}>
      <MemberComingUp activity={activity} modules={ALL} memberBase="/m/forge/member" now={NOW} /></MemoryRouter>);
    const list = screen.getByRole("list");
    expect(within(list).getAllByRole("listitem")).toHaveLength(1);
    expect(within(list).getByRole("link", { name: /Intro to CNC/ })).toHaveAttribute("href", "/m/forge/member/events");
    fireEvent.click(screen.getByRole("radio", { name: "All" }));
    expect(within(screen.getByRole("list")).getAllByRole("listitem")).toHaveLength(4);
  });

  it("explains what will appear when nothing is coming up", () => {
    render(<MemoryRouter><MemberComingUp activity={{ ...activity, active_hardware_loans: [], bookings: { upcoming: [], past: [] }, event_registrations: [] }}
      modules={ALL} memberBase="/member" now={NOW} /></MemoryRouter>);
    expect(screen.getByText(/Nothing coming up/)).toBeInTheDocument();
    expect(screen.queryByRole("radiogroup")).not.toBeInTheDocument();
  });
});
