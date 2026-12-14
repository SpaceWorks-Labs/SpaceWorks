import { useState } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { StructuredApiError } from "../../lib/api/errors";
import { ShopCheckout } from "./ShopCheckout";
import type { ShopSummary } from "./shopApi";

const { quote } = vi.hoisted(() => ({ quote: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), tenantMemberRequest: quote }));

it("names withdrawn basket lines and removes them before asking the server for a fresh quote", async () => {
  quote.mockRejectedValueOnce(new StructuredApiError(409, { code: "item_unavailable", variant_ids: [7] }))
    .mockResolvedValue({ lines: [], subtotal: "5", total: "5", amount_due: "5", currency: "usd", discount_total: "0", tax_total: "0" });
  const shop: ShopSummary = { name: "Lab", currency: "usd", pay_online: false, guest_checkout: true,
    member_prices: false, pickup_events: [], pickup_note: "", policy_text: "", returns_days: 0, hold_minutes: null };
  function Basket() {
    const [lines, setLines] = useState([
      { label: "Withdrawn pen", variantId: 7, quantity: 1, price: "4", productSlug: "pen" },
      { label: "Sticker", variantId: 8, quantity: 1, price: "5", productSlug: "sticker" },
    ]);
    return <ShopCheckout slug="lab" shop={shop} lines={lines} session="authenticated" onSession={vi.fn()}
      onPlaced={vi.fn()} path={() => "/shop"} onRemoveUnavailable={ids => setLines(lines.filter(line => !ids.includes(line.variantId)))} />;
  }
  render(<QueryClientProvider client={new QueryClient()}><MemoryRouter><Basket /></MemoryRouter></QueryClientProvider>);
  expect(await screen.findByText("Withdrawn pen · No longer on sale")).toBeVisible();
  expect(screen.getByRole("button", { name: "Place order" })).toBeDisabled();
  fireEvent.click(screen.getByRole("button", { name: "Remove unavailable items" }));
  await waitFor(() => expect(quote).toHaveBeenCalledTimes(2));
  expect(JSON.parse(quote.mock.calls[1][2].body)).toEqual({ lines: [{ variant_id: 8, quantity: 1 }] });
  expect(screen.queryByText(/Withdrawn pen/)).toBeNull();
});
