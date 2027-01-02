import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../../lib/api")>("../../../lib/api"),
  memberRequest: mocks.request, staffRequest: mocks.request }));

import { TenantProvider } from "../../../lib/tenant";
import { EventOrderDetail } from "../../staff/eventTicketing/EventOrderDetail";
import { EventOrdersList } from "../../staff/eventTicketing/EventOrdersList";
import { MemberOrderDetail } from "./MemberOrderDetail";

const seat = { id: 12, event_id: 5, ticket_type_id: 1, status: "unclaimed", attendee_email: "asha@example.com",
  registration_id: null, invited_at: null, claimed_at: null, seating_problem: "try_again" };
const order = { id: 44, kind: "tickets", status: "paid", event: 5, series: null, event_title: "Robot night", currency: "inr",
  subtotal: "20.00", discount_total: "0", fee_total: "0", total: "20.00", created_at: "2026-11-01T10:00:00Z",
  paid_at: "2026-11-01T10:05:00Z", checkout_url: "", payment_status: "paid_online", payment_disputed: false, hold_expires_at: null,
  buyer: 3, buyer_name: "Asha", lines: [], seats: [seat] };

function show(screenUnderTest: React.ReactElement, value: object) {
  mocks.request.mockImplementation(async (path: string) => path.includes("/orders/?") ? { count: 1, next: null, previous: null, results: [value] } : value);
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter><TenantProvider>{screenUnderTest}</TenantProvider></MemoryRouter></QueryClientProvider>);
}
const mine = <MemberOrderDetail makerspaceId={7} orderId={44} makerspaceSlug="lab" />;

beforeEach(() => vi.clearAllMocks());

// Decision 2265: a paid place that is still empty was only a line in the server log.
describe("a paid place that is still empty", () => {
  it("tells the buyer that it is paid and what to do", async () => {
    show(mine, order);
    expect(await screen.findByText(/This place is paid, but it could not be confirmed yet/)).toBeInTheDocument();
  });

  it("tells the desk in the list and in the order", async () => {
    show(<><EventOrdersList eventId={5} /><EventOrderDetail orderId={44} onClose={() => {}} /></>, order);
    const dialog = await screen.findByRole("dialog", { name: "Order #44" });
    expect(await within(dialog).findByText(/Paid, but not on the guest list yet/)).toBeInTheDocument();
    expect(await screen.findAllByText(/Paid, but not on the guest list yet/)).toHaveLength(2);
  });

  it("says nothing about a place that simply waits for its person", async () => {
    show(mine, { ...order, seats: [{ ...seat, seating_problem: "" }] });
    expect(await screen.findByText("asha@example.com")).toBeInTheDocument();
    expect(screen.queryByText(/could not be confirmed/)).toBeNull();
  });
});

it("never asks for the money again while a paid order is being confirmed", async () => {
  show(mine, { ...order, status: "pending", seats: [{ ...seat, seating_problem: "" }] });
  expect(await screen.findByText("We have your payment. Your places are being confirmed.")).toBeInTheDocument();
  expect(screen.getByText("Paid, being confirmed")).toBeInTheDocument();
  expect(screen.queryByText("Awaiting payment")).toBeNull();
  expect(screen.queryByRole("link", { name: "See how to pay" })).toBeNull();
});

// screens-05-r2 F8: money without a place is explained, and nobody pays twice.
describe("a payment without a place", () => {
  const gone = "You paid, but the places were gone.";
  it("says the refund is being reviewed", async () => {
    show(mine, { ...order, status: "unfulfilled", refund: { state: "waiting", amount: "20.00" }, seats: [{ ...seat, status: "void", seating_problem: "" }] });
    expect(await screen.findByText(gone)).toBeVisible();
    expect(screen.getByText(/The event team has your refund to review\. You do not need to pay again\./)).toBeVisible();
  });
  it("says it at the one place that could not be given", async () => {
    show(mine, { ...order, seats: [{ ...seat, status: "void", seating_problem: "", refund: { state: "waiting", amount: "20.00" } }, { ...seat, id: 13, status: "claimed", claimed_at: "2026-11-02T10:00:00Z", seating_problem: "" }] });
    expect(await screen.findAllByText(/This place was paid but could not be given/)).toHaveLength(1);
    expect(screen.queryByText(gone)).toBeNull();
  });
  it.each([
    [{ state: "sent", amount: "20.00" }, /^This place was given back\. .*20\.00 is on its way back to you\.$/, /20\.00 is on its way back to you\. You do not need/],
    [{ state: "paid", amount: "20.00" }, /^This place was given back\. .*20\.00 was paid back to you\.$/, /20\.00 was paid back to you\. You do not need/],
    [{ state: "declined", amount: null }, /^This place was given back\. The event team declined the refund for it\.$/, /^The event team declined the refund\./],
    [null, /^This place was given back\. Ask the event team about your money\.$/, /^Ask the event team about your money\./],
  ])("B25-r9 F6: says what happened to the money: %o", async (refund, place, whole) => {
    const ended = { ...seat, status: "void", seating_problem: "" };
    show(mine, { ...order, seats: [{ ...ended, refund }] });
    expect(await screen.findByText(place)).toBeVisible();
    cleanup();
    show(mine, { ...order, status: "unfulfilled", refund, seats: [ended] });
    expect(await screen.findByText(whole)).toBeVisible();
    expect(screen.queryByText(/refund to review/)).toBeNull();
  });
  it("says nothing on a paid order, a cancelled place that was used, or an unpaid one", async () => {
    show(mine, { ...order, seats: [{ ...seat, seating_problem: "" }, { ...seat, id: 13, status: "void", claimed_at: "2026-11-02T10:00:00Z", seating_problem: "" }] });
    expect(await screen.findByText("Cancelled")).toBeVisible();
    expect(screen.queryByText(gone)).toBeNull();
    expect(screen.queryByText(/could not be given/)).toBeNull();
  });
});

// screens-05-r2 F7: the page says how many reminders really went out.
describe("reminding people", () => {
  const waiting = { ...order, seats: [{ ...seat, seating_problem: "" }] };
  const remind = async (sent: number) => {
    show(mine, { ...waiting, reminders_sent: sent });
    fireEvent.click(await screen.findByRole("button", { name: "Remind people to claim" }));
  };
  it("counts them", async () => { await remind(2); expect(await screen.findByText("2 reminders sent.")).toBeVisible(); });
  it("does not claim one that was not sent", async () => {
    await remind(0);
    expect(await screen.findByText("No reminder sent: everyone was reminded in the last 24 hours.")).toBeVisible();
  });
  it("is not offered while no waiting place has an address", async () => {
    show(mine, { ...order, seats: [{ ...seat, attendee_email: "", seating_problem: "" }] });
    expect(await screen.findByText("No one named yet")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Remind people to claim" })).toBeNull();
  });
});
