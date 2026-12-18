import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { DirectLoanItemLines } from "./DirectLoanIssueFields";
import type { ProductOption } from "./DirectLoansTypes";

function mount(trackingMode: string) {
  const product: ProductOption = {
    id: 3, name: "Bench meter", storage_location: "", available_quantity: 2,
    tracking_mode: trackingMode, is_public: true, public_self_checkout_enabled: false, is_archived: false,
  };
  render(<QueryClientProvider client={new QueryClient()}>
    <DirectLoanItemLines makerspaceId={7} lineRows={[{ key: 1, productId: "3", quantity: "1" }]}
      productById={new Map([[3, product]])} onAdd={vi.fn()} onUpdate={vi.fn()} onPick={vi.fn()} onRemove={vi.fn()} />
  </QueryClientProvider>);
}

it("shows the scan hint and disables quantity for a unit-tracked product", () => {
  mount("individual");
  expect(screen.getByText(/scan unit QR/)).toBeVisible();
  expect(screen.getByRole("spinbutton", { name: "Quantity" })).toBeDisabled();
});

it("allows quantity entry and omits the scan hint for a counted product", () => {
  mount("quantity");
  expect(screen.queryByText(/scan unit QR/)).toBeNull();
  expect(screen.getByRole("spinbutton", { name: "Quantity" })).toBeEnabled();
});
