import { QueryClient, QueryClientProvider, useMutation } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";

import { DonatePage } from "../features/donations/DonatePage";
import { MemberRenewalPanel } from "../features/members/MemberRenewalPanel";
import { ClosedNoticeSettings } from "../features/staff/ClosedNoticeSettings";
import { ReviewStagesPanel } from "../features/staff/eventParticipation/ReviewStagesPanel";
import { SeriesInvitesPanel } from "../features/staff/eventProgramme/SeriesInvitesPanel";
import { AccountabilityChargeForm } from "../features/staff/loanCharges/AccountabilityChargeForm";
import { HelpCategoryEditor } from "../features/staff/mentorDesk/MentorSettingsPanel";
import { OAuthAppsSection } from "../features/staff/OAuthAppsSection";
import { AssetEditForm } from "../features/staff/panels/AssetEditForm";
import { AdapterWebhook } from "../features/staff/panels/machine/adapters/AdapterWebhook";
import { CertificationTypeForm } from "../features/staff/panels/machine/CertificationTypeForm";
import { TemplateForm } from "../features/staff/panels/machine/typeWizard/TemplateForm";
import { emptyScheduleForm, ReportScheduleForm } from "../features/staff/panels/ReportScheduleForm";
import { SpacePacksPanel } from "../features/staff/SpacePacksPanel";
import { TenantMigrationExports } from "../features/staff/TenantMigrationExports";
import { TenantMigrationPairings } from "../features/staff/TenantMigrationPairings";
import { hasUnsavedWork, useUnsavedForm } from "../lib/unsavedWork";

// leave-guard-r3 F3, fourth group. Untouched: no question. Typed: one. Put back, or sent: none again.
const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../lib/api", async original => ({ ...await original<typeof import("../lib/api")>(), staffRequest: request, memberRequest: request,
  tenantPublicRequest: (_slug: string, path: string, init?: RequestInit) => request(path, init), getAccessToken: () => "member-token", refreshAccessToken: () => Promise.resolve(false) }));
vi.mock("../lib/api/piiAccess", async original => ({ ...await original<object>(), getPiiAccess: () => Promise.resolve({ viewer_is_superadmin: true, pii_visible: true }) }));
vi.mock("../features/staff/eventProgramme/sessionScope", async original => ({ ...await original<object>(), sessionScope: () => ["actor-17"] }));
vi.mock("../features/donations/DonationShell", () => ({
  useDonationSpace: () => ({ slug: "lab", bootstrap: undefined, path: (part = "") => `/m/lab/${part}`, error: null, refetch: vi.fn() }),
  DonationShell: ({ children }: { children: React.ReactNode }) => <main>{children}</main> }));
vi.mock("../features/staff/panels/machine/typeWizard/SpecEditor", () => ({ SpecEditor: () => null }));

const scope = { accountId: 17, makerspaceId: 9, eventId: 42 };
const none = vi.fn();
const donation = { makerspace: "The Lab", intro: "", currency: "inr", minimum_amount: "10.00", suggested_amounts: [], campaigns: [], online_available: true,
  recurring_available: false, tax_receipts_available: false, tax_registration_number: "", guest_allowed: true, tax_schemes: [], tax_receipt_needs_pan: true,
  receipt_note: "", nonprofit: { is_nonprofit: false, legal_name: "", registration_number: "", exemptions: [] } };
const row = { id: 31, issue_type: "damaged", quantity: 1, item_label: "Drill", suggested_amount: "5.00", has_return_photo: true } as never;
const asset = { id: 6, asset_tag: "A-6", serial_number: "", status: "available", box: null, notes: "", public_self_checkout_enabled: false };
const spec = { version: 1, basics: { metering_unit: "minutes", requires_booking: false, is_public: true }, consumables: [], intake_fields: [], pricing: { charge_by: "none" },
  access: { open_to_all_members: true, supervised: false }, bookings: { bookable: false }, safety: {}, maintenance: [], job: { accepts_job_requests: false, runs_unattended: false },
  notifications: { job_finished: false, job_failed: false, low_stock: false }, documents: { training_notes: "" } };
const template = { id: null, key: "laser", name: "Laser", description: "", category: "Cutting", icon: "Zap", spec, is_builtin: true, customised: false, based_on: null, is_active: true } as never;
const renewal = { term_id: 5, plan_name: "Monthly", ends_at: "2026-12-01T00:00:00Z", target_plan_name: "Monthly", waiting_for: "you", asks_answers: true, asks_photo: false,
  application_schema: [{ id: "why", label: "Why join?", type: "short_text", options: [], required: true }], payment_mode: "online_or_hand", payment_instructions: "", renewal_payment_id: null };
const reports = [{ key: "loans", label: "Loans", grains: ["day"], formats: ["csv"], columns: [] }] as never;
beforeEach(() => {
  request.mockReset().mockImplementation(async (path: string, init?: RequestInit) => {
    const text = String(path);
    if (text.includes("/account/renewal")) return { ...renewal, ...(init?.method === "POST" ? { asks_answers: false } : {}) };
    if (init?.method === "PUT") return { url: "https://new.example/hook", enabled: true, include_data: false, secret_version: 1 };
    if (init?.method === "POST") return { id: 9, version: 1, created: [], skipped: 0 };
    if (text.includes("deliveries")) return { results: [] };
    if (text.includes("/webhook")) return { url: "https://old.example/hook", enabled: true, include_data: false, secret_version: 1 };
    if (text.includes("closed-notice")) return { public_closed_notice: "Closed", public_reopens_on: null };
    if (text.includes("donat")) return donation;
    if (text.includes("identity")) return { deployment_id: "d", fingerprint: "f", age_recipient: "age1" };
    if (/stages|approvals|exports|oauth-apps|profiles/.test(text)) return [];
    return { count: 0, next: null, previous: null, results: [] };
  });
});
const mount = (tree: React.ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
  <MemoryRouter>{tree}</MemoryRouter></QueryClientProvider>);

const cases: [name: string, tree: React.ReactNode, label: string | RegExp][] = [
  ["a gift", <DonatePage key="1" />, /^A note for the space/],
  ["a webhook", <AdapterWebhook key="2" makerspaceId={9} adapterId="a1" />, /^Endpoint URL/],
  ["a machine template", <TemplateForm key="3" source={template} copy={false} saving={false} onSave={none} onCancel={none} />, "Description"],
  ["a damage charge", <AccountabilityChargeForm key="4" makerspaceId={9} requestId={3} currency="inr" row={row} />, /^Amount/],
  ["a help category", <HelpCategoryEditor key="5" scope={scope} />, "Category label"],
  ["a closed notice", <ClosedNoticeSettings key="6" makerspaceId={9} />, "Notice"],
  ["a certification", <CertificationTypeForm key="7" initial={{ machine_type: 1, name: "", description: "", validity_days: null } as never} pending={false} onSave={none} />, "Description"],
  ["a pasted pack", <SpacePacksPanel key="8" makerspaceId={9} isSuperadmin={false} />, "Space pack JSON"],
  ["a review stage", <ReviewStagesPanel key="9" eventId={42} />, "Name"],
  ["a report schedule", <ReportScheduleForm key="10" reports={reports} destinations={[]} initial={emptyScheduleForm(reports)} editing={false} pending={false} onSubmit={none} />, /^Recipient emails/],
  ["an export's recipient", <TenantMigrationExports key="11" makerspaceId={9} tenantName="Forge" closureDigest="a" pairings={[]} />, /encryption key/],
  ["a pairing", <TenantMigrationPairings key="12" pairings={[]} />, "Migration/import job ID"],
  ["an item's notes", <AssetEditForm key="13" asset={asset} makerspaceId={9} onSaved={none} onCancel={none} />, /^Notes/],
  ["a list of addresses", <SeriesInvitesPanel key="14" seriesId={5} timeZone="UTC" />, "Email addresses"],
  ["a connected app", <OAuthAppsSection key="15" makerspaceId={9} />, "App name"],
  ["a renewal's answers", <MemberRenewalPanel key="16" makerspaceId={9} />, /^Why join/],
];
it.each(cases)("%s: untouched holds nothing, typed text does, put back it does not", async (_name, tree, label) => {
  mount(tree);
  const field = await screen.findByLabelText<HTMLInputElement>(label);
  await act(() => new Promise(done => setTimeout(done, 30)));
  expect(hasUnsavedWork()).toBe(false);
  const before = field.value;
  fireEvent.change(field, { target: { value: "https://typed.example" } });
  expect(hasUnsavedWork()).toBe(true);
  fireEvent.change(field, { target: { value: before } });
  await waitFor(() => expect(hasUnsavedWork()).toBe(false));
});

it("a pairing that was sent is no unsaved work, though its text stays", async () => {
  mount(<TenantMigrationPairings pairings={[]} />);
  const id = await screen.findByLabelText("Migration/import job ID");
  fireEvent.change(id, { target: { value: "job-1" } });
  for (const label of ["Source space ID", "Archive digest"]) fireEvent.change(screen.getByLabelText(label), { target: { value: "x1" } });
  fireEvent.click(await screen.findByRole("button", { name: "Use this deployment as source" }));
  expect(hasUnsavedWork()).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Pin this deployment pairing" }));
  await waitFor(() => expect(hasUnsavedWork()).toBe(false));
  expect(id).toHaveValue("job-1");
});

it("a renewal that was confirmed is no unsaved work", async () => {
  mount(<MemberRenewalPanel makerspaceId={9} />);
  fireEvent.change(await screen.findByLabelText(/^Why join/), { target: { value: "Robots" } });
  expect(hasUnsavedWork()).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Confirm my details" }));
  await waitFor(() => expect(hasUnsavedWork()).toBe(false));
});

it("text typed while a form is being saved still counts", async () => {
  let answer: (value: unknown) => void = () => undefined;
  function Form() {
    const [text, setText] = useState("");
    const sent = useUnsavedForm(text);
    const save = useMutation({ mutationFn: () => new Promise(done => { answer = done; }) });
    return <><input aria-label="Text" value={text} onChange={event => setText(event.target.value)} />
      <button onClick={() => save.mutate(undefined, { onSuccess: sent })}>Save</button>{save.isSuccess ? "Saved" : null}</>;
  }
  mount(<Form />);
  fireEvent.change(screen.getByLabelText("Text"), { target: { value: "one" } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await act(() => Promise.resolve());
  fireEvent.change(screen.getByLabelText("Text"), { target: { value: "one and two" } });
  await act(async () => { answer(null); });
  expect(await screen.findByText(/Saved/)).toBeInTheDocument();
  expect(hasUnsavedWork()).toBe(true);
  fireEvent.change(screen.getByLabelText("Text"), { target: { value: "one" } });
  await waitFor(() => expect(hasUnsavedWork()).toBe(false));
});
