import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { Route, Routes } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";

import { PauseForm } from "../features/community/pause/PauseForm";
import { VolunteerQueue } from "../features/community/staff/VolunteerQueue";
import { EraserProviderCard } from "../features/cardEraser/EraserProviderCard";
import { GuestPaidClaim } from "../features/donations/GuestPaidClaim";
import { PrizeClaimForm } from "../features/events/prizes/PrizeClaimForm";
import { PrizeSplitEditor } from "../features/events/prizes/PrizeSplitEditor";
import { OrdinaryProgrammeRegistration } from "../features/events/programme/OrdinaryProgrammeRegistration";
import { PayoutRecording } from "../features/finance/eventPayouts/PayoutRecording";
import { payout, scope } from "../features/finance/eventPayouts/testData";
import { OpeningBalances } from "../features/finance/OpeningBalances";
import { HostingInvitePage } from "../features/hosting/HostingInvitePage";
import { AdmissionFormStep } from "../features/members/AdmissionFormStep";
import { AdmissionJoin } from "../features/members/AdmissionJoin";
import { ApplicationChanges } from "../features/members/ApplicationChanges";
import { MemberPaymentOffline } from "../features/members/MemberPaymentOffline";
import { ChannelSetupForm } from "../features/notifications/ChannelSetupForm";
import { channelSpecs } from "../features/notifications/channelCatalog";
import { JoinPage } from "../features/organizations/idProgrammes/JoinPage";
import { PageEditorAssets } from "../features/publicPages/PageEditorAssets";
import { ShopCheckout } from "../features/shop/ShopCheckout";
import { AnthiasSettings } from "../features/spaceDisplay/AnthiasSettings";
import { BookingIssuesList } from "../features/staff/BookingIssuesList";
import { EventCategoryManager } from "../features/staff/EventCategoryManager";
import { OrganizationInvitations } from "../features/staff/OrganizationInvitations";
import { WalkInMemberForm } from "../features/staff/WalkInMemberForm";
import { hasUnsavedWork } from "../lib/unsavedWork";
import { mountForm, provesUnsaved, type UnsavedCase } from "./unsavedCases";

// leave-guard-r3 F3, sixth group: forms of people outside the staff console, and the forms whose fields are drawn by another part.
const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../lib/api", async original => ({ ...await original<typeof import("../lib/api")>(), staffRequest: request, memberRequest: request, publicV1Request: request,
  tenantPublicRequest: (_slug: string, path: string, init?: RequestInit) => request(path, init), tenantMemberRequest: (_slug: string, path: string, init?: RequestInit) => request(path, init),
  getAccessToken: () => "session" }));
vi.mock("../lib/tenant", async original => ({ ...await original<object>(), useOptionalTenant: () => ({ mode: "single", slug: "lab", loading: false }),
  useTenant: () => ({ mode: "single", slug: "lab", loading: false, bootstrap: { charges_tracked: {} } }) }));

const none = vi.fn();
const schema = [{ id: "why", label: "Why join?", type: "short_text" as const, options: [], required: true }];
const admission = { join_mode: "approval", vouches_required: 0, payment_timing: "after_activation", application_schema: schema, default_plan: null, joining_fee: "0.00" } as never;
const changes = { id: 21, state: "changes_requested", edit_schema: schema, application_answers: { answers: [{ id: "why", value: "To learn" }] } } as never;
const player = { id: 7, name: "Lab player", host_url: "https://player.test", username: "lab", has_password: true, api_version: "", anthias_version: "", status: "never", last_error: "", last_synced_at: null } as never;
const eraser = { configured: true, provider_url: "https://eraser.test", fingerprint: "abc", last_test_at: null, last_test_ok: null, last_test_error: "", use_platform_provider: true, platform_available: true, effective: "space" };
const page = { version: 3, capabilities: { can_edit_details: true }, limits: { upload_bytes: 1000, storage_bytes: null, storage_bytes_used: 0, assets: 5 }, assets: [] } as never;
const payee = [{ template_key: "in", country: "IN", method: "bank_transfer", fields: [{ key: "account", label: "Account number", required: true, help: "" }] }] as never;
const issue = { id: 5, booking_id: 6, space_id: 8, space_name: "Workshop", booker_name: "Ada", starts_at: "2026-11-01T10:00:00Z", ends_at: "2026-11-01T11:00:00Z", outcome: "damaged",
  remark: "Broken chair", source: "staff", created_at: "2026-11-01T11:00:00Z", resolved_at: null, resolution_note: "" };
const organization = { id: 4, slug: "guild", name: "Guild", governance_actions: ["manage_organization_members"], granted_actions: ["manage_events"], is_active: true, review_status: "approved" } as never;
const programme = { name: "Cards", organization_name: "Guild", description: "", photo_mode: "none", registration_open: true, requires_approval: true, state: "open",
  questions: [{ key: "team", label: "Team", type: "text", required: false }] };
const registration = { makerspace: { id: 1, slug: "lab", name: "Lab" }, event: { id: 9, event_date_revision: 1, public_token: "t" }, saved_details: { readiness: "unavailable" }, registration_form: { schema_version: 2, form_id: "f", revision: 1, questions: schema },
  admission_requirements: { ticket_selection_required: false, ticket_types: [], currency: "inr", host_waiver: null, invite_code_allowed: false, promo_codes_enabled: false,
    contact_requirements: { email: { fallback_required: false }, phone: { fallback_required: false } } }, routes: { member_base: "/member", ordinary_register: { name: "register", url: "/r/" } } } as never;
const shop = { name: "Lab", currency: "inr", pay_online: false, guest_checkout: true, member_prices: false, policy_text: "", pickup_note: "", returns_days: 0, hold_minutes: null, pickup_events: [] } as never;
const quote = { currency: "inr", lines: [], subtotal: "1", discount_total: "0", total: "1", tax_total: "0", amount_due: "1", tax_inclusive: true, discount_name: "", digest: "d" };
const invitation = { expires_at: "2027-01-15T12:00:00Z", inviter_name: "Harbour", join_organization_name: null, space_name: "", applicant_email: "mira@example.test", invite_note: "" };
const telegram = channelSpecs().find(spec => spec.key === "telegram")!;
const list = (results: unknown[]) => ({ count: results.length, next: null, previous: null, results });

beforeEach(() => {
  window.localStorage.clear();
  window.history.replaceState(null, "", "/hosting/invite#token=test");
  request.mockReset().mockImplementation(async (path: string, init?: RequestInit) => {
    if (path.includes("hosting")) return invitation;
    if (path.endsWith("/quote/")) return quote;
    if (init?.method) return {};
    if (path.endsWith("/admission/form")) return { request_id: 21, schema, editable: true };
    if (path.includes("/teams/")) return list([{ leader_member_id: 4, members: [{ member_id: 4, profile: { display_name: "Asha" } }] }]);
    if (path.includes("image-adapter")) return eraser;
    if (path.includes("booking-issues")) return { ...list([issue]), open_count: 1 };
    if (path.includes("categor")) return list([{ id: 2, name: "Workshops", slug: "workshops" }]);
    if (path.includes("/ids/") || path.includes("programme")) return programme;
    if (path.includes("opening-balances") || path.includes("credit")) return [];
    if (path === "/auth/me") return { email: "asha@example.test" };
    if (/admission|walk-in/.test(path)) return admission;
    return list([]);
  });
});

const join = <Routes><Route path="*" element={<JoinPage />} /></Routes>;
const cases: UnsavedCase[] = [
  ["an application's answers", <AdmissionJoin settings={admission} signedIn pending={false} onJoin={none} onSignIn={none} />, /^Why join/],
  ["the form after approval", <AdmissionFormStep makerspaceId={7} />, /^Why join/],
  ["an application sent back", <ApplicationChanges makerspaceId={7} request={changes} />, /^Why join/, { open: [/^Edit my application/] }],
  ["a walk-in", <WalkInMemberForm makerspaceId={7} onCreated={none} />, "Name", { open: [/^Not a member yet/] }],
  ["a guest's order", <ShopCheckout slug="lab" shop={shop} lines={[{ variantId: 1, quantity: 1, label: "Pen", price: "1", productSlug: "pen" }]} session="anonymous" onSession={none} onPlaced={none} path={() => "/"} />, "Your name"],
  ["a programme registration", <OrdinaryProgrammeRegistration context={registration} accountId={4} />, /^Why join/],
  ["a pause", <PauseForm busy={false} error={null} submitLabel="Pause" onSubmit={none} />, /^Reason/],
  ["hours for a member", <VolunteerQueue makerspaceId={7} />, "What they did (optional)"],
  ["a gift that was paid", <GuestPaidClaim token="t" />, "Transaction reference (UTR)"],
  ["a winner's details", <PrizeClaimForm templates={payee} askPan pending={false} onSubmit={none} onCancel={none} />, "Account number"],
  ["a prize split", <PrizeSplitEditor makerspaceId={7} eventId={9} actorId={4} pending={false} onSubmit={none} onCancel={none} />, "Asha", { typed: "5" }],
  ["a new space's request", <HostingInvitePage />, /^About your space/],
  ["a payment reference", <MemberPaymentOffline makerspaceId={3} paymentId={9} offline={{ upi: null, instructions: "", claim: null, claimable: true }} />, "Transaction reference (UTR)"],
  ["a card request", join, "Team (optional)"],
  ["a channel", <ChannelSetupForm makerspaceId={5} spec={telegram} moduleInstalled />, telegram.providers[0].identityLabel!],
  ["a page image", <PageEditorAssets state={page} pending={false} dirty={false} run={none} />, "Image description"],
  ["an image service", <EraserProviderCard scope={{ kind: "platform" }} />, "Service address", { open: ["Replace service"] }],
  ["a new player", <AnthiasSettings makerspaceId={5} players={[]} allowPrivate={false} />, "Player name"],
  ["an edited player", <AnthiasSettings makerspaceId={5} players={[player]} allowPrivate={false} />, "Player name", { open: [/^Edit/] }],
  ["opening balances", <OpeningBalances makerspaceId={7} access={{ record_everything: true } as never} />, /^Cash/, { typed: "5" }],
  ["a payout", <PayoutRecording scope={scope} payout={payout} />, "Payment reference"],
  ["an issue's note", <BookingIssuesList makerspaceId={7} />, "What was done? (optional)", { open: ["Resolve"] }],
  ["a category", <EventCategoryManager makerspaceId={7} onDeleted={none} />, "Category name", { open: ["Rename Workshops"] }],
  ["an organization's invitation", <OrganizationInvitations organization={organization} />, /email/i, { typed: "a@example.test" }],
];
it.each(cases)("%s: untouched holds nothing, typed text does, put back it does not", async (...one) => { await provesUnsaved(one); });

it("an invitation that was made and a claim that was sent are no unsaved work", async () => {
  mountForm(<OrganizationInvitations organization={organization} />);
  fireEvent.change(await screen.findByLabelText(/email/i), { target: { value: "a@example.test" } });
  fireEvent.click(screen.getByRole("checkbox", { name: "Manage organization members" }));
  expect(hasUnsavedWork()).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Create invitation" }));
  await waitFor(() => expect(hasUnsavedWork()).toBe(false));
  cleanup();
  mountForm(<GuestPaidClaim token="t" />);
  fireEvent.change(screen.getByLabelText("Transaction reference (UTR)"), { target: { value: "UTR123456" } });
  expect(hasUnsavedWork()).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Tell the space" }));
  await waitFor(() => expect(hasUnsavedWork()).toBe(false));
});
