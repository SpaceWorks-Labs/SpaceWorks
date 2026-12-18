import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../../lib/api/errors";
import { DonationsArea } from "../DonationsArea";
import { SponsorCharges } from "../SponsorMoneyAndEvents";
import { SponsorsSection } from "../SponsorsSection";
import { fundraisingError } from "../staffSponsorsApi";

// Lane UX-C (decision 1089): sponsors, perks and sponsor money under every condition that applies.
const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));

const sponsor = { id: 7, name: "Acme Robotics", organization: null, tier: 1, tier_name: "Gold", logo_url: "", website_url: "",
  blurb: "", contact_name: "", contact_email: "", contact_phone: "", starts_on: null, ends_on: "2026-12-31", show_on_wall: true,
  perks_open: 1, created_at: "2026-11-01T00:00:00Z", updated_at: "2026-11-01T00:00:00Z", archived_at: null };
const tier = { id: 1, name: "Gold", rank: 1, amount: "500.00", currency: "inr", description: "" };
const perk = { id: 3, tier: null, sponsor: 7, source_perk: null, description: "Logo on the banner", due_on: "2026-11-30",
  fulfilled_at: null, fulfilled_by: null, fulfilled_by_name: "", note: "" };
const charge = (over: object) => ({ id: 8, sponsor: 7, amount: "1500", currency: "jpy", description: "Prize money", payment_id: 4,
  payment_status: "pending", created_at: "2026-11-05T00:00:00Z", event: null, earmark: "general", ...over });
type Answer = unknown | ((init?: RequestInit) => unknown);
let routes: Record<string, Answer>;

function answer(path: string, init?: RequestInit) {
  const key = Object.keys(routes).sort((a, b) => b.length - a.length).find(prefix => path.split("?")[0].replace(/\/$/, "").endsWith(prefix));
  const value = key === undefined ? [] : routes[key];
  const result = typeof value === "function" ? (value as (init?: RequestInit) => unknown)(init) : value;
  return result instanceof Error ? Promise.reject(result) : Promise.resolve(result);
}
function wrap(node: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(<MemoryRouter initialEntries={["/admin/donations/sponsors"]}><QueryClientProvider client={client}>{node}</QueryClientProvider></MemoryRouter>);
}
beforeEach(() => {
  api.staffRequest.mockReset();
  routes = { "/sponsors": [sponsor], "/sponsors/tiers": [tier], "/sponsors/perks": [perk], "/sponsors/7/charges": [],
    "/sponsors/7/event-links": [], "/sponsors/event-sponsors": [], "/events": { count: 0, next: null, previous: null, results: [] } };
  api.staffRequest.mockImplementation(answer);
});

describe("refusal copy (fundraisingError)", () => {
  it.each([
    [new StructuredApiError(404, { detail: "Not found.", code: "not_found" }), /no longer available in this space/],
    [new StructuredApiError(404, { detail: "x", code: "feature_disabled", key: "finance.sponsors" }), /switched off for this space/],
    [new StructuredApiError(400, { detail: "x", code: "charges_off" }), /not recording donation or sponsor money/],
    [new StructuredApiError(403, {}), /You don't have access to this money/],
  ])("maps %s to member language, never the raw server word", (error, copy) => {
    expect(fundraisingError(error)).toMatch(copy);
    expect(fundraisingError(error)).not.toBe("Not found.");
  });
});

describe("sponsors list", () => {
  it("shows a loader, then the sponsor with its end date as a calendar day", async () => {
    let release: (value: unknown) => void = () => undefined;
    routes["/sponsors"] = () => new Promise(resolve => { release = resolve; });
    wrap(<SponsorsSection makerspaceId={2} canRecordPayment />);
    expect(screen.getByText("Loading sponsors…")).toBeInTheDocument();
    release([sponsor]);
    expect(await screen.findByText("Acme Robotics")).toBeInTheDocument();
    expect(screen.getByText(/Gold · Until Dec 31, 2026/)).toBeInTheDocument();
  });

  it.each([
    [new StructuredApiError(503, { detail: "Down." }), true],
    [new Error("Network down"), true],
    [new StructuredApiError(429, {}), true],
    [new StructuredApiError(403, {}), false],
  ])("explains a failed load (%s); Retry only where a retry can help (%s)", async (error, retry) => {
    let failed = false;
    routes["/sponsors"] = () => { if (!failed) { failed = true; return error; } return [sponsor]; };
    wrap(<SponsorsSection makerspaceId={2} canRecordPayment />);
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    const button = screen.queryByRole("button", { name: /retry|try again/i });
    expect(Boolean(button)).toBe(retry);
    if (button) { fireEvent.click(button); expect(await screen.findByText("Acme Robotics")).toBeInTheDocument(); }
  });

  it("hides every write control from a read-only actor", async () => {
    wrap(<SponsorsSection makerspaceId={2} canRecordPayment={false} />);
    fireEvent.click(await screen.findByText("Acme Robotics"));
    const drawer = await screen.findByRole("dialog");
    expect(within(drawer).queryByRole("button", { name: "Edit" })).toBeNull();
    expect(within(drawer).queryByRole("button", { name: "Archive" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Add a sponsor" })).toBeNull();
    expect(await within(drawer).findByText("Logo on the banner")).toBeInTheDocument();
    expect(within(drawer).getByRole("checkbox")).toBeDisabled();
  });

  it("asks before archiving and says the history is kept", async () => {
    routes["/sponsors/7/archive"] = { ...sponsor, archived_at: "2026-11-26T00:00:00Z" };
    wrap(<SponsorsSection makerspaceId={2} canRecordPayment />);
    fireEvent.click(await screen.findByText("Acme Robotics"));
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Archive" }));
    const confirm = await screen.findByRole("dialog", { name: "Archive Acme Robotics?" });
    expect(within(confirm).getByText(/perks, money and history are kept/)).toBeInTheDocument();
    expect(api.staffRequest.mock.calls.some(([path]) => String(path).endsWith("/archive"))).toBe(false);
    fireEvent.click(within(confirm).getByRole("button", { name: "Archive sponsor" }));
    await waitFor(() => expect(api.staffRequest.mock.calls.filter(([path]) => String(path).endsWith("/archive"))).toHaveLength(1));
  });
});

describe("sponsor form", () => {
  async function openForm() {
    wrap(<SponsorsSection makerspaceId={2} canRecordPayment />);
    fireEvent.click(await screen.findByRole("button", { name: "Add a sponsor" }));
    const dialog = await screen.findByRole("dialog", { name: "Add a sponsor" });
    fireEvent.change(within(dialog).getByRole("textbox", { name: "Name" }), { target: { value: "Zed Labs" } });
    return dialog;
  }

  it("puts a 400 on its field and keeps the typed values", async () => {
    routes["/sponsors"] = (init?: RequestInit) => init?.method === "POST"
      ? new StructuredApiError(400, { contact_email: ["Enter a valid email address."] }) : [sponsor];
    const dialog = await openForm();
    fireEvent.click(within(dialog).getByRole("button", { name: "Add sponsor" }));
    expect(await within(dialog).findByText("Enter a valid email address.")).toBeInTheDocument();
    expect(within(dialog).getByRole("textbox", { name: /Contact email/ })).toHaveAttribute("aria-invalid", "true");
    expect(within(dialog).getByRole("textbox", { name: "Name" })).toHaveValue("Zed Labs");
  });

  it("shows a clean message when the chosen tier now answers the canonical 404 (foreign or removed id)", async () => {
    routes["/sponsors"] = (init?: RequestInit) => init?.method === "POST"
      ? new StructuredApiError(404, { detail: "Not found.", code: "not_found" }) : [sponsor];
    const dialog = await openForm();
    fireEvent.click(within(dialog).getByRole("button", { name: "Add sponsor" }));
    expect(await within(dialog).findByText(/no longer available in this space\. Refresh the page/)).toBeInTheDocument();
    expect(within(dialog).queryByText("Not found.")).toBeNull();
  });

  it("guards a double submit and refreshes the list after saving", async () => {
    let release: (value: unknown) => void = () => undefined;
    routes["/sponsors"] = (init?: RequestInit) => init?.method === "POST" ? new Promise(resolve => { release = resolve; }) : [sponsor];
    const dialog = await openForm();
    fireEvent.click(within(dialog).getByRole("button", { name: "Add sponsor" }));
    expect(await within(dialog).findByRole("button", { name: "Saving…" })).toBeDisabled();
    const lists = () => api.staffRequest.mock.calls.filter(([path, init]) => String(path).endsWith("/sponsors") && !init?.method).length;
    const before = lists();
    release({ ...sponsor, id: 9, name: "Zed Labs" });
    await waitFor(() => expect(lists()).toBeGreaterThan(before));
    expect(api.staffRequest.mock.calls.filter(([, init]) => init?.method === "POST")).toHaveLength(1);
  });
});

describe("sponsor money: charges versus the online rail", () => {
  it("formats amounts per currency, including a zero-decimal one, and the prize-pool earmark as one sentence", async () => {
    routes["/sponsors/7/charges"] = [charge({}), charge({ id: 9, amount: "250.50", currency: "eur", payment_status: "paid_offline",
      event: 41, earmark: "prize_pool" })];
    routes["/sponsors/7/charges/event-options"] = {
      count: 1, next: null, previous: null, results: [{ id: 41, title: "HackDay", starts_at: "2026-11-05T00:00:00Z" }],
    };
    wrap(<SponsorCharges makerspaceId={2} sponsorId={7} canRecord />);
    expect(await screen.findByText("¥1,500")).toBeInTheDocument();
    expect(screen.getByText("€250.50")).toBeInTheDocument();
    expect(await screen.findByText("HackDay · prize pool")).toBeInTheDocument();
    expect(screen.getByText("Owed")).toBeInTheDocument();
  });

  it("does not offer to record new sponsor money while charges are off, but still settles what is owed", async () => {
    routes["/sponsors/7/charges"] = [charge({})];
    wrap(<SponsorCharges makerspaceId={2} sponsorId={7} canRecord moneyOn={false} />);
    expect(await screen.findByText(/not recording donation or sponsor money right now/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Record as owed" })).toBeNull();
    expect(await screen.findByRole("button", { name: "Record payment" })).toBeInTheDocument();
  });

  it("settles with a receipt (method, reference, received date) through the shared dialog", async () => {
    routes["/sponsors/7/charges"] = [charge({})];
    routes["/payments/4/mark-offline"] = {};
    wrap(<SponsorCharges makerspaceId={2} sponsorId={7} canRecord />);
    fireEvent.click(await screen.findByRole("button", { name: "Record payment" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText(/kept as a permanent receipt/)).toBeInTheDocument();
    fireEvent.change(within(dialog).getByRole("textbox", { name: "Reference" }), { target: { value: "UTR77" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Save receipt" }));
    await waitFor(() => expect(api.staffRequest).toHaveBeenCalledWith("/admin/makerspace/2/payments/4/mark-offline", expect.objectContaining({ method: "POST" })));
    const [, init] = api.staffRequest.mock.calls.find(([path]) => String(path).endsWith("/mark-offline"))!;
    expect(JSON.parse(init.body).settlement).toMatchObject({ method: "cash", reference: "UTR77", received_at: expect.any(String) });
  });

  it("explains the refund case before opening one for a paid sponsorship", async () => {
    routes["/sponsors/7/charges"] = [charge({ payment_status: "paid_offline" })];
    wrap(<SponsorCharges makerspaceId={2} sponsorId={7} canRecord />);
    fireEvent.click(await screen.findByRole("button", { name: "Return…" }));
    expect(within(await screen.findByRole("dialog", { name: "Open a refund case?" })).getByText(/Nothing is paid back until someone with refund authority approves it/)).toBeInTheDocument();
  });

  it("shows the server's charges_off refusal in plain words if a stale screen still submits", async () => {
    routes["/sponsors/7/charges"] = (init?: RequestInit) => init?.method === "POST"
      ? new StructuredApiError(400, { detail: "x", code: "charges_off" }) : [];
    wrap(<SponsorCharges makerspaceId={2} sponsorId={7} canRecord />);
    fireEvent.change(await screen.findByLabelText("Amount"), { target: { value: "10" } });
    fireEvent.click(screen.getByRole("button", { name: "Record as owed" }));
    expect(await screen.findByText(/not recording donation or sponsor money right now/)).toBeInTheDocument();
    expect(screen.getByLabelText("Amount")).toHaveValue("10");
  });
});

describe("Donations area gates (condition B)", () => {
  const area = (features: string[], actions = ["manage_donations"]) => wrap(
    <DonationsArea makerspace={{ id: 2, enabled_modules: [], enabled_features: features }} actions={actions} />);

  it.each([
    [["finance.donations", "charges.enabled", "charges.donations"], true],
    [["finance.donations", "charges.enabled"], false],
    [["finance.donations", "charges.donations"], false],
  ])("offers Record a gift only while charges track donations (%j)", async (features, offered) => {
    routes["/donations/campaigns"] = [];
    routes["/donations"] = [];
    area(features as string[]);
    fireEvent.click(await screen.findByRole("tab", { name: "Gifts" }));
    await screen.findByRole("button", { name: "Download CSV" });
    expect(Boolean(screen.queryByRole("button", { name: "Record a gift" }))).toBe(offered);
    if (!offered) expect(screen.getByText(/not recording donation money right now/)).toBeInTheDocument();
  });

  it("explains that fundraising is switched off instead of showing an empty page", () => {
    area([]);
    expect(screen.getByText(/Donations are switched off for this space/)).toBeInTheDocument();
  });
});
