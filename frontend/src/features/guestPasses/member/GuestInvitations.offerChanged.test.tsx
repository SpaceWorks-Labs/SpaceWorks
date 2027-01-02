import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { memberRequest, StructuredApiError } from "../../../lib/api";
import { GuestInvitations } from "./GuestInvitations";

vi.mock("../../../lib/api", async (original) => ({ ...(await original<typeof import("../../../lib/api")>()), memberRequest: vi.fn() }));

// aud-security-3-r4 F2: accepting names the price shown; a new one comes back as 409 `offer_changed` and is shown first.
it("sends the price shown, shows the new one when it changed and accepts that one next", async () => {
  const offer = { id: 7, product_name: "Workshop day", day: "2026-12-30", sponsor_name: "", amount: "5.00", currency: "EUR" };
  const dearer = { ...offer, amount: "9.00" };
  let current = offer;
  const accepts: unknown[] = [];
  vi.mocked(memberRequest).mockImplementation(async (path: string, options?: RequestInit) => {
    if (path.endsWith("/guest-passes/invitations")) return [current];
    accepts.push(JSON.parse(String(options?.body)));
    if (accepts.length === 1) {
      current = dearer;
      throw new StructuredApiError(409, { code: "offer_changed", detail: "This offer changed since you opened it.", offer: dearer });
    }
    return {};
  });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <GuestInvitations makerspaceId={3} /></QueryClientProvider>);
  expect(await screen.findByText(/5\.00/)).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Accept pass" }));
  expect(await screen.findByText(/9\.00/)).toBeVisible();
  expect(screen.queryByText(/5\.00/)).toBeNull();
  expect(screen.getByText(/This offer changed/)).toBeVisible();
  await waitFor(() => expect(screen.getByRole("button", { name: "Accept pass" })).toBeEnabled());
  fireEvent.click(screen.getByRole("button", { name: "Accept pass" }));
  await waitFor(() => expect(accepts).toEqual([
    { amount: "5.00", currency: "EUR", product_name: "Workshop day" }, { amount: "9.00", currency: "EUR", product_name: "Workshop day" }]));
});
