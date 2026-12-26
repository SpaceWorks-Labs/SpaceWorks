import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { ShopReports } from "./ShopReports";
import { ShopReturnDialog } from "./ShopReturnDialog";
import { ShopStockDialog } from "./ShopStockDialog";
import { sendOnce } from "../eventProgramme/useOperationId";
import { moveStock } from "./staffShopApi";
import { returnItems, type ShopCurrencyReport, type ShopStaffOrder } from "./staffShopOrdersApi";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));
beforeEach(() => { staffRequest.mockReset().mockResolvedValue({}); });

const breakdown = (currency: string, sales: string): ShopCurrencyReport => ({
  currency, totals: { sales, orders: 1, refunds: "0", net: sales, tax: "0" },
  by_channel: [{ channel: "pos", orders: 1, sales }], by_method: [], by_month: [], top_items: [],
});
const showReports = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <ShopReports makerspaceId={7} />
</QueryClientProvider>);
const headers = () => staffRequest.mock.calls.map(([, options]) => new Headers(options.headers).get("Idempotency-Key"));

it("renders shop totals and channel amounts within their currency sections", async () => {
  staffRequest.mockResolvedValue({ by_currency: [breakdown("inr", "250"), breakdown("usd", "12")] });
  showReports();
  const inr = await screen.findByRole("region", { name: "INR" });
  const usd = screen.getByRole("region", { name: "USD" });
  expect(within(inr).getByRole("table", { name: "By channel" })).toHaveTextContent("₹250.00");
  expect(within(usd).getByRole("table", { name: "By channel" })).toHaveTextContent("$12.00");
  expect(inr).not.toHaveTextContent("$12.00");
  expect(usd).not.toHaveTextContent("₹250.00");
});

it("withholds legacy totals that have no currency breakdown", async () => {
  staffRequest.mockResolvedValue(breakdown("inr", "262"));
  showReports();
  expect(await screen.findByText("Shop totals by currency are unavailable.")).toBeVisible();
  expect(screen.queryByText("₹262.00")).toBeNull();
});

it("reuses the shop return key only for the same submission", () => {
  const order = { id: 5, lines: [{ id: 8, label: "Pen", quantity: 3 }], returns: [] } as unknown as ShopStaffOrder;
  render(<ShopReturnDialog open order={order} pending={false} error={null} onClose={vi.fn()} onSubmit={(rows, reason, key) => {
    void returnItems(order.id, rows, reason, key);
  }} />);
  const quantity = screen.getByRole("spinbutton", { name: "Quantity" });
  fireEvent.change(quantity, { target: { value: "1" } });
  fireEvent.change(screen.getByRole("textbox", { name: "Reason" }), { target: { value: "Wrong item" } });
  const record = screen.getByRole("button", { name: "Record return" });
  fireEvent.click(record);
  fireEvent.click(record);
  fireEvent.change(quantity, { target: { value: "2" } });
  fireEvent.click(record);
  const [first, second, edited] = headers();
  expect(first).toMatch(/^[0-9a-f-]{36}$/);
  expect(second).toBe(first);
  expect(edited).not.toBe(first);
  expect(staffRequest.mock.calls[0][0]).toBe("/admin/shop/orders/5/returns/");
  expect(JSON.parse(String(staffRequest.mock.calls[0][1].body))).toEqual({
    rows: [{ line_id: 8, quantity: 1, disposition: "restock" }], reason: "Wrong item",
  });
});

it.each([
  { mode: "restock", label: "How many arrived", kind: "restock", delta: 8, field: "quantity" },
  // A shelf count now sends the counted number itself, not a delta from the listed stock (EV-F24).
  { mode: "adjust", label: "Counted on the shelf", kind: "count", delta: 8, field: "counted" },
] as const)("uses one key for repeated $mode submissions", ({ mode, label, kind, delta, field }) => {
  const target = { variantId: 5, label: "Pen", onHand: 5 };
  render(<ShopStockDialog target={target} mode={mode} pending={false} error={null} onClose={vi.fn()} onSubmit={move => {
    void sendOnce("shop-stock:5", move, key => moveStock(target.variantId, move, key));
  }} />);
  fireEvent.change(screen.getByRole("spinbutton", { name: label }), { target: { value: "8" } });
  if (mode === "adjust") fireEvent.change(screen.getByRole("textbox", { name: "Reason" }), { target: { value: "Counted" } });
  const record = screen.getByRole("button", { name: "Record" });
  fireEvent.click(record);
  fireEvent.click(record);
  const [first, second] = headers();
  expect(first).toMatch(/^[0-9a-f-]{36}$/);
  expect(second).toBe(first);
  expect(staffRequest.mock.calls[0][0]).toBe("/admin/shop/variants/5/stock/");
  expect(JSON.parse(String(staffRequest.mock.calls[0][1].body))).toMatchObject({ kind, [field]: delta });
});
