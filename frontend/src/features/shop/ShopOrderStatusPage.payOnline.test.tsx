import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../lib/api/errors";
import { ShopOrderStatusPage } from "./ShopOrderStatusPage";

// DEFECTS-UXA B1 / UX-A P1 M2: a guest who cancelled the hosted checkout can pay online again from the order link.
const mocks = vi.hoisted(() => ({ status: vi.fn(), shop: vi.fn(), restart: vi.fn() }));
vi.mock("./shopApi", async (original) => ({ ...(await original<typeof import("./shopApi")>()),
  fetchOrderStatus: mocks.status, fetchShop: mocks.shop, restartGuestCheckout: mocks.restart }));
vi.mock("./useShopSpace", () => ({
  useShopSpace: () => ({ slug: "lab", name: "Lab", bootstrap: undefined, brandStyle: {}, path: (part = "") => `/m/lab${part ? `/${part}` : ""}`,
    chrome: { makerspace: { slug: "lab", name: "Lab" }, nav: [], footer: { links: [] } } }),
}));

const order = { id: 19, status: "awaiting_payment", channel: "online", pickup_code: "TEST42", pickup_at: "space", pickup_event_title: "",
  pickup_requires_staff_confirmation: false, space_name: "Demo space", currency: "inr", subtotal: "80.00", discount_total: "0.00",
  total: "80.00", tax_total: "0.00", amount_due: "80.00", created_at: "2026-11-07T01:00:00Z", expires_at: null, paid_at: null,
  ready_at: null, collected_at: null, closed_at: null, returns: [],
  lines: [{ id: 7, variant_id: 4, label: "Demo shirt", quantity: 2, unit_amount: "40.00", discount_amount: "0.00", line_total: "80.00",
    hsn_code: "", tax_rate_bps: null, tax_amount: "0.00" }] };
const shop = (payOnline: boolean) => ({ name: "Lab shop", currency: "inr", pay_online: payOnline, guest_checkout: true, member_prices: false,
  policy_text: "", pickup_note: "", returns_days: 0, hold_minutes: null, pickup_events: [] });

const assign = vi.fn();
const realLocation = window.location;
function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/m/lab/shop/order/tok-1"]}>
    <Routes><Route path="/m/:slug/shop/order/:token" element={<ShopOrderStatusPage />} /></Routes></MemoryRouter></QueryClientProvider>);
}

beforeEach(() => {
  Object.values(mocks).forEach(mock => mock.mockReset());
  assign.mockReset();
  Object.defineProperty(window, "location", { value: { ...realLocation, assign }, writable: true });
});
afterEach(() => { Object.defineProperty(window, "location", { value: realLocation, writable: true }); });

describe("guest order link: pay online again (B1)", () => {
  it("restarts the checkout from the link's token and stays busy while the browser leaves", async () => {
    mocks.status.mockResolvedValue(order);
    mocks.shop.mockResolvedValue(shop(true));
    mocks.restart.mockResolvedValue({ checkout_url: "https://pay.example/s/1" });
    show();
    const pay = await screen.findByRole("button", { name: "Pay online" });
    expect(screen.getByText("Still to pay")).toBeInTheDocument();
    fireEvent.click(pay);
    await waitFor(() => expect(assign).toHaveBeenCalledWith("https://pay.example/s/1"));
    expect(mocks.restart).toHaveBeenCalledWith("lab", "tok-1");
    const busy = screen.getByRole("button", { name: "Opening payment…" });
    expect(busy).toBeDisabled();
    fireEvent.click(busy);
    expect(mocks.restart).toHaveBeenCalledTimes(1);
  });

  it("offers no online payment when the shop takes none, and says the balance is paid at the desk", async () => {
    mocks.status.mockResolvedValue(order);
    mocks.shop.mockResolvedValue(shop(false));
    show();
    expect(await screen.findByText("To pay at the desk")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Pay online" })).not.toBeInTheDocument();
  });

  it("offers nothing to pay on an order that is already paid", async () => {
    mocks.status.mockResolvedValue({ ...order, status: "paid", amount_due: "0.00" });
    mocks.shop.mockResolvedValue(shop(true));
    show();
    expect(await screen.findByText("Demo shirt")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Pay online" })).not.toBeInTheDocument();
  });

  it("explains a refused restart, drops the button and re-reads the order (409 order_not_payable)", async () => {
    mocks.status.mockResolvedValue(order);
    mocks.shop.mockResolvedValue(shop(true));
    mocks.restart.mockRejectedValue(new StructuredApiError(409, { code: "order_not_payable", detail: "This order can no longer be paid online." }));
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Pay online" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("This order can no longer be paid online. You can still pay at the desk when you collect it.");
    expect(screen.queryByRole("button", { name: "Pay online" })).not.toBeInTheDocument();
    await waitFor(() => expect(mocks.status).toHaveBeenCalledTimes(2));
    expect(assign).not.toHaveBeenCalled();
  });

  it("keeps Pay online for a retry when the provider is down (503 checkout_unavailable)", async () => {
    mocks.status.mockResolvedValue(order);
    mocks.shop.mockResolvedValue(shop(true));
    mocks.restart.mockRejectedValueOnce(new StructuredApiError(503, { code: "checkout_unavailable", detail: "x" }))
      .mockResolvedValueOnce({ checkout_url: "https://pay.example/s/2" });
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Pay online" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Online payment is unavailable right now. Try again in a few minutes.");
    fireEvent.click(screen.getByRole("button", { name: "Pay online" }));
    await waitFor(() => expect(assign).toHaveBeenCalledWith("https://pay.example/s/2"));
  });
});
