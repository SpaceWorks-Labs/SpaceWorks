import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../../lib/api/errors";
import { TenantProvider } from "../../../../lib/tenant";
import { TicketClaimPage } from "../TicketClaimPage";
import { TicketManageActions } from "../TicketManageActions";

// UIEB-EP: the member's ticket edits (transfer, change type, claim). Mocked at the member and tenant request helpers.
const mocks = vi.hoisted(() => ({ member: vi.fn(), tenant: vi.fn() }));
vi.mock("../../../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../../../lib/api")>("../../../../lib/api"),
  memberRequest: mocks.member, tenantPublicRequest: mocks.tenant, getAccessToken: () => "session" }));
vi.mock("../../../members/MemberAuthPanel", () => ({ MemberAuthPanel: () => <p>Sign in to claim</p> }));

const type = (id: number, name: string, over: object = {}) => ({ id, name, amount: "30.00", audience: "public", pricing_mode: "fixed",
  min_amount: "0", seats_per_ticket: 1, min_quantity: 1, per_order_limit: 4, spots_left: 5, sold_out: false, next_tier: null, ...over });
const shop = { event_id: 5, orders_enabled: true, currency: "inr", addons: [], booking_fee_fixed: "0", booking_fee_bps: 0,
  max_tickets_per_order: 4, promo_codes_enabled: false, policy: { text: "", overridden: false, terms: null },
  ticket_types: [type(1, "General"), type(3, "Supporter")] };
const future = new Date(Date.now() + 7 * 86400000).toISOString();
const past = new Date(Date.now() - 86400000).toISOString();

function manage(props: Partial<Parameters<typeof TicketManageActions>[0]> = {}) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/m/lab/member/events/31/ticket"]}><TenantProvider>
    <TicketManageActions makerspaceId={7} makerspaceSlug="lab" registrationId={31} status="registered" transfer="allowed"
      event={{ public_token: "tok", starts_at: future }} currentTicketTypeId={1} {...props} />
  </TenantProvider></MemoryRouter></QueryClientProvider>);
  return invalidate;
}
beforeEach(() => {
  mocks.member.mockReset();
  mocks.tenant.mockReset();
  mocks.tenant.mockResolvedValue(shop);
  setChange(() => ({}));
});

function setChange(write: () => unknown) {
  mocks.member.mockImplementation(async (path: string, init?: RequestInit) => {
    if (!path.endsWith("/change-type/")) return write();
    const body = JSON.parse(String(init?.body));
    return body.preview ? (body.ticket_type_id ? { status: "quoted", digest: "quote", difference: "0", currency: "INR" }
      : { status: "available" }) : write();
  });
}

async function confirmChange() {
  const select = await screen.findByLabelText("New ticket type");
  fireEvent.change(select, { target: { value: "3" } });
  const button = screen.getByRole("button", { name: "Change my ticket" });
  await waitFor(() => { expect(button).toBeEnabled(); expect(button).not.toHaveAttribute("aria-disabled"); });
  fireEvent.click(button);
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Confirm ticket change" }));
  return select;
}

describe("manage my ticket by registration state", () => {
  it("a registered place at an upcoming event offers transfer and change", async () => {
    manage({ status: "registered" });
    expect(screen.getByText("Transfer this ticket")).toBeVisible();
    expect(await screen.findByText("Change ticket type")).toBeVisible();
  });
  it("an attended place at an upcoming event offers transfer and change", async () => {
    manage({ status: "attended" });
    expect(screen.getByText("Transfer this ticket")).toBeVisible();
    expect(await screen.findByText("Change ticket type")).toBeVisible();
  });
  it("a cancelled place offers neither", () => {
    manage({ status: "cancelled" });
    expect(screen.queryByText("Transfer this ticket")).toBeNull();
    expect(screen.queryByText("Change ticket type")).toBeNull();
  });
  it("a waitlisted place offers neither", () => {
    manage({ status: "waitlisted" });
    expect(screen.queryByText("Transfer this ticket")).toBeNull();
    expect(screen.queryByText("Change ticket type")).toBeNull();
  });
  it("an event that has started offers neither: the place cannot move", () => {
    manage({ event: { public_token: "tok", starts_at: past } });
    expect(screen.queryByText("Transfer this ticket")).toBeNull();
  });
  it("hides the change card when nothing else is on sale, and keeps transfer", async () => {
    mocks.tenant.mockResolvedValue({ ...shop, ticket_types: [type(1, "General")] });
    manage();
    await waitFor(() => expect(mocks.tenant).toHaveBeenCalled());
    expect(screen.getByText("Transfer this ticket")).toBeVisible();
    expect(screen.queryByText("Change ticket type")).toBeNull();
  });
});

describe("ticket edits: refusals, double submit and refresh", () => {
  it("a refused type change shows the server's sentence and keeps the chosen type", async () => {
    setChange(() => Promise.reject(new StructuredApiError(409, { detail: "That ticket type sold out while you decided.", code: "sold_out" })));
    manage();
    const select = await confirmChange();
    expect(await screen.findByText("That ticket type sold out while you decided.")).toBeVisible();
    expect((select as HTMLSelectElement).value).toBe("3");
  });
  it("sends the change once while it is in flight and reloads the ticket afterwards", async () => {
    let finish: (value: unknown) => void = () => undefined;
    setChange(() => new Promise(resolve => { finish = resolve; }));
    const invalidate = manage();
    await confirmChange();
    await waitFor(() => expect(screen.getByRole("button", { name: /Changing/ })).toBeDisabled());
    fireEvent.click(screen.getByRole("button", { name: /Changing/ }));
    expect(mocks.member.mock.calls.filter(([, init]) => !JSON.parse(init.body).preview)).toHaveLength(1);
    finish({ status: "changed", registration_id: 31, order: null, checkout_url: "" });
    await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: ["event-ticket"] }));
  });
  it("a change that still needs payment does not reload the ticket: the type is not changed yet", async () => {
    setChange(() => ({ status: "payment_required", registration_id: 31, order: { id: 44 }, checkout_url: "https://pay.example.com/c/1" }));
    const invalidate = manage();
    await confirmChange();
    expect(await screen.findByText("Pay the difference to finish the change.")).toBeVisible();
    expect(invalidate).not.toHaveBeenCalledWith({ queryKey: ["event-ticket"] });
  });
  it("sends the transfer once while it is in flight", async () => {
    let finish: (value: unknown) => void = () => undefined;
    setChange(() => new Promise(resolve => { finish = resolve; }));
    manage();
    fireEvent.change(screen.getByLabelText("Their email address"), { target: { value: "friend@example.com" } });
    fireEvent.click(screen.getByRole("button", { name: "Send the transfer offer" }));
    await waitFor(() => expect(screen.getByRole("button", { name: /Sending/ })).toBeDisabled());
    expect(mocks.member.mock.calls.filter(([path]) => String(path).endsWith("/transfer/"))).toHaveLength(1);
    finish({ id: 1, status: "offered", expires_at: "2026-12-01T10:00:00Z" });
  });
});

function claim(kind: "claim" | "transfer") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/m/lab/member/ticket-claims/tok"]}><TenantProvider><Routes>
    <Route path="/m/:slug/member/ticket-claims/:token" element={<TicketClaimPage kind={kind} />} />
  </Routes></TenantProvider></MemoryRouter></QueryClientProvider>);
}
const preview = { event_id: 5, makerspace_id: 7, event_title: "Robot night", starts_at: "2026-12-01T18:00:00Z", ticket_type: "General", from_name: "Asha", email_matches: true };

describe("claim or accept a ticket link", () => {
  const refuse = async (code: string, sentence: string) => {
    mocks.member.mockImplementation((_path: string, init?: RequestInit) => init?.method === "POST"
      ? Promise.reject(new StructuredApiError(409, { detail: "raw server text", code })) : Promise.resolve(preview));
    claim("claim");
    fireEvent.click(await screen.findByRole("button", { name: "Claim my place" }));
    expect(await screen.findByText(sentence)).toBeVisible();
    expect(screen.queryByText("raw server text")).toBeNull();
  };
  it("a claim_invalid refusal reads as plain copy", () => refuse("claim_invalid", "This link is not valid any more. Ask the sender for a new one."));
  it("a claim_email_mismatch refusal reads as plain copy", () => refuse("claim_email_mismatch", "Sign in with the verified email address this ticket was sent to."));
  it("a already_registered refusal reads as plain copy", () => refuse("already_registered", "You already have a place at this event."));
  it("a mismatched signed-in address cannot accept, and says which address to use", async () => {
    mocks.member.mockResolvedValue({ ...preview, email_matches: false });
    claim("transfer");
    expect(await screen.findByText("You are signed in with a different email address than the one this ticket was sent to.")).toBeVisible();
    expect(screen.getByRole("button", { name: "Accept the ticket" })).toHaveAttribute("aria-disabled", "true");
  });
  it("accepts once while the request is in flight", async () => {
    let finish: (value: unknown) => void = () => undefined;
    mocks.member.mockImplementation((_path: string, init?: RequestInit) => init?.method === "POST"
      ? new Promise(resolve => { finish = resolve; }) : Promise.resolve(preview));
    claim("claim");
    fireEvent.click(await screen.findByRole("button", { name: "Claim my place" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Working…" })).toBeDisabled());
    expect(mocks.member.mock.calls.filter(call => call[1]?.method === "POST")).toHaveLength(1);
    finish({ registration_id: 31, event_id: 5, status: "registered" });
  });
});
