import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { EventPromosPanel } from "./EventPromosPanel";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async importOriginal => ({ ...await importOriginal<object>(), staffRequest }));

function show(currency: string) {
  const writes: unknown[] = [];
  const page = (results: unknown[]) => ({ count: results.length, next: null, previous: null, results });
  staffRequest.mockImplementation(async (path: string, init?: RequestInit) => {
    if (path === "/admin/events/4/") return { currency, registration_audience: "accounts", registration_requires_approval: false,
      ticketing_features: ["events.orders", "events.ticket_types", "events.promo_codes"] };
    if (path.includes("/ticket-types/")) return page([{ id: 8, name: "Hidden workshop", is_hidden: true }]);
    if (init?.method === "POST") {
      writes.push(JSON.parse(String(init.body)));
      return { code: "ONE-TIME" };
    }
    return page([]);
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><EventPromosPanel eventId={4} /></QueryClientProvider>);
  return writes;
}

it("creates an access code for the selected hidden ticket type", async () => {
  const writes = show("usd");
  fireEvent.change(await screen.findByLabelText("Code type"), { target: { value: "access" } });
  await screen.findByRole("option", { name: "Hidden workshop" });
  fireEvent.change(screen.getByLabelText("Ticket type"), { target: { value: "8" } });
  expect(screen.queryByLabelText("Amount discount")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Create promo code" }));
  expect(await screen.findByText("ONE-TIME")).toBeVisible();
  expect(writes).toEqual([{ kind: "access", ticket_type_id: 8, max_uses: 1, expires_at: null }]);
});

it("creates a per-order fixed discount with the KWD step", async () => {
  const writes = show("kwd");
  fireEvent.change(await screen.findByLabelText("Apply discount per"), { target: { value: "order" } });
  fireEvent.change(screen.getByLabelText("Discount type"), { target: { value: "amount" } });
  const amount = screen.getByLabelText("Amount discount");
  expect(amount).toHaveAttribute("min", "0.001");
  expect(amount).toHaveAttribute("step", "0.001");
  fireEvent.change(amount, { target: { value: "1.251" } });
  fireEvent.click(screen.getByRole("button", { name: "Create promo code" }));
  expect(await screen.findByText("ONE-TIME")).toBeVisible();
  expect(writes).toEqual([{ amount_off: "1.251", applies_per: "order", max_uses: 1, expires_at: null }]);
});
