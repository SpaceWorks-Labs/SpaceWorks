import { act, render, renderHook, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { useShopCart } from "./useShopCart";
import { ShopCartLines } from "./ShopCartLines";
import variantSource from "./ShopVariantPicker.tsx?raw";

const line = { variantId: 6, quantity: 1, label: "Pin", price: "100", productSlug: "pin" };

it("shows the fresh quoted unit price on the basket line", () => {
  render(<ShopCartLines lines={[line]} currency="usd" onQuantity={vi.fn()} onRemove={vi.fn()}
    prices={[{ variant_id: 6, label: "Pin", unit_amount: "80", quantity: "1", discount: "20", net: "80", tax: null, tax_rate_bps: null }]} />);
  expect(screen.getByText("$80.00 each")).toBeVisible();
  expect(screen.queryByText("$100.00 each")).toBeNull();
});

it("caps quantities even when the product has no per-order limit", () => {
  const hook = renderHook(() => useShopCart("fx-o-quantity"));
  act(() => hook.result.current.add({ ...line, max: null }, 5000));
  expect(hook.result.current.lines[0].quantity).toBe(999);
});

it("uses opaque disabled tokens on sold-out variants", () => {
  expect(variantSource).not.toContain("opacity-70");
  expect(variantSource).toContain("bg-surface text-muted");
});
