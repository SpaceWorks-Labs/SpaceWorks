// Staff's browser is in Berlin, whatever machine runs this.
process.env.TZ = "Europe/Berlin";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";

const request = vi.hoisted(() => vi.fn());
vi.mock("../../lib/api", async original => ({ ...(await original<object>()), staffRequest: request }));
import { EventHistoryLists } from "../events/EventHistoryLists";
import { FinanceEventPicker } from "../finance/FinanceEventPicker";
import { PresenceRelatedDialog } from "../presence/PresenceRelatedDialog";
import { EventsSection } from "../stats/StatsSectionsMore";
import { EventInsightsCard } from "./eventProgramme/EventInsightsCard";
import { EventRegistrationQueue } from "./EventRegistrationQueue";
import { GrantedEventsPanel } from "./GrantedEventsPanel";
import { Choices } from "./loanContext/Choices";
import { OrganizedAttendanceTable } from "./panels/OrganizedAttendanceTable";
import { OrganizedEventsPanel } from "./panels/OrganizedEventsPanel";

/** 21:30 on the 15th in Berlin is 2:00 on the 16th in Kolkata, where the event is (screens-01a-r3 F2). */
const event = { id: 21, makerspace_id: 8, title: "Night market", starts_at: "2027-01-15T20:30:00Z", ends_at: "2027-01-15T22:30:00Z",
  timezone_name: "Asia/Kolkata", status: "published", location: "Hall", capacity: 0, staff_permissions: ["check_in"], organizers: [],
  registration_counts: { registered: 0, attended: 0, waitlisted: 0, pending_approval: 0, cancelled: 0, rejected: 0 } };
const page = (row: object) => ({ count: 1, next: null, previous: null, results: [row] });
const inKolkata = /Jan 16, 2027, 2:00\sAM GMT\+5:30/;
const mount = (node: ReactNode) => render(<MemoryRouter><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  {node}</QueryClientProvider></MemoryRouter>);
const chip = () => expect(screen.getByLabelText("January 16, 2027")).toBeVisible();
beforeEach(() => { request.mockReset(); });

it("runs in Berlin", () => { expect(new Date(event.starts_at).getDate()).toBe(15); });

it("assigned events", async () => {
  request.mockResolvedValue(page(event));
  mount(<GrantedEventsPanel />);
  expect(await screen.findByText(inKolkata)).toBeVisible();
  chip();
});
it("organized events", async () => {
  request.mockResolvedValue(page(event));
  mount(<OrganizedEventsPanel />);
  expect((await screen.findAllByText(inKolkata))[0]).toBeVisible();
  chip();
});
it("the attendance table", async () => {
  request.mockResolvedValue({ results: [{ event_id: 21, title: event.title, venue_name: "North", starts_at: event.starts_at, timezone_name: event.timezone_name,
    status: "completed", registered: 4, attended: 2, attendance_rate_percent: 50 }], totals: { events: 1, registered: 4, attended: 2 }, truncated: false });
  mount(<OrganizedAttendanceTable tabs={[]} activeTab="attendance" />);
  expect((await screen.findAllByText(inKolkata))[0]).toBeInTheDocument();
});
it("registrations waiting on staff, both times on one clock", async () => {
  request.mockResolvedValue(page({ id: 1, status: "waitlisted", created_at: "2027-01-14T20:30:00Z", name: "Ana", event }));
  mount(<EventRegistrationQueue makerspaceId={8} onOpenEvent={() => undefined} />);
  expect((await screen.findByText(/registered Jan/)).textContent).toMatch(/Jan 16, 2027, 2:00\sAM GMT\+5:30 · registered Jan 15, 2027, 2:00\sAM GMT\+5:30/);
  chip();
});
it("the event to link to a loan", async () => {
  request.mockResolvedValue(page(event));
  mount(<Choices tenant={8} domain="event" scope="s" onSelect={() => undefined} />);
  expect(await screen.findByRole("button", { name: inKolkata })).toBeVisible();
});
it("the best attended events and the finance picker show the event's day", async () => {
  request.mockImplementation(async (path: string) => path.includes("insights")
    ? { window_days: 180, k: 5, top_events: [{ event_id: 21, title: event.title, starts_at: event.starts_at, timezone_name: event.timezone_name, attended: 9 }],
      returning: { suppressed: true, attendees: null, returning_percent: null } }
    : page(event));
  mount(<><EventInsightsCard path="/admin/events/insights/?makerspace=8" /><FinanceEventPicker makerspaceId={8} value="" onChange={() => undefined} /></>);
  expect(await screen.findByText("Jan 16, 2027")).toBeVisible();
  expect(await screen.findByRole("option", { name: "Night market · Jan 16, 2027" })).toBeInTheDocument();
});
it("the event beside a check-in", async () => {
  request.mockResolvedValue({ event: { event_id: 21, title: event.title, starts_at: event.starts_at, ends_at: event.ends_at, timezone_name: event.timezone_name,
    registration_status: "attended" }, booking: null, machine_sessions: [] });
  mount(<PresenceRelatedDialog makerspaceId={8} accountId={3} name="Ana" onClose={() => undefined} />);
  expect((await screen.findByText(inKolkata)).textContent).toMatch(/2:00\sAM GMT\+5:30 – Jan 16, 2027, 4:00\sAM GMT\+5:30/);
});
it("the public numbers page and a person's event history", () => {
  mount(<><EventsSection period="All time" eventHref={() => "/e"} events={{ upcoming: [{ public_token: "t", title: event.title, starts_at: event.starts_at, ends_at: event.ends_at,
    timezone_name: event.timezone_name, image_url: null }], upcoming_count: null, held: null, attendees: null }} />
    <EventHistoryLists emptyMessage="None" history={{ counts: { registered: 1, attended: 0, cancelled: 0, speaking: 0 }, speaking: [],
      registrations: [{ registration_id: 1, status: "registered", event }] } as never} /></>);
  expect(screen.getByText("Jan 16, 2027")).toBeVisible();
  expect(screen.getAllByLabelText("January 16, 2027")).toHaveLength(2);
});
it("an event without a zone keeps the browser's clock", async () => {
  request.mockResolvedValue(page({ ...event, timezone_name: "" }));
  mount(<GrantedEventsPanel />);
  expect(await screen.findByText(/9:30\sPM/)).toBeVisible();
  expect(screen.getByLabelText("January 15, 2027")).toBeVisible();
});
