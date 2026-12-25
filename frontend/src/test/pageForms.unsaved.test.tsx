import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";

import { PublicBookingForm } from "../features/bookings/PublicBookingForm";
import type { PublicBookableSpace } from "../features/bookings/publicBookingsApi";
import { NoticeForm } from "../features/community/notices/NoticeForm";
import { ApplicationReviewsPage } from "../features/events/participation/ApplicationReviewsPage";
import { EventTicketShop } from "../features/events/ticketing/EventTicketShop";
import type { Incident } from "../features/incidents/api";
import { IncidentTriage } from "../features/incidents/IncidentTriage";
import { EventRegistrationForm } from "../features/inventory/EventRegistrationForm";
import { PublicEventFeedbackPage } from "../features/inventory/PublicEventFeedbackPage";
import { MemberEventFeedback } from "../features/members/MemberEventFeedback";
import { StaffClaimForm } from "../features/staff/eventReimbursements/StaffClaimForm";
import { ReviewWorkbench } from "../features/staff/hackathonAdmission/ReviewWorkbench";
import { PostingEditor } from "../features/staff/mentorDesk/PostingEditor";
import { ChatTemplateForm } from "../features/staff/platformParity/ChatTemplateForm";
import { AnnouncementForm } from "../features/staff/platformSpaces/AnnouncementForm";
import { hasUnsavedWork } from "../lib/unsavedWork";

// leave-guard-r2 F3: the page forms with long text. Untouched: no question. Typed: one. Put back: none again.
const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../lib/api", async original => ({ ...await original<typeof import("../lib/api")>(), staffRequest: request, memberRequest: request,
  tenantMemberRequest: (_slug: string, path: string, init?: RequestInit) => request(path, init), tenantPublicRequest: (_slug: string, path: string, init?: RequestInit) => request(path, init),
  getAccessToken: () => null, refreshAccessToken: () => Promise.resolve(false) }));
vi.mock("../lib/tenant", async original => ({ ...await original<typeof import("../lib/tenant")>(),
  useTenantPath: () => (path = "") => `/${path}`, useTenant: () => ({ mode: "single", makerspaceId: 1, bootstrap: { makerspace: { id: 1, name: "Lab" }, branding: {}, theme: {}, modules: [], features: [], charges_tracked: {} } }) }));
vi.mock("../features/payments/PricePreview", () => ({ PricePreview: () => null }));
vi.mock("../features/help/PageHelp", () => ({ PageHelp: () => null }));

const survey = { event: { title: "Wood workshop", starts_at: "2026-11-01T10:00:00Z", ends_at: "2026-11-01T12:00:00Z" }, mode: "anonymous", requires_auth: false, certificate: null,
  survey: { title: "How was it?", thank_you_text: "", questions: [{ id: "q", label: "What did you learn?", type: "long_text", required: false, options: [] }] } };
const shop = { event_id: 5, orders_enabled: true, currency: "inr", booking_fee_fixed: "0", booking_fee_bps: 0, max_tickets_per_order: 4, promo_codes_enabled: false,
  policy: { text: "", overridden: false, terms: { full_before_minutes: "0", partial_before_minutes: "0", partial_percent: "0", cancellation_fee: "0" } }, ticket_types: [], addons: [] };
const review = { id: 81, event_id: 42, version: 1, state: "assigned", round: 1, allowed_actions: ["submit"], rubric: { revision: 1, criteria: [] },
  applications: [{ id: 61, event_id: 42, version: 1, state: "submitted", alias: "A", blind: false, answers: [] }] };
const scope = { accountId: 1, actorId: 1, makerspaceId: 2, eventId: 3 };
const incident = { id: 7, status: "reported", severity: "high", area: "machines", resolution_note: "First look." } as unknown as Incident;
const room = { public_token: "room", name: "Bay", kind: "bench", approval_mode: "instant", custom_form: null, timezone: "UTC" } as unknown as PublicBookableSpace;
beforeEach(() => {
  request.mockReset().mockImplementation(async (path: string) => {
    if (path.includes("my-application-reviews")) return [{ id: 1, event_id: 7, event_title: "Workshop", name: "Review", criteria: [] }];
    if (path.includes("my-reviews")) return { assignments: [{ id: 2, state: "assigned", allowed_actions: ["submit"], application: { id: 4, alias: "A", answers: [] } }] };
    if (path.includes("application-reviews")) return review;
    if (path.includes("feedback")) return survey;
    if (path.includes("ticket")) return shop;
    if (path.endsWith("/programme/")) return { initialized: true, id: 8, version: 1, currency: "usd", allowed_categories: ["rail"], pools: [] };
    if (path.endsWith("/staff-claims/")) return { initialized: true, currency: "usd", allowed_categories: ["rail"] };
    return { count: 0, next: null, results: [] };
  });
});

type Case = [name: string, tree: React.ReactNode, label: string | RegExp, open?: string, value?: string];
const cases: Case[] = [
  ["a notice", <NoticeForm key="1" editing={null} busy={false} error={null} onSubmit={vi.fn()} onCancel={vi.fn()} />, /^Text/],
  ["a contributor posting", <PostingEditor key="2" scope={scope} onSaved={vi.fn()} renderFormBuilder={() => null} />, "Description"],
  ["an application review", <ApplicationReviewsPage key="3" />, "Private notes", "Open"],
  ["an incident", <IncidentTriage key="4" incident={incident} mutation={{ mutate: vi.fn(), error: null, isPending: false } as never} />, /note/i],
  ["an announcement", <AnnouncementForm key="5" />, /^Message|^Text/],
  ["a hackathon review", <ReviewWorkbench key="6" eventId={42} reviewId={81} />, "Private review notes"],
  ["an expense claim", <StaffClaimForm key="7" scope={scope} onFiled={vi.fn()} />, "Note for the reviewer (optional)"],
  ["a chat template", <ChatTemplateForm key="8" spaceId={2} row={{ id: 4, feature: "hardware_requests", event: "accepted", text_body: "New {{ id }}", is_active: true, updated_at: "" }} choices={[]} />, /^Message|^Text|^Template/],
  ["a room request", <PublicBookingForm key="9" makerspaceSlug="lab" space={room} showCalendar={false} />, "Starts", undefined, "2099-01-01T10:00"],
  ["an event registration", <EventRegistrationForm key="10" makerspaceSlug="lab" publicToken="tok" waitlist={false} approvalRequired={false} customForm={null} promoEnabled />, "Promo code (optional)"],
  ["a ticket order", <EventTicketShop key="11" makerspaceSlug="lab" makerspaceId={1} publicToken="tok" ordersHref={() => "/"} />, /^Emails of the other people/],
  ["public event feedback", <PublicEventFeedbackPage key="12" />, /What did you learn/],
  ["a member's event feedback", <MemberEventFeedback key="13" makerspaceId={1} makerspaceSlug="lab" registrationId={9} feedbackPath="/feedback" certificate={null} />, /What did you learn/, "Leave feedback"],
];
it.each(cases)("%s: untouched holds nothing, typed text does, put back it does not", async (_name, tree, label, open, value = "A long text") => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/m/lab/events/tok/feedback"]}><Routes>
    <Route path="/m/:slug/events/:publicToken/feedback" element={tree} /></Routes></MemoryRouter></QueryClientProvider>);
  if (open) fireEvent.click(await screen.findByRole("button", { name: open }));
  const field = await screen.findByLabelText<HTMLInputElement>(label);
  await act(() => new Promise(done => setTimeout(done, 30)));
  const loaded = field.value;
  expect(hasUnsavedWork()).toBe(false);
  fireEvent.change(field, { target: { value } });
  expect(hasUnsavedWork()).toBe(true);
  fireEvent.change(field, { target: { value: loaded } });
  await waitFor(() => expect(hasUnsavedWork()).toBe(false));
});
