import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { beforeEach, expect, it, vi } from "vitest";

import { BulkDecisionBar } from "../features/staff/bulk/BulkDecisionBar";
import { EventHelperInvites } from "../features/staff/EventHelperInvites";
import { EventInvitesPanel } from "../features/staff/EventInvitesPanel";
import { CrewPanel } from "../features/staff/eventParticipation/CrewPanel";
import { CrewRowCard } from "../features/staff/eventParticipation/CrewRowCard";
import { EventSponsorsPanel } from "../features/staff/eventProgramme/EventSponsorsPanel";
import { EventPromosPanel } from "../features/staff/EventPromosPanel";
import { EventStaffAccess } from "../features/staff/EventStaffAccess";
import { EventAddonsEditor } from "../features/staff/eventTicketing/EventAddonsEditor";
import { SeriesPassTypes } from "../features/staff/eventTicketing/SeriesPassTypes";
import { TicketOrderOptions } from "../features/staff/eventTicketing/TicketOrderOptions";
import { EventTicketRow } from "../features/staff/EventTicketRow";
import { EventTicketsPanel } from "../features/staff/EventTicketsPanel";
import { PlaceStep } from "../features/staff/firstRun/PlaceStep";
import { BulkDecideBar } from "../features/staff/membershipLifecycle/BulkDecideBar";
import { DestinationForm } from "../features/staff/notificationDestinations/DestinationForm";
import { Categories } from "../features/staff/panels/Categories";
import { QuantityAdjust } from "../features/staff/panels/InventoryPanelParts";
import { ScannerUnknownCode } from "../features/staff/panels/ScannerUnknownCode";
import { IpRuleForm } from "../features/staff/platformParity/IpRuleForm";
import { SsoProviderForm } from "../features/staff/platformParity/SsoProviderForm";
import { RefundBulkMatching } from "../features/staff/refunds/RefundBulkMatching";
import { RefundPolicyCard } from "../features/staff/refunds/RefundPolicyCard";
import { ShowcaseModeration } from "../features/staff/showcase/ShowcaseModeration";
import { GiftActions } from "../features/staff/sponsors/GiftActions";
import { SponsorCharges } from "../features/staff/sponsors/SponsorMoneyAndEvents";
import { StageShortlistPanel } from "../features/staff/submissionStages/StageShortlistPanel";
import { hasUnsavedWork } from "../lib/unsavedWork";
import { mountForm, provesUnsaved, type UnsavedCase } from "./unsavedCases";

// leave-guard-r3 F3, seventh group: the event forms and the rest of the staff console.
const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../lib/api", async original => ({ ...await original<typeof import("../lib/api")>(), staffRequest: request }));

const none = vi.fn();
const list = (results: unknown[]) => ({ count: results.length, next: null, previous: null, results });
const ticket = { id: 5, name: "Standard", amount: "10.00", audience: "public", capacity: 40, sales_start_at: null, sales_end_at: null, is_active: true, registration_count: 0 };
const crew = { id: 3, version: 2, member_id: 9, name: "Asha", crew_role: "Door", state: "approved", origin: "staff", show_publicly: true, registration_id: 1, has_place: true, kind: "mentor", position: 1, staff_hidden: false } as never;
const lab = { id: 7, name: "Lab", location: "Old Road", enabled_modules: ["inventory"], enabled_features: [] } as never;
const profile = { timezone: "UTC", country: "", default_currency: "usd", support_email: "", opening_hours: {}, timezone_choices: ["UTC"], country_choices: [] };
const provider = { id: 3, slug: "keycloak", display_name: "Keycloak", issuer: "https://id.test/main", jwks_url: "https://id.test/certs", client_id: "spaceworks", is_enabled: true, allow_auto_link: false } as never;
const gift = { id: 4, payment_id: 9, status: "pending", amount: "5.00", currency: "usd", donor_name: "Ada", open_claim: null } as never;
const policy = { area: "events", plan: null, plan_name: "", currency: "usd", configured: true, full_before_minutes: 2880, partial_before_minutes: 1440, partial_percent: 50, cancellation_fee: "2.00", partial_mode: "percent", full_within_days: 0 } as never;
const product = { id: 1, name: "Drill", tracking_mode: "quantity", available_quantity: 3, damaged_quantity: 0, lost_quantity: 0, total_quantity: 3 } as never;
const channels = [{ key: "slack", label: "Slack" }];

beforeEach(() => {
  request.mockReset().mockImplementation(async (path: string, init?: RequestInit) => {
    if (init?.method) return { ...ticket, token: "t", code: "C" };
    if (path.endsWith("/profile")) return profile;
    if (path.includes("ticket-types")) return list([ticket]);
    if (path.includes("/categories")) return list([{ id: 2, name: "Tools", slug: "tools", display_order: 1, icon: "" }]);
    if (path.endsWith("/crew/catering/")) return { approved: 0, with_needs: 0, needs: [] };
    if (path.includes("/charges") || path.endsWith("/crew/")) return [];
    return list([]);
  });
});

/** A parent that keeps the number boxes, as the stock panel does. */
function Adjust() {
  const [form, setForm] = useState({ delta_available: "0", delta_damaged: "0", delta_lost: "0", reason: "" });
  return <QuantityAdjust product={product} form={form} setForm={setForm} pending={false} onSubmit={none} />;
}
const helper = <EventHelperInvites eventId={9} makerspaceId={7} held={["check_in", "manage_registrations", "view_registrations"]} />;
const cases: UnsavedCase[] = [
  ["a helper's invitation", helper, "Invite email", { typed: "a@example.test" }],
  ["an event invitation", <EventInvitesPanel eventId={9} />, "Recipient email (optional)", { typed: "a@example.test" }],
  ["a promo code", <EventPromosPanel eventId={9} />, "Code (optional)", { typed: "WELCOME" }],
  ["event staff", <EventStaffAccess makerspaceId={7} target={{ kind: "event", id: 9 }} />, "Invite email", { typed: "a@example.test" }],
  ["an edited ticket", <EventTicketRow row={ticket as never} eventId={9} disabled={false} />, "Ticket name", { open: ["Edit Standard"] }],
  ["a new ticket", <EventTicketsPanel eventId={9} />, "Ticket name"],
  ["crew", <CrewPanel eventId={9} signupUrl="/crew" />, "Role (optional)"],
  ["an edited crew role", <CrewRowCard row={crew} kinds pending={false} onDecide={none} onRemove={none} onSave={none} />, "Role", { open: ["Edit"] }],
  ["an event sponsor", <EventSponsorsPanel scope={{ accountId: 1, makerspaceId: 7, eventId: 9 }} programme={false} />, "Sponsor name", { open: [/^Add/] }],
  ["an add-on", <EventAddonsEditor eventId={9} />, "Name"],
  ["a series pass", <SeriesPassTypes seriesId={4} />, "Name"],
  ["order options", <TicketOrderOptions eventId={9} />, "Tier group"],
  ["the space's place", <PlaceStep makerspace={lab} onSaved={none} />, /^Address/],
  ["a notification room", <DestinationForm basePath="/d" channels={channels} makerspaceId={7} onDone={none} options={{ machineTypes: [], machines: [], categories: [], loading: false, error: null } as never} />, "Room name"],
  ["a bulk decision", <BulkDecisionBar title="Decide several" rows={[{ id: 1, label: "One" }, { id: 2, label: "Two" }]} decisions={[{ key: "reject", label: "Reject", needsReason: true }]} path={() => "/x"} onDone={none} />, /^Reason/, { open: ["Decide several at once"] }],
  ["bulk rejections", <BulkDecideBar makerspaceId={7} rows={[{ id: 1, kind: "request", state: "requested", user: null }]} onDone={none} />, /^Reason for rejections/],
  ["an IP rule", <IpRuleForm />, "Note (optional)"],
  ["a sign-in provider", <SsoProviderForm row={provider} onDone={none} />, /^Client ID/i],
  ["refunds decided together", <RefundBulkMatching makerspaceId={7} count={3} onDone={none} />, /^Reason/, { open: ["Decide all 3 matching"] }],
  ["a refund policy", <RefundPolicyCard title="Events" policy={policy} canEdit saving={false} removing={false} saveError={null} onSave={none} />, /^Cancellation fee/, { open: [/^(Edit|Change)/], typed: "9" }],
  ["a moderation reason", <ShowcaseModeration makerspaceId={7} />, "Reason (optional)"],
  ["a gift received", <GiftActions makerspaceId={7} gift={gift} canRecord taxOn={false} />, "Reference (optional)", { open: ["Mark received"] }],
  ["a cancelled gift", <GiftActions makerspaceId={7} gift={gift} canRecord taxOn={false} />, "Why cancel? (optional)", { open: ["Cancel"] }],
  ["sponsor money", <SponsorCharges makerspaceId={7} sponsorId={3} canRecord />, "For"],
  ["a stock correction", <Adjust />, "Adjustment reason"],
  ["an edited category", <Categories makerspace={lab} />, "Name for Tools", { open: ["Edit"] }],
  ["a scanned code's item", <ScannerUnknownCode makerspace={lab} value="X1" canCreate onLinked={none} onCancel={none} />, "Item name", { open: ["Create new item"] }],
];
it.each(cases)("%s: untouched holds nothing, typed text does, put back it does not", async (...one) => { await provesUnsaved(one); });

it("order options that were saved and an invitation that was made are no unsaved work", async () => {
  mountForm(<TicketOrderOptions eventId={9} />);
  fireEvent.change(await screen.findByLabelText("Tier group"), { target: { value: "Early" } });
  expect(hasUnsavedWork()).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Save options" }));
  await waitFor(() => expect(hasUnsavedWork()).toBe(false));
  mountForm(<EventInvitesPanel eventId={9} />);
  fireEvent.change(screen.getByLabelText("Recipient email (optional)"), { target: { value: "a@example.test" } });
  expect(hasUnsavedWork()).toBe(true);
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Create invitation" })); });
  await waitFor(() => expect(hasUnsavedWork()).toBe(false));
});

it("teams picked for a shortlist are asked about until the shortlist is applied", async () => {
  const stage = { id: 7, position: 1, version: 1, name: "Idea", shortlist_after: true } as never;
  const shortlist = { stage_id: 7, label: "Shortlist", pending_triage: 0, candidates: 2, email_enabled: true, current: null, allowed_actions: ["apply"],
    stage_entries: [{ submission_id: 1, team_id: 11, team_name: "Arm crew", snapshot_id: 21, triage: "eligible", submitted_at: null }] };
  request.mockImplementation(async (path: string) => path.endsWith("/preview/") ? { fingerprint: "f", candidates: 2, tied_at_cutoff: false, entries: [{ submission_id: 1 }] }
    : path.includes("/shortlist/") ? shortlist : list([]));
  mountForm(<StageShortlistPanel eventId={42} stage={stage} />);
  const team = await screen.findByRole("checkbox", { name: "Arm crew" });
  expect(hasUnsavedWork()).toBe(false);
  fireEvent.click(team);
  expect(hasUnsavedWork()).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Preview" }));
  fireEvent.click(await screen.findByRole("button", { name: "Apply this shortlist" }));
  await waitFor(() => expect(hasUnsavedWork()).toBe(false));
});
