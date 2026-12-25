// unit-scope-3: the screens do not offer what the server refuses a role limited to one unit (decision 2242).
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { StaffNotice } from "../../community/notices/api";
import { NoticeDesk } from "../../community/notices/NoticeDesk";
import { EventMoneySection } from "../../finance/EventMoneySection";
import type { FinanceAccess } from "../../finance/financeApi";
import { LoanChargesPanel } from "../loanCharges/LoanChargesPanel";
import { useMakerspaceSettingsSections } from "../makerspaceSettingsSections";
import type { Makerspace } from "../StaffPanels";
import { ModuleFeatureRows } from "../modules/ModuleFeatureRows";
import type { CardModel } from "../modules/moduleModel";
import { CardProgrammesPage } from "../panels/LimitedPeoplePages";
import { SettingsTab } from "../panels/memberCards/SettingsTab";
import { PricingCurrency } from "../pricing/PricingCurrency";
import { RefundPolicyPanel } from "../refunds/RefundPolicyPanel";
import { DonationsArea } from "../sponsors/DonationsArea";
import { SponsorCharges } from "../sponsors/SponsorMoneyAndEvents";
import { WholeSpaceFieldset } from "./unitLimit";

const { request } = vi.hoisted(() => ({ request: vi.fn<(path: string, init?: RequestInit) => Promise<unknown>>() }));
vi.mock("../../../lib/api", async original => ({ ...await original<object>(), staffRequest: request }));

const WHY = "Your role is limited to one unit, so you can't change this.";
const notice = (over: Partial<StaffNotice>): StaffNotice => ({ id: 1, title: "Laser down", body: "", link_url: "", link_label: "",
  pinned: false, starts_at: "2026-11-18T09:00:00Z", ends_at: null, has_image: false, image_alt: "", audience: "members",
  status: "live", removed_at: null, announced_at: null, created_at: "2026-11-18T09:00:00Z", updated_at: "2026-11-18T09:00:00Z",
  created_by_name: "Ada", dismissed_count: 0, unit: null, unit_name: "", can_edit: true, ...over });
const event = [{ event_id: 5, event: "Open day", currency: "usd", income: "10.00", refunds: "0.00", spent: "0.00", net: "10.00",
  budget: null, budget_left: null }];
const damaged = { id: 31, issue_type: "damaged", quantity: 1, item_label: "Iron", has_return_photo: true,
  suggested_amount: "25.00", suggested_source: "unit_cost", charge: null, no_charge_decided: false };
let outside = false;

/** `scoped`: what the units list says about the signed-in staff member. */
function serve(scoped: boolean) {
  request.mockImplementation(async (path, init) => {
    if (path.includes("/member-units")) return { levels: [], templates: [], limit: null, used: 2, scoped, limited_staff: null,
      units: [{ id: 4, name: "Robotics", path: "/4/" }, ...(scoped ? [] : [{ id: 6, name: "Drama", path: "/6/" }])] };
    if (path.includes("/space-notices")) return init?.method === "POST" ? notice({ id: 9 }) : { count: 2, next: null, previous: null,
      results: [notice({ can_edit: !scoped }), notice({ id: 2, title: "Bench moved", unit: 4, unit_name: "Robotics" })] };
    if (path.includes("/finance/events/5")) return event;
    if (path.includes("/refund-policies")) return [{ area: "events", plan: null, plan_name: "", currency: "usd", configured: true,
      updated_at: "2026-10-20T10:00:00Z", full_within_days: 0, partial_mode: "percent", full_before_minutes: 2880,
      partial_before_minutes: 1440, partial_percent: 50, cancellation_fee: "2.00" }];
    if (path.includes("/requests/9/charges")) return { request_id: 9, currency: "usd", pricing_enabled: true, charges_enabled: true,
      waivers_enabled: true, can_waive: !outside, charges: [], waivers: [], accountability: [damaged], borrower_outside_unit: outside };
    if (path.includes("/pricing/currency")) return { default_currency: "usd" };
    if (path.includes("/member-cards/settings") || path.includes("/member-card-settings")) return { auto_issue: true, email_on_issue: false,
      public_verify: true, verify_show_plan: false, email_available: true, wallet_platforms: [], photo_cleanup_available: false };
    if (path.includes("/organizations")) return { count: 0, next: null, previous: null, results: [] };
    if (path.includes("/card-approval-levels")) return { groups: [], organisations: [] };
    if (path.includes("/sponsors/3/charges")) return path.includes("event-options") ? { results: [], next: null } : [];
    return [];
  });
}
const wrap = (node: ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <MemoryRouter>{node}</MemoryRouter></QueryClientProvider>);
const access = { default_currency: "usd", record_everything: true, record_domains: [] } as unknown as FinanceAccess;
const donations = { id: 7, enabled_modules: ["payments"], enabled_features: ["charges.enabled", "charges.donations",
  "finance.donations", "finance.sponsors", "finance.recurring_donations"] };

beforeEach(() => { request.mockReset(); outside = false; });

describe("a role limited to one unit", () => {
  beforeEach(() => serve(true));

  it("sees whole-space settings switched off, with the reason", async () => {
    wrap(<WholeSpaceFieldset makerspaceId={7}><button type="button">Save tax settings</button></WholeSpaceFieldset>);
    expect(await screen.findByText(WHY)).toBeVisible();
    expect(screen.getByRole("button", { name: "Save tax settings" })).toBeDisabled();
  });

  it("reads the currency and the refund rules but cannot change them", async () => {
    wrap(<><PricingCurrency makerspaceId={7} canEdit={false} /><RefundPolicyPanel makerspaceId={7} canEdit /></>);
    expect(await screen.findByRole("textbox", { name: /Currency for new charges/ })).toBeDisabled();
    await waitFor(() => expect(screen.getAllByText(WHY).length).toBe(2));
    expect(screen.queryByRole("button", { name: /Edit|Change/ })).toBeNull();
  });

  it("keeps the card-check switches off and the other card switches on", async () => {
    wrap(<SettingsTab makerspaceId={7} />);
    await screen.findByRole("checkbox", { name: /Public check page/ });
    await waitFor(() => expect(screen.getByRole("checkbox", { name: /Public check page/ })).toBeDisabled());
    expect(screen.getByRole("checkbox", { name: /Issue a card when/ })).toBeEnabled();
  });

  it("shows an event's money without the budget form", async () => {
    wrap(<EventMoneySection makerspaceId={7} access={access} />);
    fireEvent.change(await screen.findByRole("textbox", { name: /Event number/ }), { target: { value: "5" } });
    expect(await screen.findByText(/Open day/)).toBeVisible();
    expect(await screen.findByText(WHY)).toBeVisible();
    expect(screen.queryByRole("button", { name: "Set budget" })).toBeNull();
  });

  it("offers sponsors only, without their payments, and asks for no gift or donor", async () => {
    wrap(<DonationsArea makerspace={donations} actions={["manage_donations", "manage_makerspace"]} />);
    expect(await screen.findByText(WHY)).toBeVisible();
    expect(screen.queryByRole("tab", { name: "Donors" })).toBeNull();
    expect(screen.getAllByRole("tab", { name: "Sponsors" }).length).toBeGreaterThan(0);
    expect(await screen.findByText("No sponsors yet.")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Add a sponsor" })).toBeNull();
  });

  it("is told why a sponsor's payments are missing", async () => {
    wrap(<SponsorCharges makerspaceId={7} sponsorId={3} canRecord />);
    expect(await screen.findByText(WHY)).toBeVisible();
    expect(screen.queryByRole("button", { name: "Record as owed" })).toBeNull();
  });

  it("does not see ID programmes offered", async () => {
    wrap(<CardProgrammesPage makerspaceId={7} enabledFeatures={["membership.id_programmes"]} canViewProgrammes canApproveDesigns={false} />);
    // The card page code is loaded on first use (aud-webperf F1), which can take longer than the default wait.
    expect(await screen.findByText("ID programmes cover the whole space, and your role is limited to one unit.", {}, { timeout: 15_000 })).toBeVisible();
  });

  it("posts notices to its unit, and cannot edit a whole-space one", async () => {
    wrap(<NoticeDesk makerspaceId={7} />);
    const picker = await screen.findByRole("combobox", { name: "Who sees it" });
    await waitFor(() => expect(within(picker).getAllByRole("option").map(row => row.textContent)).toEqual(["Members of Robotics"]));
    const rows = screen.getAllByRole("listitem");
    expect(within(rows[0]!).queryByRole("button", { name: "Edit" })).toBeNull();
    expect(within(rows[0]!).getByText(WHY)).toBeVisible();
    expect(within(rows[1]!).getByRole("button", { name: "Edit" })).toBeEnabled();
    fireEvent.change(screen.getByRole("textbox", { name: /^Title/ }), { target: { value: "New bench" } });
    fireEvent.click(screen.getByRole("button", { name: "Post notice" }));
    await waitFor(() => expect(request.mock.calls.some(([, init]) => init?.method === "POST")).toBe(true));
    const body = JSON.parse(String(request.mock.calls.find(([, init]) => init?.method === "POST")![1]!.body));
    expect(body).toMatchObject({ unit: 4, audience: "members" });
  });
});

describe("whole-space staff", () => {
  beforeEach(() => serve(false));

  it("change the settings as before", async () => {
    wrap(<><WholeSpaceFieldset makerspaceId={7}><button type="button">Save tax settings</button></WholeSpaceFieldset>
      <SettingsTab makerspaceId={7} /><SponsorCharges makerspaceId={7} sponsorId={3} canRecord /></>);
    expect(await screen.findByRole("checkbox", { name: /Public check page/ })).toBeEnabled();
    await waitFor(() => expect(request.mock.calls.some(([path]) => path.includes("/member-units"))).toBe(true));
    expect(screen.getByRole("button", { name: "Save tax settings" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Record as owed" })).toBeEnabled();
    expect(screen.queryByText(WHY)).toBeNull();
  });

  it("post to everyone, to members or to one unit", async () => {
    wrap(<NoticeDesk makerspaceId={7} />);
    const picker = await screen.findByRole("combobox", { name: "Who sees it" });
    await waitFor(() => expect(within(picker).getAllByRole("option")).toHaveLength(4));
    fireEvent.change(picker, { target: { value: "unit:6" } });
    expect(picker).toHaveValue("unit:6");
    fireEvent.change(picker, { target: { value: "public" } });
    fireEvent.change(screen.getByRole("textbox", { name: /^Title/ }), { target: { value: "Closed" } });
    fireEvent.click(screen.getByRole("button", { name: "Post notice" }));
    await waitFor(() => expect(request.mock.calls.some(([, init]) => init?.method === "POST")).toBe(true));
    const body = JSON.parse(String(request.mock.calls.find(([, init]) => init?.method === "POST")![1]!.body));
    expect(body).toMatchObject({ unit: null, audience: "public" });
  });
});

it.each([true, false])("every feature switch is off limits to a role limited to one unit (decision 2252, limited: %s)", limited => {
  const feature = (key: string, label: string) => ({ key, label, on: false, help: "", needs: null, lock: null });
  const card = { key: "events", label: "Events", features: [feature("charges.events", "Event charges"), feature("events.website", "Event websites")] };
  render(<ModuleFeatureRows card={card as unknown as CardModel} id="x" busy={false} unitLimited={limited} onToggle={vi.fn()} />);
  expect(screen.getByRole("switch", { name: "Event charges" }).hasAttribute("disabled")).toBe(limited);
  expect(screen.getByRole("switch", { name: "Event websites" }).hasAttribute("disabled")).toBe(limited);
  expect(screen.queryAllByText(WHY)).toHaveLength(limited ? 2 : 0);
});

it("editing a unit's notice keeps it with that unit", async () => {
  serve(false);
  wrap(<NoticeDesk makerspaceId={7} />);
  fireEvent.click((await screen.findAllByRole("button", { name: "Edit" }))[1]!);
  const dialog = await screen.findByRole("dialog", { name: "Edit notice" });
  expect(within(within(dialog).getByRole("combobox", { name: "Who sees it" })).getAllByRole("option").map(row => row.textContent))
    .toEqual(["Members of Robotics"]);
  fireEvent.click(within(dialog).getByRole("button", { name: "Save changes" }));
  await waitFor(() => expect(request.mock.calls.some(([, init]) => init?.method === "PATCH")).toBe(true));
  expect(JSON.parse(String(request.mock.calls.find(([, init]) => init?.method === "PATCH")![1]!.body))).not.toHaveProperty("unit");
});

it.each([true, false])("a loan's charge buttons follow the borrower's unit (outside: %s)", async isOutside => {
  serve(true); outside = isOutside;
  wrap(<LoanChargesPanel loan={{ id: 9, status: "returned", makerspace_id: 7 }} />);
  expect(await screen.findByText(/Iron/)).toBeVisible();
  expect(screen.queryAllByRole("button", { name: /Set charge/ })).toHaveLength(isOutside ? 0 : 1);
  expect(screen.queryAllByText(/This borrower is outside your unit/)).toHaveLength(isOutside ? 1 : 0);
});

it.each([true, false])("the space's own settings page is read-only for a role limited to one unit (limited: %s)", async limited => {
  serve(limited);
  const space = { id: 7, slug: "lab", name: "Lab", enabled_modules: ["membership"], enabled_features: [] } as unknown as Makerspace;
  function Page() {
    const sections = useMakerspaceSettingsSections({ makerspace: space, settings: space, loading: false, isSuperadmin: false, canManageMakerspace: true });
    return <>{sections.find(section => section.id === "groupings")!.rows}</>;
  }
  wrap(<Page />);
  const boxes = await screen.findAllByRole("checkbox");
  await waitFor(() => expect(screen.queryAllByText(WHY)).toHaveLength(limited ? 1 : 0));
  for (const box of boxes) expect(box.matches(":disabled")).toBe(limited);
});
