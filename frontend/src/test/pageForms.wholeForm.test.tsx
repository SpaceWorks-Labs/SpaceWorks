import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";

import { LostFoundDesk } from "../features/community/lostFound/LostFoundDesk";
import { HelpDetail } from "../features/events/contributions/HelpDetail";
import { EventTicketShop } from "../features/events/ticketing/EventTicketShop";
import { CollectionSheet } from "../features/finance/CollectionSheet";
import { MachineIntakeForm } from "../features/inventory/MachineIntakeForm";
import { PersonalApiAccessPage } from "../features/members/apiAccess/PersonalApiAccessPage";
import { BookingBroadcastsPanel } from "../features/staff/BookingBroadcastsPanel";
import { BookingWebsiteEditor } from "../features/staff/BookingWebsiteEditor";
import { EventTicketsPanel } from "../features/staff/EventTicketsPanel";
import { EventWebsiteEditor } from "../features/staff/EventWebsiteEditor";
import { SmartGroupsPanel } from "../features/staff/groupings/SmartGroupsPanel";
import { InviteLinksManager } from "../features/staff/membershipLifecycle/InviteLinksManager";
import { RoleLifecycleActions } from "../features/staff/mentorDesk/RoleLifecycleActions";
import { MaintenanceTab } from "../features/staff/panels/machine/MaintenanceTab";
import { MaterialCataloguePanel } from "../features/staff/panels/machine/MaterialCataloguePanel";
import { StaffSessionCard } from "../features/staff/panels/machine/sessions/StaffSessionCard";
import { UsageTab } from "../features/staff/panels/machine/UsageTab";
import { MachineTypesPanel } from "../features/staff/panels/MachineTypesPanel";
import { StageTools } from "../features/staff/submissionStages/StageTools";
import { hasUnsavedWork } from "../lib/unsavedWork";

// leave-guard-r3 F3: these page forms guarded some of their typed fields only, so the ones named here were lost without a question.
const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../lib/api", async original => ({ ...await original<typeof import("../lib/api")>(), staffRequest: request, memberRequest: request, publicV1Request: request,
  tenantMemberRequest: (_slug: string, path: string, init?: RequestInit) => request(path, init), tenantPublicRequest: (_slug: string, path: string, init?: RequestInit) => request(path, init),
  getAccessToken: () => null, refreshAccessToken: () => Promise.resolve(false) }));
vi.mock("../features/payments/PricePreview", () => ({ PricePreview: () => null }));

const shop = { event_id: 5, orders_enabled: true, currency: "inr", booking_fee_fixed: "0", booking_fee_bps: 0, max_tickets_per_order: 4, promo_codes_enabled: true,
  policy: { text: "", overridden: false, terms: { full_before_minutes: "0", partial_before_minutes: "0", partial_percent: "0", cancellation_fee: "0" } },
  ticket_types: [{ id: 1, name: "Seat", amount: "5.00", available: true, audience: "public" }], addons: [] };
const machineType = { id: 4, slug: "laser", name: "Laser", icon: "", is_builtin: false, managing_action: "", makerspace: 7, capability_config: { metering_unit: "count", requires_booking: false } };
const website = { revision: 1, released: false, sections: [], sessions: [], assets: [], embed_path: "", capabilities: { can_edit_details: true, can_publish_schedule: true } };
const session = { id: 3, machine_id: 4, machine_name: "Laser", member_id: 8, status: "ended", source: "scan", minutes: 45, duration_minutes: 45, started_at: "2026-11-01T10:00:00Z",
  needs_review: true, amendments: [], payment: null, event: null };
const stage = { id: 6, position: 1, version: 1, name: "Round 1", extensions: [], shortlist_after: false } as never;
beforeEach(() => {
  request.mockReset().mockImplementation(async (path: string, init?: RequestInit) => {
    if (init?.method === "POST") return { id: 1 };
    if (path.includes("/help/") && !path.includes("comments")) return { id: 9, event_id: 3, version: 1, state: "claimed", category: "Tools", summary: "Help", allowed_actions: ["resolve"] };
    if (path.includes("downtime")) return { summary: { days: 30, uptime_percent: 100, periods: 0, mean_hours_to_repair: null }, periods: [] };
    if (/access-token-scopes$/.test(path)) return { scopes: [], staff_spaces: [] };
    if (/invite|plans|access-tokens|connected-apps/.test(path)) return [];
    if (path.endsWith("machine-type-pricing")) return { currency: "INR", results: [] };
    if (path.endsWith("machine-types")) return [machineType];
    if (path.endsWith("/intake")) return { materials: [], intake_schema: { version: 1, fields: [{ key: "size", label: "Size", type: "text" }] } };
    if (path.includes("website")) return website;
    if (path.includes("ticket-types")) return { count: 0, next: null, results: [] };
    if (path.includes("tok")) return shop;
    return { count: 0, next: null, previous: null, results: [] };
  });
});
const show = (tree: React.ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
  <MemoryRouter>{tree}</MemoryRouter></QueryClientProvider>);
const settle = () => act(() => new Promise(done => setTimeout(done, 30)));

type Case = [name: string, tree: React.ReactNode, label: string | RegExp, value: string, open?: string];
const cases: Case[] = [
  ["a found item", <LostFoundDesk key="1" makerspaceId={2} />, /^What was found/, "Phone"],
  ["the note of a help request", <HelpDetail key="2" scope={{ accountId: 1, makerspaceId: 2, eventId: 3 }} helpId={9} surface="admin" onClose={vi.fn()} />, "Resolution note", "Fixed it"],
  ["the promo code of an order", <EventTicketShop key="3" makerspaceSlug="lab" makerspaceId={1} publicToken="tok" ordersHref={() => "/"} />, "Promo code", "EARLY"],
  ["a row of a collection sheet", <CollectionSheet key="4" makerspaceId={2} makerChecker={false} />, "Reference, row 1", "Book 7"],
  ["the answers of a job request", <MachineIntakeForm key="5" available slug="lab" machineId={7} typeId={4} />, /^Size/, "A4"],
  ["the days of an access token", <PersonalApiAccessPage key="6" />, /^Expires after/, "30"],
  ["the window of a broadcast", <BookingBroadcastsPanel key="7" makerspaceId={2} spaceId={3} />, /^Booking starts from/, "2099-01-01T10:00"],
  ["the image of a room website", <BookingWebsiteEditor key="8" space={{ id: 3, makerspace_id: 2, can_manage_grants: true } as never} />, "Image description", "The bench"],
  ["a condition of a smart group", <SmartGroupsPanel key="10" makerspaceId={2} dimensions={[]} />, "Condition", "joined"],
  ["the uses of an invite link", <InviteLinksManager key="11" makerspaceId={2} slug="lab" />, "Uses", "3"],
  ["the reason of a role decision", <RoleLifecycleActions key="12" scope={{ accountId: 1, makerspaceId: 2, eventId: 3 }} row={{ id: 4, version: 1, state: "applied" } as never} />, /^Reason for application/, "Full"],
  ["the cost of a maintenance entry", <MaintenanceTab key="13" makerspaceId={2} machineId={4} enabled canEdit canOperate retired={false} />, /^Cost/, "12.50"],
  ["the colours of a material", <MaterialCataloguePanel key="14" makerspaceId={2} typeId={4} custom materialsEnabled intakeEnabled={false} />, /^Colours/, "red, blue"],
  ["the start of a usage entry", <UsageTab key="15" machineId={4} makerspaceId={2} canOperate />, /^Started at/, "2026-11-01T10:00"],
  ["the minutes of a session", <StaffSessionCard key="16" session={session as never} makerspaceId={2} />, "Minutes", "30", "Correct time"],
  ["the price of a machine type", <MachineTypesPanel key="17" makerspaceId={7} canConfigureMachineTypes />, /^Rate per unit/, "9.00"],
  ["the reason of a deadline extension", <StageTools key="18" eventId={3} stage={stage} timezone="UTC" />, "Reason", "Ill", "Deadline extensions"],
];
it.each(cases)("%s counts as unsaved work on its own", async (_name, tree, label, value, open) => {
  show(tree);
  if (open) fireEvent.click(await screen.findByRole("button", { name: new RegExp(`^${open}`) }));
  const field = (await screen.findAllByLabelText<HTMLInputElement>(label))[0];
  await settle();
  const loaded = field.value;
  expect(hasUnsavedWork()).toBe(false);
  fireEvent.change(field, { target: { value } });
  expect(hasUnsavedWork()).toBe(true);
  if (_name !== "the price of a machine type") { // a price typed back is still a price to save
    fireEvent.change(field, { target: { value: loaded } });
    await waitFor(() => expect(hasUnsavedWork()).toBe(false));
  }
});

it("the renamed machine type is unsaved work until it holds its stored name again", async () => {
  show(<MachineTypesPanel makerspaceId={7} canConfigureMachineTypes />);
  const name = await screen.findByDisplayValue("Laser");
  fireEvent.change(name, { target: { value: "Laser 2" } });
  expect(hasUnsavedWork()).toBe(true);
  fireEvent.change(name, { target: { value: "Laser" } });
  await waitFor(() => expect(hasUnsavedWork()).toBe(false));
});

it("a ticket's price and sales dates count, and are sent work after the save although they stay in the form", async () => {
  show(<EventTicketsPanel eventId={3} currency="INR" />);
  const [name, price, start] = [/^Ticket name/, /^Price/, /^Sales start/].map(label => screen.getByLabelText<HTMLInputElement>(label));
  await settle();
  for (const [field, value] of [[price, "5.00"], [start, "2099-01-01T10:00"]] as const) {
    const loaded = field.value;
    fireEvent.change(field, { target: { value } });
    expect(hasUnsavedWork()).toBe(true);
    fireEvent.change(field, { target: { value: loaded } });
    await waitFor(() => expect(hasUnsavedWork()).toBe(false));
  }
  fireEvent.change(price, { target: { value: "5.00" } });
  fireEvent.change(name, { target: { value: "Seat" } });
  fireEvent.click(screen.getByRole("button", { name: "Add ticket type" }));
  await waitFor(() => expect(name).toHaveValue(""));
  expect(price).toHaveDisplayValue("5.00");
  await waitFor(() => expect(hasUnsavedWork()).toBe(false));
  fireEvent.change(price, { target: { value: "6.00" } });
  expect(hasUnsavedWork()).toBe(true);
});

it("the description of an event image counts before the image is sent", async () => {
  show(<EventWebsiteEditor target={{ makerspaceId: 2, eventId: 3 } as never} canEdit canPublish status="draft" />);
  const field = (await screen.findAllByLabelText<HTMLInputElement>("Image description")).at(-1)!;
  await settle();
  expect(hasUnsavedWork()).toBe(false);
  fireEvent.change(field, { target: { value: "The hall" } });
  expect(hasUnsavedWork()).toBe(true);
});
