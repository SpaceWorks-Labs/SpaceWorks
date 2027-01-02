process.env.TZ = "Europe/Berlin";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";

import { TenantProvider } from "../../lib/tenant";
import { MemberActivityPanel, type MemberActivity } from "./MemberActivity";
import { MemberComingUp } from "./MemberComingUp";

const { staffRequestBlob } = vi.hoisted(() => ({ staffRequestBlob: vi.fn() }));
vi.mock("../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), memberRequest: vi.fn(), staffRequest: vi.fn(() => new Promise(() => {})), staffRequestBlob }));

// screens-01a-r4 F1: the reader is in Berlin (21:30 on the 15th), the event in Kolkata (2:00 on the 16th).
const EVENT_TIME = /Jan 16, 2027.*2:00.*GMT\+5:30/;
const SPACE_ZONE = "America/New_York";
const activity = {
  active_hardware_loans: [],
  bookings: { upcoming: [{ space_name: "Laser room", starts_at: "2027-01-15T20:30:00Z", ends_at: "2027-01-15T21:30:00Z", status: "confirmed" }], past: [] },
  event_registrations: [{ registration_id: 3, event_title: "Night market", starts_at: "2027-01-15T20:30:00Z", ends_at: "2027-01-15T22:30:00Z",
    timezone_name: "Asia/Kolkata", status: "registered", waitlist_position: null, can_cancel: true, cancellation_cutoff_at: "2027-01-14T20:30:00Z",
    checkin_token: "qr-token", feedback_available: false, feedback_path: null, certificate: null }],
  recent_presence_sessions: [], currently_checked_in: false,
  accountability: { membership_active: true, waiver_acceptance_required: false, restriction_code: null },
} as MemberActivity;

beforeEach(() => {
  staffRequestBlob.mockResolvedValue(new Blob(["qr"]));
  vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: () => "blob:qr", revokeObjectURL: () => undefined }));
});

it("shows the member's own event and its check-in card on the event's clock, with the zone named", async () => {
  render(<QueryClientProvider client={new QueryClient()}><MemoryRouter><TenantProvider>
    <MemberActivityPanel section="events" modules={["membership", "events"]} activity={activity} makerspaceId={7} makerspaceSlug="lab" makerspaceName="Lab" timeZone={SPACE_ZONE} />
  </TenantProvider></MemoryRouter></QueryClientProvider>);
  expect(screen.getByLabelText("January 16, 2027")).toBeVisible();
  expect(screen.getByText(EVENT_TIME)).toBeVisible();
  expect(screen.getByText(/^Cancel before Jan 15, 2027.*2:00.*GMT\+5:30/)).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Show check-in QR" }));
  const ticket = await screen.findByRole("dialog", { name: "Your event ticket" });
  expect(await within(ticket).findByText(EVENT_TIME)).toBeVisible();
});

it("puts events in Coming up on their own clock and keeps bookings on the space's", () => {
  render(<MemoryRouter><MemberComingUp activity={activity} modules={["membership", "bookings", "events"]} memberBase="/member"
    now={Date.parse("2027-01-10T00:00:00Z")} timeZone={SPACE_ZONE} /></MemoryRouter>);
  const row = (name: RegExp) => screen.getAllByRole("listitem").find(item => name.test(item.textContent ?? ""))!;
  expect(row(/Night market/)).toHaveTextContent(EVENT_TIME);
  expect(within(row(/Night market/)).getByLabelText("January 16, 2027")).toBeVisible();
  expect(row(/Laser room/)).toHaveTextContent(/Jan 15, 2027.*3:30.*EST/);
  expect(within(row(/Laser room/)).getByLabelText("January 15, 2027")).toBeVisible();
});
