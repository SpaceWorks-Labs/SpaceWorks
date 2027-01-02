/** line-web-04a-r6 F4: the shop report words a payment method like every other screen, never as its code. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { ShopReports } from "./ShopReports";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async () => ({ ...(await vi.importActual<object>("../../../lib/api")), staffRequest }));

it("shows a bank transfer in words", async () => {
  staffRequest.mockResolvedValue({ by_currency: [{ currency: "inr",
    totals: { orders: 1, sales: "500.00", refunds: "0.00", net: "500.00", tax: "0.00" },
    by_channel: [{ channel: "pos", orders: 1, sales: "500.00" }], by_method: [{ method: "bank_transfer", amount: "500.00" }],
    by_month: [{ month: "2026-12", sales: "500.00", refunds: "0.00" }], top_items: [] }] });
  const { container } = render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <ShopReports makerspaceId={4} /></QueryClientProvider>);
  expect(await screen.findByText("Bank transfer")).toBeVisible();
  expect(container.textContent).not.toContain("bank_transfer");
});
