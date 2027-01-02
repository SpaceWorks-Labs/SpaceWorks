import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { Product } from "../../types/inventory";
import type { TenantBootstrap } from "../../lib/api";
import { ItemRequestForm, useItemRequestDraft } from "./ItemRequestForm";

vi.mock("./PublicRequestPanel", () => ({
  PublicRequestPanel: ({ items, onClear }: { items: { quantity: number }[]; onClear: () => void }) =>
    <><output aria-label="Requested quantity">{items[0]?.quantity ?? 0}</output><button onClick={onClear}>Clear selection</button></>,
}));

it("accepts a blank field, accepts a new number, and offers one after clearing the selection", () => {
  const product = { id: 3, name: "Drill", availability: { mode: "exact_count", count: 20 } } as Product;
  const bootstrap = { makerspace: { id: 1, slug: "lab" }, modules: [], features: [] } as unknown as TenantBootstrap;
  function Example() { return <ItemRequestForm product={product} bootstrap={bootstrap} state={useItemRequestDraft(null)} />; }
  render(<Example />);
  const field = screen.getByRole("spinbutton", { name: "Quantity" });
  fireEvent.change(field, { target: { value: "" } });
  expect(field).toHaveValue(null);
  fireEvent.change(field, { target: { value: "5" } });
  expect(field).toHaveValue(5);
  expect(screen.getByLabelText("Requested quantity")).toHaveTextContent("5");
  fireEvent.click(screen.getByRole("button", { name: "Clear selection" }));
  expect(field).toHaveValue(1);
  expect(screen.getByLabelText("Requested quantity")).toHaveTextContent("0");
});
