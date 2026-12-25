import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { ShopCashUp } from "./ShopCashUp";

const mocks = vi.hoisted(() => ({ staff: vi.fn() }));
vi.mock("../../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../../lib/api")>("../../../lib/api"), staffRequest: mocks.staff }));

it("lets a new drawer be opened while the last count waits for its second check (EV-F21)", async () => {
  const closing = { id: 5, status: "closing", currency: "inr", opening_float: "500.00", opened_by: 1,
    opened_at: "2026-11-04T09:00:00Z", counted_cash: "735.00", expected_cash: "740.00", variance: "-5.00", note: "",
    closed_by: 1, closing_at: "2026-11-04T12:00:00Z", confirmed_by: null, closed_at: null, expected_now: null };
  mocks.staff.mockResolvedValue({ count: 1, next: null, previous: null, results: [closing] });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <ShopCashUp makerspaceId={4} canManage onLeave={vi.fn()} /></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "Open a new drawer meanwhile" }));
  expect(await screen.findByLabelText("Opening float")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "A count is waiting for a second person" }));
  expect(screen.getByRole("button", { name: "Open a new drawer meanwhile" })).toBeVisible();
});
