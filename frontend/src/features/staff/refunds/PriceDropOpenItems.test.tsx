// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

import { staffRequest } from "../../../lib/api";
import { PriceDropOpenItems } from "./PriceDropOpenItems";

vi.mock("../../../lib/api", () => ({ staffRequest: vi.fn() }));
afterEach(cleanup);

const item = { registration_id: 9, payment_id: 4, label: "Soldering class", amount: "25.00", currency: "usd",
  since: "2026-12-20T10:00:00Z", given_back: null, charged: "300.00" };

it("lists money no refund case could carry and settles it after a confirmation", async () => {
  vi.mocked(staffRequest).mockImplementation(async (_path, init) => (init ? undefined : [item]) as never);
  render(<QueryClientProvider client={new QueryClient()}><PriceDropOpenItems makerspaceId={7} canSettle /></QueryClientProvider>);
  expect(await screen.findByText(/Registration #9 · Soldering class/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Mark settled" }));
  fireEvent.click(screen.getAllByRole("button", { name: "Mark settled" }).at(-1)!);
  await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/makerspace/7/price-drop-open-items/settle",
    { method: "POST", body: JSON.stringify({ registration_id: 9, payment_id: 4, amount: "25.00" }) }));
  expect(screen.queryByText(/already gave back/)).toBeNull();
});

it("says what the payment already gave back when nobody tied it to a place", async () => {
  vi.mocked(staffRequest).mockResolvedValue([{ ...item, given_back: "120.00" }] as never);
  render(<QueryClientProvider client={new QueryClient()}><PriceDropOpenItems makerspaceId={7} canSettle={false} /></QueryClientProvider>);
  expect(await screen.findByText(/already gave back .*120.* of .*300.*Check whether that covered this person/)).toBeTruthy();
});
