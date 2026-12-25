import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";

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
const reader = { login: { role: "reader", exists: false, created_at: null, rotated_at: null }, database: { host: "db", port: 5432, database: "db", schema: "analytics" }, views_version: 1 };
type Row = [name: string, form: ReactNode, path: RegExp, stored: object, label: string | RegExp, value: string | boolean, save: string | RegExp, sent: object];
const rows: Row[] = [
  ["tax", <TaxSettings makerspaceId={7} />, /billing\/tax$/, { enabled: true, mode: "gst_india", tax_name: "GST", rate_bps: 1800, prices_include_tax: false, gstin: "",
    state_code: "", scheme: "regular", exempt: false, sac_code: "", foreign_currency: "no_gst", lut_number: "", invoice_prefix: "INV", credit_note_prefix: "CN" },
  "SAC code", "9983", "Save tax settings", { sac_code: "9983" }],
  ["event refund policy", <EventRefundPolicyForm eventId={3} />, /refund-policy/, { overridden: true, locked: false, text: "Old",
    terms: { full_before_minutes: "1440", partial_before_minutes: "60", partial_percent: "50", cancellation_fee: "0.00" } },
  "Partial refund, percent", "60", "Save refund policy", { partial_percent: 60 }],
  ["event refund policy, switched on", <EventRefundPolicyForm eventId={3} />, /refund-policy/, { overridden: false, locked: false, text: "",
    terms: { full_before_minutes: "1440", partial_before_minutes: "60", partial_percent: "50", cancellation_fee: "0.00" } },
  /^Use this event's own policy/, true, "Save refund policy",
  { enabled: true, policy_text: "", full_before_minutes: 1440, partial_before_minutes: 60, partial_percent: 50, cancellation_fee: "0.00" }],
  ["sales rules", <EventSalesRules eventId={3} transfers={false} />, /sales-settings/, { booking_fee_fixed: "5.00", booking_fee_bps: 100, max_tickets_per_order: 10,
    transfers_allowed: false, type_changes_allowed: false, transfer_cutoff_hours: 0 }, "Most tickets in one order", "4", "Save sales rules", { max_tickets_per_order: 4 }],
  ["venue fee", <EventVenueFeeForm eventId={3} />, /venue-fee/, fee, /^Amount/, "75.00", "Save venue fee", { amount: "75.00" }],
  ["donations", <DonationSettingsForm makerspaceId={7} taxOn={false} />, /donations\/settings/, { page_intro: "Old", suggested_amounts: ["10", "20"], minimum_amount: "1.00",
    is_nonprofit: false, legal_name: "", registration_number: "", tax_exemptions: [] }, "Smallest gift", "2.00", "Save settings", { minimum_amount: "2.00" }],
  ["billing documents", <BillingDocumentsSettings makerspaceId={7} />, /billing-settings/, { number_prefix: "R", bill_prefix: "B", payment_instructions: "", legal_name: "Lab",
    address: "", tax_id: "", footer: "", account_codes: { income: "4000" }, upi_vpa: "", upi_payee_name: "" }, "Footer", "Thanks", /^Save/, { footer: "Thanks" }],
  ["hosting billing", <BillingSettingsSection />, /hosting-billing-settings/, { auto_enforce_enabled: false, grace_days: 7, provider: "stripe", razorpay_key_id: "",
    online_billing_switch: true, notice_templates: {} }, "Grace days after the due date", "9", /^Save/, { grace_days: 9 }],
  ["Stripe Connect", <PlatformStripeConnectPanel />, /platform\/payment-settings/, { stripe_connect_client_id: "ca_1", application_fee_bps: 100 },
    "Stripe Connect client ID", "ca_2", /^Save/, { stripe_connect_client_id: "ca_2" }],
  ["hours bank", <OrganizationHoursBankEditor makerspaceId={7} organizationId={5} />, /hours-bank\/$/, { organization_id: 5, makerspace_id: 7, configured: true, allowance_minutes: 600,
    period: "monthly", period_key: "", period_ends_at: null, pool_minutes: 600, used_minutes: 0, remaining_minutes: 600 }, "Allowance (hours per period)", "12", "Save allowance", { allowance_minutes: 720 }],
  ["guest passes", <GuestPassPolicySettings makerspaceId={7} />, /guest-pass-policy/, guests, "Guest borrowing", "full_with_deposit", /^Save/, { guest_borrowing_mode: "full_with_deposit" }],
  ["visitor waiver", <GuestWaiverSettings makerspaceId={7} passesOn={false} />, /guest-pass-policy/, { ...guests, waiver_required_on_site: true }, "Ask for the waiver while guest passes are off", true, /^Save/, { waiver_gate_without_passes: true }],
  ["machine reminders", <MachineReminderPolicy makerspaceId={7} machineTypeId={2} />, /policy$/, { cert_reminder_days: 14, reminder_lead_days: 7, grace_days: 0 },
    "Overdue grace days (default 0)", "3", "Save policy", { grace_days: 3 }],
  ["count policy", <StocktakeDiscipline makerspaceId={7} />, /stocktake-policy/, { blind_default: false, variance_threshold: 2 }, "Variance units allowed without approval", "5", /^Save/, { variance_threshold: 5 }],
  ["staff numbering", <StaffNumbering makerspaceId={7} />, /staff-cards\/settings/, { prefix: "STF", pattern: "{PREFIX}-{SEQ:4}", preview: [], auto_issue: true, desk_print: false },
    "Prefix", "TEAM", "Save numbering", { prefix: "TEAM" }],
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

const writes = () => staffRequest.mock.calls.filter(([, init]) => init?.method && init.method !== "GET" && !/preview/.test(String(init.body)))
  .filter(([path]) => !/\/preview$/.test(String(path)));
beforeEach(() => { staffRequest.mockReset(); });

it.each(rows)("%s sends only the changed field", async (_name, form, path, stored, label, value, save, sent) => {
  staffRequest.mockImplementation(async (url: string) => path.test(url) ? stored
    : /\/events\/3\/?$/.test(url) ? { id: 3, makerspace_id: 7, title: "Talk" } : { count: 0, next: null, previous: null, results: [] });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
    <MemoryRouter>{form}</MemoryRouter></QueryClientProvider>);
  const open = screen.queryByRole("button", { name: "Configure documents" });
  if (open) fireEvent.click(open);
  const field = (await screen.findAllByLabelText(label)).find(node => node.matches("input, select, textarea"))!;
  await waitFor(() => expect(field).toBeEnabled());
  if (typeof value === "boolean") fireEvent.click(field);
  else fireEvent.change(field, { target: { value } });
  fireEvent.click(screen.getAllByRole("button", { name: save })[0]);
  await waitFor(() => expect(writes()).toHaveLength(1));
  expect(JSON.parse(String(writes()[0][1].body))).toEqual(sent);
});
