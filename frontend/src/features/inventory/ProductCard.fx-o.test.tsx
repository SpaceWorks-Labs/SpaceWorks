import { QueryClient } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { invalidatePublicInventory } from "../staff/queryInvalidation";
import type { Product } from "../../types/inventory";
import { ProductCard } from "./ProductCard";
import cardSource from "./BorrowRequestCard.tsx?raw";
import catalogueSource from "./PublicInventoryPage.tsx?raw";

it("retains item details without cart controls when borrowing is disabled", () => {
  render(<ProductCard product={{ id: 7, name: "Drill", availability: null } as Product}
    quantity={2} requestable={false} onIncrement={vi.fn()} onDecrement={vi.fn()} onOpenDetails={vi.fn()} />);
  expect(screen.queryByRole("button", { name: "Add Drill" })).toBeNull();
  expect(screen.getByRole("button", { name: "Open details for Drill" })).toBeVisible();
});

it("invalidates activity and borrowing history after an inventory handover", () => {
  const client = new QueryClient();
  const keys = [["member", "lab", "activity"], ["member", "borrowing-history", "7:8"]];
  for (const key of keys) client.setQueryData(key, []);
  invalidatePublicInventory(client, "lab");
  expect(keys.every(key => client.getQueryState(key)?.isInvalidated)).toBe(true);
});

it("uses the neutral search token and an opaque error border", () => {
  expect(cardSource).toContain("border-danger-line");
  expect(cardSource).not.toContain("border-danger/");
  expect(catalogueSource.match(/<SearchField[^>]+>/)?.[0]).not.toMatch(/bg-success|text-on-success/);
});
