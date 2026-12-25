import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";

import { SavedDetailEditor } from "../features/accountSavedDetails/SavedDetailEditor";
import { fields } from "../features/accountSavedDetails/fieldPresentation";
import { PublicBookingForm } from "../features/bookings/PublicBookingForm";
import type { PublicBookableSpace } from "../features/bookings/publicBookingsApi";
import { NoticeForm } from "../features/community/notices/NoticeForm";
import { ApplicationReviewsPage } from "../features/events/participation/ApplicationReviewsPage";
import { EventTicketShop } from "../features/events/ticketing/EventTicketShop";
import type { Incident } from "../features/incidents/api";
import { IncidentTriage } from "../features/incidents/IncidentTriage";
import { EventRegistrationForm } from "../features/inventory/EventRegistrationForm";
import { PublicEventFeedbackPage } from "../features/inventory/PublicEventFeedbackPage";
import { InvitationRequestForm } from "../features/members/InvitationRequestForm";
import { MemberEventFeedback } from "../features/members/MemberEventFeedback";
import type { Programme } from "../features/organizations/idProgrammes/api";
import { ProgrammeSettings } from "../features/organizations/idProgrammes/ProgrammeSettings";
import { StaffClaimForm } from "../features/staff/eventReimbursements/StaffClaimForm";
import { ReviewWorkbench } from "../features/staff/hackathonAdmission/ReviewWorkbench";
import { HostingInvitations } from "../features/staff/HostingInvitations";
import { PostingEditor } from "../features/staff/mentorDesk/PostingEditor";
import { ChatTemplateForm } from "../features/staff/platformParity/ChatTemplateForm";
import { AnnouncementForm } from "../features/staff/platformSpaces/AnnouncementForm";
import { PlanForm } from "../features/staff/platformSpaces/PlanForm";
import { ShopSettingsForm } from "../features/staff/shop/ShopSettingsForm";
import { TechnicianForm } from "../features/staff/technicians/TechnicianForm";
import { hasUnsavedWork } from "../lib/unsavedWork";

// leave-guard-r2 F3: the page forms with long text. Untouched: no question. Typed: one. Put back: none again.
const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../lib/api", async original => ({ ...await original<typeof import("../lib/api")>(), staffRequest: request, memberRequest: request, publicV1Request: request,
  tenantMemberRequest: (_slug: string, path: string, init?: RequestInit) => request(path, init), tenantPublicRequest: (_slug: string, path: string, init?: RequestInit) => request(path, init),
  getAccessToken: () => null, refreshAccessToken: () => Promise.resolve(false) }));
vi.mock("../lib/tenant", async original => ({ ...await original<typeof import("../lib/tenant")>(),
  useTenantPath: () => (path = "") => `/${path}`, useTenant: () => ({ mode: "single", makerspaceId: 1, bootstrap: { makerspace: { id: 1, name: "Lab" }, branding: {}, theme: {}, modules: [], features: [], charges_tracked: {} } }) }));
vi.mock("../features/payments/PricePreview", () => ({ PricePreview: () => null }));
vi.mock("../features/staff/DomainSettingsSection", () => ({ DomainSettingsSection: () => null }));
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
const programme = { id: 3, organization: 1, organization_slug: "org", makerspace: 1, name: "Student ID", slug: "student", description: "For students", status: "draft",
  registration_open: false, requires_approval: true, id_prefix: "ST", next_sequence: 1, validity_mode: "none", valid_until: null, validity_days: null, photo_mode: "none",
  form_schema: [{ key: "size", label: "Size", type: "choice", options: ["S", "M"], required: false, placement: "hidden" }], public_verify: false, email_daily_cap: 0,
  counts: { all: 0, pending: 0, approved: 0, rejected: 0, revoked: 0 }, can_manage: true, created_at: "", updated_at: "" } as Programme;
beforeEach(() => {
  request.mockReset().mockImplementation(async (path: string) => {
    if (path === "/config") return { hosting_requests: { enabled: true } };
    if (path.includes("settings-authority")) return { modules: [{ module: "shop", space_manager: false, grant_id: null, keys: ["shop_policy_text", "shop_pickup_note"].map(key => ({ key, editable: true, via: null, locked: false, code: null, lock_note: "" })) }] };
    if (path.includes("shop") && path.endsWith("/settings/")) return { policy_text: "No returns.", pickup_note: "" };
    if (path.includes("machine-types")) return [{ id: 5, name: "Laser" }];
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
  ["a hosting plan", <PlanForm key="14" onDone={vi.fn()} />, /^Description/],
  ["the shop settings", <ShopSettingsForm key="15" makerspaceId={2} />, /^Shop policy/],
  ["a hosting invitation", <HostingInvitations key="16" scope={{ organizationId: 1 }} />, /^Note \(optional\)/],
  ["an ID programme", <ProgrammeSettings key="17" programme={programme} />, /^Description/],
  ["the options of a join question", <ProgrammeSettings key="18" programme={programme} />, /^Options, one per line/],
  ["a request for an invitation", <InvitationRequestForm key="19" slug="lab" />, /^Message/],
  ["a saved detail", <SavedDetailEditor key="20" actorId={1} version={1} saved={undefined} presentation={fields.find(row => row.key === "dietary_needs")!} />, /^Dietary needs/],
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

// leave-guard-r3 F3: the dialog sees typed text by itself, but no choice; a ticked channel was lost without a question.
it("a technician's ticked channel is unsaved work, ticked back it is not", async () => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter><TechnicianForm makerspaceId={2} technician={null} canSetCoverage onClose={vi.fn()} /></MemoryRouter></QueryClientProvider>);
  const channel = (await screen.findAllByRole<HTMLInputElement>("checkbox")).find(box => !box.disabled && !box.checked)!;
  expect(hasUnsavedWork()).toBe(false);
  fireEvent.click(channel);
  expect(hasUnsavedWork()).toBe(true);
  fireEvent.click(channel);
  await waitFor(() => expect(hasUnsavedWork()).toBe(false));
});
