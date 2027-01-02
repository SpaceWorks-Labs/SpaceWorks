import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";

import { CommunityPolicySettings } from "../community/settings/CommunityPolicySettings";
import { GuestWaiverSettings } from "../community/settings/GuestWaiverSettings";
import { TaxSettings } from "../finance/TaxSettings";
import { GuestPassPolicySettings } from "../guestPasses/settings/GuestPassPolicySettings";
import { PublicPageSettings } from "../spaceDisplay/PublicPageSettings";
import { AnalyticsSettings } from "./analytics/AnalyticsSettings";
import { GrafanaSettings } from "./analytics/GrafanaSettings";
import { BillingDocumentsSettings } from "./BillingDocumentsSettings";
import { EventRefundPolicyForm } from "./eventTicketing/EventRefundPolicyForm";
import { EventSalesRules } from "./eventTicketing/EventSalesRules";
import { EventVenueFeeForm } from "./eventTicketing/EventVenueFeeForm";
import { OrganizationEmailSender } from "./OrganizationEmailSender";
import { OrganizationHoursBankEditor } from "./OrganizationHoursBankEditor";
import { EmailTemplateEditor } from "./panels/EmailTemplateEditor";
import { JobSettingsEditor } from "./panels/machine/JobSettingsEditor";
import { MachineReminderPolicy } from "./panels/machine/MachineReminderPolicy";
import { StaffNumbering } from "./panels/staffCards/StaffNumbering";
import { StocktakeDiscipline } from "./panels/StocktakeDiscipline";
import { DrillSettingsForm } from "./platformParity/DrillSettingsForm";
import { BillingSettingsSection } from "./platformSpaces/BillingSettingsSection";
import { PlatformStripeConnectPanel } from "./PlatformStripeConnectPanel";
import { SpaceEmailSender } from "./SpaceEmailSender";
import { DonationSettingsForm } from "./sponsors/DonationSettingsForm";
import { WarrantySection } from "./WarrantySection";

// screens-04-r3 F2: a page that was open for long holds old values. It sends only what the person changed, so it never
// puts back what a colleague saved meanwhile. One row per form: what the server gave, the one change, the body sent.
const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), staffRequest }));

const guests = { guest_borrowing_mode: "none", guest_machine_mode: "none", sponsored_liability: "guest", walk_in_registration_creates: "guest",
  sponsor_must_be_present: false, hard_visit_cap: 5, waiver_required_on_site: false, waiver_gate_without_passes: false };
const fee = { id: 1, payer: 4, payer_name: "Asha", organization: null, room: null, mode: "custom", basis: "flat", amount: "50.00", status: "configured",
  quote_total: "50.00", currency: "INR", payment_id: null, last_charge_error: "", charge_retry_blocked: false };
const credit = { volunteer_minutes_per_credit: 600, volunteer_credit_kind: "discount", volunteer_credit_amount: "5.00", volunteer_credit_days: 0 };
const reader = { login: { role: "reader", exists: false, created_at: null, rotated_at: null }, database: { host: "db", port: 5432, database: "db", schema: "analytics" }, views_version: 1 };
type Row = [name: string, form: ReactNode, path: RegExp, stored: object, label: string | RegExp, value: string | boolean, save: string | RegExp, sent: object];
const rows: Row[] = [
  ["tax", <TaxSettings makerspaceId={7} />, /billing\/tax$/, { enabled: true, mode: "gst_india", tax_name: "GST", rate_bps: 1800, prices_include_tax: false, gstin: "",
    state_code: "", scheme: "regular", exempt: false, sac_code: "", foreign_currency: "no_gst", lut_number: "", invoice_prefix: "INV", credit_note_prefix: "CN" },
  "SAC code", "9983", "Save tax settings", { sac_code: "9983" }],
  ["event refund policy", <EventRefundPolicyForm eventId={3} />, /refund-policy/, { overridden: true, locked: false, text: "Old",
    terms: { full_before_minutes: "1440", partial_before_minutes: "60", partial_percent: "50", cancellation_fee: "0.00" } },
  "Partial refund, percent", "60", "Save refund policy",
  { enabled: true, full_before_minutes: 1440, partial_before_minutes: 60, partial_percent: 60, cancellation_fee: "0.00" }],
  ["event refund policy, switched on", <EventRefundPolicyForm eventId={3} />, /refund-policy/, { overridden: false, locked: false, text: "",
    terms: { full_before_minutes: "1440", partial_before_minutes: "60", partial_percent: "50", cancellation_fee: "0.00" } },
  /^Use this event's own policy/, true, "Save refund policy",
  { enabled: true, full_before_minutes: 1440, partial_before_minutes: 60, partial_percent: 50, cancellation_fee: "0.00" }],
  ["sales rules", <EventSalesRules eventId={3} transfers={false} />, /sales-settings/, { booking_fee_fixed: "5.00", booking_fee_bps: 100, max_tickets_per_order: 10,
    transfers_allowed: false, type_changes_allowed: false, transfer_cutoff_hours: 0 }, "Most tickets in one order", "4", "Save sales rules", { max_tickets_per_order: 4 }],
  ["venue fee", <EventVenueFeeForm eventId={3} />, /venue-fee/, fee, /^Amount/, "75.00", "Save venue fee", { mode: "custom", basis: "flat", amount: "75.00" }],
  ["donations", <DonationSettingsForm makerspaceId={7} taxOn={false} />, /donations\/settings/, { page_intro: "Old", suggested_amounts: ["10", "20"], minimum_amount: "1.00",
    is_nonprofit: false, legal_name: "", registration_number: "", tax_exemptions: [] }, "Smallest gift", "2.00", "Save settings", { minimum_amount: "2.00" }],
  ["billing documents", <BillingDocumentsSettings makerspaceId={7} />, /billing-settings/, { number_prefix: "R", bill_prefix: "B", payment_instructions: "", legal_name: "Lab",
    address: "", tax_id: "", footer: "", account_codes: { income: "4000" }, upi_vpa: "", upi_payee_name: "" }, "Footer", "Thanks", /^Save/, { footer: "Thanks" }],
  ["hosting billing", <BillingSettingsSection />, /hosting-billing-settings/, { auto_enforce_enabled: false, grace_days: 7, provider: "stripe", razorpay_key_id: "",
    online_billing_switch: true, notice_templates: {} }, "Grace days after the due date", "9", /^Save/, { auto_enforce_enabled: false, grace_days: 9 }],
  ["Stripe Connect", <PlatformStripeConnectPanel />, /platform\/payment-settings/, { stripe_connect_client_id: "ca_1", application_fee_bps: 100 },
    "Stripe Connect client ID", "ca_2", /^Save/, { stripe_connect_client_id: "ca_2" }],
  ["hours bank", <OrganizationHoursBankEditor makerspaceId={7} organizationId={5} />, /hours-bank\/$/, { organization_id: 5, makerspace_id: 7, configured: true, allowance_minutes: 600,
    period: "monthly", period_key: "", period_ends_at: null, pool_minutes: 600, used_minutes: 0, remaining_minutes: 600 }, "Allowance (hours per period)", "12", "Save allowance", { allowance_minutes: 720, period: "monthly" }],
  ["guest passes", <GuestPassPolicySettings makerspaceId={7} />, /guest-pass-policy/, guests, "Guest borrowing", "full_with_deposit", /^Save/, { guest_borrowing_mode: "full_with_deposit" }],
  ["visitor waiver", <GuestWaiverSettings makerspaceId={7} passesOn={false} />, /guest-pass-policy/, { ...guests, waiver_required_on_site: true }, "Ask for the waiver while guest passes are off", true, /^Save/,
    { waiver_required_on_site: true, waiver_gate_without_passes: true }],
  ["volunteer credit", <CommunityPolicySettings makerspaceId={7} flags={{ minors: false, volunteer: true, joinFunnel: true }} />, /community-policy/, { minors_admitted: false, minors_minimum_age: 12,
    adult_age: 18, guardian_must_be_present: false, minors_may_borrow: false, minors_may_use_machines: false, consent_valid_days: 365, ...credit, join_followup_enabled: false, join_followup_delay_hours: 24, currency: "usd" },
  "Discount per credit (in the space's currency)", "50", /^Save/, { ...credit, volunteer_credit_amount: "50" }],
  ["job settings", <JobSettingsEditor makerspaceId={7} machineTypeId={2} />, /job-settings$/, { accepts_job_requests: true, quote_mode: "above", quote_above_amount: "100.00", payment_timing: "completion",
    member_fault_charge: "none", max_open_jobs: null, max_job_minutes: null, runs_unattended: null, file_groups: [] }, "Quote above this amount", "250", "Save job settings",
    { quote_mode: "above", quote_above_amount: "250" }],
  ["machine reminders", <MachineReminderPolicy makerspaceId={7} machineTypeId={2} />, /policy$/, { cert_reminder_days: 14, reminder_lead_days: 7, grace_days: 0 },
    "Overdue grace days (default 0)", "3", "Save policy", { grace_days: 3 }],
  ["count policy", <StocktakeDiscipline makerspaceId={7} />, /stocktake-policy/, { blind_default: false, variance_threshold: 2 }, "Variance units allowed without approval", "5", /^Save/, { variance_threshold: 5 }],
  ["staff numbering", <StaffNumbering makerspaceId={7} />, /staff-cards\/settings/, { prefix: "STF", pattern: "{PREFIX}-{SEQ:4}", preview: [], auto_issue: true, desk_print: false },
    "Prefix", "TEAM", "Save numbering", { prefix: "TEAM", pattern: "{PREFIX}-{SEQ:4}" }],
  ["restore drills", <DrillSettingsForm saved={{ restore_drill_interval_days: 30, archive_ready_notice_enabled: true } as never} />, /drills/, {}, "Days between drills of each space", "60", /^Save/,
    { restore_drill_interval_days: 60 }],
  ["public now page", <PublicPageSettings makerspaceId={7} />, /presence-now-config/, { sections: ["here_now", "events"], privacy: "counts", refresh_seconds: 60 }, "Refresh every (seconds)", "90",
    "Save page settings", { refresh_seconds: 90 }],
  ["space email sender", <SpaceEmailSender makerspaceId={7} />, /makerspaces\/7$/, { email_from_name: "Lab", email_reply_to: "a@example.org", enabled_features: ["email.sender_identity"] },
    "Sender name", "North Lab", /^Save/, { email_from_name: "North Lab" }],
  ["organization email sender", <OrganizationEmailSender organizationId={5} />, /email-sender/, { sender_name: "Org", reply_to: "a@example.org", updated_at: null }, "Sender name", "New", /^Save/, { sender_name: "New" }],
  ["Metabase", <AnalyticsSettings scope={{ kind: "space", makerspaceId: 7 }} />, /metabase\/connection$/, { provider: "metabase", metabase_url: "https://a.example.org", dashboards: [{ id: 1, title: "One" }],
    show_member_details: true, embed_secret_set: true, ...reader }, /^Metabase site URL/, "https://b.example.org", "Save connection", { metabase_url: "https://b.example.org" }],
  ["Grafana", <GrafanaSettings scope={{ kind: "space", makerspaceId: 7 }} />, /grafana\/connection/, { provider: "grafana", grafana_url: "https://a.example.org", org_id: 1, dashboards: [], private_hosts_allowed: true, ...reader },
    /^Organization ID/, "2", "Save Grafana connection", { org_id: 2 }],
  ["email text", <EmailTemplateEditor makerspaceId={7} selected={{ stream: "hardware", audience: "members", key: "accepted", machineType: null, canEditSpaceDefault: true, overridableTypes: [] }}
    onSelectMachineType={() => {}} />, /hardware/, { stream: "hardware", audience: "members", key: "accepted", label: "Request accepted", is_active: true, is_overridden: false, can_edit_space_default: true,
    overridable_types: [], description: "", fields: [], subject: "Old", text_body: "Hello", html_body: "", default_subject: "Old", default_text: "Hello", default_html: "" },
    "Subject", "New", "Save", { subject: "New" }],
  ["warranty", <WarrantySection hostKind="asset" hostId={9} />, /warranty/, { id: 2, purchased_on: "2026-01-02", warranty_expires_on: null, vendor_name: "Acme", vendor_contact: "", documents: [], status: "none" },
    "Vendor", "Bolt", /^Save/, { vendor_name: "Bolt" }],
];

// screens-04-r4 F1: for each form, the fields that make one price or one rule together. They are always sent together, so two
// people's halves are never mixed. A string says why a form has none.
const GROUPS: Record<string, string[][] | string> = {
  tax: [["mode", "tax_name", "rate_bps", "prices_include_tax", "scheme", "exempt"], ["gstin", "state_code"], ["foreign_currency", "lut_number"]],
  "event refund policy": [["enabled", "full_before_minutes", "partial_before_minutes", "partial_percent", "cancellation_fee"]],
  "event refund policy, switched on": [["enabled", "full_before_minutes", "partial_before_minutes", "partial_percent", "cancellation_fee"]],
  "sales rules": [["booking_fee_fixed", "booking_fee_bps"]],
  "venue fee": [["mode", "basis", "amount"]],
  donations: "The smallest gift and the suggested amounts are each checked on their own when a gift is made; the rest is text.",
  "billing documents": [["upi_vpa", "upi_payee_name"]],
  "hosting billing": [["auto_enforce_enabled", "grace_days"]],
  "Stripe Connect": "The client ID and the platform fee do not depend on each other; the secrets are write-only.",
  "hours bank": [["allowance_minutes", "period"]],
  "guest passes": "Each limit is a rule of its own.",
  "visitor waiver": [["waiver_required_on_site", "waiver_gate_without_passes"]],
  "volunteer credit": [["volunteer_minutes_per_credit", "volunteer_credit_kind", "volunteer_credit_amount", "volunteer_credit_days"]],
  "job settings": [["quote_mode", "quote_above_amount"]],
  "machine reminders": "The days before and the days after are two separate reminders.",
  "count policy": "Blind counting and the allowed variance are separate rules.",
  "staff numbering": [["prefix", "pattern"]],
  "restore drills": "The interval and the archive notice are separate settings.",
  "public now page": "Sections, privacy and refresh are separate settings.",
  "space email sender": "A name and an address to reply to, each right on its own.",
  "organization email sender": "A name and an address to reply to, each right on its own.",
  Metabase: "The address belongs to a write-only secret, so a whole group could not be put together.",
  Grafana: "The address belongs to a write-only token, so a whole group could not be put together.",
  "email text": "Subject, text and HTML are separate texts.",
  warranty: "Dates and contact details, each right on its own.",
};

const writes = () => staffRequest.mock.calls.filter(([, init]) => init?.method && init.method !== "GET" && !/preview/.test(String(init.body)))
  .filter(([path]) => !/\/preview$/.test(String(path)));
beforeEach(() => { staffRequest.mockReset(); });

it("names the groups of every form, and sends a group whole or not at all", () => {
  expect(rows.map(([name]) => name).sort()).toEqual(Object.keys(GROUPS).sort());
  for (const [name, , , , , , , sent] of rows) {
    const groups = GROUPS[name];
    if (typeof groups === "string") { expect(Object.keys(sent), name).toHaveLength(1); continue; }
    for (const group of groups) expect([0, group.length], name).toContain(group.filter(field => field in sent).length);
  }
});

const show = (form: ReactNode, path: RegExp, stored: () => object) => {
  staffRequest.mockImplementation(async (url: string) => path.test(url) ? stored()
    : /\/events\/3\/?$/.test(url) ? { id: 3, makerspace_id: 7, title: "Talk" }
    // line-web-04b r5 F2: donation amounts are read in the space's currency, which the space profile gives.
    : /\/makerspace\/7\/profile$/.test(url) ? { default_currency: "usd" } : { count: 0, next: null, previous: null, results: [] });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
    <MemoryRouter>{form}</MemoryRouter></QueryClientProvider>);
  const open = screen.queryByRole("button", { name: "Configure documents" });
  if (open) fireEvent.click(open);
};
const change = async (label: string | RegExp, value: string | boolean) => {
  const field = (await screen.findAllByLabelText(label)).find(node => node.matches("input, select, textarea"))!;
  await waitFor(() => expect(field).toBeEnabled());
  if (typeof value === "boolean") fireEvent.click(field);
  else fireEvent.change(field, { target: { value } });
};

it.each(rows)("%s sends only the changed field and what belongs to it", async (_name, form, path, stored, label, value, save, sent) => {
  show(form, path, () => stored);
  await change(label, value);
  fireEvent.click(screen.getAllByRole("button", { name: save })[0]);
  await waitFor(() => expect(writes()).toHaveLength(1));
  expect(JSON.parse(String(writes()[0][1].body))).toEqual(sent);
});

const stored = (name: string) => rows.find(row => row[0] === name)!;
type Clash = [name: string, label: string | RegExp, value: string | boolean, theirs: object, sent: object];
/** What I change, and what a colleague saved meanwhile in the same group while this page stayed open. */
const clashes: Clash[] = [
  ["venue fee", /^Amount/, "250.00", { basis: "per_hour", amount: "20.00" }, { mode: "custom", basis: "flat", amount: "250.00" }],
  ["venue fee", /^Amount/, "250.00", { mode: "free", amount: null }, { mode: "custom", basis: "flat", amount: "250.00" }],
  ["hours bank", "Allowance (hours per period)", "12", { period: "yearly" }, { allowance_minutes: 720, period: "monthly" }],
  ["tax", "Rate (%)", "12", { prices_include_tax: true }, { mode: "gst_india", tax_name: "GST", rate_bps: 1200, prices_include_tax: false, scheme: "regular", exempt: false }],
  ["event refund policy", "Partial refund, percent", "60", { terms: { full_before_minutes: "1440", partial_before_minutes: "600", partial_percent: "50", cancellation_fee: "0.00" } },
    { enabled: true, full_before_minutes: 1440, partial_before_minutes: 60, partial_percent: 60, cancellation_fee: "0.00" }],
  ["sales rules", "Booking fee, fixed per order", "9", { booking_fee_bps: 500 }, { booking_fee_fixed: "9", booking_fee_bps: 100 }],
  ["billing documents", "UPI payee name", "Lab", { upi_vpa: "new@bank" }, { upi_vpa: "", upi_payee_name: "Lab" }],
  ["hosting billing", /^Make a space read-only/, true, { grace_days: 0 }, { auto_enforce_enabled: true, grace_days: 7 }],
  ["visitor waiver", "Ask for the waiver while guest passes are off", true, { waiver_required_on_site: false }, { waiver_required_on_site: true, waiver_gate_without_passes: true }],
  ["volunteer credit", "Discount per credit (in the space's currency)", "50", { volunteer_minutes_per_credit: 60 }, { ...credit, volunteer_credit_amount: "50" }],
  ["job settings", "Quote above this amount", "250", { quote_mode: "always" }, { quote_mode: "above", quote_above_amount: "250" }],
  ["staff numbering", "Prefix", "TEAM", { pattern: "{SEQ:6}" }, { prefix: "TEAM", pattern: "{PREFIX}-{SEQ:4}" }],
];

it.each(clashes)("%s (%s, %s): a colleague's change to the other part is shown before it is replaced", async (name, label, value, theirs, sent) => {
  const [, form, path, before, , , save] = stored(name);
  let now = before;
  show(form, path, () => now);
  await change(label, value);
  now = { ...before, ...theirs };
  fireEvent.click(screen.getAllByRole("button", { name: save })[0]);
  expect(await screen.findByText(/^Not saved: someone else changed this/)).toBeInTheDocument();
  expect(await screen.findByText(/^This changed elsewhere while you were editing/)).toBeInTheDocument();
  expect(writes()).toHaveLength(0);
  fireEvent.click(screen.getAllByRole("button", { name: save })[0]);
  await waitFor(() => expect(writes()).toHaveLength(1));
  expect(JSON.parse(String(writes()[0][1].body))).toEqual(sent);
});

it("a colleague's change outside the group neither stops the save nor is put back", async () => {
  const [, form, path, before, , , save] = stored("venue fee");
  let now = before;
  show(form, path, () => now);
  await change(/^Amount/, "250.00");
  now = { ...before, payer: 9, payer_name: "Ravi", room: 3 };
  fireEvent.click(screen.getAllByRole("button", { name: save })[0]);
  await waitFor(() => expect(writes()).toHaveLength(1));
  expect(JSON.parse(String(writes()[0][1].body))).toEqual({ mode: "custom", basis: "flat", amount: "250.00" });
});
