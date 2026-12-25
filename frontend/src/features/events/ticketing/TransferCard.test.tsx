import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../lib/api";
import { hasUnsavedWork } from "../../../lib/unsavedWork";
import { TransferCard } from "./TransferCard";
import type { OpenTransferOffer } from "./ticketingMemberApi";

const mocks = vi.hoisted(() => ({ member: vi.fn() }));
vi.mock("../../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../../lib/api")>("../../../lib/api"), memberRequest: mocks.member }));

const PATH = "/member/makerspaces/7/event-registrations/31/transfer/";
const ENDS = "2026-12-01T18:30:00Z";
type Ticket = { registration_id: number; transfer_offer: OpenTransferOffer | null };

/** The server side of one ticket: what the ticket answer says is what the card may show. */
function serve(start: OpenTransferOffer | null) {
  const server = { offer: start, refuse: null as Error | null };
  mocks.member.mockImplementation(async (path: string, init?: RequestInit) => {
    if (path !== PATH) return { registration_id: 31, transfer_offer: server.offer } satisfies Ticket;
    if (server.refuse) throw server.refuse;
    if (init?.method === "DELETE") { server.offer = null; return null; }
    server.offer = { to_email: JSON.parse(String(init?.body)).email, expires_at: ENDS };
    return { id: 9, status: "pending", expires_at: ENDS };
  });
  return server;
}

function Page({ canOffer }: { canOffer: boolean }) {
  const ticket = useQuery({ queryKey: ["event-ticket", 7, 1, "31"], queryFn: () => mocks.member("/ticket/") as Promise<Ticket> });
  return ticket.data ? <TransferCard makerspaceId={7} registrationId={31} timeZone="Asia/Kolkata" offer={ticket.data.transfer_offer} canOffer={canOffer} /> : null;
}
const show = (canOffer = true) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
  <Page canOffer={canOffer} /></QueryClientProvider>);
const writes = (method: string) => mocks.member.mock.calls.filter(([path, init]) => path === PATH && init?.method === method);

beforeEach(() => { vi.clearAllMocks(); });

describe("a ticket offer that waits for an answer (screens-05-r2 F3)", () => {
  it("says on a fresh page whom it was offered to and until when, and cancels it", async () => {
    serve({ to_email: "friend@example.com", expires_at: ENDS });
    show();
    expect(await screen.findByText(/Offered to friend@example\.com\. The offer ends on Dec 2, 2026, 12:00\sAM GMT\+5:30/)).toBeVisible();
    expect(screen.queryByLabelText("Their email address")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Cancel the offer" }));
    expect(await screen.findByText(/The offer is cancelled\. The ticket stays yours/)).toBeVisible();
    expect(writes("DELETE")).toHaveLength(1);
    expect(screen.queryByText(/Offered to/)).toBeNull();
    expect(screen.getByRole("heading", { name: "Transfer this ticket" })).toHaveFocus();
    expect(screen.getByLabelText("Their email address")).toBeEnabled(); // it can be offered again
  });

  it("sends the offer to a different address, which replaces the first", async () => {
    serve({ to_email: "wrong@example.com", expires_at: ENDS });
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Send to a different address" }));
    expect(screen.getByText("When you send this offer, the earlier one stops working.")).toBeVisible();
    fireEvent.change(screen.getByLabelText("Their email address"), { target: { value: "right@example.com" } });
    fireEvent.click(screen.getByRole("button", { name: "Send the transfer offer" }));
    expect(await screen.findByText(/Offered to right@example\.com/)).toBeVisible();
    expect(writes("POST")).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: "Send to a different address" }));
    expect(screen.getByLabelText("Their email address")).toBeEnabled();
  });

  it("still cancels after the transfer deadline, but offers nothing new", async () => {
    serve({ to_email: "friend@example.com", expires_at: ENDS });
    show(false);
    expect(await screen.findByRole("button", { name: "Cancel the offer" })).toBeEnabled();
    expect(screen.queryByRole("button", { name: "Send to a different address" })).toBeNull();
    expect(screen.queryByLabelText("Their email address")).toBeNull();
  });

  it("keeps the offer on screen when the cancel fails, and explains a ticket that was accepted meanwhile", async () => {
    const server = serve({ to_email: "friend@example.com", expires_at: ENDS });
    show();
    server.refuse = new StructuredApiError(503, { detail: "Busy, try later." });
    fireEvent.click(await screen.findByRole("button", { name: "Cancel the offer" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Busy, try later.");
    expect(screen.getByText(/Offered to friend/)).toBeVisible();
    server.refuse = new StructuredApiError(404, { detail: "Not found.", code: "not_found" });
    fireEvent.click(screen.getByRole("button", { name: "Cancel the offer" }));
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("This ticket is not yours any more."));
  });
});

it("a typed address counts as unsaved until it is sent (leave-guard, decision 2270)", async () => {
  serve(null);
  show();
  const field = await screen.findByLabelText("Their email address");
  expect(hasUnsavedWork()).toBe(false);
  fireEvent.change(field, { target: { value: "friend@example.com" } });
  expect(hasUnsavedWork()).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Send the transfer offer" }));
  expect(await screen.findByText(/Offered to friend@example\.com/)).toBeVisible();
  expect(hasUnsavedWork()).toBe(false);
});

it("offers a new transfer when the offer it sent ended somewhere else (screens-05-r3 F4)", async () => {
  serve(null);
  const client = new QueryClient();
  const card = (offer: OpenTransferOffer | null) => <QueryClientProvider client={client}>
    <TransferCard makerspaceId={7} registrationId={31} timeZone="Asia/Kolkata" offer={offer} canOffer /></QueryClientProvider>;
  const view = render(card(null));
  const send = async (address: string) => {
    fireEvent.change(screen.getByLabelText("Their email address"), { target: { value: address } });
    fireEvent.click(screen.getByRole("button", { name: "Send the transfer offer" }));
    expect(await screen.findByText(/Offer sent\./)).toBeVisible();
  };
  await send("friend@example.com");
  view.rerender(card({ to_email: "friend@example.com", expires_at: ENDS }));
  view.rerender(card(null));
  expect(screen.queryByText(/Offer sent\./)).toBeNull();
  expect(screen.getByLabelText("Their email address")).toBeEnabled();
  await send("friend@example.com");
  const keys = writes("POST").map(([, init]) => new Headers(init.headers).get("Idempotency-Key"));
  expect(keys).toHaveLength(2);
  expect(new Set(keys).size).toBe(2); // the same address again is a new offer, not the answer to the ended one
});
