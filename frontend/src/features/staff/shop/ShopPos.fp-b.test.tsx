import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { shopAccess } from "./shopAccess";
import { ShopPos } from "./ShopPos";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async importOriginal => ({ ...await importOriginal<object>(), staffRequest }));

it("retries a desk sale with the same key and request after losing the response", async () => {
  const sales: RequestInit[] = [];
  const quote = { currency: "usd", lines: [], subtotal: "4", discount_total: "0", total: "4",
    tax_total: "0", amount_due: "4", tax_inclusive: true, digest: "first-quote" };
  staffRequest.mockImplementation(async (path: string, init: RequestInit) => {
    if (path.includes("/products/")) return { next: null, results: [{ id: 1, name: "Pen",
      variants: [{ id: 11, sku: "PEN-1", price: "4.00", available: 1 }] }] };
    if (path.endsWith("/pos/quote/")) return quote;
    if (path.endsWith("/pos/sale/")) {
      sales.push(init);
      if (sales.length === 1) throw new Error("Response lost");
      return { id: 77, status: "collected" };
    }
    throw new Error(path);
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const access = shopAccess(["sell_shop"], false, { enabled_modules: ["shop"], enabled_features: [] });
  render(<QueryClientProvider client={client}><ShopPos makerspaceId={4} access={access} /></QueryClientProvider>);
  const scan = await screen.findByLabelText("Scan or type an item");
  await waitFor(() => expect(scan).toBeEnabled());
  fireEvent.change(scan, { target: { value: "PEN-1" } });
  fireEvent.keyDown(scan, { key: "Enter" });
  const sell = screen.getByRole("button", { name: "Sell" });
  await waitFor(() => expect(sell).toBeEnabled());
  fireEvent.click(sell);
  expect(await screen.findByText("Response lost")).toBeVisible();
  fireEvent.click(sell);
  expect(await screen.findByText("Sale recorded: order #77.")).toBeVisible();
  expect(sales).toHaveLength(2);
  const key = new Headers(sales[0].headers).get("Idempotency-Key");
  expect(key).toMatch(/^[0-9a-f-]{36}$/);
  expect(new Headers(sales[1].headers).get("Idempotency-Key")).toBe(key);
  expect(sales[1].body).toBe(sales[0].body);
});
