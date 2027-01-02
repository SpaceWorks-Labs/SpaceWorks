import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { QueryState } from "../../../components/ui";
import { DonatePage } from "../DonatePage";
import type { DonationPage, GiftStatus, PledgeStatus } from "../donationsApi";
import { GuestGiftPage } from "../GuestGiftPage";
import { GuestPledgePage } from "../GuestPledgePage";
import { MemberGifts } from "../MemberGifts";

// Decisions 1121-1123: what a giver can change (their gift, pledge and identity), in each state, refusals in plain words.
const { tenantPublicRequest, getAccessToken, memberRequest, memberRequestBlob } = vi.hoisted(() => ({
  tenantPublicRequest: vi.fn(), getAccessToken: vi.fn(() => null as string | null), memberRequest: vi.fn(), memberRequestBlob: vi.fn(),
}));
vi.mock("../../../lib/api", async () => ({
  ...await vi.importActual<typeof import("../../../lib/api")>("../../../lib/api"), tenantPublicRequest, getAccessToken, memberRequest, memberRequestBlob,
}));
vi.mock("../DonationShell", () => ({
  useDonationSpace: () => ({ slug: "lab", bootstrap: undefined, path: (part = "") => `/m/lab/${part}`, error: null, refetch: vi.fn() }),
  DonationShell: ({ title, children }: { title: string; state?: QueryState; children: ReactNode }) => <main><h1>{title}</h1>{children}</main>,
}));
vi.mock("../../../lib/tenant", async original => ({ ...(await original<typeof import("../../../lib/tenant")>()),
  useTenantPath: () => (path: string) => `/m/lab/${path}` }));
vi.mock("../../members/MemberPaymentOffline", () => ({ useUpiQr: () => null }));
vi.mock("../../members/calendarFeeds/MemberCalendarLinks", () => ({
  useSpaceSwitches: () => Object.assign((key: string) => ["finance.donations", "finance.recurring_donations"].includes(key), { known: true }) }));

const fetchMock = vi.fn();
const reply = (status: number, body: unknown) => Promise.resolve(new Response(status === 202 ? null : JSON.stringify(body), { status, headers: { "X-Request-ID": "ref-1234" } }));
const wrap = (node: ReactNode, path = "/x/tok", route = "/x/:token") => render(<MemoryRouter initialEntries={[path]}>
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
    <Routes><Route path={route} element={node} /></Routes></QueryClientProvider></MemoryRouter>);
const posts = () => fetchMock.mock.calls.filter(([, init]) => init?.method === "POST");

const donationPage: DonationPage = { makerspace: "The Lab", intro: "", currency: "inr", minimum_amount: "10.00", suggested_amounts: ["500"],
  campaigns: [], online_available: true, recurring_available: true, tax_receipts_available: false, tax_registration_number: "", guest_allowed: true,
  tax_schemes: [], tax_receipt_needs_pan: true, receipt_note: "", nonprofit: { is_nonprofit: false, legal_name: "", registration_number: "", exemptions: [] } };
const pledge = (over: Partial<PledgeStatus> = {}) => ({ id: 5, makerspace: "The Lab", campaign: "", amount: "100.00", currency: "inr", interval: "monthly",
  status: "active", starts_on: "2026-11-01", next_due_on: "2026-12-01", donor_pan_masked: "", manage_token: "tk", ...over }) as PledgeStatus;
const gift = (over: Partial<GiftStatus> = {}) => ({ id: 7, amount: "750.00", currency: "inr", makerspace: "The Lab", campaign: "", status: "pending",
  payment_status: "pending", created_at: "2026-11-01T10:00:00Z", paid_at: null, receipt_number: "", receipt_note: "", donor_pan_masked: "",
  tax_receipt_number: "", checkout_url: "", status_token: "tok", online_available: true, offline: null, ...over }) as GiftStatus;

beforeEach(() => { vi.stubGlobal("fetch", fetchMock); getAccessToken.mockReturnValue(null); });
afterEach(() => { vi.unstubAllGlobals(); fetchMock.mockReset(); tenantPublicRequest.mockReset(); memberRequest.mockReset(); memberRequestBlob.mockReset(); });

describe("a guest proves their email (GuestIdentity)", () => {
  async function open() {
    tenantPublicRequest.mockResolvedValue(donationPage);
    wrap(<DonatePage />, "/donate", "/donate");
    await screen.findByRole("form", { name: "Give to this space" });
  }
  it("the code button is off until an email is typed and is guarded while sending", async () => {
    fetchMock.mockReturnValue(new Promise(() => undefined));
    await open();
    const send = screen.getByRole("button", { name: "Email me a code" });
    expect(send).toBeDisabled();
    expect(screen.queryByRole("textbox", { name: "Code from the email" })).toBeNull();
    fireEvent.change(screen.getByRole("textbox", { name: "Email" }), { target: { value: "a@b.test" } });
    fireEvent.click(send);
    fireEvent.click(await screen.findByRole("button", { name: /Sending/ }));
    expect(posts()).toHaveLength(1);
  });
  it("a refused code request says to wait, and no code box appears", async () => {
    fetchMock.mockImplementation(() => reply(429, { detail: "throttled" }));
    await open();
    fireEvent.change(screen.getByRole("textbox", { name: "Email" }), { target: { value: "a@b.test" } });
    fireEvent.click(screen.getByRole("button", { name: "Email me a code" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Too many tries. Wait a minute and try again.");
    expect(screen.queryByRole("textbox", { name: "Code from the email" })).toBeNull();
  });
  it("after a send the status names the address and the button offers a new code", async () => {
    fetchMock.mockImplementation(() => reply(202, null));
    await open();
    fireEvent.change(screen.getByRole("textbox", { name: "Email" }), { target: { value: "a@b.test" } });
    fireEvent.click(screen.getByRole("button", { name: "Email me a code" }));
    expect(await screen.findByRole("status")).toHaveTextContent("If a@b.test can receive mail, a code is on its way.");
    expect(screen.getByRole("button", { name: "Send a new code" })).toBeEnabled();
  });
});

describe("the donation form (DonatePage)", () => {
  async function fill(frequency?: string) {
    tenantPublicRequest.mockResolvedValue(donationPage);
    getAccessToken.mockReturnValue("member-token");
    wrap(<DonatePage />, "/donate", "/donate");
    await screen.findByRole("form", { name: "Give to this space" });
    if (frequency) fireEvent.click(screen.getByRole("radio", { name: frequency }));
    fireEvent.change(screen.getByRole("textbox", { name: /Amount/ }), { target: { value: "500" } });
  }
  it("a gift in flight turns the button into Working and sends only once", async () => {
    memberRequest.mockReturnValue(new Promise(() => undefined));
    await fill();
    fireEvent.click(screen.getByRole("button", { name: "Continue to payment" }));
    expect(await screen.findByRole("button", { name: /Working/ })).toBeDisabled();
    expect(memberRequest).toHaveBeenCalledTimes(1);
  });
  it("a refused gift shows the plain sentence and keeps what was typed", async () => {
    const { StructuredApiError } = await vi.importActual<typeof import("../../../lib/api")>("../../../lib/api");
    memberRequest.mockRejectedValue(new StructuredApiError(409, { code: "campaign_closed" }));
    await fill();
    fireEvent.click(screen.getByRole("button", { name: "Continue to payment" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("That campaign isn't taking gifts right now.");
    expect(screen.getByRole("textbox", { name: /Amount/ })).toHaveValue("500");
  });
  it("choosing a repeat period turns the note away and sends a pledge, not a gift", async () => {
    memberRequest.mockResolvedValue(pledge({ manage_token: "" }));
    await fill("Every month");
    expect(screen.queryByRole("textbox", { name: /A note for the space/ })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Make my pledge" }));
    await waitFor(() => expect(memberRequest).toHaveBeenCalledWith("/public/lab/donations/pledges", expect.objectContaining({ method: "POST" })));
    expect(JSON.parse(memberRequest.mock.calls[0][1].body)).toMatchObject({ amount: "500", interval: "monthly" });
  });
});

describe("a guest's own gift link (GuestGiftPage)", () => {
  it("a link that no longer exists says so and offers no action", async () => {
    fetchMock.mockImplementation(() => reply(404, { detail: "no" }));
    wrap(<GuestGiftPage />);
    expect(await screen.findByText("This link isn't valid any more. Check the latest email from the space.")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Pay online" })).toBeNull();
  });
  it("a refused online payment says to pay offline, and the gift stays", async () => {
    fetchMock.mockImplementation((_url: string, init?: RequestInit) => init?.method === "POST" ? reply(409, { code: "feature_disabled" }) : reply(200, gift()));
    wrap(<GuestGiftPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Pay online" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Online payment isn't available right now. Pay offline, or try again later.");
    expect(screen.getByText("Waiting for payment")).toBeVisible();
  });
  it("a paid gift offers no way to pay again", async () => {
    fetchMock.mockImplementation(() => reply(200, gift({ status: "paid", paid_at: "2026-11-02T10:00:00Z" })));
    wrap(<GuestGiftPage />);
    expect(await screen.findByText("Received")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Pay online" })).toBeNull();
  });
});

describe("a guest's own pledge link (GuestPledgePage)", () => {
  it("an active pledge pauses once and then offers Resume", async () => {
    fetchMock.mockImplementation((_url: string, init?: RequestInit) => reply(200, init?.method === "POST" ? pledge({ status: "paused" }) : pledge()));
    wrap(<GuestPledgePage />);
    fireEvent.click(await screen.findByRole("button", { name: "Pause" }));
    expect(await screen.findByRole("button", { name: "Resume" })).toBeVisible();
    expect(posts()).toHaveLength(1);
  });
  it("a cancelled pledge is read-only and says why", async () => {
    fetchMock.mockImplementation(() => reply(200, pledge({ status: "cancelled" })));
    wrap(<GuestPledgePage />);
    expect(await screen.findByText("This pledge is cancelled. Thank you for your support.")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Pause" })).toBeNull();
    expect(screen.queryByRole("form", { name: "Change this pledge" })).toBeNull();
  });
  it("cancelling asks first and says gifts already made stay recorded; Keep pledge sends nothing", async () => {
    fetchMock.mockImplementation(() => reply(200, pledge()));
    wrap(<GuestPledgePage />);
    fireEvent.click(await screen.findByRole("button", { name: "Cancel pledge…" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("Gifts you already made stay recorded.")).toBeVisible();
    fireEvent.click(within(dialog).getByRole("button", { name: "Keep pledge" }));
    expect(posts()).toHaveLength(0);
  });
  it("a refused change shows the plain sentence under the pledge and keeps the typed amount", async () => {
    fetchMock.mockImplementation((_url: string, init?: RequestInit) => init?.method === "POST" ? reply(400, { code: "amount_below_minimum" }) : reply(200, pledge()));
    wrap(<GuestPledgePage />);
    fireEvent.change(await screen.findByRole("spinbutton", { name: "Amount" }), { target: { value: "1" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("That amount is below the smallest gift here.");
    expect(screen.getByRole("spinbutton", { name: "Amount" })).toHaveValue(1);
  });
  it("a link that no longer exists says so", async () => {
    fetchMock.mockImplementation(() => reply(404, { detail: "no" }));
    wrap(<GuestPledgePage />);
    expect(await screen.findByText("This link isn't valid any more. Check the latest email from the space.")).toBeVisible();
  });
});

describe("a member's own gifts and pledges (MemberGifts)", () => {
  const show = () => wrap(<MemberGifts makerspaceId={3} makerspaceSlug="lab" />, "/m", "/m");
  it("a pledge change refreshes the pledges; a cancelled pledge is not listed", async () => {
    memberRequest.mockImplementation(async (path: string, init?: RequestInit) => path.endsWith("/donations") ? [] : init?.method === "POST" ? pledge() : [pledge(), pledge({ id: 6, status: "cancelled" })]);
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Pause" }));
    await waitFor(() => expect(memberRequest.mock.calls.filter(([path]) => path.endsWith("/pledges")).length).toBeGreaterThan(1));
    expect(screen.getAllByRole("button", { name: "Pause" })).toHaveLength(1);
  });
  it("a refused pledge change shows its plain sentence on the card", async () => {
    const { StructuredApiError } = await vi.importActual<typeof import("../../../lib/api")>("../../../lib/api");
    memberRequest.mockImplementation(async (path: string, init?: RequestInit) => {
      if (init?.method === "POST") throw new StructuredApiError(429, {});
      return path.endsWith("/donations") ? [] : [pledge()];
    });
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Pause" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Too many tries. Wait a minute and try again.");
  });
  it("a failed receipt download shows a sentence beside the gift", async () => {
    memberRequest.mockImplementation(async (path: string) => path.endsWith("/donations") ? [gift({ status: "paid", tax_receipt_number: "TR-1" })] : []);
    memberRequestBlob.mockRejectedValue(new Error("Receipt not ready."));
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Tax receipt" }));
    // Decision 2084: a failure the API did not describe reads as our own sentence, not the raw error text.
    expect(await screen.findByRole("alert")).toHaveTextContent("Something went wrong. Try again.");
    expect(screen.queryByText(/Receipt not ready/)).toBeNull();
  });
});
