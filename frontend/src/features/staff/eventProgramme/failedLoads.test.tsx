import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { StructuredApiError } from "../../../lib/api/errors";
import { StaffClaimForm } from "../eventReimbursements/StaffClaimForm";
import { ReviewStagesPanel } from "../eventParticipation/ReviewStagesPanel";
import { CrewPanel } from "../eventParticipation/CrewPanel";
import { EventOrdersList } from "../eventTicketing/EventOrdersList";
import { SeriesPassTypes } from "../eventTicketing/SeriesPassTypes";
import { MentorAlertRooms } from "../mentorDesk/MentorAlertRooms";
import { SponsorEventLinks } from "../sponsors/SponsorMoneyAndEvents";
import { EventAnalyticsExtras } from "./EventAnalyticsExtras";
import { EventDayPanel } from "./EventDayPanel";
import { EventFunnel } from "./EventFunnel";
import { EventReadinessPanel } from "./EventReadinessPanel";
import { ProgrammeFormEditor } from "./ProgrammeFormEditor";
import { staffListCell } from "./staffListLabels";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...await original<object>(), staffRequest: request }));
vi.mock("../useStaffChargesOn", () => ({ useStaffChargesOn: () => true }));

const scope = { accountId: 1, actorId: 1, makerspaceId: 2, eventId: 9 };
const show = (ui: ReactElement) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <MemoryRouter>{ui}</MemoryRouter></QueryClientProvider>);
beforeEach(() => { request.mockReset().mockRejectedValue(new StructuredApiError(503, { detail: "Service unavailable" })); });

describe("a failed load says so and offers a retry (screens-03 F27)", () => {
  it.each<[string, ReactElement, RegExp | null]>([
    ["sponsor event links", <SponsorEventLinks makerspaceId={2} sponsorId={3} canRecord={false} />, /Not linked to an event/],
    ["the staff claim form", <StaffClaimForm scope={scope} onFiled={() => {}} />, /Set up the reimbursement programme/],
    ["mentor chat rooms", <MentorAlertRooms scope={scope} />, null],
    ["event analytics", <EventAnalyticsExtras makerspaceId={2} eventId={9} />, null],
    ["series passes", <SeriesPassTypes seriesId={4} />, /No passes yet/],
    ["orders", <EventOrdersList eventId={9} />, /No orders yet/],
    ["readiness", <EventReadinessPanel eventId={9} />, null],
    ["review stages", <ReviewStagesPanel eventId={9} />, /No stages yet/],
    ["crew", <CrewPanel eventId={9} signupUrl="" />, /Nobody is on the crew yet/],
    ["a programme form", <ProgrammeFormEditor eventId={9} formKey="registration" />, null],
  ])("%s", async (_name, ui, empty) => {
    show(ui);
    const retry = (await screen.findAllByRole("button", { name: "Retry" }))[0];
    if (empty) expect(screen.queryByText(empty)).toBeNull();
    const before = request.mock.calls.length;
    fireEvent.click(retry);
    await waitFor(() => expect(request.mock.calls.length).toBeGreaterThan(before));
  });

  it("event day, once it is switched on", async () => {
    show(<EventDayPanel eventId={9} />);
    fireEvent.click(screen.getByRole("checkbox"));
    expect(await screen.findByRole("button", { name: "Retry" })).toBeVisible();
  });
});

describe("whole sentences and words, not stored values (screens-03 F29, F30)", () => {
  it("shows an order with one place in the singular", async () => {
    request.mockResolvedValue({ count: 1, next: null, previous: null, results: [{ id: 3, buyer_name: "Asha", total: "10.00", currency: "usd",
      status: "paid", payment_disputed: false, seats: [{ status: "claimed" }] }] });
    show(<EventOrdersList eventId={9} />);
    expect(await screen.findByText(/1 place$/)).toBeVisible();
  });

  it("names the state of a row the way the filter does", () => {
    expect(staffListCell("state", "under_review")).toBe("Under review");
    expect(staffListCell("published", true)).toBe("Yes");
    expect(staffListCell("submitted_at", "2026-11-07T10:00:00Z")).not.toContain("T10:00");
    expect(staffListCell("title", "under_review")).toBe("under_review");
  });

  it("says an unlimited event has no limit, once", () => {
    show(<EventFunnel data={{ event_id: 9, timezone_name: "UTC", stages: [], timeline: [], capacity: { limit: null, going: 4, remaining: null, state: "unlimited" },
      caveat: "", reading: "", hint: "" }} />);
    expect(screen.getByText("Capacity: no limit")).toBeVisible();
  });
});
