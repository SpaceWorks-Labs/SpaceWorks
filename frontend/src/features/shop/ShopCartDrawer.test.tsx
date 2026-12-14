import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ShopCartDrawer } from "./ShopCartDrawer";
import { quoteCart, type ShopQuote, type ShopSummary } from "./shopApi";
import type { CartLine } from "./useShopCart";

// MOD-3B frontend states for the basket sheet: closed, empty, editing lines, keyboard close, checkout hand-off.
const checkout = vi.hoisted(() => vi.fn());
vi.mock("./ShopCheckout", () => ({
  ShopCheckout: (props: { lines: CartLine[]; session: string; onPlaced: () => void }) => {
    checkout(props);
    return <button type="button" onClick={props.onPlaced}>place-order ({props.lines.length} lines, {props.session})</button>;
  },
}));
vi.mock("./shopApi", async original => ({ ...await original<typeof import("./shopApi")>(), quoteCart: vi.fn() }));
vi.mock("./useShopSpace", () => ({ useMemberSession: () => ["anonymous", vi.fn()] }));

const shop = { name: "Lab", currency: "inr" } as unknown as ShopSummary;
const pen: CartLine = { variantId: 11, quantity: 2, label: "Pen", price: "60.00", productSlug: "pen", max: 3 };
const quote: ShopQuote = {
  currency: "inr", subtotal: "100.00", discount_total: "0.00", total: "100.00", tax_total: "0.00",
  amount_due: "100.00", tax_inclusive: false, discount_name: "", digest: "basket-quote",
  lines: [{ variant_id: 11, label: "Pen", quantity: "2", unit_amount: "50.00", discount: "0.00",
    net: "100.00", tax_rate_bps: null, tax: null }],
};
const cart = (lines: CartLine[] = [pen]) => ({
  lines, count: lines.length, add: vi.fn(), setQuantity: vi.fn(), remove: vi.fn(), removeMany: vi.fn(), clear: vi.fn(),
});

function show(open: boolean, theCart = cart(), onClose = vi.fn()) {
  render(<QueryClientProvider client={new QueryClient()}><ShopCartDrawer open={open} onClose={onClose} slug="lab" shop={shop} cart={theCart} path={(part = "") => `/m/lab/${part}`} /></QueryClientProvider>);
  return { theCart, onClose };
}

beforeEach(() => {
  checkout.mockClear();
  vi.mocked(quoteCart).mockReset().mockResolvedValue(quote);
});

describe("ShopCartDrawer", () => {
  it("closed: renders nothing and does not mount checkout", () => {
    show(false);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(checkout).not.toHaveBeenCalled();
  });

  it("empty basket: says so while checkout still receives zero lines", () => {
    show(true, cart([]));
    expect(screen.getByRole("dialog", { name: "Your basket" })).toBeInTheDocument();
    expect(screen.getByText("Your basket is empty.")).toBeInTheDocument();
    expect(checkout).toHaveBeenLastCalledWith(expect.objectContaining({ lines: [], session: "anonymous" }));
  });

  it("lists lines with the quoted unit price and edits them through the cart: fewer, more, remove", async () => {
    const { theCart } = show(true);
    expect(screen.getByText("Pen")).toBeInTheDocument();
    expect(await screen.findByText("₹50.00 each")).toBeVisible();
    expect(quoteCart).toHaveBeenCalledExactlyOnceWith("lab", [{ variant_id: 11, quantity: 2 }], false);
    fireEvent.click(screen.getByRole("button", { name: "One fewer Pen" }));
    expect(theCart.setQuantity).toHaveBeenCalledWith(11, 1);
    fireEvent.click(screen.getByRole("button", { name: "One more Pen" }));
    expect(theCart.setQuantity).toHaveBeenCalledWith(11, 3);
    fireEvent.click(screen.getByRole("button", { name: "Remove Pen" }));
    expect(theCart.remove).toHaveBeenCalledWith(11);
  });

  it("a line at its per-order maximum cannot be raised, and says why", () => {
    show(true, cart([{ ...pen, quantity: 3 }]));
    const more = screen.getByRole("button", { name: "One more Pen" });
    expect(more).toBeDisabled();
    expect(more).toHaveAttribute("title", "At most 3 per order");
  });

  it("keyboard: Escape and the close button both call onClose", () => {
    const { onClose } = show(true);
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole("button", { name: "Close dialog" }));
    expect(onClose).toHaveBeenCalledTimes(2);
  });

  it("an order placed in checkout clears the basket", () => {
    const { theCart } = show(true);
    fireEvent.click(screen.getByRole("button", { name: /place-order/ }));
    expect(theCart.clear).toHaveBeenCalledTimes(1);
  });
});
