import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
const request = vi.hoisted(() => vi.fn());
vi.mock("../../lib/api", async original => ({ ...(await original<object>()), staffRequest: request }));
import { EventTimeZone } from "../events/EventTimeInput";
import { NextUpEvents } from "./eventProgramme/NextUpEvents";
import { WindowSummary } from "./eventEquipment/EventEquipmentPlanParts";
import { signupSummary, type SignupAnswers } from "./eventPublishing/SignupsQuestion";
import { ReimbursementClaims } from "./eventReimbursements/ReimbursementClaims";
import { StageActivationRuns } from "./eventStageForms/StageActivationRuns";
import { StageAssignments } from "./eventStageForms/StageAssignments";

/** Lists beside the event forms show the event's own clock, whatever clock the device has (screens-03-r2 F5). */
const at = "2026-07-01T22:00:00Z";
const evening = /6:00\sPM/;
const scope = { actorId: 17, accountId: 17, makerspaceId: 9, eventId: 42 };
const mount = (node: ReactNode) => render(<MemoryRouter><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <EventTimeZone.Provider value="America/New_York">{node}</EventTimeZone.Provider></QueryClientProvider></MemoryRouter>);
const page = (row: object) => ({ count: 1, next: null, previous: null, results: [row] });
beforeEach(() => { request.mockReset(); });

it("shows when a stage form is due", async () => {
  request.mockResolvedValue(page({ id: 1, event_id: 42, version: 1, response_id: 3, title: "Travel form", owner_label: "Asha", due_at: at, available_at: null, required: true,
    state: "assigned", pinned_form_revision_id: 2, published_revisions: [], allowed_actions: [] }));
  mount(<StageAssignments scope={scope} onResponse={() => undefined} />);
  expect((await screen.findByText(/^Due /)).textContent).toMatch(evening);
});
it("shows when a claim is due", async () => {
  request.mockResolvedValue(page({ id: 1, event_id: 42, version: 1, owner_label: "Asha", effective_due_at: at, info_due_at: null, state: "submitted", claimed_minor: 100, currency: "USD", allowed_actions: [] }));
  mount(<ReimbursementClaims scope={scope} onOpen={() => undefined} />);
  expect((await screen.findByText(/^Due /)).textContent).toMatch(evening);
});
it("shows an activation run, the equipment window and the closing time on the event clock", () => {
  mount(<><StageActivationRuns runs={[{ id: 1, state: "pending", created_at: at, processed_count: 0, participant_count: 1, skipped: [] } as never]} />
    <WindowSummary data={{ window: { starts_at: at, return_due_at: at }, equipment_return_hours: 0 } as never} /></>);
  expect(screen.getByText(evening, { selector: "time" })).toBeInTheDocument();
  expect(screen.getByText(/Availability from/).textContent).toMatch(/6:00\sPM.*6:00\sPM/);
  expect(signupSummary({ capacity: 0, close: "at", closes_at: at, lead_minutes: 0, registration_requires_approval: false } as SignupAnswers, "America/New_York")).toMatch(evening);
});
it("shows the next events on staff home on each event's own clock", () => {
  render(<MemoryRouter><NextUpEvents now={new Date("2026-06-01T00:00:00Z")} events={[{ id: 1, title: "Open day", starts_at: at, ends_at: "2026-07-01T23:00:00Z",
    timezone_name: "America/New_York", href: "/admin/events?event=1" }]} /></MemoryRouter>);
  expect(screen.getByText(evening)).toBeInTheDocument();
});
