/** screens-04 F9: a neighbouring setting refetches the rate card; typed prices stay. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { pricingKeys } from "./pricingApi";
import { PricingDomainCard } from "./PricingDomainCard";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest }));

it("keeps a typed price when the card is refetched in another currency", async () => {
  let currency = "usd";
  staffRequest.mockImplementation(async () => ({ domain: "bookings", label: "Bookings", enabled: true, currency, mode: "paid", stored: true, editable: true,
    via: "space_manager", locked: false, refusal: null, lending: null, lines: [{ component: "slot", label: "Slot", unit: "booking", has_cap: false, has_grace: false,
      has_increment: false, has_minimum: false, discountable: true, staff_set: false, prefill_only: false, read_only: false, amount: "2.00", cap: null }] }));
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><PricingDomainCard makerspaceId={7} domain="bookings" /></QueryClientProvider>);
  fireEvent.change(await screen.findByLabelText("Slot amount (USD)"), { target: { value: "7.50" } });
  currency = "inr";
  await act(async () => { await client.invalidateQueries({ queryKey: pricingKeys.card(7, "bookings") }); });
  expect(await screen.findByLabelText("Slot amount (INR)")).toHaveValue("7.50");
  fireEvent.click(screen.getByRole("button", { name: /Discard/ }));
  expect(screen.getByLabelText("Slot amount (INR)")).toHaveValue("2.00");
});
