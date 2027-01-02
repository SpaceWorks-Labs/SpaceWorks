/** Decision 2306: a member's bookings, Coming up and due-back times read on the SPACE's clock, naming the zone when it
 *  is not the reader's; what already happened stays on the reader's. Pacific/Chatham (+13:45 in summer, +12:45 after the
 *  April clock change) is nobody's reader zone here, so the old reader-clock text differed and named no zone. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";

import { TenantProvider } from "../../lib/tenant";
import { BorrowingHistoryList } from "./BorrowingHistoryList";
import type { OwnBorrowing } from "./borrowingHistoryApi";
import { MemberActivityPanel, type MemberActivity } from "./MemberActivity";
import { MemberComingUp } from "./MemberComingUp";

vi.mock("../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), memberRequest: vi.fn(), staffRequest: vi.fn(), staffRequestBlob: vi.fn() }));
vi.mock("./MemberCalendarActions", () => ({ MemberCalendarActions: () => null }));

const zone = "Pacific/Chatham";
const activity = {
  active_hardware_loans: [{ request_id: 1, label: "Drill", checked_out_at: "2026-11-15T09:00:00Z", due_at: "2027-04-04T20:15:00Z", overdue: false }],
  bookings: { upcoming: [{ space_name: "Bench", starts_at: "2026-12-19T12:30:00Z", ends_at: "2026-12-19T13:30:00Z", status: "confirmed" }], past: [] },
  event_registrations: [], recent_presence_sessions: [], currently_checked_in: false,
  accountability: { membership_active: true, waiver_acceptance_required: false, restriction_code: null },
} as unknown as MemberActivity;

it("lists Coming up on the space's clock, across the April clock change", () => {
  render(<MemoryRouter><MemberComingUp activity={activity} modules={["membership", "request_workflow", "bookings"]}
    memberBase="/m/lab/member" now={Date.parse("2026-12-01T00:00:00Z")} timeZone={zone} /></MemoryRouter>);
  expect(screen.getByText(/Bookings · Dec 20, 2026,? 2:15\sAM GMT\+13:45/)).toBeVisible();
  expect(screen.getByText(/Loans · Apr 5, 2027,? 9:00\sAM GMT\+12:45/)).toBeVisible();
});

it("shows a member's booking on the space's clock", () => {
  render(<QueryClientProvider client={new QueryClient()}><MemoryRouter><TenantProvider>
    <MemberActivityPanel section="bookings" modules={["membership", "bookings"]} activity={activity} makerspaceId={7} makerspaceSlug="lab"
      makerspaceName="Lab" timeZone={zone} /></TenantProvider></MemoryRouter></QueryClientProvider>);
  expect(screen.getByText(/Dec 20, 2026,? 2:15\sAM GMT\+13:45 – 3:15\sAM GMT\+13:45/)).toBeVisible();
});

it("shows when a loan is due back on the space's clock", () => {
  const row = { id: 4, status: "issued", created_at: "2026-11-15T09:00:00Z", issued_at: "2026-11-15T09:00:00Z", return_due_at: "2026-12-19T12:30:00Z",
    closed_at: null, source: "reviewed_request", checked_out_at: null, returned_at: null, items: [], returns: [] } as unknown as OwnBorrowing;
  render(<BorrowingHistoryList rows={[row]} timeZone={zone} />);
  expect(screen.getByText(/Dec 20, 2026,? 2:15\sAM GMT\+13:45/)).toBeVisible();
});
