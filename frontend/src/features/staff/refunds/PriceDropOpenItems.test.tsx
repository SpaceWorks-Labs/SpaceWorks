// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

import { staffRequest } from "../../../lib/api";
import { StructuredApiError } from "../../../lib/api/errors";
import { PriceDropOpenItems } from "./PriceDropOpenItems";

vi.mock("../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest: vi.fn() }));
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

it("says that the owed money could not be loaded and loads it again, but stays silent for a refused role", async () => {
  const mount = () => render(<QueryClientProvider client={new QueryClient()}><PriceDropOpenItems makerspaceId={7} canSettle /></QueryClientProvider>);
  vi.mocked(staffRequest).mockRejectedValueOnce(new StructuredApiError(503, { detail: "Down" })).mockResolvedValue([item] as never);
  const page = mount();
  fireEvent.click(await screen.findByRole("button", { name: "Retry" }));
  expect(await screen.findByText(/Registration #9 · Soldering class/)).toBeTruthy();
  page.unmount();
  vi.mocked(staffRequest).mockReset().mockRejectedValue(new StructuredApiError(403, { detail: "No" }));
  const { container } = mount();
  await waitFor(() => expect(staffRequest).toHaveBeenCalled());
  await new Promise(done => setTimeout(done));
  expect(container.textContent).toBe("");
});
