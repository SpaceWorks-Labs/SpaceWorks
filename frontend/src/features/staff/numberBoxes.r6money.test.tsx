/** line-web-04b r6: money, limits and boxes whose blank means "unlimited" or "free". Unreadable text is refused, never saved as blank, 0 or 1. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useState, type ReactElement } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { MembershipAdmissionSettings } from "./MembershipAdmissionSettings";
import { PlatformStripeConnectPanel } from "./PlatformStripeConnectPanel";
import type { EligibilityRule } from "./eligibility/eligibilityApi";
import { isIncomplete, RuleEditor } from "./eligibility/RuleEditor";
import { HackathonConfigPanel } from "./hackathonAdmission/HackathonConfigPanel";
import { InviteLinksManager } from "./membershipLifecycle/InviteLinksManager";
import { CreateInvoiceDialog } from "./platformSpaces/InvoiceDialogs";
import { ScheduleDialog } from "./platformSpaces/ScheduleDialog";
import type { HealthCard } from "./platformSpaces/spacesApi";
import { SecurityValueControl } from "./security/SecurityValueControl";
import { formProblem, formFromProduct } from "./shop/productDraft";
import { ShopBundleParts, type BundlePart } from "./shop/ShopBundleParts";
import { ShopStockDialog } from "./shop/ShopStockDialog";
import { TiersEditor } from "./sponsors/TiersEditor";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...(await original<object>()), staffRequest, memberRequest: staffRequest }));
vi.mock("./hackathonAdmission/RubricEditor", () => ({ RubricEditor: () => null }));
vi.mock("./hackathonAdmission/MlhPresetPicker", () => ({ MlhPresetPicker: () => null }));

const admission = { join_mode: "approval", vouches_required: 1, voucher_min_tenure_days: 30, voucher_pending_limit: 3, vouch_expiry_days: 30, vouch_replaces_approval: false,
  payment_timing: "after_activation", application_schema: null, default_plan: null, joining_fee: "5.00", joining_fee_currency: "usd", rejoin_dues_rule: "once", request_expiry_days: 30 };
const hackathon = { id: 1, event_id: 42, version: 5, state: "open", enabled: true, review_mode: "rolling", review_count: 2, rsvp_days: 4, team_mode: "individual_then_team", team_min: 1, team_max: 4,
  submission_grace_minutes: 0, review_rubric: { revision: 1, criteria: [] }, application_form: [], offer_capacity: 40, storage_budget_bytes: 104857600, coc: { body: "Be kind." }, counts: {}, allowed_actions: [] };
const wrap = (ui: ReactElement) => render(<MemoryRouter><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>{ui}</QueryClientProvider></MemoryRouter>);
const writes = () => staffRequest.mock.calls.filter(([, init]) => init?.method).map(([, init]) => JSON.parse(String(init.body)));
const type = (box: HTMLElement, value: string) => fireEvent.change(box, { target: { value } });
/** What the browser reports for text such as "1e" in a number box: an empty value with `badInput`. */
function unreadable(box: HTMLElement) {
  type(box, "7");
  Object.defineProperty(box, "validity", { configurable: true, value: { badInput: true } });
  type(box, "");
}

beforeEach(() => {
  staffRequest.mockReset().mockImplementation(async (path: string, init?: RequestInit) => init?.method ? (path.endsWith("/membership-admission") ? admission : {})
    : path.endsWith("/profile") ? { default_currency: "usd" }
    : path.endsWith("/membership-admission") ? admission
    : path.includes("/hackathon/") ? hackathon
    : path.includes("submission-stages") ? { stages: [{ id: 1 }] }
    : path.includes("payment-settings") ? { id: 1, stripe_connect_client_id: "", application_fee_bps: 250 }
    : path.endsWith("/tiers") ? [{ id: 4, name: "Gold", rank: 1, amount: "500.00", currency: "usd", description: "" }]
    : path.includes("health") ? { count: 1, results: [{ id: 30, name: "Zeta", slug: "zeta" }] } : []);
});

it("joining fee: unreadable text and more decimals than the currency has are refused, never saved as free", async () => {
  wrap(<MembershipAdmissionSettings makerspaceId={7} />);
  const box = await screen.findByLabelText("Joining fee");
  type(box, "7.125");
  expect(screen.getByText(/without a thousands separator/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Save changes" })).toBeDisabled();
  fireEvent.submit(box.closest("form")!);
  expect(writes()).toEqual([]);
  type(box, "7.50");
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  await waitFor(() => expect(writes()).toMatchObject([{ joining_fee: "7.50" }]));
});

it("application fee: unreadable text is refused", async () => {
  wrap(<PlatformStripeConnectPanel embedded />);
  const box = await screen.findByLabelText(/Application fee/, { selector: "input" });
  await waitFor(() => expect(box).toHaveValue(250));
  unreadable(box);
  expect(screen.getByText("Enter a whole number.")).toBeInTheDocument();
  expect(writes()).toEqual([]);
});

it("eligibility rule: unreadable text is not the same as no age limit", () => {
  let rule: EligibilityRule | null = { audience: "members", min_age: 18 };
  function Holder() { const [value, set] = useState(rule); rule = value; return <RuleEditor rule={value} onChange={set} builtIn="Members" />; }
  render(<Holder />);
  const age = screen.getByLabelText(/Minimum age/);
  unreadable(age);
  expect(isIncomplete(rule)).toBe(true);
  expect(screen.getByText(/from 1 to 120/)).toBeInTheDocument();
  Object.defineProperty(age, "validity", { configurable: true, value: { badInput: false } });
  type(age, "9"); type(age, "");
  expect(isIncomplete(rule)).toBe(false);
  expect(rule!.min_age).toBeUndefined();
});

it.each(["Offer ceiling (blank uses event capacity)", "Storage budget in MB (blank uses the deployment limit)"])("hackathon %s: unreadable text never lifts the limit; an emptied box still does", async label => {
  wrap(<HackathonConfigPanel eventId={42} FormEditor={() => null} mlhPresets={[]} />);
  const box = await screen.findByLabelText(new RegExp(label.slice(0, 12)));
  await waitFor(() => expect(box).not.toHaveValue(null));
  unreadable(box);
  const save = screen.getByRole("button", { name: "Save admission settings" });
  expect(save).toBeDisabled();
  Object.defineProperty(box, "validity", { configurable: true, value: { badInput: false } });
  type(box, "9"); type(box, "");
  fireEvent.click(save);
  await waitFor(() => expect(writes()).toHaveLength(1));
  expect(writes()[0][label.startsWith("Offer") ? "offer_capacity" : "storage_budget_bytes"]).toBeNull();
});

it("invite link uses: an emptied box is refused with a message, never unlimited", async () => {
  wrap(<InviteLinksManager makerspaceId={7} slug="forge" />);
  type(await screen.findByLabelText("Uses"), "");
  expect(screen.getByText("Enter a number.")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Create link" })).toBeDisabled();
});

it("hosting invoice: 1.005 dollars is refused instead of being billed as 1.01", async () => {
  wrap(<CreateInvoiceDialog onClose={vi.fn()} />);
  await screen.findByRole("option", { name: "Zeta" });
  fireEvent.change(screen.getByRole("combobox", { name: "Space" }), { target: { value: "30" } });
  type(screen.getByLabelText("Description"), "Hosting");
  type(screen.getByLabelText("Amount"), "1.005");
  expect(screen.getByRole("button", { name: "Create invoice" })).toBeDisabled();
  type(screen.getByLabelText("Amount"), "1.01");
  fireEvent.click(screen.getByRole("button", { name: "Create invoice" }));
  await waitFor(() => expect(writes()).toMatchObject([{ amount_minor: 101 }]));
});

it("purge schedule: an emptied grace period says what to enter", () => {
  wrap(<ScheduleDialog card={{ id: 3, name: "Zeta", slug: "zeta", archived_at: "2026-10-01T00:00:00Z" } as HealthCard} onClose={vi.fn()} />);
  type(screen.getByLabelText(/Grace period/), "");
  expect(screen.getByText("Enter a number.")).toBeInTheDocument();
});

it("purge schedule: a moved space asks first where it went (backend-B07-r8 P4)", async () => {
  const moved_out = { server: "s-2", fingerprint: "ab:cd", moved_at: "2026-12-01T00:00:00Z" };
  wrap(<ScheduleDialog card={{ id: 3, name: "Zeta", slug: "zeta", archived_at: "2026-12-01T00:00:00Z", moved_out } as unknown as HealthCard} onClose={vi.fn()} />);
  type(screen.getByLabelText(/to confirm/), "zeta");
  expect(screen.getByText(/this may be the only complete copy/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Schedule purge" })).toBeDisabled();
  fireEvent.click(screen.getByRole("checkbox"));
  expect(screen.getByRole("button", { name: "Schedule purge" })).toBeEnabled();
  fireEvent.click(screen.getByRole("button", { name: "Schedule purge" }));
  await waitFor(() => expect(writes()).toMatchObject([{ confirm_slug: "zeta", confirm_moved: true }]));
});

it("security limit: unreadable text is refused", () => {
  const onChange = vi.fn();
  render(<SecurityValueControl id="x" disabled={false} onChange={onChange} setting={{ key: "security.staff_session_max_hours", kind: "int", value: 30, choices: [], lock: null } as never} />);
  const box = screen.getByRole("spinbutton");
  unreadable(box);
  fireEvent.submit(box.closest("form")!);
  expect(onChange).not.toHaveBeenCalled();
  expect(screen.getByText("Enter a whole number.")).toBeInTheDocument();
});

it("kit part quantity: an emptied box stays empty and the kit is refused, never one of each", () => {
  let parts: BundlePart[] = [{ variant_id: 5, quantity: 3 }];
  function Holder() { const [value, set] = useState(parts); parts = value; return <ShopBundleParts parts={value} choices={[{ id: 5, label: "Pen" }]} bundleMode onBundleMode={vi.fn()} onChange={set} />; }
  render(<Holder />);
  type(screen.getByLabelText("Quantity"), "");
  expect(screen.getByLabelText("Quantity")).toHaveValue(null);
  const form = { ...formFromProduct(), name: "Kit", bundle_mode: true, parts };
  expect(formProblem({ ...form, variants: [{ ...form.variants[0], price: "5.00" }] })).toMatch(/kit part/);
});

it("shop restock: unreadable text says so and records nothing", () => {
  const onSubmit = vi.fn();
  wrap(<ShopStockDialog target={{ variantId: 5, label: "Pen", onHand: 4 }} mode="restock" pending={false} error={null} onClose={vi.fn()} onSubmit={onSubmit} />);
  const box = screen.getByLabelText("How many arrived");
  unreadable(box);
  expect(screen.getByText("Enter a whole number.")).toBeInTheDocument();
  fireEvent.submit(box.closest("form")!);
  expect(onSubmit).not.toHaveBeenCalled();
});

it("sponsor tier: an amount that could be a thousand is refused, the saved one is kept as it is", async () => {
  wrap(<TiersEditor makerspaceId={1} canRecord />);
  fireEvent.click(await screen.findByRole("button", { name: "Edit Gold" }));
  type(screen.getByLabelText("Suggested amount"), "1,500");
  expect(screen.getByRole("button", { name: "Save tier" })).toBeDisabled();
  type(screen.getByLabelText("Suggested amount"), "500.00");
  fireEvent.click(screen.getByRole("button", { name: "Save tier" }));
  await waitFor(() => expect(writes()).toMatchObject([{ amount: "500.00", rank: 1 }]));
});
