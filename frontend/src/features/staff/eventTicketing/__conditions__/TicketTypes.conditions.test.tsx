import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../../lib/api/errors";
import { EventTicketsPanel } from "../../EventTicketsPanel";
import { ticketPrice } from "../../eventTicketingApi";
import { EventAddonsEditor } from "../EventAddonsEditor";

// Lane UX-C (decision 1089), journey "ticketing": prices through the shared money formatter in the event's
// currency, the audience in words, a long name that wraps, and the load states. Mocked at `staffRequest`.
const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));

const ticket = (over: object) => ({ id: 5, name: "Standard", amount: "10.00", audience: "public", capacity: 40,
  sales_start_at: null, sales_end_at: null, is_active: true, registration_count: 2, ...over });
const page = (results: unknown[]) => ({ count: results.length, next: null, previous: null, results });
function show(currency?: string, readOnly = false) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><EventTicketsPanel eventId={4} currency={currency} readOnly={readOnly} /></QueryClientProvider>);
}
beforeEach(() => { api.staffRequest.mockReset(); });

describe("ticket type money and words", () => {
  it.each([["eur", "€10.00"], ["jpy", "¥1,500"], ["inr", "₹10.00"]])("shows a %s price as %s, with the audience in words", async (currency, text) => {
    api.staffRequest.mockResolvedValue(page([ticket({ amount: currency === "jpy" ? "1500" : "10.00", audience: "member" })]));
    show(currency);
    expect(await screen.findByText(new RegExp(`${text.replace(/[.$]/g, m => `\\${m}`)} · Active members · 40 places · 2 registered`))).toBeInTheDocument();
  });

  it("calls a zero price Free and an unlimited type Unlimited places", async () => {
    api.staffRequest.mockResolvedValue(page([ticket({ amount: "0.00", capacity: 0 })]));
    show("usd");
    expect(await screen.findByText(/Free · All accounts · Unlimited places · 2 registered/)).toBeInTheDocument();
  });

  it("keeps the bare amount when an older payload gives no currency", () => {
    expect(ticketPrice("10.00")).toBe("10.00");
    expect(ticketPrice("10.00", "usd")).toBe("$10.00");
  });

  it("shows read-only staff the price in words too", async () => {
    api.staffRequest.mockResolvedValue(page([ticket({})]));
    show("usd", true);
    expect(await screen.findByText(/Price \$10\.00/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Add ticket type" })).toBeNull();
  });
});

describe("ticket type load states", () => {
  it("shows the empty line once loaded with no types", async () => {
    api.staffRequest.mockResolvedValue(page([]));
    show("usd");
    expect(await screen.findByText("No ticket types yet.")).toBeInTheDocument();
  });

  it("keeps a very long name inside its card", async () => {
    const name = "A".repeat(160);
    api.staffRequest.mockResolvedValue(page([ticket({ name })]));
    show("usd");
    expect((await screen.findByText(name)).className).toContain("break-words");
  });

  it("explains a refused load", async () => {
    api.staffRequest.mockRejectedValue(new StructuredApiError(403, { detail: "You do not have permission to perform this action." }));
    show("usd");
    expect(await screen.findByRole("alert")).toHaveTextContent(/permission/);
  });
});

describe("add-on money (B-2: the payload's own currency)", () => {
  const addon = (over: object) => ({ id: 1, name: "Lunch", description: "", kind: "food", amount: "500", stock: 0, per_order_limit: 0,
    is_active: true, remaining: null, sold: 3, variants: [], ...over });

  it("prices each add-on in the currency the server sent, falling back to the event's for an older payload", async () => {
    api.staffRequest.mockResolvedValue(page([addon({ currency: "jpy" }), addon({ id: 2, name: "Kit", amount: "12.50", remaining: 4 })]));
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <EventAddonsEditor eventId={4} currency="eur" /></QueryClientProvider>);
    expect(await screen.findByText("¥500 · sold 3")).toBeInTheDocument();
    expect(screen.getByText("€12.50 · sold 3 · 4 left")).toBeInTheDocument();
  });

  it("marks an add-on that is off sale in words", async () => {
    api.staffRequest.mockResolvedValue(page([addon({ currency: "usd", is_active: false })]));
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <EventAddonsEditor eventId={4} /></QueryClientProvider>);
    expect(await screen.findByText("Lunch (not on sale)")).toBeInTheDocument();
  });
});
