import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { ShopCartLines } from "./ShopCartLines";

const line = { variantId: 6, quantity: 1, label: "Filament", price: "2", productSlug: "filament" };

it("takes a typed quantity, so 250 units are not 250 presses (EV-F25)", () => {
  const onQuantity = vi.fn();
  render(<ShopCartLines lines={[line]} currency="usd" onQuantity={onQuantity} onRemove={vi.fn()} />);
  const box = screen.getByRole("textbox", { name: "1 of Filament" });
  fireEvent.change(box, { target: { value: "250" } });
  expect(onQuantity).toHaveBeenLastCalledWith(6, 250);
  fireEvent.change(box, { target: { value: "" } });
  expect(onQuantity).toHaveBeenCalledTimes(1);
  fireEvent.blur(box);
  expect(box).toHaveValue("1");
});
